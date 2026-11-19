# Store absence confirmed: Samsung Q70A sideload readiness (2026-11-19)

**Owner observation:** On the actual Australian Samsung QA75Q70AAWXXY
(`ViewWho`), Jellyfin does **not** appear in the built-in Samsung App Store.
The store-first route is exhausted for this TV unless Samsung expands coverage.
Do not silently retry region changes, spoof the TV's model or reset Smart Hub.

## Recommended fallback — Apps2Samsung CLI

[Apps2Samsung v3.3.1](https://github.com/Apps2Samsung/Apps2Samsung/releases/tag/v3.3.1)
ships a signed-release Linux x64 CLI that can install a WGT after normal
Samsung Developer Mode and certificate setup. Its catalog was queried from an
isolated DawnHA work folder without contacting the TV. It lists a Jellyfin
12.z WGT, alongside many legacy/experimental variants. Prefer the plain
**Jellyfin-12.z.wgt**, not `master`, Bonfire, AVPlay patches or `Jellyfin.wgt`
(the catalog default is a generic Jellyfin WGT). Jellyfin 12.4 server compatibility
and TV WebKit rendering still need a physical test. No custom client fork is
justified without a demonstrated defect.

We staged two pinned, verified artifacts with hashes recorded below:

| Artifact | Version and SHA-256 |
| --- | --- |
| [`Apps2Samsung.Cli-v3.3.1-linux-x64.tar.gz`](https://github.com/Apps2Samsung/Apps2Samsung/releases/tag/v3.3.1) | `385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375` |
| [`Jellyfin-12.z.wgt`](https://github.com/jeppevinkel/jellyfin-tizen-builds/releases/tag/2026-11-19-0320) | `9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386` |

The WGT contains 1,252 entries, declares Tizen API >=2.3 (so the
Q70A's 6.0 model group meets the **declared minimum**) and privileges for TV
input and Samsung product info. It requests wildcard web origins. Both files
come from third-party distribution projects, **not** the Samsung Store;
static inspection doesn't prove signature provenance or benign behaviour.
The hash check detects changes to the selected artifact, not upstream
compromise. The current Jellyfin server and actual TV firmware still need
compatibility verification.

### Offline-only staging now (safe to repeat)

```sh
bash media_stack/experiments/tizen/prepare-offline.sh /data/workspace/haos-media-tizen-research/staged-sideload
```

The script needs `gh`, `python3`, `sha256sum` and Internet access to download
only those two pinned GitHub release artifacts, verify their SHA-256 values,
and run the read-only package inspector. It has **no TV address, no SDB calls,
no certificate signing, no package installation**, and won't overwrite a
conflicting file. The installer archive is not even extracted or executed.

### Future device test — requires explicit user approval

1. Confirm TV firmware/model in Settings → Support → About This TV. On the TV,
   open Apps, use `12345` to enable Developer Mode, set **Host PC IP** to the
   LAN address of the actual CLI host, and restart the TV as directed. All
   changes require explicit approval. Use a machine that the TV can reach;
   DawnHA's container/bridge IP may not be the correct Host PC IP.
2. Run the verified Apps2Samsung CLI on that machine, with a dedicated private
   data directory for the Samsung signing certs. The normal Samsung certificate
   path requires a Samsung account sign-in once; a Tizen certificate option
   exists, but whether the particular TV trusts it isn't established.
3. Verify TV state and installed apps before any modifications. At that
   separately authorised time, use the *local pinned file*, not a moving
   `catalog jellyfin` default. The action would be equivalent to:

   ```sh
   apps2samsung-cli install /private/staged/Jellyfin-12.z.wgt --tv YOUR_TV_LAN_IP
   ```

   **Don't run it until approval.** No `--yes`, `--remove-first`, `--allow-remove`,
   `--new-id` or automatic app updating by default. Avoid wiping existing
   app state; keep backups of certificates in a private protected location.
4. Ensure Jellyfin **native** API `8096` is safely exposed on the local LAN.
   The preview defaults this port to **disabled**; HA ingress cannot serve
   native Tizen clients. Pair through our HA-admin protected Quick Connect
   flow to a deliberately non-admin Jellyfin profile; don't expose admin
   credentials or HA session tokens to the TV.
5. Complete the acceptance matrix in `README.md` before considering anything
   production-ready. Confirm user-specific history and seeking/subtitles,
   then document removal/rollback. No device tests have been done yet.

## Why this is preferable to building our own WGT

Apps2Samsung provides app installation, signing, updates and diagnostics
without maintaining Tizen SDK dependencies. We should still prefer the official
Jellyfin source and matching web UI releases; this community-built binary is
for cautious testing only, not automatically production-trusted.
