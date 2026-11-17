"""Read-only collector: queue compatibility, least privilege, no secret leakage."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import overview


class OverviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        (self.root / "internal").mkdir(parents=True)
        patcher = patch.multiple(
            overview,
            DATA=self.root,
            OUTPUT=self.root / "status/overview.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_queue_redacts_identifiers_paths_and_secrets(self):
        api_key = "a" * 64
        (self.root / "internal/sonarr.key").write_text(api_key)

        class Response:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def geturl(self): return "http://127.0.0.1:8989/api/v3/queue?page=1&pageSize=6"
            def read(self, limit):
                return json.dumps({
                    "totalRecords": 2,
                    "records": [{
                        "title": "Episode & <Special>",
                        "size": 100,
                        "sizeleft": 25,
                        "status": "downloading",
                        "apiKey": api_key,
                        "outputPath": "/private/media",
                        "downloadId": "torrent-secret",
                        "downloadClient": "client-name",
                    }],
                }).encode()

        class Opener:
            def open(self, request, timeout):
                self_request = request
                self.assertKey = self_request.get_header("X-api-key")
                assert self.assertKey == api_key
                assert timeout == 5
                return Response()

        with patch("overview.urllib.request.build_opener", return_value=Opener()):
            snapshot = overview.fetch_queue("sonarr", 8989)
        self.assertEqual(snapshot["total"], 2)
        self.assertEqual(snapshot["items"], [{
            "title": "Episode & <Special>",
            "status": "downloading",
            "progress": 75,
        }])
        serialized = json.dumps(snapshot)
        for value in (api_key, "torrent-secret", "/private/media", "client-name"):
            self.assertNotIn(value, serialized)

    def test_titles_statuses_and_progress_sanitized(self):
        snapshot = overview.summarize_queue({
            "totalRecords": 2,
            "records": [
                {"title": "<b>Me</b>\nsecret", "status": "downloading", "size": 10, "sizeleft": 5},
                {"title": "bad", "status": {"unexpected": True}, "size": -1, "sizeleft": 0},
            ],
        })
        self.assertEqual(snapshot["items"][0]["title"], "<b>Me</b> secret")
        self.assertEqual(snapshot["items"][0]["progress"], 50)
        self.assertEqual(snapshot["items"][1]["status"], "unknown")
        self.assertIsNone(snapshot["items"][1]["progress"])

    def test_redirects_never_forward_api_credentials(self):
        req = __import__("urllib.request", fromlist=["Request"]).Request(
            "http://127.0.0.1:8989/api/v3/queue",
            headers={"X-Api-Key": "do-not-forward"},
        )
        redirect = overview.NoRedirect()
        self.assertIsNone(redirect.redirect_request(
            req, None, 302, "moved", {}, "https://outside.example/api"
        ))

    def test_collector_degrades_gracefully_without_credentials(self):
        data = overview.collect()
        self.assertEqual(set(data["services"]), {"sonarr", "radarr"})
        self.assertTrue(all(x["state"] == "unavailable" for x in data["services"].values()))

    def test_status_is_world_readable_but_contains_only_sanitized_data(self):
        payload = {"schema": 1, "services": {"sonarr": {"state": "ok", "items": []}}}
        overview.write_snapshot(payload)
        self.assertEqual(json.loads(overview.OUTPUT.read_text()), payload)
        self.assertEqual(stat.S_IMODE(overview.OUTPUT.stat().st_mode), 0o644)
        self.assertEqual(list(overview.OUTPUT.parent.iterdir()), [overview.OUTPUT])

    def test_symlinked_snapshot_refused(self):
        overview.OUTPUT.parent.mkdir(parents=True)
        outside = self.root / "outside"
        outside.write_text("untouched")
        overview.OUTPUT.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            overview.write_snapshot({"schema": 1})
        self.assertEqual(outside.read_text(), "untouched")


if __name__ == "__main__":
    unittest.main()
