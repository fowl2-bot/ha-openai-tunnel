# Media Stack 2.4 — final Samsung Tizen handoff (2026-11-21)

**Status:** Final branch-specific recovery checkpoint; **retired/frozen** after pushing this handoff. No new client or hardware work. Successor: **Media Stack 3.2 Client Acceptance**, intentionally *deferred* until isolated preview and explicit approval. Reference coordinator handoff: `docs/media-stack/consolidation-2026-11-21/HANDOFF-3.2.md` on `dawnha/work/media-integration-2026-11-19`.

## Exact source and integration checkpoint

- Owned worktree `/data/workspace/haos-media-tizen`, branch `work/media-tizen`, local Git remote `dawnha=/data/workspace/git-remotes/ha-openai-tunnel.git`. Prior implementation **HEAD before this handoff**: `f4be3a2ac83eddb8c06c63aa94e480282c6ce991`. This is an ancestor of the coordinator's `work/media-integration-2026-11-19` at `facc65a4fdc0f8dcd55dd0f6ae30093dda246fa3` (`git merge-base --is-ancestor` succeeded 2026-11-21 12:06 AEDT); implementation is already integrated. This final checkpoint is on the *original worker branch only*, not the coordinator's branch. Historical Tizen commits include `90fa69f467baf18fa55c535b37ff122cd49b2d9c` (initial QA), `18c43f950198c49d0a20239a0cf43f6ca97be20c` (offline staging), and `f4be3a2...` (digest and negative tests).
- Upstream adapter source examined at `jellyfin/jellyfin-tizen@31408c121e34e73c9f50c4e201c05e95140675df` (MPL-2.0). Separately, `jellyfin-web` `release-12.z` observed at `8bc18bab760b8d849567edeac17f533e4c7aa1cb` at initial investigation, **not** evidence that the community WGT was built from that Web SHA.
- Primary test code and docs (owned area only): `media_stack/experiments/tizen/{README.md,compatibility.md,SIDELOAD.md,prepare-offline.sh,inspect_wgt.py,audit_wgt.py,test_inspect_wgt.py,test_audit_wgt.py,test_offline_staging.py,verify-shell.cjs}`. All CI code is isolated in `.github/workflows/media-tizen.yml`. Previous historical GitHub Actions result for the early source contract: successful run `44412423616`; **not a current exact-head build**. Current host-only verification below supersedes it.

## Physical TV evidence and user decision

- Home Assistant `samsungtv` integration previously identified `ViewWho`, model **Samsung QA75Q70AAWXXY** (2021 Q70A 75-inch; Samsung Tizen 6.0 *model group*). HA did not expose exact installed firmware/Tizen build or application inventory. Do not infer software version from group alone.
- **User personally checked the Australian Samsung App Store on this TV** on 2026-11-19; **Jellyfin absent**. Do not request a redundant Store search or reset Smart Hub/change account region. Official Jellyfin Tizen 6+ Store release elsewhere is not proof of regional/model availability here.
- User explicitly prohibited **accessing or modifying the TV** during offline worker research. No TV SDB/network discovery, login, Developer Mode, reboot, signing for this TV, sideload, remote-control command, port opening or HAOS deployment has been performed by 2.4.

## Prepared artifacts: *offline only*

- Installer: [Apps2Samsung](https://github.com/Apps2Samsung/Apps2Samsung) CLI release **v3.3.1** `Apps2Samsung.Cli-v3.3.1-linux-x64.tar.gz`, SHA-256 **`385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375`**. `--version` printed `3.3.1+896c53eb2b80156e573431f54e686f5d27655c4d`. Installer uses Tizen signing + SDB in an *approved future deployment*; this worker only ran its version check and offline catalog inspection. App2Samsung itself is GPL-3.0.
- Community-built vanilla Jellyfin WGT: [`jeppevinkel/jellyfin-tizen-builds` release `2026-11-19-0320`](https://github.com/jeppevinkel/jellyfin-tizen-builds/releases/tag/2026-11-19-0320) file `Jellyfin-12.z.wgt`, SHA-256 **`9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386`**, 1,252 ZIP members. Not the Samsung Store binary, not signed/endorsed by us. Tizen manifest `required_version=2.3` is a *minimum API declaration*, not a Store eligibility claim or full device support guarantee. Declared TV privileges: `tv.inputdevice`, Samsung `productinfo`; manifest network access `origin="*"`. An optional future reviewer must assess this broad Web reachability together with per-user credentials and server exposure.
- Privately cached on DawnHA at `/data/workspace/haos-media-tizen-research/staged-sideload/` (outside Git); source checkout `/data/workspace/haos-media-tizen-research/jellyfin-tizen`. These paths are recovery hints, not distributed artifacts; reverify hashes if files have moved or changed. The `prepare-offline.sh --offline` path **never downloads or contacts any device**, fails if a cache is missing or tampered with, rejects symlinked destinations/cache artifacts, and uses a restrictive umask. Without `--offline`, it can download *only the pinned GitHub artifacts*, still with no TV actions. Never run installation from a moving catalog default; the catalog includes unrelated modified clients and older Jellyfin Web lines.

## What the security audit proves — and does not prove

- The read-only `inspect_wgt.py` checks archive paths, symlinks, duplicates, format, declared privileges, minimum API and compression limits. `audit_wgt.py` verified **1,250 SHA-512 file references** in `author-signature.xml` and **1,251** in `signature1.xml`, including the author signature file covered by the distributor manifest. The payload references include percent-encoded member paths; both manifests are internally consistent with the WGT byte payloads.
- `config.xml` exactly matched pinned upstream, and the Tizen `tizen.js` matched upstream after deleting a *single* community-builder string ` compiled 2026/11/19 @ 03h20 with Jellyfin-12.z` from the app version. **No other adapter/source modifications observed by that comparison.**
- Crucial **UNVERIFIED**: The XML `#prop` references with C14N11 transforms, full XML cryptographic signatures, certificate chain trust/identity and signing authority, and reproducible provenance of the 1,200+ **bundled Jellyfin Web JS/CSS** assets. An attacker able to regenerate unsigned manifest digests could also pass these file-reference checks. SHA-256 release pinning detects changes to *the selected third-party binary*, not supply-chain compromise. The script deliberately reports `xml_signature_authenticity_verified: false`; do not misrepresent it as authenticated or malware-free.
- Full trusted signing and/or source-reproducible WGT may be a future 3.2 security improvement; no need for a permanent fork or active new worker merely for signing research. Apps2Samsung can produce device-specific signing only after separate user approval and proper handling of Samsung login/certificates.

## Client feature expectations versus actual evidence

- Official `tizen.js` has `window.NativeShell.getPlugins()` returning `[]`. The Tizen WGT embeds its own Jellyfin Web bundle; **server-side Jellyfin Enhanced injected browser JS/Seerr request pages are not automatically present**. In-library server-generated recommendations can be available by normal APIs; Seerr new-title request UX in this client is **unverified**. Do not presume it works from HA Web tests.
- Offline adapter mock verifies Tizen `tv` layout, 4K resolution detection and remote media-key listeners, stable local device ID, advertised subtitle flags and MKV/SSA client-profile hints. Jellyfin Web 12 code has native Quick Connect and MediaSegments/intro-skip implementation, but this is **not** a physical TV playback or confirmation of those features in the exact installed WGT. `www/config.json` indicates `multiserver:false` even though the adapter advertises a multiserver feature; physical UX unknown.
- Actual Q70A firmware, store-delivered version (none found), remote navigation, subtitle timing/PGS/ASS, 4K HEVC/HDR/H.264/AAC, direct play vs transcoding, media-segment seeking/intro skip, DRM/TLS trust, session progress, resume, accessibility, multi-user switching, logout and revocation are **untested on hardware**. Related upstream issue examples: `jellyfin/jellyfin-tizen#423` subtitle sync and `#425` inaccurate seeking.

## Runtime/identity contracts and blockers for 3.0/3.1/3.2

1. **Preview network gate:** `media_stack_sso/config.yaml` previously defaulted native Jellyfin `8096/tcp` to `null` while HA ingress serves authenticated browser UI. Samsung native clients cannot authenticate to HA ingress or use an HA ingress URL as the Jellyfin server address; a separately approved trusted LAN endpoint is required. Avoid general Internet exposure, privileged host ports, accidental stable/preview concurrency or broad HA bearer-token propagation. 3.0 owns release/port policy; 2.4 made no edits to it.
2. **Household identity:** Native TV should obtain **non-admin, per-person Jellyfin tokens** via Quick Connect, with HA-user-to-household identity mapping that rejects browser-selected impersonation, supports unlink/revocation and isolates watched history, favourites and resume. 3.1 owns this. Never sign TV into HA/Jellyfin administrator or export Seerr/*arr keys to TV. Current provisional non-admin Viewer may be a shared identity; do not call that cross-device *personal* progress.
3. **3.2 physical acceptance:** After 3.0 delivers an isolated runnable feature-complete preview and user explicitly authorizes TV access, first confirm firmware, developer mode/certificate policy and installed app state. Then sign and install the **known pinned vanilla WGT** with Apps2Samsung only after independent package review. Verify 8096 LAN, Quick Connect for two users, revocation, playback direct/transcode stats, subtitle/audio controls, skip intro/credits, seek accuracy, reload/resume/history and restart/rollback. Record TV firmware, client package SHA, actual server build, error logs and exact outcomes. Do not automatically `--remove-first`, `--allow-remove`, `--new-id`, change regions or delete existing app data. Avoid TV commands until approved.
4. **No silent feature deferral:** Under `RELEASE-GATES.md`, physical TV is a *required acceptance gate* assigned to deferred 3.2, not an omitted feature. Feature-complete preview before deployment remains the project decision. No deployment authorization has been given.

## Latest exact local verification (DawnHA, 2026-11-21 12:06 AEDT)

Commands run in `/data/workspace/haos-media-tizen`, no TV connection or external install:

```sh
PYTHONWARNINGS=error python3 -m unittest discover -s media_stack/experiments/tizen -p 'test_*.py' -q
# Ran 21 tests ... OK
/data/workspace/haos-media-tizen-research/node media_stack/experiments/tizen/verify-shell.cjs /data/workspace/haos-media-tizen-research/jellyfin-tizen/tizen.js
# PASS: upstream Jellyfin Tizen adapter — offline shell...
UPSTREAM_TIZEN_DIR=/data/workspace/haos-media-tizen-research/jellyfin-tizen bash media_stack/experiments/tizen/prepare-offline.sh /data/workspace/haos-media-tizen-research/staged-sideload --offline
# Both artifacts cached and hash-verified; 1250+1251 XML file digest references match; adapter comparison true; offline staging complete
bash -n media_stack/experiments/tizen/prepare-offline.sh
# PASS
git merge-base --is-ancestor f4be3a2ac83eddb8c06c63aa94e480282c6ce991 dawnha/work/media-integration-2026-11-19
# exit 0
```

These are host-only/adapter-mock/ZIP tests, **not** HAOS, Samsung browser, on-device decoding or trusted signature tests. Previous integration coordinator reported combined 251 host checks at `facc65a4`; the 2.4 subset was 21 tests, and this worker did not independently rerun the complete combined suite.

## Rhizome adoption / worker retirement decision

At 2026-11-21 12:05 AEDT, `/data/workspace/meta-orchestrator/config/workers.json` listed **no logical `media-stack-2.4` worker** and **no active `media-stack-3.2` worker**. The named Media Stack 2.0 coordinator role is *handoff-only*, and 3.0/3.1 are distinct owners. `python3 tools/workq.py jobs --ready-only` yielded **no job owned by 2.4/3.2**. We therefore **did not claim or invent a worker ID**, lease, issue or process, and did not edit Rhizome's registry/production SQLite state. If 3.2 becomes active, the orchestration owner should explicitly register the approved new identity after current Git/context and resource checks; this retired session must not impersonate it.

## Final disposition

**Done:** offline WGT QA tooling, compatibility matrix, cautious pinning, integrity and negative tests, device authorization runbook, coordinator integration and final reproducible handoff.

**Not done / reserved to future 3.2:** device installation, trusted signature verification, full Jellyfin-Web source reconstruction, live native 8096 configuration, actual TV functionality and rollback. No running processes or pending 2.4 automation are required for this retired stream. Preserve Git history and private cached artifacts where useful; do not reset, rebase, delete or move the branch/worktree. This is the terminal 2.4 work product.
