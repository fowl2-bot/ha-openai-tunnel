# First-run API-key provisioning — source vs HAOS packaging

**Status:** verified in a disposable Docker smoke test; NOT yet tested with alexbelgium's Home Assistant OS apps or live Home Assistant configuration.

## Finding: source-level fork unnecessary for API key provisioning

Sonarr, Radarr and Prowlarr already use .NET configuration options with `AuthOptions.ApiKey`; their configuration providers prefer the supplied option over the generated/persisted `config.xml` API key. Environment variables use the existing names:

| Application | Key environment variable | Default API port |
| --- | --- | --- |
| Sonarr | `SONARR__AUTH__APIKEY` | 8989 |
| Radarr | `RADARR__AUTH__APIKEY` | 7878 |
| Prowlarr | `PROWLARR__AUTH__APIKEY` | 9696 |

The source files are [Sonarr AuthOptions](https://github.com/Sonarr/Sonarr/blob/develop/src/NzbDrone.Common/Options/AuthOptions.cs), [Radarr AuthOptions](https://github.com/Radarr/Radarr/blob/develop/src/NzbDrone.Common/Options/AuthOptions.cs), and [Prowlarr AuthOptions](https://github.com/Prowlarr/Prowlarr/blob/develop/src/NzbDrone.Common/Options/AuthOptions.cs); each has `ConfigFileProvider.ApiKey` reading `_authOptions.ApiKey` first. Sonarr also defines initial username/password options, but do not assume equivalent options in all *arr versions.

**Tested:** [Nix *arr CI workflow](../../.github/workflows/nix-arr-experiment.yml), [successful run #9](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/43765686457), with the systemd-free combined OCI image. The test generated distinct random keys and supplied `__AUTH__APIKEY`, `__AUTH__METHOD=Forms`, `__AUTH__REQUIRED=Enabled` per application at startup. Each accepted a valid `X-Api-Key` on its `/api/v*/system/status` endpoint, rejected a wrong key, and repeated those checks after container deletion and recreation with persistent `/data`. The tests never used real HAOS keys.

**Not tested:** alexbelgium's image-specific startup/ingress behavior, HAOS Supervisor's settings management, app-to-app connectivity, or access to credentials from a reconciler in a different app.

## Existing HAOS hooks, and their caveats

The [alexbelgium Sonarr](https://github.com/alexbelgium/hassio-addons/tree/master/sonarr), [Radarr](https://github.com/alexbelgium/hassio-addons/tree/master/radarr), and [Prowlarr](https://github.com/alexbelgium/hassio-addons/tree/master/prowlarr) apps already provide `env_vars`, declared in their Supervisor manifests. Their standard startup scripts also run customization hooks.

**Important:** these apps' `connection_mode: ingress_noauth` default explicitly manipulates `config.xml` to disable certain authentication and set a `UrlBase` corresponding to the app slug. Their manifests publish TCP ports by default. **Do not treat a working API key as proof that every other request is authenticated** in that mode. Before deployment, verify external and LAN/API access in `ingress_auth` or another appropriate mode, and deliberately restrict exposed ports.

The manifests reviewed also grant broader host capabilities for mounting disks, including `SYS_ADMIN` and `DAC_READ_SEARCH`, and expose storage mounts. These privileges are already part of the upstream HAOS packaging; they aren't required by our API-key test. Don't copy them uncritically into a new reconciler.

## Credential/bootstrap options

1. **Simplest PoC:** generate unique random API keys *outside* the images, supply them to each app's existing environment configuration, and provide the corresponding keys to the reconciler via runtime files. This still requires a secure delivery channel and one-time provisioning; Supervisor app options/environment are **not** automatically a secure secret store. Keys can be visible through container inspection to host administrators.
2. **Reuse generated app keys:** allow each app to create its initial `config.xml` and obtain its API key using a narrowly authorized, explicit enrollment operation; transfer to the reconciler securely. A separate HAOS app does not normally have free access to another app's private state. Do not make the entire `app_config` tree readable just to solve pairing.
3. **Possible later upstream improvement:** a supported credential-file/pairing protocol if existing mechanisms cannot satisfy secure, low-friction enrollment. Requires a concrete gap and security review; do not fork application source preemptively.

A key in an environment variable doesn't mean its value is saved in `config.xml`, or that it survives if you remove the environment variable. Verify the exact semantics during updates and rollback.

## Nixflix reconciliation

[Nixflix](https://github.com/kiriwalawren/nixflix) already generates *arr REST configuration scripts. We [proved extraction without systemd](../../experiments/nixflix-config/README.md), but haven't run them against HAOS apps.

**Safety prior art:** [Nixflix PR #421](https://github.com/kiriwalawren/nixflix/pull/421) (open draft at review time) implements `delete`, `keep`, and `refuse` modes for collections such as root folders and Prowlarr indexers/application links. Its **default remains `delete`**. Do not duplicate this work; re-check status and use explicit `keep`/safe behavior before touching real applications.

For independent HAOS apps, Nixflix needs its **management API endpoint** separated from the service's own listening/bind configuration. Reusing `bindAddress` for remote connectivity would cause host-settings reconciliation to write invalid network settings. Also avoid running Nixflix's host-config script unchanged: it invokes `systemctl restart`.

## Immediate next experiment

- Test supported alexbelgium `env_vars` and `connection_mode` behavior on a **disposable** HAOS install with protected network exposure; no real indexers or libraries.
- Expose/resolve management endpoints separately from local service binds in a small upstream-compatible Nixflix change, first against mocks.
- Reuse PR #421's non-destructive sync modes after reviewing its actual merge state, then run a read-only plan before applying anything.
- Once enhanced MCP/Supervisor access exists, evaluate whether an explicit enrollment flow can inject/read keys without manual copying and without broad host file access.

**Do not run the current generated Nixflix scripts against working media apps.**
