# Reviewed upstream patch pending binary attestation

`patch_je_server_only_v2.py` is 2.1's later hardened JE 12.16 source transform
from `dawnha/work/media-experience`, exact SHA256
`35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309`.
It additionally removes compiled browser-facing resources rather than merely
blocking injection middleware, script routes and Web page registration.

**Do not replace** `../patch_je_server_only.py` with this file while the active
`plugins/vendor/je-server-only-12.16.0.0.zip` is unchanged. That ZIP is pinned
to the earlier patch SHA256 `e4de9f5983bf7709f9f090c88c7b9baa89e49e8a193d2c086e107392ab424be1`
and tested DLL digest. Switching either without rebuilding and independently
validating the native assembly breaks provenance and fail-closed guarantees.

DawnHA has no .NET SDK, Nix or Docker. Once an isolated build host is available,
rebuild from the reviewed source commit, audit the managed resources, compare
repeated builds, install into disposable Jellyfin 12.4, retest first-response
script denial, sealed XML, Seerr permissions and restart; commit a new
immutable ZIP SHA256 only after all checks. Keep the current runtime pinned
and browser injection disabled in the meantime.

Reco+ `1.0.42.0` is similarly staged as a **source-patched, review-only**
package recipe (`../package_recoplus_server_only.py`), pinned to upstream
`88570cfa9a2184be4328b2417e4056803849cb1b` and the exact reviewed
source patch SHA256 `440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f`.
It removes the default Reco+ Web injection path. The compiled Reco+ plugin and
engine DLLs are **not available** in DawnHA, so no runnable ZIP or SHA256
has been admitted to the Nix manifest. This deliberately prevents users from
selecting an unreviewed or incomplete plugin.
