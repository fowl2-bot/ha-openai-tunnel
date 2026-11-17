#!/usr/bin/env python3
"""Read-only, least-privilege media queue snapshot for Home Assistant ingress.

This root-only collector owns *arr API keys. The non-root HTTP dashboard only
reads sanitized, world-readable snapshots from /data/status/overview.json.
No API keys, download IDs, download paths, or provider URLs are copied.
"""
import datetime
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

DATA = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
OUTPUT = DATA / "status" / "overview.json"
SOURCES = (
    ("sonarr", 8989),
    ("radarr", 7878),
)
MAX_RESPONSE_BYTES = 256 * 1024
MAX_ITEMS = 6
POLL_SECONDS = 30
STATUSES = {
    "queued", "paused", "downloading", "completed", "failed", "warning",
    "delay", "downloadClientUnavailable", "fallback", "unknown",
}


def clean_title(value: object) -> str:
    if not isinstance(value, str):
        return "Untitled"
    # Prevent HTML and terminal-control injection even before rendering.
    title = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    return title[:120] or "Untitled"


def summarize_queue(payload: object) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise ValueError("Unexpected queue response")
    records = payload["records"][:MAX_ITEMS]
    items = []
    for record in records:
        if not isinstance(record, dict):
            continue
        size = record.get("size")
        remaining = record.get("sizeleft")
        progress = None
        if (
            isinstance(size, (int, float)) and not isinstance(size, bool)
            and isinstance(remaining, (int, float)) and not isinstance(remaining, bool)
            and 0 < size < 1e15 and 0 <= remaining <= size
        ):
            progress = round(100 * (size - remaining) / size)
        raw_status = record.get("status")
        status = raw_status if isinstance(raw_status, str) and raw_status in STATUSES else "unknown"
        items.append({
            "title": clean_title(record.get("title")),
            "status": status,
            "progress": progress,
        })
    total = payload.get("totalRecords")
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        total = len(items)
    return {"state": "ok", "total": total, "items": items}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward X-Api-Key on a redirected request, even to loopback."""

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def fetch_queue(service: str, port: int) -> dict:
    api_key_path = DATA / "internal" / (service + ".key")
    key = api_key_path.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid API key")
    url = f"http://127.0.0.1:{port}/api/v3/queue?page=1&pageSize={MAX_ITEMS}"
    request = urllib.request.Request(url, headers={"X-Api-Key": key})
    # URL is fixed to loopback; never follow external redirects.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=5) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected queue redirect")
        data = response.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise ValueError("Queue response too large")
    return summarize_queue(json.loads(data))


def collect() -> dict:
    result = {"schema": 1, "updated": datetime.datetime.now(datetime.timezone.utc).isoformat(), "services": {}}
    for service, port in SOURCES:
        try:
            result["services"][service] = fetch_queue(service, port)
        except (OSError, UnicodeError, ValueError, urllib.error.URLError, json.JSONDecodeError):
            # Never leak authentication headers or sensitive API responses.
            result["services"][service] = {"state": "unavailable", "total": 0, "items": []}
    return result


def write_snapshot(payload: dict) -> None:
    directory = OUTPUT.parent
    if directory.is_symlink() or OUTPUT.is_symlink():
        raise RuntimeError("Refusing symlinked media status path")
    directory.mkdir(parents=True, exist_ok=True)
    # Explicitly readable to non-root dashboard, without granting access to
    # API credentials under /data/internal (0700).
    tmp = OUTPUT.with_name(f".overview.{os.getpid()}.tmp")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(tmp, flags, 0o644)
    # The parent launcher runs with umask 0027. This *sanitized* snapshot
    # must be world-readable to the non-root ingress process.
    os.fchmod(fd, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            json.dump(payload, target, separators=(",", ":"), ensure_ascii=True)
            target.write("\n")
        os.replace(tmp, OUTPUT)
    finally:
        if tmp.exists():
            tmp.unlink()


def main() -> None:
    once = len(sys.argv) == 2 and sys.argv[1] == "--once"
    if len(sys.argv) > 1 and not once:
        raise SystemExit("Usage: overview.py [--once]")
    while True:
        write_snapshot(collect())
        if once:
            return
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
