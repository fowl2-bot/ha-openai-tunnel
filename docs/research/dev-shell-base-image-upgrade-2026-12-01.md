# Dev Shell Base-Image Upgrade Test Report

> Historical test evidence for Orch #432; superseded by the uv-only trixie runtime in #438 / PR70. Recommendations below describe the test date, not current deployment policy.
**Issue:** #432 (ha-openai-tunnel)  
**Executor:** opencode:ses_dd36852a8ffeO2S943G1xYJ7iE  
**Date:** 2026-12-01  
**Host under test:** jLap (Xubuntu) — NOT DawnHA production, NOT devLaptop.  
**Canonical source:** /data/workspace/git-remotes/ha-openai-tunnel.git main @ 925f123eba08b401fe16618fa465f2f291d6b09f (includes a4ec082).  
**Resource used:** laptop-runner:disposable-rootless-pod (exclusive, fault_policy=release) via Orch supervised exec.  
**Coordination:** #428 (Forgejo SSO on jLap, non-production), #430 (publish local mirrors), GH CLI bump thread (GH 2.106.0 pin retained across variants).

## Environment

- SSH: pinned SSH key, IdentitiesOnly=yes, StrictHostKeyChecking=yes, HostKeyAlias=jlap-xubuntu-installed, UserKnownHostsFile=.../known_hosts-xubuntu-installed. Direct LAN succeeds.
- Podman 5.7.0 (rootless), crun 1.21, 212 GiB free, ~6.7 GiB RAM available.
- Host (jLap) lacks gh/tmux/curl/cc/gcc/make/pkg-config/docker; all provided by image via apt. No host changes or sudo used.
- tunnel-client GHCR image `ghcr.io/openai/tunnel-client:v0.0.21`: accessible (pulled successfully). No blocker.

## Build matrix (isolated scratch contexts, sequential rootless builds)

Scratch root on jLap: `/home/fowl/devshell-baseimage-test/ctx-<variant>`. No production/private volume mounts. Tunnel credentials absent (synthetic only).

| Variant tag | Base image | Image ID | Digest (sha256) | Build op | Exit |
|---|---|---|---|---|---|
| devshell-test:bookworm-3.12 | python:3.12-slim-bookworm | c7623025b3a7b3bb12a961cd10137ece96662365ccbb5966166e4ef907298f58 | 8f9d80bd8b32a63a19228db2e946131c2f0163594a4ee8e9763f17220537c1cb | op-454-k5p7kq | 0 |
| devshell-test:trixie-3.12 | python:3.12-slim-trixie | 7a04a8737e42ab5bec2d0fe4296d09f8312d83151dfe52f4d0a042ec463ad892 | f8286ca34afe5923fc19daeb013611bd785e894ef5fd634b08984784582944cd | op-455-3sc4am | 0 |
| devshell-test:trixie-3.14 | python:3.14-slim-trixie | d015086c976d0dbdd149faea13edd0b36b97613edd56de1e83800934bc11d490 | 97f6236579d00b5a89f8441e1399055513905bf477bfd3731c03b7495dd70d04 | op-456-h6rqq8 | 0 |

All builds succeeded. Dependency pin kept identical across variants: GH CLI 2.106.0, relay-shell @ 5657aeda (0.5.3), waitress==3.0.2.

## Verification results (per image)

Smoke checks (command presence, native compile, gh version, relay-shell --help, py_compile, waitress import, relay-shell --check-config): PASS for all three.

| Check | bookworm-3.12 | trixie-3.12 | trixie-3.14 |
|---|---|---|---|
| git | 2.39.5 | 2.47.3 | 2.47.3 |
| gh | 2.106.0 | 2.106.0 | 2.106.0 |
| python | 3.12.16 | 3.12.16 | 3.14.10 |
| relay-shell | 0.5.3 | 0.5.3 | 0.5.3 |
| waitress import | OK | OK | OK |
| native cc compile | OK | OK | OK |
| tmux | present (image) | present (image) | present (image) |
| ssh (client) | present (image) | present (image) | present (image) |
| relay-shell --check-config | OK | OK | OK |

Portable startup fixture (synthetic env, no /data/options.json, no tunnel creds): PASS for all three — read_options, environments, secret isolation (CONTROL_PLANE_API_KEY absent from shell env), PATH local_bin dedup, tunnel HOME/PATH unchanged.

## Repo test suite

`dev_shell_mcp` tests (test_start, test_orch_web_runtime, test_t3_supervisor, test_backup_exclude): 30 passed, 1 skipped, 9 subtests passed (local, against canonical main 925f123).

## Venv compatibility (synthetic fixture)

- Created venv under bookworm (3.12) in scratch: `/home/fowl/.../venv-scratch/venv312`, pyvenv.cfg version=3.12.16, interpreter symlink target `/usr/local/bin/python`.
- Under trixie-3.12 (same minor): venv reports Python 3.12.16 — works.
- Under trixie-3.14: venv reports Python 3.14.10 — interpreter silently resolves to the new base python, but pyvenv.cfg still claims 3.12.16. Site-packages compiled for 3.12 may be incompatible; this is a latent incompatibility risk on base upgrade.
- Safe recovery: recreate venv with the target image's interpreter (`python -m venv`), producing pyvenv.cfg matching the new version (verified: venv314 -> 3.14.10). Procedure recommended for upgrades: remove/rename old venv, recreate with new image python, reinstall requirements.

## Orch/T3 representative compatibility

- orch_web_runtime.py imports and runs (unit tests pass); T3 supervisor logic unit-tested. Images retain T3_BIN path /data/home/.local/bin/t3 and ORCH_WEB_RUNTIME entrypoint wiring; no host T3 service was started (no deployment). T3 not launched to avoid port/credential exposure. Compatibility inferred from unit tests + image file presence (start.py, orch_web_runtime.py, ha-lock py_compile OK).

## Recommendations

1. Safe to proceed with Dev Shell base migration to python:3.12-slim-trixie as the primary candidate (same Python minor, apt packages newer; git 2.47; no observed breakage). Consider adopting trixie 3.12 first to reduce risk.
2. Python 3.14-slim-trixie is buildable and passes smoke/startup, but introduces a Python-minor bump. Requires: (a) explicit venv rebuild instructions for users/persistent /data volumes, (b) validation of any compiled extensions and relay-shell/waitress compatibility (passed here), (c) coordination with dependent code expecting 3.12.
3. Retain GH CLI pin 2.106.0 and relay-shell 0.5.3 across all variants (done). Keep same dependency pin during GH CLI bump thread coordination.
4. Before any production/HAOS slug cutover: re-run smoke + startup fixture on the exact published image digest; verify /data volume upgrade path and venv recovery; confirm no unrelated image pruning.
5. No tunnel connection or deployment performed. No existing jLap work/services altered; scratch contexts left under /home/fowl/devshell-baseimage-test (recoverable). Images retained on jLap for verification.

## Blockers / limitations

- None blocking build/test. tunnel-client GHCR accessible. No genuine host limitation encountered (podman rootless functional).
- Venv silent interpreter retargeting on minor upgrade is a real compatibility caveat (documented above), not a host limitation.

## Live background processes / resources

- None. All Orch ops (op-454, op-455, op-456) succeeded and exited 0; laptop-runner resource released (state=available). No SSH sessions or podman builds remain running. Scratch contexts and images retained for recovery.

## Evidence references

- Build logs: /data/workspace/meta-orchestrator-state/logs/op-454-k5p7kq.log, op-455-3sc4am.log, op-456-h6rqq8.log.
- Canonical SHA: 925f123eba08b401fe16618fa465f2f291d6b09f.
- jLap scratch: /home/fowl/devshell-baseimage-test.
