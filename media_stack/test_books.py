"""Books-only provisioner is opt-in, idempotent, and never rewrites user media."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from books import provision as books
import configure


class FakeBooksAPI:
    def __init__(self, entries=None):
        self.entries = list(entries or [])
        self.calls = []

    def __call__(self, method, path, payload=None, expected=(200,)):
        self.calls.append((method, path, payload))
        if method == "GET" and path == "/Library/VirtualFolders":
            return json.loads(json.dumps(self.entries))
        if method == "POST" and path.startswith("/Library/VirtualFolders?"):
            args = parse_qs(urlsplit(path).query)
            self.entries.append({"Name": args["name"][0], "CollectionType": args["collectionType"][0],
                                 "Locations": [args["paths"][0]]})
            return None
        if method == "POST" and path == "/Library/Refresh":
            return None
        raise AssertionError((method, path))


class BooksProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "media"
        self.root.mkdir()
        self.path = self.root / "audiobooks"
        self.library = {"Name": "Audiobooks", "CollectionType": "books", "Locations": [str(self.path)]}

    def test_explicit_boolean_opt_in_only(self):
        opts = Path(self.temp.name) / "options.json"
        self.assertFalse(books.books_enabled(opts))
        opts.write_text('{"auto_configure": true}')
        self.assertFalse(books.books_enabled(opts))
        for bad in [1, "true", None, {}, []]:
            opts.write_text(json.dumps({"audiobooks": bad}))
            with self.assertRaisesRegex(books.BooksError, "boolean"):
                books.books_enabled(opts)
        opts.write_text('{"audiobooks": true}')
        self.assertTrue(books.books_enabled(opts))
        other = Path(self.temp.name) / "unsafe"
        other.symlink_to(opts)
        with self.assertRaisesRegex(books.BooksError, "Unsafe"):
            books.books_enabled(other)

    def test_creates_only_new_empty_folder_and_new_library(self):
        api = FakeBooksAPI()
        self.assertEqual(books.ensure_books_library(self.root, api, manage_ownership=False), "new Books library initialized")
        self.assertTrue(self.path.is_dir())
        self.assertEqual(self.path.stat().st_mode & 0o7777, 0o2775)
        self.assertEqual(api.entries, [self.library])
        self.assertEqual(len([c for c in api.calls if c[0] == "POST"]), 2)

    def test_existing_library_exact_path_is_idempotent_no_scan(self):
        self.path.mkdir()
        self.path.chmod(0o700)
        sample = self.path / "mybook.m4b"
        sample.write_bytes(b"owned-book-original-data")
        api = FakeBooksAPI([self.library])
        self.assertEqual(books.ensure_books_library(self.root, api), "existing Books library preserved")
        self.assertEqual([x[0] for x in api.calls], ["GET"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o700)
        self.assertEqual(sample.read_bytes(), b"owned-book-original-data")

    def test_collision_name_other_location_fails_without_filesystem_write(self):
        api = FakeBooksAPI([{"Name": "Audiobooks", "CollectionType": "books", "Locations": ["/other/books"]}])
        with self.assertRaisesRegex(books.BooksError, "differs"):
            books.ensure_books_library(self.root, api)
        self.assertFalse(self.path.exists())
        self.assertFalse(any(c[0] == "POST" for c in api.calls))

    def test_collision_other_name_same_path_fails(self):
        api = FakeBooksAPI([{"Name": "Music", "CollectionType": "music", "Locations": [str(self.path)]}])
        with self.assertRaisesRegex(books.BooksError, "different library"):
            books.ensure_books_library(self.root, api)
        self.assertFalse(self.path.exists())

    def test_name_casefold_duplicate_or_wrong_type_rejected(self):
        for entries in (
            [dict(self.library, Name="AUDIOBOOKS")],
            [dict(self.library, CollectionType="music")],
            [self.library, self.library],
            [dict(self.library, Locations=[str(self.path), "/extra/path"])],
        ):
            with self.subTest(entries=entries):
                with self.assertRaises(books.BooksError):
                    books.ensure_books_library(self.root, FakeBooksAPI(entries))
                self.assertFalse(self.path.exists())

    def test_existing_foreign_file_and_symlink_never_modified(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        marker = outside / "private"
        marker.write_bytes(b"keep me")
        self.path.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(books.BooksError, "symlink"):
            books.ensure_books_library(self.root, FakeBooksAPI())
        self.assertEqual(marker.read_bytes(), b"keep me")
        self.path.unlink()
        self.path.write_text("not a directory")
        with self.assertRaisesRegex(books.BooksError, "not a directory"):
            books.ensure_books_library(self.root, FakeBooksAPI())

    def test_missing_unmounted_root_fails_without_creating_tree(self):
        missing = self.root / "missing"
        with self.assertRaisesRegex(books.BooksError, "root"):
            books.ensure_books_library(missing, FakeBooksAPI())
        self.assertFalse(missing.exists())

    def test_mapped_ci_path_does_not_write_host_layout(self):
        api = FakeBooksAPI()
        mapped = Path("/media/media-stack")
        books.ensure_books_library(self.root, api, manage_ownership=False, jellyfin_root=mapped)
        self.assertEqual(api.entries[0]["Locations"], ["/media/media-stack/audiobooks"])
        self.assertTrue(self.path.is_dir())

    def test_existing_folder_state_not_rewritten_on_api_failure(self):
        self.path.mkdir()
        marker = self.path / "original.mp3"
        marker.write_bytes(b"hands off")
        class Failing:
            def __call__(self, method, path, **kwargs):
                raise books.BooksError("API failure")
        with self.assertRaisesRegex(books.BooksError, "API failure"):
            books.ensure_books_library(self.root, Failing())
        self.assertEqual(marker.read_bytes(), b"hands off")

    def test_configure_only_opt_in_in_sso(self):
        opts = Path(self.temp.name) / "options.json"
        opts.write_text('{"auto_configure": true, "audiobooks": true}')
        with patch.object(configure, "OPTIONS", opts):
            self.assertFalse(configure.audiobooks_enabled())
            with patch.dict(os.environ, {"MEDIA_STACK_SSO_PROTOTYPE": "true"}):
                self.assertTrue(configure.audiobooks_enabled())
                opts.write_text('{"audiobooks": "yes"}')
                with self.assertRaisesRegex(ValueError, "boolean"):
                    configure.audiobooks_enabled()


if __name__ == "__main__":
    unittest.main()
