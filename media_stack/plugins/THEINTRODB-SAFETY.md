# TheIntroDB 1.3.1.0 — reviewed fail-closed preview build

**Only for isolated preview testing.** No HAOS rollout, origin push, release or
native claim is authorized by this package. The upstream plugin is GPL-3.0;
retain upstream attribution and source/patch availability if distributing.

| Input / output | Exact identity |
| --- | --- |
| Upstream source | `TheIntroDB/jellyfin-plugin` tag `v1.3.1.0`, commit `59b2e5aad727cb89ce95ca44e68827c5c246bd2b` |
| Upstream release ZIP | SHA256 `db9d6b4e9ccfe8fb5a3fcc9c0ad29648366d9ab7e4e5c4f94cab7623674f78cb` |
| Local source patch | `theintrodb-safety.patch`, SHA256 `81add33dc1881113158bd26804bc0089a1a158546b384b4b5355aa97011e7710` |
| Source-built DLL | SHA256 `346f8063085bc1732066dc683e476bbd223af3e1c4e68ee88155bfd0003dac7a` |
| Pinned runtime ZIP | `vendor/theintrodb-safe-1.3.1.0.zip`, SHA256 `b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369` |

## Why a source change is required

Unmodified upstream has `EnableOnDemandFetch=true` and
`EnableAnonymousUsageReporting=true` at first plugin load, and interprets
empty `SelectedLibraryIds` plus empty show filters as all libraries.
Supervisor library-name validation happens **before** Jellyfin starts but
actual library GUID configuration happens **after** startup. Delaying the
admin API call cannot close that race.

The patch sets both defaults to false, rejects empty/partially malformed
library GUID sets for on-demand, provider and reporting paths, and never lets a
show-only filter override a library whitelist. **No remote lookup is authorized
until Jellyfin saves a valid explicit selected-library GUID.** The opt-in
onboarding continues to force on-demand and reporting OFF, then explicitly
assigns GUIDs for the configured library names. Manual selected-library
Media Segment Scan is still required for segment generation; no automatic
whole-server scan is scheduled by the installer.

The runtime installer accepts only the reviewed variant and exact pinned
source patch/bundle digests **plus** a nonempty, unique `intro_libraries`
Supervisor-name allowlist. Missing/malformed names fail before filesystem
mutation. User-installed/unmanaged TheIntroDB copies are rejected even if the
managed plugin was not selected, preventing a bypass at Jellyfin load.
Plugin SHA and source attestation are checked by `release_audit.py`.

## Rebuild and independent verification

Use an isolated source checkout and trusted .NET 10 SDK; never overwrite
another worker's build cache or Jellyfin data directory:

```sh
git clone --depth 1 --branch v1.3.1.0 https://github.com/TheIntroDB/jellyfin-plugin.git intro-src
cd intro-src
test "$(git rev-parse HEAD)" = 59b2e5aad727cb89ce95ca44e68827c5c246bd2b
git apply /path/to/media_stack/plugins/theintrodb-safety.patch
# Supply a trusted .NET 10 SDK and package cache. On DawnHA's minimal
# container, use DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1.
dotnet test TheIntroDB.Tests/TheIntroDB.Tests.csproj -c Release \
  -p:Version=1.3.1.0 -p:AssemblyVersion=1.3.1.0 -p:FileVersion=1.3.1.0
python3 /path/to/media_stack/plugins/package_theintrodb.py \
  /path/to/verified-upstream-release.zip \
  TheIntroDB/bin/Release/net10.0/TheIntroDB.dll \
  /path/to/media_stack/plugins/vendor/theintrodb-safe-1.3.1.0.zip
```

Actual DawnHA source check: .NET SDK `10.0.404`, xUnit **101/101 PASS**
with analyzers enabled and the version flags above. `test_intro_preboot.py`
covers installer initial plan/apply/verify, repeated valid apply, invalid
restart options with unchanged bytes, unreviewed upstream artifact rejection,
and unmanaged plugin collision. Tests use disposable temporary data only.
`local-ci.sh`, `local-plugin-ci.sh` and `release_audit.py` are separate host
regression gates.

## Completed isolated native Jellyfin 12.4 acceptance

The initial lack of Nix and Docker was bypassed **for Jellyfin only** using
Jellyfin's official portable Linux server archive and official portable
Jellyfin FFmpeg in a disposable, unprivileged user+network namespace
(`unshare -Urn`). No local/HAOS host ports were exposed. Every Jellyfin
process and file was confined to a uniquely named throwaway fixture under
`/data/workspace/.media-30-native`. Scratch dependencies were extracted to
private paths with `dpkg-deb -x` (fontconfig, freetype, libpng, ICU, etc.);
**no system packages were installed**. No household media or credentials.

Pinned exact inputs, collected from official downloads:

- Jellyfin `12.4.0` self-contained `jellyfin_12.4-amd64.tar.xz` SHA256
  `29831bfda5699018d1d3058085c6b837fb31da34b5eab3c98259aa12da80375f`.
- `jellyfin-ffmpeg_8.1.3-2_portable_linux64-gpl.tar.xz` SHA256
  `1df84d04c4322902dba81c290508cdf3d89524d210b9fe03154bea6c4e3bfbb6`
  (matched the publisher's GitHub release checksum).
- Compiled TheIntroDB DLL and plugin ZIP match the source-review SHA256 pins
  above. Runtime manifest/server ABI `12.4.0.0` verified before and after.

**Run on 2026-11-22 AEDT:** The production-independent
`media_stack/plugins/native_intro_acceptance.py` harness ran a fresh native
first boot, clean restart, invalid-config restarts with (1) empty library IDs,
(2) arbitrary invalid ID, and (3) valid+invalid mixed IDs, then a restored
valid-default restart. All **six** starts returned HTTP 200 at
`/System/Info/Public`, reported Jellyfin version `12.4.0`, logged
`Loaded plugin: TheIntroDB 1.3.1.0` and `Startup complete`, and shut down
cleanly. Persisted `TheIntroDB.xml` after first boot had empty whitelist,
`EnableOnDemandFetch=false`, `EnableAnonymousUsageReporting=false`. On the
three malformed cases both flags were explicitly forced to `true` before
restart and the malformed IDs were retained: the **source guard** is what
must deny lookups; these cases verify load/startup resilience, **not a real
API request from a seeded media item**. Restoring defaults survived a final
restart. Offline managed-plugin `plan/apply/verify` passed before native
startup and `verify` passed afterward. All test data were disposable.

Network evidence: the harness raised the isolated loopback interface and
verified a connect to `1.1.1.1:53` failed with `ENETUNREACH` **before**
starting the server. Therefore no external packets could leave any of those
native runs. A separate diagnostic `strace -f -e connect` observed **zero
non-loopback connect syscalls**, but that traced attempt was slower and did
not pass HTTP readiness; do not count it among the six accepted starts.
The zero-egress namespace is NOT proof that plugin code never attempted a
DNS lookup or that a real authorized media scan was performed; the source
patch/101 xUnit tests are the companion fail-closed evidence.

Reproduce against a **new** unique isolated scratch fixture, after unpacking
both official archives and their required userspace shared libraries into
private scratch paths (the script never installs packages or downloads):

```sh
export MEDIA_STACK_NATIVE_INTRO_FIXTURE=/data/workspace/.media-30-native/native-intro-unique-test
export MEDIA_STACK_NATIVE_JELLYFIN=/data/workspace/.media-30-native/distribution/jellyfin/jellyfin
export MEDIA_STACK_NATIVE_FFMPEG=/data/workspace/.media-30-native/ffmpeg/ffmpeg
export MEDIA_STACK_NATIVE_LIBS=/data/workspace/.media-30-native/libs/usr/lib/x86_64-linux-gnu
python3 media_stack/plugins/native_intro_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_acceptance.py native
python3 media_stack/plugins/native_intro_acceptance.py verify
```

## Native controlled Media Segment Scan — actual provider path

A second reproducible acceptance script, `native_intro_segment_probe.py`,
exercises the **real** media segment provider API, not just configuration
loads. It creates a synthetic four-second MP4 in private scratch with the
verified offline Jellyfin FFmpeg (fixture SHA256
`63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933`),
then creates a disposable Jellyfin admin (random secret, scratch `0600`,
never printed or committed), completes first-run setup, creates one movie
library and indexes an identifiable real Movie. The admin logs out via
`POST /Sessions/Logout` after each test. No household files or secrets.

**2026-11-22 reproducible exact test:** the four phases `bootstrap`,
`empty`, `invalid`, and `partial` all passed using the pinned native Jellyfin
12.4 and source-patched TheIntroDB 1.3.1.0. The film had Jellyfin item ID
`4223fb6523cb488a357be80d8e5f1ca2`. Before *each* of three invalid
scans, the persisted TheIntroDB XML was deliberately set to
`EnableOnDemandFetch=true`, `EnableAnonymousUsageReporting=true`, and a
nonempty show filter; `SelectedLibraryIds` was respectively empty,
`not-a-guid`, and `valid-guid,not-a-guid`. Authenticated plugin configuration
confirmed all invalid inputs persisted. The script made a real API
`POST /ScheduledTasks/Running/{id}` (204), polled native **Media Segment Scan**
to `Completed`, and verified `/MediaSegments/{itemId}` returned HTTP 200
with **zero segments**. Jellyfin DEBUG logs verified that its real
`TheIntroDbSegmentProvider.GetMediaSegments` method was invoked with that
exact item ID each time. Source MP4 SHA256 unchanged and managed plugin
verified afterward. The user+network namespace blocked all outbound packets
in every run. This exercises and falsifies an actually invoked scan path;
it does not require pretending a plugin-only unit test is a native scan.

To reproduce after staging the plugin with `native_intro_acceptance.py setup`,
use the **same scratch environment variables** shown above, and a fresh
`native-intro-*` fixture. Run:

```sh
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
for scope in empty invalid partial; do
  unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py "$scope"
done
python3 media_stack/plugins/native_intro_acceptance.py verify
```

The original invalid-config-only scanner produced no positive segment.
ISSUE-20 subsequently added a synthetic, identified movie with a real Jellyfin
library GUID and an entirely local sealed TLS response; see below. It still
**does not test the public TheIntroDB backend or a real identified episode**.

## ISSUE-20: native observing-proxy and positive scoped synthetic segment

Run date 2026-11-22 AEDT, branch `work/media-3.0-release`; actual pinned
portable Jellyfin 12.4 and patched `TheIntroDB 1.3.1.0`, not a mock Jellyfin.
The script now bootstraps a disposable 4-second MP4 with a deliberately synthetic
TMDB ID `99887766`, resolves a **real fixture library GUID** from Jellyfin's
`/Library/VirtualFolders` and persists it in scratch. This prevents the
provider's missing-metadata shortcut from trivialising the negative tests.

`native_intro_mock_proxy.py` starts a **loopback-only observing HTTPS CONNECT
proxy inside `unshare -Urn`**, generating a unique 24-hour local CA/server
certificate for the scratch fixture. `HTTPS_PROXY` and `SSL_CERT_FILE` are
passed to only the disposable Jellyfin subprocess; the proxy accepts CONNECT
to `api.theintrodb.org:443` but **never forwards any connection**. It supplies
one synthetic JSON intro `0–2000 ms` and records the exact HTTPS request.
Unknown targets (including Jellyfin's background `repo.jellyfin.org` update
check and, when explicitly enabled, `analytics.theintrodb.org`) are refused;
they are visible as **attempts, not successful egress**. External routes are
unavailable in the entire namespace (`ENETUNREACH`). The production plugin
ZIP, hashes, trusted CA, Jellyfin startup binaries and system packages are
not modified by the proxy.

Native verified **independent fresh fixture** results:

| Case | Native scanner result | Observed TheIntroDB network attempts | Persisted intro |
| --- | --- | --- | --- |
| Empty library whitelist, analytics/on-demand forced true | Completed | zero `api` or `analytics` CONNECT | zero |
| Malformed whitelist, both toggles true | Completed | zero `api` or `analytics` CONNECT | zero |
| Mixed valid+malformed whitelist, both toggles true | Completed | zero `api` or `analytics` CONNECT | zero |
| Valid actual library GUID, both toggles true | Completed | one API CONNECT and HTTPS GET; analytics CONNECT attempted (blocked) | one |
| Valid actual library GUID, both toggles **false** | Completed | one API CONNECT and HTTPS GET; **zero analytics** CONNECT | one |

In valid tests, request path was exactly
`/v4/media?tmdb_id=99887766&duration_ms=4000`; the mock returned HTTP 200,
Jellyfin's `/MediaSegments/{itemId}` returned one segment, and persisted
Jellyfin DB contained an `Intro` segment spanning `0–20,000,000 ticks`
(`0–2000 ms`). Source MP4 hash and plugin attestation stayed intact, session
tokens were explicitly logged out, and native Jellyfin shut down cleanly.
The observing proxy does not prove other on-demand/event/restore paths or
live-backend identity matching, nor is it a public network integration test.

Reproduce with a **brand-new fixture directory per independent scenario** and
all four `MEDIA_STACK_NATIVE_*` variables from the earlier commands:

```sh
python3 media_stack/plugins/native_intro_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
for scope in empty-mock invalid-mock partial-mock valid-mock; do
  unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py "$scope"
done
python3 media_stack/plugins/native_intro_acceptance.py verify
```

Run `valid-private-mock` with a *separate fresh fixture* after bootstrap.
Positive scans insert a real segment; rerunning a test in the same fixture
would violate its deliberately empty baseline. Never reuse household media,
real credentials or internet for these probes.

## ISSUE-35: native HTTP 429/503, persisted segment, clean restart

On 2026-11-22 AEDT the exact source-pinned Jellyfin 12.4 process and safe
TheIntroDB 1.3.1.0 bundle were tested again inside `unshare -Urn`. A **fresh
private fixture** first bootstrapped the real Jellyfin admin and a synthetic
TMDB-identified four-second movie; a sealed loopback HTTPS 200 mock seeded
one native Jellyfin intro segment spanning 0–2000 ms. Source movie SHA256
`63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933`.

The subsequent **independent Jellyfin process restarts** modified the
scratch-only persisted plugin configuration to set
`IgnoreMediaWithExistingSegments=false` (otherwise a pre-existing segment
could trivially skip the native plugin fetch). With on-demand and analytics
both OFF, the actual Jellyfin Media Segment Scan task returned `Completed`:

| Scenario | Sealed proxy evidence | Native Jellyfin outcome |
| --- | --- | --- |
| `valid-rate-mock` | Exactly one scoped HTTPS GET, response **429**, `Retry-After: 60` | Rate-limit log confirms backoff; original Intro retained |
| `valid-error-mock` | Exactly one scoped HTTPS GET, response **503** | Error log confirms transient failure; original Intro retained |
| `valid-restart` | No metadata proxy or manual scan; fresh server boot | Original Intro retained, HTTP API serving it |

The native SQLite `MediaSegments` row's **ID, provider ID, type, start and
end** stayed identical from the 200 seed through both HTTP failures and
restart; timestamps were `StartTicks=0`, `EndTicks=20,000,000`, `Type=5`.
The harness verifies full row equality after each phase, not just a count.
Admin token logout and plugin pre/post attestation succeeded. External IPv4
was unreachable; no household credentials/media or live services were used.
The proxy refused and logged Jellyfin's unrelated update checks.

Repeat with a brand-new `MEDIA_STACK_NATIVE_INTRO_FIXTURE` path (never reuse a
positive fixture for the earlier empty-baseline cases), and the three pinned
Jellyfin/FFmpeg/private-library paths above:

```sh
python3 media_stack/plugins/native_intro_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
for scenario in valid-private-mock valid-rate-mock valid-error-mock valid-restart; do
  unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py "$scenario"
done
python3 media_stack/plugins/native_intro_acceptance.py verify
```

This is a native **synthetic backend** test, not a production TheIntroDB API
request, TV episode or complete Jellyfin/Seerr/Nix integration. These tested
error and restart paths now have falsifiable evidence; others remain blocked.

## Remaining release gates — NOT approved for release

- Extend the **positive synthetic-movie native proxy** acceptance to a real
  metadata-identified episode and a genuine approved backend response; verify
  on-demand item events, 429/error, upgrade/restore and scoped identity,
  including requests attempted on those paths. Scanner-only negative and
  positive paths already have actual observing-proxy evidence, but not every
  event or all network call sites.
- Run the entire exact-head Nix/HAOS **six-service** isolated image with
  Seerr, JE JSON/no-JS, Reco+ controlled candidate, first HTTP, restart,
  rollback, backup, full scoped subtitles, SSO rights, and WebKit. The
  portable server runner is **not** the Nix image and has no Docker/Nix.
- Obtain user approval before physical Tizen or iOS tests. Preserve the
  feature-complete preview requirements in `RELEASE-GATES.md`; no release,
  branch merge, origin push or live HAOS changes are authorized.
