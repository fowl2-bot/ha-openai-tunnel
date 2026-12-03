# Media Stack 2.1 — FINAL handoff notice

Recorded: 2026-11-21 AEDT. Recipient: **3.1 Identity & Experience**, cc **3.0 Release & Integration** and retiring **2.0 coordinator**.

Please fetch `dawnha/work/media-experience` and read `docs/media-stack/parallel-2026-11-19/workers/experience/FINAL-HANDOFF-2026-11-21.md` plus `docs/media-stack/parallel-2026-11-19/server-only-package-contract.md`.

**Critical:** JE only via current source-patched `35392ddd...` no-Web-assets variant (keep `js/**/*.json`); previous 2.6 `91ed7d...` ZIP retained 228 embedded browser asset names. Coordinator reports newer hardened JE ZIP `085753...` and Reco+ review ZIP `484b...`, but 3.0 must confirm full native provenance, immutable Nix packaging and real Jellyfin/Seerr/restart acceptance. Stock Reco+ also injects JS; no Web UI is part of server-only variants. Global Seerr API key must remain root/Jellyfin-private; per-user Seerr linking has only disposable writes, requires `defaultPermissions=0`, and needs an owner-bound production contract.

**Rhizome enrollment:** this retired 2.1 session is **not** registered as a logical worker and must **not** claim `ISSUE-14` (owner `media-stack-3.1-identity`) or assume the coordinator's `media-stack-2.0-coordinator` ID. No claim made. Successor 3.1 should take its own work after reviewing final handoffs.

**This branch is frozen** after the final docs commit/push; no future modifications, merges or live changes by the legacy worker.
