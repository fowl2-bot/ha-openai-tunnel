# Media Stack — current coordinator status
Updated: 2026-11-20 18:08 AEDT
Branch: work/media-integration-2026-11-19; remote dawnha.
Integrated: 2.6 f0776d0 hardened JE 12.16 (bundle SHA256 08575302...) and review-only Reco+ (SHA256 484b9150...). Previous 2.1/2.2/2.3/2.4/2.5 changes retained.
Local integration: 130 core + 56 experience + 6 books + 31 subtitles + 21 Tizen = **244 Python tests PASS**, bash syntax PASS. local-plugin-ci.sh PASS. release_audit.py PASS for JE source/CLR attestation and Reco+ read-only candidate.
New: exact-opt-in TheIntroDB restart smoke retained; sealed root-owned 0600 Docker options fixture to satisfy strict startup preflight, preserving audiobook opt-in and native administrator-token isolation.
Release still BLOCKED on missing Nix/Docker/Jellyfin 12.4, Seerr native rights, WebKit, real device tests and explicit approval. Do not enable Reco+ or default intro scans. No live HAOS, TV or iOS changes, no release/main merge/GitHub Actions.
Independent 2.7 ebook research-only branch work/media-ebooks at c8eae7d established, physical books excluded; no integration/runtime impact.
