"""Host-only build driver tests; no container engine or network."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_local_images as driver


class BuildDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / "source.tar.gz"
        self.commit = "a" * 40
        self.runner = "docker.io/nixos/nix@sha256:" + "b" * 64
        self.output = self.root / "output"
        with tarfile.open(self.archive, "w:gz", format=tarfile.PAX_FORMAT,
                          pax_headers={"comment": self.commit}) as tree:
            for name, data in (("media_stack/flake.nix", b"flake"),
                               ("media_stack/flake.lock", b"lock")):
                member = tarfile.TarInfo(name)
                member.size = len(data)
                tree.addfile(member, io.BytesIO(data))
        self.sha = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        rootless = patch.object(driver.subprocess, "check_output", return_value="true\n")
        self.rootless = rootless.start()
        self.addCleanup(rootless.stop)

    def build(self, **changes):
        args = dict(archive=self.archive, commit=self.commit, archive_sha256=self.sha,
                    runner=self.runner, output=self.output)
        args.update(changes)
        return driver.build(**args)

    def fake_run(self, args, *, check):
        self.assertTrue(check)
        self.assertEqual(args[:4], ["podman", "--remote=false", "run", "--rm"])
        self.assertIn("--userns=host", args)
        self.assertIn("--cap-add=SYS_ADMIN", args)
        self.assertIn("--security-opt=unmask=/proc/*", args)
        self.assertIn("--security-opt=no-new-privileges", args)
        self.assertNotIn("--privileged", args)
        self.assertNotIn("--publish", args)
        self.assertNotIn("--network=host", args)
        self.assertIn("--no-update-lock-file", args[-1])
        self.assertIn("--no-write-lock-file", args[-1])
        self.assertIn("--option sandbox true", args[-1])
        self.assertIn("--option sandbox-fallback false", args[-1])
        source_arg = next(x for x in args if x.endswith("dst=/source,ro=true"))
        source = Path(source_arg.split("src=", 1)[1].split(",dst=", 1)[0])
        self.assertEqual((source / "media_stack/flake.lock").read_bytes(), b"lock")
        dest_arg = next(x for x in args if x.endswith("dst=/output"))
        dest = Path(dest_arg.split("src=", 1)[1].split(",dst=", 1)[0])
        (dest / "nix-version.txt").write_text("nix (test)\n")
        (dest / "nix-store-paths.txt").write_text(
            "/nix/store/" + "a" * 32 + "-media.tar.gz\n"
            "/nix/store/" + "b" * 32 + "-sso.tar.gz\n")
        for name in driver.OUTPUTS.values():
            (dest / name).write_bytes(name.encode())

    def test_two_outputs_with_manifest(self):
        with patch.object(driver.subprocess, "run", side_effect=self.fake_run):
            manifest = self.build()
        self.assertEqual(manifest["nix_cache_volume"], "media-nix-" + "b" * 64)
        self.assertFalse(manifest["installed"])
        self.assertFalse(manifest["smoke_tested"])
        self.assertEqual(set(manifest["images"]), set(driver.OUTPUTS))
        self.assertEqual(json.loads((self.output / "BUILD-MANIFEST.json").read_text()), manifest)
        for entry in manifest["images"].values():
            self.assertEqual(hashlib.sha256((self.output / entry["file"]).read_bytes()).hexdigest(),
                             entry["sha256"])

    def test_cold_build_opt_out(self):
        with patch.object(driver.subprocess, "run", side_effect=self.fake_run) as run:
            manifest = self.build(no_cache=True)
        self.assertIsNone(manifest["nix_cache_volume"])
        self.assertNotIn("--volume", run.call_args.args[0])

    def test_persistent_volume_pinned_to_runner(self):
        with patch.object(driver.subprocess, "run", side_effect=self.fake_run) as run:
            self.build()
        self.assertIn("media-nix-" + "b" * 64 + ":/nix", run.call_args.args[0])

    def credentials(self):
        bundle = self.root / "credentials"
        bundle.mkdir(mode=0o700)
        for name, value in {
            "known_hosts": "pinned host key",
            "trusted-public-keys": "builder:" + base64.b64encode(bytes(32)).decode(),
            "read_key": "READ-SECRET",
            "publish_key": "PUBLISH-SECRET",
            "signing_key": "SIGNING-SECRET",
        }.items():
            path = bundle / name
            path.write_text(value)
            path.chmod(0o600)
        return bundle

    def test_read_only_ssh_cache(self):
        bundle = self.credentials()
        def run(args, *, check):
            mount = next(x for x in args if x.endswith("dst=/cache,ro=true"))
            directory = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
            self.assertEqual(set(x.name for x in directory.iterdir()),
                             {"known_hosts", "read_key", "ssh_config"})
            config = (directory / "ssh_config").read_text()
            self.assertIn("StrictHostKeyChecking yes", config)
            self.assertIn("HostName cache.example.ts.net", config)
            self.assertIn("IdentityAgent none", config)
            self.assertIn("extra-substituters = ssh://nix-cache-read?priority=10",
                          " ".join(args))
            self.assertIn("require-sigs = true", " ".join(args))
            self.assertNotIn("trusted=true", " ".join(args))
            self.assertNotIn("READ-SECRET", " ".join(args))
            self.fake_run(args, check=check)
        with patch.object(driver.subprocess, "run", side_effect=run) as cmd:
            manifest = self.build(cache_host="cache.example.ts.net", cache_credentials=bundle)
        self.assertEqual(cmd.call_count, 1)
        self.assertTrue(manifest["ssh_cache_enabled"])
        self.assertFalse(manifest["ssh_cache_published"])
        self.assertFalse((self.output / "nix-store-paths.txt").exists())

    def test_publication_separate_from_build(self):
        bundle = self.credentials()
        stages = []
        def run(args, *, check):
            mount = next(x for x in args if x.endswith("dst=/cache,ro=true"))
            directory = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
            names = set(x.name for x in directory.iterdir())
            stages.append(names)
            if len(stages) == 1:
                self.fake_run(args, check=check)
                self.assertNotIn("signing_key", names)
                self.assertNotIn("publish_key", names)
            else:
                self.assertIn("signing_key", names)
                self.assertIn("publish_key", names)
                self.assertNotIn("read_key", names)
                self.assertNotIn("--cap-add=SYS_ADMIN", args)
                self.assertIn("nix store sign", args[-1])
                self.assertIn("nix copy --to ssh://nix-cache-publish", args[-1])
                self.assertIn("media-nix-" + "b" * 64 + ":/nix", args)
                self.assertNotIn("SIGNING-SECRET", " ".join(args))
        with patch.object(driver.subprocess, "run", side_effect=run):
            manifest = self.build(cache_host="cache.example.ts.net", cache_credentials=bundle,
                                  publish=True)
        self.assertEqual(len(stages), 2)
        self.assertTrue(manifest["ssh_cache_published"])
        self.assertFalse((self.output / "nix-store-paths.txt").exists())

    def test_invalid_cache_configuration(self):
        bundle = self.credentials()
        with patch.object(driver.subprocess, "run") as run:
            for changes in (
                {"cache_host": "cache.example.ts.net"},
                {"cache_credentials": bundle},
                {"cache_host": "host\nProxyCommand malicious", "cache_credentials": bundle},
                {"cache_host": "host", "cache_port": 0, "cache_credentials": bundle},
                {"publish": True},
                {"cache_host": "host", "cache_credentials": bundle, "publish": True,
                 "no_cache": True},
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    self.build(**changes)
            (bundle / "read_key").chmod(0o644)
            with self.assertRaises(ValueError):
                self.build(cache_host="host", cache_credentials=bundle)
            run.assert_not_called()

    def test_symlink_credential_rejected(self):
        bundle = self.credentials()
        (bundle / "read_key").unlink()
        (bundle / "read_key").symlink_to(bundle / "publish_key")
        with patch.object(driver.subprocess, "run") as run, self.assertRaises(OSError):
            self.build(cache_host="host", cache_credentials=bundle)
        run.assert_not_called()

    def test_bad_public_signing_key(self):
        bundle = self.credentials()
        (bundle / "trusted-public-keys").write_text("builder:invalid")
        with patch.object(driver.subprocess, "run") as run, self.assertRaises(ValueError):
            self.build(cache_host="host", cache_credentials=bundle)
        run.assert_not_called()

    def test_failed_publication_no_success_directory(self):
        bundle = self.credentials()
        with patch.object(driver.subprocess, "run", side_effect=[
            None, subprocess.CalledProcessError(1, ["podman"])
        ]) as run:
            def stage(args, *, check):
                if run.call_count == 1:
                    self.fake_run(args, check=check)
                else:
                    raise subprocess.CalledProcessError(1, ["podman"])
            run.side_effect = stage
            with self.assertRaises(subprocess.CalledProcessError):
                self.build(cache_host="host", cache_credentials=bundle, publish=True)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".media-build-*")), [])

    def test_invalid_inputs_no_build(self):
        with patch.object(driver.subprocess, "run") as run:
            for changes in ({"archive_sha256": "0" * 64}, {"commit": "0" * 40},
                            {"runner": "docker.io/nixos/nix:latest"}):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    self.build(**changes)
            run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_rootful_refused(self):
        self.rootless.return_value = "false\n"
        with patch.object(driver.subprocess, "run") as run, self.assertRaises(RuntimeError):
            self.build()
        run.assert_not_called()

    def test_failed_build_has_no_success_directory(self):
        with patch.object(driver.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, ["podman"])):
            with self.assertRaises(subprocess.CalledProcessError):
                self.build()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".media-build-*")), [])

    def test_existing_output_refused(self):
        self.output.mkdir()
        with patch.object(driver.subprocess, "run") as run, self.assertRaises(ValueError):
            self.build()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
