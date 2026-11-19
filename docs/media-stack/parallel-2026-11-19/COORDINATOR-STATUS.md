# Media Stack — current coordinator status
Updated: 2026-11-20 00:30 AEDT
Branch: work/media-integration-2026-11-19, remote dawnha.
Integrated: experience e2e3889 (attestation handoff), Tizen f4be3a2 (offline WGT audit); other current worker commits already integrated.
Host suite: 118 core + 45 experience + 6 books + 30 subtitles + 21 Tizen = 220 Python tests; shell syntax checks green. No new Nix/Docker/WebKit or device tests.
Release BLOCKED: JE source patch mismatch (vendored e4de9f59 vs hardened 35392ddd), reproducible rebuild and full integration/image tests missing.
Fail-closed offline gate: python3 media_stack/plugins/release_audit.py (currently exit 1 as expected).
No live HAOS, TV or iOS changes; no release, GitHub Actions, GitHub-origin pushes or main merge.
