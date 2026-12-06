"""Fail-closed drift guard for the accepted media-stack build baseline.

The manifest at media_stack/build-baseline.json maps every tracked media
input (under media_stack/ and media_stack_sso/) at the accepted evidence
commit to its sha256. Stdlib only; no network, Nix, or credentials.

    python3 media_stack/build_baseline.py --check            # working tree vs manifest
    python3 media_stack/build_baseline.py --check --rev REV  # Git revision vs manifest
    python3 media_stack/build_baseline.py --update           # rewrite manifest from working tree
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence

BASELINE_COMMIT = "5c437ff36a9b6ad122f25af13500b6ee2b04aee3"
ALGORITHM = "sha256"
INPUT_ROOTS = ("media_stack", "media_stack_sso")
MANIFEST_PATH = "media_stack/build-baseline.json"
# The guard cannot guard itself. These files did not exist at the baseline
# commit, so they are never media inputs.
GUARD_PATHS = frozenset({
    MANIFEST_PATH,
    "media_stack/build_baseline.py",
    "media_stack/test_build_baseline.py",
})
REBUILD_MESSAGE = (
    "media image inputs changed — rebuild both Nix images (mediaImage + ssoPrototypeImage), "
    "re-record suites 1/2/3 evidence, then run `python3 media_stack/build_baseline.py --update` "
    "and review the manifest diff."
)


class GuardError(Exception):
    """The guard could not evaluate the requested inputs."""


@dataclasses.dataclass(frozen=True)
class Drift:
    changed: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()

    @property
    def clean(self) -> bool:
        return not (self.changed or self.added or self.removed)


def is_input(path: str) -> bool:
    """True when a repo-relative POSIX path is a guarded media input."""
    return path.split("/", 1)[0] in INPUT_ROOTS and path not in GUARD_PATHS


def repo_root(start: Path) -> Path | None:
    """Return the Git worktree root containing start, or None outside a worktree."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=start, check=True, capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return Path(out.decode("utf-8").strip())


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        return subprocess.run(
            ["git", *args], cwd=root, input=stdin, check=True, capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", b"") or b""
        raise GuardError(f"git {' '.join(args)} failed: {detail.decode(errors='replace').strip()}") from exc


def git_manifest(root: Path, rev: str) -> dict[str, str]:
    """Hash media inputs from Git blob objects at rev (not the working tree)."""
    listing = _git(root, "ls-tree", "-r", "-z", rev, "--", *INPUT_ROOTS)
    entries: list[tuple[str, str]] = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, _, raw_path = record.partition(b"\t")
        _mode, kind, sha = meta.decode("ascii").split()
        if kind != "blob":
            continue
        path = raw_path.decode("utf-8")
        if is_input(path):
            entries.append((path, sha))
    if not entries:
        return {}
    request = "".join(f"{sha}\n" for _, sha in entries).encode("ascii")
    batch = _git(root, "cat-file", "--batch", stdin=request)
    files: dict[str, str] = {}
    pos = 0
    for path, sha in entries:
        header_end = batch.index(b"\n", pos)
        header = batch[pos:header_end].split()
        if len(header) != 3 or header[0].decode() != sha or header[1] != b"blob":
            raise GuardError(f"unexpected cat-file header for {path}: {header!r}")
        size = int(header[2])
        start = header_end + 1
        content = batch[start:start + size]
        files[path] = hashlib.sha256(content).hexdigest()
        pos = start + size + 1
    return dict(sorted(files.items()))


def working_manifest(root: Path) -> dict[str, str]:
    """Hash media inputs as they currently exist on disk.

    Includes tracked and untracked, non-ignored files. A tracked file that is
    missing on disk is omitted, so it reports as removed.
    """
    listing = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                   "--", *INPUT_ROOTS)
    files: dict[str, str] = {}
    for raw in sorted(set(listing.split(b"\0"))):
        if not raw:
            continue
        path = raw.decode("utf-8")
        if not is_input(path):
            continue
        full = root / path
        if not full.is_file():
            continue
        files[path] = hashlib.sha256(full.read_bytes()).hexdigest()
    return dict(sorted(files.items()))


def compare(baseline: Mapping[str, str], current: Mapping[str, str]) -> Drift:
    changed = sorted(p for p in baseline.keys() & current.keys() if baseline[p] != current[p])
    added = sorted(current.keys() - baseline.keys())
    removed = sorted(baseline.keys() - current.keys())
    return Drift(tuple(changed), tuple(added), tuple(removed))


def format_failure(drift: Drift) -> str:
    lines = [REBUILD_MESSAGE]
    for label, paths in (("changed", drift.changed), ("added", drift.added), ("removed", drift.removed)):
        for path in paths:
            lines.append(f"  {label}: {path}")
    return "\n".join(lines)


def load_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("algorithm") != ALGORITHM:
        raise GuardError(f"manifest algorithm must be {ALGORITHM!r}, got {data.get('algorithm')!r}")
    if not isinstance(data.get("files"), dict):
        raise GuardError("manifest has no files map")
    return data


def render_manifest(files: Mapping[str, str], baseline_commit: str) -> str:
    manifest = {
        "algorithm": ALGORITHM,
        "baseline_commit": baseline_commit,
        "files": dict(sorted(files.items())),
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return json.dumps(manifest, indent=2, sort_keys=False) + "\n"


def _resolve_commit(root: Path, rev: str) -> str:
    return _git(root, "rev-parse", "--verify", f"{rev}^{{commit}}").decode("ascii").strip()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare inputs with the manifest (default)")
    mode.add_argument("--update", action="store_true", help="rewrite the manifest from the inputs")
    parser.add_argument("--rev", help="hash inputs from this Git revision instead of the working tree")
    parser.add_argument("--baseline-commit", help="with --update, commit recorded in the manifest (default: --rev or HEAD)")
    args = parser.parse_args(argv)

    root = repo_root(Path(__file__).resolve().parent)
    if root is None:
        print("error: not inside a Git worktree; media inputs cannot be enumerated", file=sys.stderr)
        return 2
    try:
        if args.update:
            source = working_manifest(root) if args.rev is None else git_manifest(root, args.rev)
            commit = _resolve_commit(root, args.baseline_commit or args.rev or "HEAD")
            (root / MANIFEST_PATH).write_text(render_manifest(source, commit), encoding="utf-8")
            print(f"wrote {MANIFEST_PATH}: {len(source)} inputs, baseline_commit {commit}")
            return 0

        manifest = load_manifest(root / MANIFEST_PATH)
        current = working_manifest(root) if args.rev is None else git_manifest(root, args.rev)
        drift = compare(manifest["files"], current)
        if drift.clean:
            print(f"ok: {len(current)} media inputs match baseline {manifest['baseline_commit']}")
            return 0
        print(format_failure(drift))
        return 1
    except GuardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
