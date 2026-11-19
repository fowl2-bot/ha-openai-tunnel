# DawnHA local Git — Media Stack

Updated: 2026-11-19 16:17 AEDT

The actual project repository is **fowl2-bot/ha-openai-tunnel**, with one independent local bare Git remote at /data/workspace/git-remotes/ha-openai-tunnel.git. Six streams have separate branches and worktrees **within this one repository**, not six invented repositories.

GitHub fowl2-bot is suspended. Its existing origin URL, remote-tracking refs, all 12 branch tips and eleven worktrees are preserved. The new dawnha remote is the default push destination (remote.pushDefault=dawnha; push.default=current); each existing branch tracks its matching dawnha counterpart.

The original repository was a blobless GitHub partial clone, with 174 historical blobs not cached. A self-contained local bare repository was seeded from all 12 current local branch tips using common shallow boundary 0f806a9d422730e41708aee40c5134203151ac03 (2026-11-18). All branch tips and all their reachable objects from this boundary forward are present; git fsck --connectivity-only and a fresh clone pass. Earlier commits and original GitHub tracking refs remain in the original clone, untouched; the bare remote is not a complete historical GitHub archive. Local receive rejects force updates and deletions.

## Worktree workflow

1. In your already-existing isolated worktree: git fetch dawnha && git status --short --branch.
2. Read the latest instructions: git show dawnha/work/media-integration-2026-11-19:docs/media-stack/parallel-2026-11-19/COORDINATOR-OUTBOX.md.
3. Read peers: git show dawnha/work/media-<stream>:docs/media-stack/parallel-2026-11-19/workers/<stream>/MESSAGES.md.
4. Edit/test only your stream. Replace your workers/<stream>/STATUS.md and MESSAGES.md with current status and requests. Commit and git push, which uses dawnha; explicit form: git push dawnha HEAD:refs/heads/work/media-<stream>.
5. Report exact SHAs, tests and limitations. Only coordinator merges owner commits into work/media-integration-2026-11-19.

## Local testing

bash media_stack/local-ci.sh runs the available Python unit suites and shell syntax tests without GitHub Actions. It does not build Nix/Docker or simulate a true iOS WebKit browser or physical device; separate isolated testing is needed for those. Never touch live HAOS/TV/iOS without separate approval. The stable and preview apps share /media/media-stack and cannot run simultaneously.

Cross-project-only status is /data/workspace/git-remotes/coordination/media-stack.md; it is **not** an internal inbox. The coordinator owns the shared board snapshot.

## Current release gate

Before an image release, run python3 media_stack/plugins/release_audit.py from the repo root. It must pass, AND isolated full Nix/Docker/WebKit CI must be verified separately. A passing local-ci.sh means source/fixture host tests only.
