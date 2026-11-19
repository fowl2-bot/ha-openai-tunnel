"""Self-contained HTTP contract tests; run without Docker/iPhone/real media."""
import http.server
import json
import os
import sys
import threading
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import Jellyfin, ProbeError

USER = "11111111111111111111111111111111"
LIBRARY = "22222222222222222222222222222222"
BOOK = "33333333333333333333333333333333"
SECRET = "synthetic-token-never-log"


class FakeJellyfin(http.server.BaseHTTPRequestHandler):
    user_admin = False
    log_message = lambda *args: None

    def respond(self, code, content, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.end_headers()
        self.wfile.write(content if isinstance(content, bytes) else json.dumps(content).encode())

    def route(self):
        path = self.path.split("?", 1)[0]
        auth = self.headers.get("Authorization", "")
        if f'Token="{SECRET}"' not in auth:
            return self.respond(401, {})
        if path == "/jellyfin/Users/Me":
            return self.respond(200, {"Id": USER, "Name": "NonAdmin", "Policy": {"IsAdministrator": self.user_admin}})
        if path == f"/jellyfin/Users/{USER}/Views":
            return self.respond(200, {"Items": [{"Name": "Audiobooks", "Id": LIBRARY, "CollectionType": "books"}]})
        if path == "/jellyfin/Items":
            return self.respond(200, {"Items": [{"Id": BOOK, "Type": "AudioBook", "RunTimeTicks": 90000000,
                "MediaSources": [{"Container": "m4b"}], "Chapters": [{"Name": "Opening", "StartPositionTicks": 0},
                {"Name": "Middle", "StartPositionTicks": 30000000}, {"Name": "Finale", "StartPositionTicks": 60000000}]}]})
        if path == f"/jellyfin/Items/{BOOK}/Download":
            if self.headers.get("Range") != "bytes=0-31":
                return self.respond(400, {})
            return self.respond(206, b"TEST_AUDIO_STREAM", "audio/mp4")
        if path == f"/jellyfin/UserItems/{BOOK}/UserData":
            if self.command == "POST":
                self.server.last_write = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                return self.respond(200, self.server.last_write)
            return self.respond(200, getattr(self.server, "last_write", {"PlaybackPositionTicks": 0}))
        return self.respond(404, {})

    do_GET = route
    do_POST = route


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeJellyfin)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def client(self):
        return Jellyfin(f"http://127.0.0.1:{self.server.server_port}/jellyfin/", SECRET, USER)

    def test_bookplayer_uses_nonadmin_token_and_books_view(self):
        client = self.client()
        self.assertFalse(client.verify_identity()["Policy"]["IsAdministrator"])
        self.assertEqual(client.library()["Id"], LIBRARY)
        items = client.books(LIBRARY)
        self.assertEqual(len(items), 1)
        self.assertTrue(client.usable_item(items[0]))
        self.assertEqual([c["Name"] for c in items[0]["Chapters"]], ["Opening", "Middle", "Finale"])
        self.assertEqual(client.verify_download(BOOK), {"download_http": 206, "unauthenticated_http": 401})

    def test_admin_account_rejected(self):
        with patch.object(FakeJellyfin, "user_admin", True):
            with self.assertRaisesRegex(ProbeError, "non-administrator"):
                self.client().verify_identity()

    def test_only_explicit_disposable_progress_mutation(self):
        client = self.client()
        with patch.dict(os.environ, {"BOOKS_DISPOSABLE_WRITE_TEST": "false"}):
            with self.assertRaisesRegex(ProbeError, "disposable"):
                client.push_progress(BOOK, 30000000, 33.3)
        with patch.dict(os.environ, {"BOOKS_DISPOSABLE_WRITE_TEST": "true"}):
            client.push_progress(BOOK, 30000000, 33.3)
        self.assertEqual(client.read_progress(BOOK)["PlaybackPositionTicks"], 30000000)

    def test_rejects_credential_exposure_to_insecure_remote_url(self):
        with self.assertRaisesRegex(ProbeError, "HTTPS"):
            Jellyfin("http://192.0.2.1:8096", SECRET, USER)
        with self.assertRaisesRegex(ProbeError, "Invalid"):
            Jellyfin("https://user:password@example.org", SECRET, USER)
        with self.assertRaisesRegex(ProbeError, "unsafe"):
            Jellyfin("https://example.org", SECRET + '\"', USER)

    def test_rejects_invalid_ids_before_network(self):
        with self.assertRaisesRegex(ProbeError, "Invalid"):
            self.client().books("/etc/passwd")
        with self.assertRaisesRegex(ProbeError, "Invalid"):
            self.client().push_progress("../secrets", 0, 0)
        self.assertFalse(self.client().usable_item({"Id": BOOK, "Type": "AudioBook", "RunTimeTicks": 0}))

    def test_auth_and_download_do_not_put_secret_in_url(self):
        with self.assertRaises(ProbeError) as err:
            Jellyfin(f"http://127.0.0.1:{self.server.server_port}/jellyfin", "wrong-secret", USER).verify_identity()
        self.assertNotIn("wrong-secret", str(err.exception))
        self.assertEqual(self.client().request("GET", "/Users/Me")[0], 200)


if __name__ == "__main__":
    unittest.main()
