"""Unit tests for the legacy MCP stdio discovery compatibility shim."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


WRAPPER = Path(__file__).resolve().parents[1] / "wslc/mcp-legacy-stdio.py"


class LegacyMcpStdioTests(unittest.TestCase):
    def run_shim(self, requests, server):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "server.py"
            path.write_text(server)
            process = subprocess.Popen(
                [sys.executable, "-B", str(WRAPPER), sys.executable, "-B", str(path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            output, error = process.communicate(
                b"".join(json.dumps(req).encode() + b"\n" for req in requests),
                timeout=10,
            )
            return process.returncode, list(map(json.loads, output.splitlines())), error

    def test_discover_only_does_not_launch_legacy_child(self):
        requests = [
            {
                "jsonrpc": "2.0",
                "id": "OpenAI-mcp-discover",
                "method": "server/discover",
                "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}},
            },
        ]
        code, replies, error = self.run_shim(
            requests, 'raise SystemExit("legacy child should not launch")\n'
        )
        self.assertEqual(code, 0, error)
        self.assertEqual(
            replies,
            [
                {
                    "jsonrpc": "2.0",
                    "id": "OpenAI-mcp-discover",
                    "error": {"code": -32601, "message": "Method not found"},
                }
            ],
        )

    def test_discover_fallback_initialize_and_tool_discovery(self):
        requests = [
            {"jsonrpc": "2.0", "id": 0, "method": "server/discover"},
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        child = """
import json, sys
for line in sys.stdin:
    request = json.loads(line)
    method = request['method']
    if method == 'initialize':
        response = {'jsonrpc':'2.0','id':request['id'],'result': {'protocolVersion':'2025-11-25'}}
    elif method == 'tools/list':
        response = {'jsonrpc':'2.0','id':request['id'],'result': {'tools':[{'name':'example'}]}}
    elif method == 'notifications/initialized':
        continue
    else:
        raise SystemExit('unexpected method: ' + method)
    sys.stdout.write(json.dumps(response) + '\\n')
    sys.stdout.flush()
"""
        code, replies, stderr = self.run_shim(requests, child)
        self.assertEqual(code, 0, stderr)
        self.assertEqual([reply["id"] for reply in replies], [0, 1, 2])
        self.assertEqual(replies[0]["error"]["code"], -32601)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(replies[2]["result"]["tools"][0]["name"], "example")


if __name__ == "__main__":
    unittest.main()
