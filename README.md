# OpenAI Secure MCP Tunnel for Home Assistant OS

**Connect ChatGPT to Home Assistant without exposing Home Assistant to the public internet.**

This community HAOS app runs the [official OpenAI Secure MCP Tunnel client](https://github.com/openai/tunnel-client) in a separate container. It makes an **outbound HTTPS connection** to OpenAI, receives MCP requests from ChatGPT, and forwards them to Home Assistant's built-in MCP server.

You don't need router port forwarding, a public Home Assistant URL, or a manually created Home Assistant access token. You **do** need an OpenAI tunnel and a runtime API key.

> **Status: experimental, with verified read-only MCP access and a working Ingress Web UI.** On **9 November 2026**, ChatGPT successfully queried Home Assistant OS 18.4 / Core 2026.11.0 (amd64) through the standard tunnel: system information, integration status, and entity searches. On **16 November 2026**, the Home Assistant Ingress Web UI was confirmed to open in **both** the standard app (**v0.1.15**) and the OAuth test app (**v0.1.20**). Opening the UI is verified; individual admin actions, OAuth authorization/token flows, device control, configuration writes, and long-running reliability have not been validated by these checks. Neither app is an official OpenAI or Home Assistant product.

## Other experiments and design discussions

This repository also hosts **Media Stack**, a six-service Jellyfin/Seerr/*arr/qBittorrent HAOS app, and a separate **Media Stack — HA sign-in preview**. The SSO preview is a one-install, six-UI experiment: Home Assistant administrators can open all six apps from its ingress dashboard without separate browser logins. Its first-run provisioning, native API checks and all six browser interfaces passed an automated iPhone WebKit test on **18 November 2026**. This is not yet a real-device HAOS/Safari validation, and the preview still maps all HA administrators to shared backend accounts. [Preview limitations and installation](media_stack_sso/README.md).

**To try it:** In Home Assistant, open **Settings → Apps → Install app**, refresh this repository, and install **Media Stack — HA sign-in preview** (v0.0.1 or newer). Stop the regular Media Stack while testing because both share the media directory. Start the preview, open its Home Assistant panel, and use the six **Open** links. No native host ports are exposed by default. On a fresh installation, provisioning may take a little time after startup; use its dashboard to check progress. Keep the regular Media Stack installed as a fallback; the preview has separate configuration state.

This repository also hosts a disposable systemd/cgroup feasibility probe. Candidate upstream issues and design questions are tracked separately in the [upstream discussion backlog](docs/upstream-backlog.md); speculative ideas are not automatically feature requests. For Codex continuation, start with the [media-stack design handoff](docs/media-stack/README.md), including [open questions](docs/media-stack/open-questions.md). A broader repository name (e.g. `haos-apps`) has been proposed; no rename is assumed by these docs.

The repository also ships **Dev Shell MCP**, a persistent isolated shell app reached through the outbound OpenAI MCP tunnel. From 0.1.14 it runs standard Debian cron under the same launcher supervisor for explicitly configured scheduled jobs (sanitized environment, bounded logs, non-overlap by default); job configuration is documented in [dev_shell_mcp/DOCS.md](dev_shell_mcp/DOCS.md).

## Is this the right option?

This is deliberately simple: **one tunnel, one MCP endpoint, one separate HAOS app**. It packages OpenAI's unmodified Go tunnel-client binary and an Nginx proxy; it installs nothing into Home Assistant Core.

| Option | Why choose it | Trade-off |
| --- | --- | --- |
| **This app** | Keep the tunnel in a separate HAOS container, with straightforward configuration and logs | Extra Nginx layer, one tunnel per app, manually managed upstream client version, high-privilege Home Assistant access (Ingress UI has been manually verified) |
| [Home Assistant MCP Tunnel](https://github.com/lukkezen/home-assistant-mcp-tunnel) | Manage **multiple independent tunnels** from one HAOS add-on | A different community-managed add-on, with a broader configuration and lifecycle model |
| [OpenAI Tunnel for HA-MCP](https://github.com/norpol/hass-codex-tunnel-mcp) | Prefer **native Home Assistant entities and controls**, plus verified binary downloads, automatic updates, and rollback | A HACS custom integration running inside Home Assistant Core; it supervises a Go subprocess and uses an HA token or OAuth |
| [Official tunnel-client](https://github.com/openai/tunnel-client) on another host | Already have an always-on machine that can reach HA, and want no HAOS app | You manage its service, credentials, updates, and HA authentication yourself |

The alternatives aren't dependencies. The comparison reflects their project documentation checked in November 2026. **If native Home Assistant controls are your priority, consider the HACS integration first.**

## What you'll need

1. **Home Assistant OS**, amd64 or aarch64, with the [built-in MCP server](https://www.home-assistant.io/integrations/mcp_server/) enabled. Find it under **Settings → Devices & services**. This app connects to the main `/api/mcp` endpoint.
2. A tunnel created in [OpenAI Platform → Tunnels](https://platform.openai.com/settings/organization/tunnels), associated with the ChatGPT workspace that will use it.
3. A **runtime API key** from [OpenAI Platform → API keys](https://platform.openai.com/settings/organization/api-keys) with **Tunnels Read + Use** permission. Creating or managing a tunnel separately requires **Tunnels Read + Manage**. Don't use a Platform admin key as the runtime key.
4. A ChatGPT workspace/account allowed to create custom MCP apps; enable developer mode if required.

OpenAI's [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) explains setup, workspace association, and permissions.

## Experimental per-user OAuth variant

This repository also provides a **second, independent HAOS app**, **OpenAI Secure MCP Tunnel (OAuth Test)**, from `openai_tunnel_oauth/`. It does not replace the working no-auth app. To try it, install that app separately and configure a **new OpenAI tunnel ID**, using the same restricted runtime API key if permitted. The test variant talks to HA Core directly and forwards each caller's OAuth bearer token rather than using Supervisor admin access.

The variant uses **upstream v0.0.21 with OAuth discovery enabled**. It proxies OAuth metadata using the configured Home Assistant origin and checks connectivity in its own logs (`oauth_probe`). The local **HTTP** authorization URL and OAuth flow remain experimental: the Web UI opening successfully on v0.1.20 **does not validate** ChatGPT OAuth compatibility, token exchange, refresh, or per-user attribution. The standard app works independently.

## Installation

1. In Home Assistant, open **Settings → Apps → Install app → ⋮ → Repositories** and add:
   `https://github.com/fowl2-bot/ha-openai-tunnel`
2. Install **OpenAI Secure MCP Tunnel** from that repository.
3. In its **Configuration** tab, set or confirm:

   | Setting | Value |
   | --- | --- |
   | `CONTROL_PLANE_TUNNEL_ID` | Your `tunnel_...` identifier |
   | `CONTROL_PLANE_API_KEY` | Your **runtime** API key (secret) |
   | `MCP_SERVER_URL` | `http://127.0.0.1:8098/mcp` |
   | `MCP_EXTRA_HEADERS` | `X-Ha-Access: env:SUPERVISOR_TOKEN` |
   | `LOG_LEVEL` / `LOG_FORMAT` | `info` / `struct-text` |

4. **Save and start** the app. In the **Logs** tab, look for `OAuth discovery disabled by configuration`, `starting control-plane poller`, and a successful MCP session initialization. Make sure there is no `control-plane polling disabled` error. `/readyz` reports readiness and `/health/control-plane` reports actual polling independently.
5. In [ChatGPT Plugins](https://chatgpt.com/plugins), choose **Add custom MCP server → Tunnel**, select the same tunnel, and choose **No auth**. Review the permission warning and create the private app.
6. Test with a **read-only** request, such as asking ChatGPT to find an entity in Home Assistant. Successful calls produce Nginx log entries resembling `mcp_proxy "POST /mcp" status=200 upstream=200`.

**"No auth" applies to the ChatGPT-facing app, not to Home Assistant.** The locally running app still authenticates to Home Assistant through the Supervisor. Only associate the OpenAI tunnel with workspaces you trust.

**Upgrading from an older version?** HAOS preserves saved settings. Check `MCP_SERVER_URL` and `MCP_EXTRA_HEADERS` after updating: new defaults may not override previously saved values.

## How it works

~~~text
ChatGPT → OpenAI-hosted tunnel endpoint
                 ↕ outbound polling and responses (HTTPS)
HAOS app: official tunnel-client
          → Nginx (loopback only)
          → Supervisor Core API proxy
          → Home Assistant MCP server (/api/mcp)
~~~

Nginx serves two separate purposes:

- **MCP proxy:** Listens only on `127.0.0.1:8098`. Forwards `/mcp` to `http://supervisor/core/api/mcp`, passing an `X-Ha-Access` header populated by `SUPERVISOR_TOKEN`. It rejects unrelated paths; OAuth discovery is disabled in the client.
- **Optional Ingress UI:** Port `8099` proxies the upstream client's local admin interface through authenticated Home Assistant Ingress. Upstream v0.0.21 supplies relative asset and API URLs for a prefix-stripping proxy, so we removed Nginx's old JavaScript/HTML string rewrites (they corrupted API route literals and could leave the UI stuck loading). The Ingress entry now uses the **relative** value `ui/` (no leading slash). Home Assistant Supervisor already appends it to a session URL ending in `/`; our earlier `/` and `/ui/` entries accidentally produced doubled slashes and redirect/404 failures. HAOS uses a session-dependent Ingress prefix, so native fixed base-path mode is not used. The Ingress Web UI was **confirmed to open on a live HAOS installation on 16 November 2026** (standard app v0.1.15; OAuth test app v0.1.20). Browser-level admin actions and broader compatibility remain untested. A Web UI failure does not necessarily mean the MCP tunnel is broken.

**Upstream v0.0.21 replaces our earlier OAuth-discovery workaround.** The standard app sets `MCP_OAUTH_DISCOVERY=disabled` because it authenticates to Home Assistant using a static Supervisor credential, not OAuth. It no longer probes well-known OAuth endpoints at startup or needs Nginx to return a specially crafted 404. Home Assistant MCP initialization and authenticated forwarding remain enabled. If you need OAuth and per-user identity, use the **separate experimental OAuth test app**, which keeps discovery enabled. See [upstream issue #109](https://github.com/openai/tunnel-client/issues/109) and the [v0.0.21 release notes](https://github.com/openai/tunnel-client/releases/tag/v0.0.21).

## Security and limitations

**The convenience comes with significant privileges.**

- **Private doesn't mean risk-free.** No inbound port or public HA endpoint is required, but authorized OpenAI clients can send requests to your home via the OpenAI-hosted service. Protect tunnel/workspace permissions and credentials.
- **Administrator access.** The Supervisor Core API proxy executes requests with **Home Assistant administrator privileges**. This app does **not** use a least-privileged HA user. It also cannot attribute actions to individual ChatGPT users using Home Assistant user identities. Avoid shared/untrusted workspaces.
- **Limit exposed MCP tools.** Home Assistant's main MCP endpoint can offer broad reading and action capabilities. Review its tool selection and, where available in your HA version, configure read-only operation. This app currently hardwires the main endpoint, not individual API paths such as `/api/mcp/assist`.
- **Protect secrets.** The runtime API key lives in HAOS app settings and the Supervisor token is available to the container. Protect backups and diagnostic exports. Don't paste credentials into issues, logs, or screenshots.
- **Updates aren't automatic for the upstream client.** The [Dockerfile](openai_tunnel/Dockerfile) now copies official `tunnel-client v0.0.21`. The app's own version is separate. Upstream images are tag-pinned, not digest-pinned.
- **Only Home Assistant MCP tools are available.** The tunnel does not automatically provide HAOS disk administration, app installation, or other Supervisor-management operations.
- **This is for private use.** OpenAI Secure MCP Tunnel does not provide a public plugin-submission mechanism.

## Troubleshooting

| Symptom | What it means / what to check |
| --- | --- |
| `tunnel-client process started`, but ChatGPT fails | Since upstream v0.0.21, this message means the process launched, **not** that it is ready or polling. Check `/readyz` and `/health/control-plane`, then try a read-only tool call. |
| `OAuth discovery disabled by configuration` | Expected for the standard static-credential app on v0.0.21. OAuth discovery is still enabled in the separate OAuth test app. |
| `POST /mcp` returns `401` | Verify the loopback URL and `X-Ha-Access: env:SUPERVISOR_TOKEN`. Don't print the actual token. |
| An initial `POST /mcp` returns `400`, or `GET /mcp` returns `405` | Can be part of the client's startup probes, not a failed user tool call. |
| ChatGPT says `App setup was rate limited` | The wording doesn't establish the actual cause. Check polling, workspace association, and local requests. If it persists, contact [OpenAI Support](https://help.openai.com/) with a time and timezone, not your credentials. |
| Ingress Web UI shows a loading screen or 404 | Verify the standard app is v0.1.15+ (OAuth test app v0.1.20+) and that its `ingress_entry` is **`ui/`**, without a leading slash. Supervisor already appends a slash to the Ingress session URL; `/ui/` created `//ui/` and could lead to redirects or 404s. Check the safe `ingress_ui` status/route/redirect logs if this recurs. |

To investigate further, set `LOG_LEVEL: debug` and `LOG_FORMAT: struct-text` (or `json`). The Nginx MCP log includes the local request path; the Ingress Web UI log records **route categories**, methods, HTTP status codes, and timings without the Ingress session path, headers, or query strings. Other logs can contain sensitive information; review before sharing.

## Repository apps and CI

This repository currently contains three separately installable HAOS apps: the standard tunnel, the experimental [OAuth tunnel](openai_tunnel_oauth/README.md), and the [systemd/cgroup probe](systemd_probe/README.md). Their versions and lifecycles are independent.

The [release workflow](.github/workflows/release.yml) discovers **all top-level directories with a `config.yaml`** and a Dockerfile or external `image`. Each declares its own `slug`, `version`, and `arch`. Adding a fourth app needs no workflow edits.

- Pull requests validate all manifests and build affected apps; shared CI changes rebuild all apps.
- Each buildable app is checked for each declared architecture. Optional `smoke-test.sh` scripts run for AMD64 builds, receiving `IMAGE_TAG`.
- Changes to an app on `main` produce only that app's patch version, changelog, and tag (e.g. `openai_tunnel_oauth/v0.1.12`).
- Updating CI, a smoke test, or a changelog alone never forces unrelated app releases. Historical global `vX.Y.Z` tags remain as the initial baseline.

These are packaging checks, **not live HAOS integration tests**.

## Updates, tests and source

Refresh the app repository in HAOS, then select **Update**. See the [app changelog](openai_tunnel/CHANGELOG.md).

GitHub Actions validates app metadata, builds each app for its declared architectures, runs per-app AMD64 smoke checks, and releases only changed apps. **CI does not test real HAOS runtime behavior, ARM64 runtime behavior, device control, or browser-level Ingress UI functionality.** The Ingress UI has instead been **manually verified to open on HAOS** in both tunnel apps (16 November 2026).

Source: [HAOS app configuration](openai_tunnel/config.yaml) · [Dockerfile](openai_tunnel/Dockerfile) · [Nginx configuration](openai_tunnel/ingress.conf) · [release workflow](.github/workflows/release.yml).
