# 2.1 → 2.6: secure Jellyfin plugins (DawnHA Git handoff)

**Status:** Source and host package contracts ready; **no new production native binary** and no live HAOS change. Source-patched server-only builds are distinct from the unsafe upstream archives. 2.6 owns Nix vendoring/rollback/UID configuration; the coordinator alone integrates.

## Exact pins and the 2.6 mismatch

| Variant | Upstream commit | Required 2.1 source-patch SHA256 | Current status |
| --- | --- | --- | --- |
| Jellyfin Enhanced 12.16 | `321701aeb2f27eee5d9514a8ec8ce87b90074247` | `35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309` | **2.6 old vendor is not this hardened variant** |
| Reco+ 1.0.42 | `88570cfa9a2184be4328b2417e4056803849cb1b` | `440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f` | Source patch + deterministic packaging available; no reviewed local native DLL |

2.6's existing JE ZIP `media_stack/plugins/vendor/je-server-only-12.16.0.0.zip` is SHA256 `91ed7d7576e84fdf9a7c4b17ec43910b6a8ddeb51864397d6c913acb2cf08836`, attested to **older patch** `e4de9f5983bf7709f9f090c88c7b9baa89e49e8a193d2c086e107392ab424be1`. It disabled registered injection and script-serving routes, but did **not remove embedded HTML/JS**. The new host-side managed-PE metadata scanner found **228** browser HTML/JS names in that DLL. This does not establish a live exploit, but it is **not** the new no-embedded-Web-assets contract. Do not silently update only the manifest/patch hash.

The hardened JE source patch omits compiled `*.js`/`*.html` resources and keeps `js/**/*.json`, essential to server-side tag status/preset initialization. Removing the entire JS resource directory **broke** real Jellyfin `/JellyfinEnhanced/public-config` with HTTP 500 in CI. Rebuild and test the current patch, record new native DLL SHA256, full package SHA256 and `source-provenance.json`; then update 2.6's vendored archive and lock in the **2.6 branch**. No production key or token belongs in any ZIP.

## Review-only, deterministic ZIP contract

- `package_server_only.py` (JE): accepts just an exact patched DLL, the strict source/binary provenance JSON, and the pinned source patch. Emits `jellyfin-enhanced-server-only-12.16.0.0.zip` with `meta.json` and the one DLL; `server-only-plugin.lock.json` carries the SHA256, GUID, Jellyfin `12.4.0.0` test ABI, `web_injection=false`, and an ephemeral build-path pointer.
- `package_recoplus_server_only.py` (Reco+): accepts exact source-patched plugin and engine DLLs plus strict provenance. Emits `recoplus-server-only-1.0.42.0.zip` containing **only** `meta.json`, `Jellyfin.Plugin.RecoPlus.dll` and `RecoPlus.Engine.dll`; `recoplus-server-only-plugin.lock.json` carries the same offline-manager fields. Original upstream Reco+ **injects client JavaScript** and must never be installed under `web_injection=false`.
- Both require valid, bounded managed PE metadata, no `.js`/`.mjs`/`.html`/`.htm`/`.xhtml` names in CLR metadata, pinned version/source-patch/binary digests, regular single-link inputs, fixed ZIP timestamps/mode, `autoUpdate=false`, exclusive/non-symlink output files and an independently SHA-verified archive before runtime installation.
- The build runner's **absolute archive path in the lock is not portable**. 2.6 must replace it with a root-owned immutable Nix store path after verifying the artifact SHA256. `ci_plugin_runtime.py --variant je|recoplus` demonstrates that rebinding and invokes the **actual 2.6 offline manager** in disposable temporary directories, including plan/apply/verify, both Reco+ DLLs, tamper rejection, disable/reinstall and XML persistence.
- The host-side CLR metadata audit is deliberately conservative; **absence of embedded assets does not by itself prove lack of HTTP script generation or disk injection**. Exact pinned source patch, route registration review, fail-closed preboot XML and previously green disposable Jellyfin/Seerr integration are independent layers.

## Seerr and identity boundaries

JE's XML persists a copy of the Seerr **global** API key: Jellyfin UID-owned private directory `0700`, XML `0600`, no browser access, non-admin clients for viewer endpoints. Preserve configuration across plugin upgrades/rollback. Set/verify injection flags before *every* Jellyfin startup; fail closed for invalid XML, unsafe owner, symlink or hardlink. No viewer-supplied Seerr `X-Api-User` identifier should be trusted; profile mappings must resolve from validated native session/HA ownership.

`profile_seerr.py` supports only disposable imports, requires the 2.2 managed Jellyfin ID + name + non-admin/non-disabled policy, and enforces `defaultPermissions=0` and **complete single-page Seerr identity enumeration** before importing. Existing grants remain unchanged; no automatic request permission is issued. A production creation/unlink/revocation trigger needs explicit 2.2+2.6 design and integration approval; this helper is not a live-user provisioning service. Seerr's global key can impersonate a linked user, so only an already-authorized backend may hold it.

## Host evidence and release gates

On DawnHA (no Docker/dotnet/Nix), 55 experience Python tests and 56 general Media Stack tests passed, plus Bash syntax checks. Both source-provenance packagers were exercised against **synthetic managed PE assemblies** and the actual pinned 2.6 offline installer, including rollback; a negative control rejected 2.6's old real JE binary (228 names). These are **not** native rebuilds or real service acceptance. Historical CI before the GitHub suspension passed all nine experience jobs on `57f4411` (real Jellyfin 12.4, Seerr 3.5.2, Reco+ two native profiles/8 scanned AVI fixtures). The subsequent Reco+ ZIP and new CLR-audit changes have **not** run in Actions and cannot be treated as approved artifacts.

**Before any merge/preview release:** produce and independently audit both updated native binaries, rerun real Nix/Docker Jellyfin load/restart + Seerr permission tests + iOS WebKit as applicable, wire 2.6's pinned Nix/UID/rollback and 2.2's identity/revocation contract. Keep browser injection disabled, including for admin sessions, until a separate non-admin origin is proven. No live deployment or release is approved here.
