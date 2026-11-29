#!/usr/bin/env python3
"""Prepare a Supervisor Local apps catalogue from committed local Git only.

Source preparation is offline. NEVER installs apps, writes /local_apps,
pulls images, changes existing Supervisor slugs, or contacts a Git remote.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

DEFAULT_APPS = ("openai_tunnel", "openai_tunnel_oauth", "dev_shell_mcp")
APP = re.compile(r"[a-z][a-z0-9_-]*")
LOCAL_IMAGE = re.compile(r"[a-zA-Z0-9_.-]+:[a-zA-Z0-9_.-]+")


def git(root: Path, *args: str) -> bytes:
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    p = subprocess.run(["git", "-C", str(root), *args], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("Local Git failed: " + p.stderr.decode(errors="replace")[:300])
    return p.stdout



def rewrite_manifest(source_text: str, app: str) -> tuple[str, str]:
    """Rewrite a *deliberately restricted* subset of YAML, failing closed.

    We do not ship a YAML parser on Dev Shell. Reject shorthand maps, anchors,
    aliases, duplicate keys, and ambiguous network/port forms rather than
    pretending regular expressions can parse arbitrary YAML.
    """
    lines = source_text.splitlines(keepends=True)
    if not lines or any(not line.endswith("\n") for line in lines):
        raise ValueError(f"{app}: manifest needs newline-terminated fields")
    if re.search(r"(?m)^\s*[&*!]|<<\s*:", source_text):
        raise ValueError(f"{app}: unsupported YAML anchors/tags/merges")
    positions: dict[str, int] = {}
    for i, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            continue
        matched = re.fullmatch(r"([a-z][a-z_0-9]*):[ \t]*(.*)\n", line)
        if not matched:
            raise ValueError(f"{app}: unsupported top-level YAML syntax")
        key = matched.group(1)
        if key in positions:
            raise ValueError(f"{app}: duplicate top-level {key}")
        positions[key] = i

    def scalar(key: str) -> str:
        if key not in positions:
            raise ValueError(f"{app}: missing {key}")
        return lines[positions[key]].split(":", 1)[1].strip()

    if scalar("slug").strip(chr(34) + chr(39)) != app:
        raise ValueError(f"{app}: manifest slug mismatch")
    version = scalar("version").strip(chr(34) + chr(39))
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"{app}: bad version")
    name = scalar("name")
    if name.startswith('"'):
        name = json.loads(name)
    elif name.startswith("'") and name.endswith("'"):
        name = name[1:-1]
    if not isinstance(name, str) or not name:
        raise ValueError(f"{app}: bad name")
    if "host_network" in positions:
        if scalar("host_network") != "false":
            raise ValueError(f"{app}: host-network setting not explicitly false")
    if "ports" in positions and scalar("ports") not in ("",):
        raise ValueError(f"{app}: inline/other ports format unsupported")
    if "options" in positions and scalar("options") not in ("",):
        raise ValueError(f"{app}: inline options not allowed")
    for key in ("url", "image"):
        if key in positions and (not scalar(key) or scalar(key) in ("|", ">")):
            raise ValueError(f"{app}: unsupported {key}")
    if "boot" in positions and scalar("boot") in ("", "|", ">"):
        raise ValueError(f"{app}: unsupported boot")
    if any("\t" in line[:len(line)-len(line.lstrip())] for line in lines):
        raise ValueError(f"{app}: tabs not supported for indentation")

    # Process blocks from the END so indices remain stable. Validates the
    # *entire* ports mapping; never leave an unspecified entry reachable.
    for key in sorted(("ports", "options"), key=lambda k: positions.get(k, -1),
                      reverse=True):
        if key not in positions:
            continue
        index = positions[key]
        following = min((j for j in positions.values() if j > index),
                        default=len(lines))
        seen: set[str] = set()
        for j in range(index + 1, following):
            line = lines[j]
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith("  ") or line.startswith("   "):
                # Only an exact two-space, flat mapping is supported.
                # YAML permits deeper first-level indentation; silently
                # ignoring it can preserve auto_configure: true.
                # Reject nested and alternative layouts instead.
                raise ValueError(f"{app}: unsupported {key} child indentation")
            token = re.fullmatch(r"  ([a-zA-Z0-9_/-]+):[ \t]*(.*)\n", line)
            if not token:
                raise ValueError(f"{app}: unsupported {key} entry")
            item, value = token.groups()
            if item in seen:
                raise ValueError(f"{app}: duplicate {key} entry")
            seen.add(item)
            if key == "ports":
                if not re.fullmatch(r"[0-9]{1,5}/(tcp|udp)", item):
                    raise ValueError(f"{app}: invalid port mapping")
                lines[j] = f"  {item}: null\n"
            elif item == "auto_configure":
                if value not in ("true", "false"):
                    raise ValueError(f"{app}: invalid auto_configure")
                lines[j] = "  auto_configure: false\n"

    lines[positions["name"]] = ("name: " + json.dumps(
        name + " (local staging)", ensure_ascii=False) + "\n")
    for key in ("image", "url"):
        if key in positions:
            lines[positions[key]] = ""
    if "boot" in positions:
        lines[positions["boot"]] = "boot: manual_only\n"
    else:
        lines.append("boot: manual_only\n")
    rendered = "".join(lines)
    if ("github.com/fowl2-bot" in rendered or
            "ghcr.io/fowl2-bot" in rendered or
            re.search(r"(?m)^image:", rendered)):
        raise ValueError(f"{app}: suspended external image/source remains")
    return rendered, version


def prepare(source: Path, output: Path, apps: list[str],
            image_bases: dict[str, str] | None = None) -> dict:
    source = source.resolve(strict=True)
    output = output.absolute()
    # Resolve the full parent rather than comparing lexical paths: an
    # apparently external symlink can target the protected source tree.
    # Do not implicitly create output parents or follow their symlinks.
    resolved_parent = output.parent.resolve(strict=True)
    if (not resolved_parent.is_dir() or resolved_parent != output.parent or
            output.is_symlink()):
        raise ValueError("Output parent must be an existing nonsymlink directory")
    if resolved_parent.is_relative_to(source):
        raise ValueError("Output must be outside the source worktree")
    image_bases = image_bases or {}
    if not apps or len(apps) != len(set(apps)) or any(not APP.fullmatch(a) for a in apps):
        raise ValueError("Apps must be unique, safe directory names")
    if any(a not in apps for a in image_bases):
        raise ValueError("Image base supplied for an app that is not selected")
    if output.exists():
        raise FileExistsError("Refusing to overwrite an existing candidate")
    # Freeze one immutable tree ID. Never dereference the mutable HEAD
    # during the rest of the transaction.
    sha = git(source, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", sha):
        raise ValueError("Invalid local Git commit identity")
    temp = Path(tempfile.mkdtemp(prefix=".local-apps-", dir=resolved_parent))
    manifest = {"local_git_commit": sha, "installed": False, "apps": []}
    try:
        for app in apps:
            tracked = git(source, "ls-tree", "-r", "-z", sha, "--", app).split(b"\0")
            blobs: dict[str, tuple[bytes, int]] = {}
            for entry in tracked:
                if not entry:
                    continue
                meta, sep, raw = entry.partition(b"\t")
                if not sep:
                    raise ValueError(f"{app}: invalid Git tree entry")
                mode, kind, _ = meta.split(b" ")
                relative = PurePosixPath(raw.decode("utf-8"))
                if (relative.is_absolute() or ".." in relative.parts or
                        not relative.parts or relative.parts[0] != app or
                        kind != b"blob" or mode not in (b"100644", b"100755")):
                    raise ValueError(f"{app}: unsafe Git tree object")
                data = git(source, "show", f"{sha}:{relative}")
                on_disk = source.joinpath(*relative.parts)
                if (not on_disk.is_file() or on_disk.is_symlink() or
                        on_disk.read_bytes() != data):
                    # This check catches assume-unchanged / skip-worktree too.
                    raise ValueError(f"{app}: uncommitted source differs from HEAD")
                blobs[str(relative)] = (data, int(mode.decode(), 8) & 0o777)
            manifest_key = app + "/config.yaml"
            if manifest_key not in blobs:
                raise ValueError(f"{app}: manifest missing from HEAD")
            rendered, version = rewrite_manifest(
                blobs[manifest_key][0].decode("utf-8"), app)
            for relative, (data, permissions) in blobs.items():
                dst = temp.joinpath(*PurePosixPath(relative).parts)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
                dst.chmod(permissions)
            dst_app = temp / app
            dockerfile = dst_app / "Dockerfile"
            base = image_bases.get(app)
            if dockerfile.exists():
                if base:
                    raise ValueError(f"{app}: source app already has a Dockerfile")
                method = "source-build"
            else:
                if base is None or not LOCAL_IMAGE.fullmatch(base):
                    raise ValueError(f"{app}: requires explicit locally imported OCI base tag")
                dockerfile.write_text(
                    f"FROM {base}\n"
                    f'LABEL io.hass.type="app" io.hass.arch="amd64" '
                    f'io.hass.version="{version}"\n')
                method = "local-imported-oci-build"
            (dst_app / "config.yaml").write_text(rendered)
            manifest["apps"].append({
                "slug": "local_" + app, "version": version, "method": method,
                "local_base": base, "files": len(blobs),
                "boot": "manual_only", "ports_disabled": True,
                "config_sha256": hashlib.sha256(rendered.encode()).hexdigest()
            })
        (temp / "SOURCE-MANIFEST.json").write_text(
            json.dumps(manifest, indent=2) + "\n")
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise



def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--app", action="append")
    parser.add_argument("--local-image-base", action="append", default=[],
                        metavar="APP=LOCAL:TAG")
    args = parser.parse_args()
    image_bases = {}
    for option in args.local_image_base:
        app, sep, image = option.partition("=")
        if not sep or app in image_bases:
            parser.error("Expected unique --local-image-base APP=LOCAL:TAG")
        image_bases[app] = image
    print(json.dumps(prepare(args.source, args.output,
                             args.app or list(DEFAULT_APPS), image_bases), indent=2))


if __name__ == "__main__":
    main()
