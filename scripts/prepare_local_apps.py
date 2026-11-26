#!/usr/bin/env python3
"""Prepare a Supervisor Local apps catalogue from committed local Git only.

Source preparation is offline. NEVER installs apps, writes /local_apps,
pulls images, changes existing Supervisor slugs, or contacts a Git remote.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

DEFAULT_APPS = ("openai_tunnel", "openai_tunnel_oauth", "dev_shell_mcp")
APP = re.compile(r"[a-z][a-z0-9_-]*")
LOCAL_IMAGE = re.compile(r"[a-zA-Z0-9_.-]+:[a-zA-Z0-9_.-]+")


def git(root: Path, *args: str) -> bytes:
    p = subprocess.run(["git", "-C", str(root), *args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("Local Git failed: " + p.stderr.decode(errors="replace")[:300])
    return p.stdout



def rewrite_manifest(source_text: str, app: str) -> tuple[str, str]:
    """Restrict textual updates to known top-level app keys; no YAML dependency.

    Retains the unmodified schema, comments, options and app-specific mounts.
    Rejects unknown/ambiguous key counts instead of guessing a YAML structure.
    """
    def unique_value(key: str) -> str:
        items = re.findall(r"(?m)^" + re.escape(key) + r":[ \t]*(.+)$",
                           source_text)
        if len(items) != 1:
            raise ValueError(f"{app}: expected exactly one {key} field")
        return items[0].strip()

    if unique_value("slug").strip(chr(34) + chr(39)) != app:
        raise ValueError(f"{app}: manifest slug mismatch")
    version = unique_value("version").strip(chr(34) + chr(39))
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"{app}: version is not semver")
    name = unique_value("name")
    if name.startswith('"'):
        name = json.loads(name)
    elif name.startswith("'") and name.endswith("'"):
        name = name[1:-1]
    if not isinstance(name, str) or not name:
        raise ValueError(f"{app}: invalid app name")

    result = re.sub(r"(?m)^name:[^\n]+$",
                    "name: " + json.dumps(name + " (local staging)", ensure_ascii=False),
                    source_text, count=1)
    result = re.sub(r"(?m)^(url|image):[^\n]*\n", "", result)
    boots = re.findall(r"(?m)^boot:", result)
    if len(boots) > 1:
        raise ValueError(f"{app}: duplicate boot field")
    if boots:
        result = re.sub(r"(?m)^boot:[^\n]*$", "boot: manual_only", result)
    else:
        result += "\nboot: manual_only\n"
    result = re.sub(r"(?m)^(  auto_configure:[ \t]*)true([ \t]*(?:#.*)?)$",
                    r"\1false\2", result)
    # Only the top-level 'ports:' block, not 'ports_description:'.
    match = re.search(r"(?m)^ports:[ \t]*\n(?P<body>(?:[ \t]+[^\n]*\n)*)", result)
    if match:
        body = match.group("body")
        body = re.sub(r"(?m)^([ \t]+[0-9]+/(?:tcp|udp):)[^\n]*$",
                      r"\1 null", body)
        result = result[:match.start("body")] + body + result[match.end("body"):]
    if "github.com/fowl2-bot" in result or "ghcr.io/fowl2-bot" in result:
        raise ValueError(f"{app}: suspended-account source reference remains")
    if re.search(r"(?m)^image:", result):
        raise ValueError(f"{app}: external image reference remains")
    if re.search(r"(?m)^host_network:\s*true(?:\s|$)", result):
        raise ValueError(f"{app}: cannot safely stage host-network app")
    return result, version


def prepare(source: Path, output: Path, apps: list[str],
            image_bases: dict[str, str] | None = None) -> dict:
    source = source.resolve(strict=True)
    output = output.absolute()
    image_bases = image_bases or {}
    if not apps or len(apps) != len(set(apps)) or any(not APP.fullmatch(a) for a in apps):
        raise ValueError("Apps must be unique, safe directory names")
    if any(a not in apps for a in image_bases):
        raise ValueError("Image base supplied for an app that is not selected")
    if output.exists():
        raise FileExistsError("Refusing to overwrite an existing candidate")
    if git(source, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("Source has uncommitted changes")
    sha = git(source, "rev-parse", "HEAD").decode().strip()
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".local-apps-", dir=output.parent))
    manifest = {"local_git_commit": sha, "installed": False, "apps": []}
    try:
        for app in apps:
            config_file = source / app / "config.yaml"
            if config_file.is_symlink() or not config_file.is_file():
                raise ValueError(f"{app}: no safe config.yaml")
            rendered, version = rewrite_manifest(config_file.read_text(), app)
            tracked = git(source, "ls-files", "--cached", "-z", "--", app).split(b"\0")
            if (app + "/config.yaml").encode() not in tracked:
                raise ValueError(f"{app}: manifest must be tracked in local Git")
            copied = 0
            for raw in tracked:
                if not raw:
                    continue
                rel = PurePosixPath(raw.decode("utf-8"))
                if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != app:
                    raise ValueError("Unsafe Git path")
                src = source.joinpath(*rel.parts)
                if src.is_symlink() or not src.is_file():
                    raise ValueError(f"{rel}: unsafe tracked object")
                dst = temp.joinpath(*rel.parts)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                copied += 1
            if not copied:
                raise ValueError(f"{app}: no tracked app files")
            dst_app = temp / app
            dockerfile = dst_app / "Dockerfile"
            base = image_bases.get(app)
            if dockerfile.exists():
                if base:
                    raise ValueError(f"{app}: already has a source Dockerfile")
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
                "slug": "local_" + app,
                "version": version,
                "method": method, "local_base": base,
                "files": copied, "boot": "manual_only", "ports_disabled": True,
                "config_sha256": hashlib.sha256(rendered.encode()).hexdigest()
            })
        (temp / "SOURCE-MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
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
