#!/usr/bin/env python3
"""Build both media images from an attested Git archive in rootless Podman."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
RUNNER = re.compile(r"docker\.io/nixos/nix@sha256:[0-9a-f]{64}")
OUTPUTS = {
    "mediaImage": "haos-media-stack-ci.tar.gz",
    "ssoPrototypeImage": "haos-media-stack-sso-ci.tar.gz",
}
BUILD = """set -eu
nix --version > /output/nix-version.txt
for target in mediaImage ssoPrototypeImage; do
    nix build --no-update-lock-file --no-write-lock-file \
      --option sandbox true --option sandbox-fallback false --option build-users-group "" \
      --max-jobs 1 --cores 2 --out-link /tmp/"$target" \
      "path:/source/media_stack#$target"
    case "$target" in
      mediaImage) name=haos-media-stack-ci.tar.gz ;;
      ssoPrototypeImage) name=haos-media-stack-sso-ci.tar.gz ;;
    esac
    cp -L /tmp/"$target" /output/"$name"
done
"""


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


def build(archive, commit, archive_sha256, runner, output, no_cache=False):
    if not SHA.fullmatch(commit) or not DIGEST.fullmatch(archive_sha256):
        raise ValueError("Exact commit and SHA256 are required")
    if not RUNNER.fullmatch(runner):
        raise ValueError("Use a digest-pinned docker.io/nixos/nix image")
    output = Path(output).absolute()
    parent = output.parent.resolve(strict=True)
    if output.parent != parent or output.exists() or output.is_symlink():
        raise ValueError("Use a new output directory under an existing real directory")
    if any(c in str(parent) for c in (":", ",", "\n")):
        raise ValueError("Unsafe Podman mount path")
    # A rootful Podman invocation is deliberately rejected.
    if subprocess.check_output(
        ["podman", "--remote=false", "info", "--format", "{{.Host.Security.Rootless}}"], text=True
    ).strip() != "true":
        raise RuntimeError("Rootless Podman is required")
    with tempfile.TemporaryDirectory(prefix=".media-build-", dir=parent) as temp:
        work = Path(temp)
        source = work / "source"
        source.mkdir()
        artifacts = work / "artifacts"
        artifacts.mkdir()
        with Path(archive).open("rb") as stream:
            if digest(stream) != archive_sha256:
                raise ValueError("Source archive SHA256 mismatch")
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r:*") as tree:
                if tree.pax_headers.get("comment") != commit:
                    raise ValueError("Git archive commit mismatch")
                selected = []
                for member in tree.getmembers():
                    path = Path(member.name)
                    if path.is_absolute() or ".." in path.parts:
                        raise ValueError("Unsafe archive path")
                    if not path.parts or path.parts[0] != "media_stack":
                        continue
                    if not (member.isfile() or member.isdir()):
                        raise ValueError("Non-regular media source")
                    selected.append(member)
                tree.extractall(source, members=selected, filter="data")
        lock = source / "media_stack" / "flake.lock"
        with lock.open("rb") as stream:
            lock_sha = digest(stream)
        if not (source / "media_stack" / "flake.nix").is_file():
            raise ValueError("Missing flake")
        # A named volume copies the base image's initial /nix on first use.
        # Pin to the full runner digest to avoid Nix DB/profile version drift.
        volume = None if no_cache else "media-nix-" + runner.rsplit(":", 1)[1]
        cache_args = [] if volume is None else ["--volume", f"{volume}:/nix"]
        subprocess.run([
            "podman", "--remote=false", "run", "--rm", "--pull=missing",
            "--userns=host", "--user", "0:0",
            # Nested Nix PID/mount/UTS namespaces require these settings
            # inside the rootless user namespace. No host-root privileges.
            "--cap-add=SYS_ADMIN", "--security-opt=unmask=/proc/*",
            "--security-opt=no-new-privileges",
            *cache_args,
            "--mount", f"type=bind,src={source},dst=/source,ro=true",
            "--mount", f"type=bind,src={artifacts},dst=/output",
            "--env", "NIX_CONFIG=experimental-features = nix-command flakes",
            "--entrypoint", "/bin/sh", runner, "-ec", BUILD,
        ], check=True)
        with lock.open("rb") as stream:
            if digest(stream) != lock_sha:
                raise RuntimeError("Pinned lock changed")
        manifest = {
            "commit": commit,
            "source_archive_sha256": archive_sha256,
            "flake_lock_sha256": lock_sha,
            "runner": runner,
            "nix_cache_volume": volume,
            "nix_version": (artifacts / "nix-version.txt").read_text().strip(),
            "images": {},
            "installed": False,
            "smoke_tested": False,
        }
        for target, name in OUTPUTS.items():
            path = artifacts / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError(f"Missing or invalid build output: {name}")
            with path.open("rb") as stream:
                manifest["images"][target] = {
                    "file": name, "sha256": digest(stream), "bytes": path.stat().st_size
                }
        (artifacts / "BUILD-MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        artifacts.rename(output)
        return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--runner", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--no-cache", action="store_true", help="Use a disposable Nix store")
    print(json.dumps(build(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
