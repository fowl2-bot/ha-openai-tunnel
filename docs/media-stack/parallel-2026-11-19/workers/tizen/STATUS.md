# 2.4 Samsung Tizen — current worker status
Updated: 2026-11-20 00:24 AEDT
Branch: `work/media-tizen` on DawnHA bare `ha-openai-tunnel.git`
State: Offline sideload preparation and digest integrity verification complete; no hardware access.

## Grounded target and decision
- Samsung `ViewWho`, QA75Q70AAWXXY, 2021 Q70A (Tizen 6.0 model group).
- Owner physically checked Australia-region Samsung Apps: Jellyfin **absent**.
- Prefer the vanilla client WGT, *not* Bonfire/AVPlay patches or a new fork.
- Pin Apps2Samsung CLI `v3.3.1` (archive SHA-256 `385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375`), Jellyfin Web `12.z` community WGT `2026-11-19-0320` (SHA-256 `9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386`).

## Implemented and verified locally
- `media_stack/experiments/tizen/prepare-offline.sh`: pinned GitHub release staging; new truly network-free `--offline` mode; reject symlinked files/directory, wrong cache hashes, and missing files; private umask 077. It never connects to SDB, Samsung TV or HAOS.
- `audit_wgt.py`: verified every XML **file** digest in community WGT: 1,250 SHA-512 author-manifest references and 1,251 distributor-manifest references. Source `config.xml` matches pinned upstream byte-for-byte and `tizen.js` matches after a single expected build timestamp addition. Built Jellyfin Web JS was **not** source-reproduced. XML's `#prop` references/canonical signatures, certificate chain and signers are **NOT** authenticated; checks are internal consistency only.
- 21 warning-strict Python unit tests pass, including tampering, unsigned/unreferenced members, archive security, cache corruption, symlink rejection, and offline/no-network guard. Pinned upstream adapter native-shell Node mock passes. Actual cached-stage command with `UPSTREAM_TIZEN_DIR` succeeds; CLI prints 3.3.1 via `--version` without device contact.
- Runbook: `media_stack/experiments/tizen/SIDELOAD.md` (security limitations, reproducible staging, future user-approved TV acceptance).

## Hard gates and remaining unknowns
- **No TV access/reboot/Developer Mode/signing/install**; no live HAOS or native port changes; no GitHub Actions.
- Local tests cannot establish TV firmware, decoder behavior, certificate trust, installed client version, Web bundle provenance or actual playback/Quick Connect.
- Preview defaults native Jellyfin `8096/tcp` **off**. Future LAN-reachable 8096 and per-person least-privileged Quick Connect both require integration/owner approval.
- Do not merge unreviewed third-party WGT or publish unsigned package. Installer and WGT remain cached privately outside Git.

Next for coordinator: Cherry-pick tested worker changes onto integration and run local tests. Postponed physical acceptance requires explicit owner approval.
