# Samsung Tizen Jellyfin client: read-only readiness + test tooling

**Store status:** Confirmed absent by owner on the actual Australian TV
on 2026-11-19. Continue with [sideload readiness](SIDELOAD.md), not automatic
deployment.

**Target:** Home Assistant `samsungtv` integration calls the TV `ViewWho`, model
`QA75Q70AAWXXY` (Samsung Q70A 75\", Australia, 2021). Samsung's TV model
[groups](https://developer.samsung.com/smarttv/develop/specifications/tv-model-groups.html)
place the QAQ70 family on **Tizen 6.0**. Actual firmware/Tizen build, Samsung
TV-installed Jellyfin app/version, and physical client behaviour
**are not verified**: HA currently exposes no firmware version
and the TV was off when checked. No TV connections or changes were made.

## Recommendation

1. **Already tried: official Jellyfin in the Samsung Apps store.** Jellyfin
   [announced Tizen 6+ store availability on 2026-05-24](https://jellyfin.org/posts/state-of-the-fin-2026-05-24/).
   Regional/model listing gaps have been reported in
   [jellyfin-tizen #420](https://github.com/jellyfin/jellyfin-tizen/issues/420).
   The owner checked this actual *Australian* Q70A and found it absent.
2. **Preferred fallback after confirmed Store absence:** use an audited WGT
   built from official Jellyfin source with [Apps2Samsung](https://github.com/Apps2Samsung/Apps2Samsung)
   (GPL-3.0, client signing + installation from separate computer). This requires
   Developer Mode, TV address, and an appropriate signing certificate; a Samsung
   login may be necessary. Use a pinned trustworthy artifact and inspect before
   installing. Alternatively build from [jellyfin-tizen](https://github.com/jellyfin/jellyfin-tizen)
   (MPL-2.0) with matching `jellyfin-web` release, Tizen Studio + TV SDK and signed WGT.
3. **Third-party/experimental only with a specific shortcoming:**
   [Moonfin](https://github.com/Moonfin-Client/Smart-TV) (MPL-2.0) or
   [JellyLean](https://github.com/MaCHeaMaRoBi/JellyLean) (distinct playback and
   UI implementation); [Apps2Samsung Jellyfin + Bonfire](https://github.com/Apps2Samsung/tizen-community-packages)
   may offer easier profiles but modifies the official client. Evaluate exact
   source/licensing, native sign-in permissions and security first. TizenBrew is
   another third-party loader, not a necessary dependency here.

Do **not** install, delete, reboot, toggle Developer Mode, scan SDB ports, or
change TV settings as part of these offline tests. No credentials or IP
addresses belong in Git or CI.

## Critical network/authentication precondition

Jellyfin native apps **do not use the authenticated Home Assistant ingress**.
The SSO preview's `media_stack_sso/config.yaml` deliberately defaults
`8096/tcp` to `null`: the server is **not automatically reachable from the TV**.
At a separately approved live test stage, enable the **Jellyfin native API**
port in HAOS Network on a LAN-only endpoint or trusted local proxy; avoid
broad Internet exposure. The native TV app signs in as a **non-admin Jellyfin
user** using its own access token, preferably native Quick Connect paired
via HA's admin-only `/jellyfin/pair`. The profiles stream is making that
account selection per-person rather than one shared Viewer. Don't enter the
root-owned Jellyfin admin password on a TV or pass HA bearer cookies to it.

The usual on-TV server URL is an accessible `http://<HAOS-LAN-IP>:8096`
(or a correctly trusted HTTPS host). An HA ingress URL is **not** a substitute.
No URL can be verified until the preview and the client have been tested
on the real network. The stable/preview media stacks must not both operate
on the same media directory concurrently.

## Offline verification

Pin the upstream Tizen adapter revision for reproducibility:
`jellyfin/jellyfin-tizen@31408c121e34e73c9f50c4e201c05e95140675df`.

```sh
python3 -m unittest discover -s media_stack/experiments/tizen -p 'test_*.py' -v
node media_stack/experiments/tizen/verify-shell.cjs /path/to/jellyfin-tizen/tizen.js
python3 media_stack/experiments/tizen/inspect_wgt.py /path/to/Jellyfin.wgt --target-tizen 6.0
```

- `verify-shell.cjs` runs **unmodified upstream adapter JavaScript** in a
  mocked isolated Tizen environment: assertions for Jellyfin TV layout,
  keyboard remote registration, device identity, 4K screen, subtitle flags,
  MKV/SSA profile options and no injected plugins. **Not** the actual bundled
  web client, hardware video decoder or TV UI.
- `inspect_wgt.py` reads a local WGT without extracting or executing it; emits
  SHA-256, widget/app IDs, declared minimum Tizen API, network access origins,
  privileges, entrypoint and packaging warnings. Refuses duplicate/traversal
  paths, symlinks, implausible compression and malformed manifest. Declared
  minimum API compatibility is **necessary, not sufficient** (Samsung store
  distribution rules and platform behaviour still matter). This is **not**
  signature validation, malware scanning, or a promise of compatibility.
- CI exercises synthetic positive and hostile WGT fixtures, plus the pinned
  upstream adapter. The inspector was also run successfully against a real
  **community-built** `Jellyfin-12.z.wgt` from
  [`jeppevinkel/jellyfin-tizen-builds` release `2026-11-18-2123`](https://github.com/jeppevinkel/jellyfin-tizen-builds/releases/tag/2026-11-18-2123):
  SHA-256 `1006eca0be0560668a66d26d16c853135fcac22eed770a79c204d36858842c55`,
  1,252 entries, required API 2.3, wildcard origins, and declared productinfo/input
  privileges. **This is not an official Samsung Store artifact** and was not
  installed or executed on a device. No device, signing credentials or app
  publishing in CI.

## Live acceptance test plan — deferred until explicitly authorised

Record TV Settings → Support → About This TV firmware/software number and Apps
search results without adjusting settings first. Then, in a separate approved
phase, check the following **on the actual TV**:

| Test | Pass condition / evidence |
| --- | --- |
| Native sign-in | Quick Connect code accepted by admin-only HA pairing; Jellyfin Devices shows a **non-admin** user and correct identity |
| Multi-person | Pair as two separate users; verify separate continue watching, played history, favourites and revocation; may require a logout/switch UX |
| Library browse | Home/collections/search/posters/back navigation/remote shortcuts function without unexpected restart |
| Direct play | Legally owned H.264/AAC sample plays, seeking/resuming works; log Jellyfin playback info actual direct-play vs transcode |
| HEVC/HDR/audio | Sample HEVC Main10, 4K/HDR, E-AC-3 and fallback formats individually; observe TV/server errors and transcode load, **do not assume support** |
| Subtitles | Toggle SRT (internal/external), ASS/SSA, bitmap PGS and language choice; note extraction/burn-in and any drift |
| Media segments | Given a known detected intro/credit segment, see skip affordance and correct seek/next; test precision; compare [#425](https://github.com/jellyfin/jellyfin-tizen/issues/425) |
| Session/reporting | Seek, pause, progress, finish, next episode and reconnect survive app restart, reports Jellyfin history for paired user |
| HTTPS/network | TV reaches the native API without HA ingress cookies; local DNS/hostname, TLS trust and no public exposure |
| Discovery/requests | Confirm library metadata/recommendations; verify if **new title** Seerr actions exist (currently not established in official client) |

On any side-load: capture original version, package SHA, signing certificate
location (not secrets), what was changed, rollback/removal procedure, and
re-test. Installing a development WGT over an official Store app can conflict
with app IDs/signatures. Do **not** delete the official app or use a production
admin identity to experiment.

See [compatibility.md](compatibility.md) for feature-by-feature evidence, source
versions and gaps. Read [SIDELOAD.md](SIDELOAD.md) for the pinned offline staging
script and digest audit. The 2026-11-20 audit verifies **2,501 XML SHA-512
file references** and compares the bundled adapter to pinned source after one
build stamp; the *signatures themselves* and Jellyfin Web JS provenance remain
unverified. Local tests cover tampered assets, malformed signatures, missing
files, symlinks, wrong hashes, and prohibited network use in `--offline` mode.
