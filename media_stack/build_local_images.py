#!/usr/bin/env python3
"""Build both media images from an attested Git archive in rootless Podman."""
import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import stat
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
    readlink -f /tmp/"$target" >> /output/nix-store-paths.txt
done
"""

PUBLISH = """set -eu
{
  IFS= read -r regular
  IFS= read -r sso
} < /output/nix-store-paths.txt
nix store sign --key-file /cache/signing_key --recursive "$regular" "$sso"
nix copy --to ssh://nix-cache-publish "$regular" "$sso"
"""
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
STORE_PATH = re.compile(r"/nix/store/[0-9a-z]{32}-[A-Za-z0-9+._?=-]+")
PUBLIC_KEY = re.compile(r"([A-Za-z0-9_.-]+):([A-Za-z0-9+/]+={0,2})")
BASE_CONFIG = "experimental-features = nix-command flakes"


def read_credential(directory, name, private=False):
    # The operator's bundle is outside the Git archive. Do not follow
    # symlinks or read special files; never put credential contents in argv.
    fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or (private and info.st_mode & 0o077)):
            raise ValueError(f"Unsafe credential file: {name}")
        data = stream.read(65537)
    if not data or len(data) > 65536:
        raise ValueError(f"Empty or oversized credential file: {name}")
    return data


def cache_mount(directory, destination, host, port, role):
    destination.mkdir(mode=0o700)
    names = ["known_hosts", "read_key"] if role == "read" else [
        "known_hosts", "publish_key", "signing_key"]
    for name in names:
        data = read_credential(directory, name, private=name != "known_hosts")
        with (destination / name).open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
    key = "read_key" if role == "read" else "publish_key"
    (destination / "ssh_config").write_text(f"""Host nix-cache-{role}
  HostName {host}
  Port {port}
  User nixcache
  IdentityFile /cache/{key}
  IdentitiesOnly yes
  IdentityAgent none
  BatchMode yes
  StrictHostKeyChecking yes
  UserKnownHostsFile /cache/known_hosts
  GlobalKnownHostsFile /dev/null
  UpdateHostKeys no
  ForwardAgent no
  ConnectTimeout 10
""")
    return ["--mount", f"type=bind,src={destination},dst=/cache,ro=true",
            "--env", "NIX_SSHOPTS=-F /cache/ssh_config"]


def trusted_keys(directory):
    keys = read_credential(directory, "trusted-public-keys").decode("ascii").split()
    if not keys:
        raise ValueError("At least one Nix public signing key is required")
    for key in keys:
        match = PUBLIC_KEY.fullmatch(key)
        try:
            valid = match and len(base64.b64decode(match[2], validate=True)) == 32
        except binascii.Error:
            valid = False
        if not valid:
            raise ValueError("Invalid Nix public signing key")
    return " ".join(keys)


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


def build(archive, commit, archive_sha256, runner, output, no_cache=False,
          cache_host=None, cache_port=2222, cache_credentials=None, publish=False):
    if not SHA.fullmatch(commit) or not DIGEST.fullmatch(archive_sha256):
        raise ValueError("Exact commit and SHA256 are required")
    if not RUNNER.fullmatch(runner):
        raise ValueError("Use a digest-pinned docker.io/nixos/nix image")
    if bool(cache_host) != bool(cache_credentials):
        raise ValueError("Use --cache-host and --cache-credentials together")
    if cache_host and (not HOST.fullmatch(cache_host) or not 1 <= cache_port <= 65535):
        raise ValueError("Invalid cache host or port")
    if publish and (not cache_host or no_cache):
        raise ValueError("Publishing requires SSH cache and a persistent local store")
    credentials = None
    if cache_host:
        credentials = Path(cache_credentials).absolute()
        if (credentials != credentials.resolve(strict=True)
                or not credentials.is_dir()
                or credentials.stat().st_uid != os.getuid()
                or credentials.stat().st_mode & 0o077):
            raise ValueError("Cache credential directory must be real, owned and private (0700)")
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
        nix_config = BASE_CONFIG
        read_args, publish_args = [], []
        if credentials is not None:
            keys = trusted_keys(credentials)
            read_args = cache_mount(credentials, work / "read", cache_host, cache_port, "read")
            nix_config += "\nrequire-sigs = true\nextra-substituters = ssh://nix-cache-read?priority=10"
            nix_config += "\nextra-trusted-public-keys = " + keys
            if publish:
                publish_args = cache_mount(credentials, work / "publish", cache_host, cache_port, "publish")
        subprocess.run([
            "podman", "--remote=false", "run", "--rm", "--pull=missing",
            "--userns=host", "--user", "0:0",
            # Nested Nix PID/mount/UTS namespaces require these settings
            # inside the rootless user namespace. No host-root privileges.
            "--cap-add=SYS_ADMIN", "--security-opt=unmask=/proc/*",
            "--security-opt=no-new-privileges",
            *cache_args, *read_args,
            "--mount", f"type=bind,src={source},dst=/source,ro=true",
            "--mount", f"type=bind,src={artifacts},dst=/output",
            "--env", "NIX_CONFIG=" + nix_config,
            "--entrypoint", "/bin/sh", runner, "-ec", BUILD,
        ], check=True)
        with lock.open("rb") as stream:
            if digest(stream) != lock_sha:
                raise RuntimeError("Pinned lock changed")
        paths_file = artifacts / "nix-store-paths.txt"
        if paths_file.is_symlink() or not paths_file.is_file():
            raise RuntimeError("Missing or invalid built Nix store path list")
        paths = paths_file.read_text().splitlines()
        if len(paths) != len(OUTPUTS) or not all(STORE_PATH.fullmatch(p) for p in paths):
            raise RuntimeError("Invalid built Nix store paths")
        # Publish in a second, unprivileged container. The build container
        # never receives publisher SSH credentials or the private signing key.
        if publish:
            subprocess.run([
                "podman", "--remote=false", "run", "--rm", "--pull=missing",
                "--userns=host", "--user", "0:0", "--security-opt=no-new-privileges",
                *cache_args, *publish_args,
                "--mount", f"type=bind,src={artifacts},dst=/output,ro=true",
                "--env", "NIX_CONFIG=" + BASE_CONFIG + "\nrequire-sigs = true",
                "--entrypoint", "/bin/sh", runner, "-ec", PUBLISH,
            ], check=True)
        paths_file.unlink()
        manifest = {
            "commit": commit,
            "source_archive_sha256": archive_sha256,
            "flake_lock_sha256": lock_sha,
            "runner": runner,
            "nix_cache_volume": volume,
            "ssh_cache_enabled": bool(cache_host),
            "ssh_cache_published": publish,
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
    parser.add_argument("--cache-host", help="Private Nix cache DNS name or IPv4 address")
    parser.add_argument("--cache-port", type=int, default=2222)
    parser.add_argument("--cache-credentials", type=Path, help="Private credential bundle directory")
    parser.add_argument("--publish", action="store_true", help="Sign and publish both outputs after build")
    print(json.dumps(build(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
