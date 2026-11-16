#!/usr/bin/env python3
"""Compatibility for older stdio MCP servers that exit on modern discovery.

MCP 2026-07-28 clients probe with server/discover before using a legacy
initialize handshake. rmcp 2.x servers terminate if the first request is not
initialize, so respond to that single unsupported method with -32601 and
transparently forward all remaining stdio messages to the legacy child.

All JSON-RPC payloads except server/discover are forwarded byte-for-byte.
Never log request bodies: they may contain credentials.
"""

import json
import signal
import subprocess
import sys
import threading
from typing import BinaryIO


def run(argv: list[str], source: BinaryIO, dest: BinaryIO) -> int:
    child: subprocess.Popen[bytes] | None = None
    stdout_thread: threading.Thread | None = None
    output_lock = threading.Lock()

    def write(data: bytes) -> None:
        with output_lock:
            dest.write(data)
            dest.flush()

    def forward_output(stream: BinaryIO) -> None:
        for line in stream:
            write(line)

    def stop_child(signum: int, _frame: object) -> None:
        if child is not None and child.poll() is None:
            child.send_signal(signum)
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop_child)
    signal.signal(signal.SIGINT, stop_child)

    try:
        for line in source:
            try:
                request = json.loads(line)
            except (ValueError, UnicodeError):
                request = None

            if isinstance(request, dict) and request.get("method") == "server/discover":
                # Only pre-2026 servers are wrapped here. The conventional
                # method-not-found error gives the client evidence to retry
                # with initialize on the SAME stdio connection.
                if "id" in request:
                    write(
                        json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "id": request["id"],
                                "error": {"code": -32601, "message": "Method not found"},
                            },
                            separators=(",", ":"),
                        ).encode("utf-8")
                        + b"\n"
                    )
                continue

            if child is None:
                child = subprocess.Popen(
                    argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=None,  # stderr remains an operator-visible log
                    bufsize=0,
                )
                assert child.stdout is not None
                stdout_thread = threading.Thread(
                    target=forward_output, args=(child.stdout,), daemon=True
                )
                stdout_thread.start()

            if child.poll() is not None:
                return child.returncode or 1
            assert child.stdin is not None
            try:
                child.stdin.write(line)
                child.stdin.flush()
            except BrokenPipeError:
                return child.wait() or 1

        if child is None:
            return 0
        if child.stdin is not None:
            child.stdin.close()
        code = child.wait()
        if stdout_thread is not None:
            stdout_thread.join(timeout=5)
        return code
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: mcp-legacy-stdio.py <server> [args...]", file=sys.stderr)
        return 2
    return run(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
