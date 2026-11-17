# OAuth test variant

Independent of the working no-auth Home Assistant app. A **different OpenAI tunnel ID** is required.

## Upstream tunnel-client v0.0.21

This variant now uses OpenAI's unmodified **v0.0.21** binary. It explicitly keeps `MCP_OAUTH_DISCOVERY=auto` because the experiment needs OAuth metadata and forwarded authorization flows. **Do not copy the standard app's `disabled` setting here**: it suppresses OAuth discovery and makes this experiment unusable.

The upstream release improves discovery diagnostics, separates process startup from readiness, and adds native reverse-proxy admin UI path support. It does **not** by itself validate the experimental browser authorization/token flows documented below. No new regional control-plane selection is enabled. See the [upstream release notes](https://github.com/openai/tunnel-client/releases/tag/v0.0.21).

## Configuring the OAuth origin (version 0.1.13+)

Set `HA_OAUTH_ORIGIN` in the add-on configuration to the URL used by your browser for Home Assistant:

- `http://dawnha.local` — **existing local HTTP default** (kept for compatibility). Other local HTTP hostnames and ports are supported.
- `https://your-host.example` — an externally accessible HTTPS origin, such as a reverse proxy, Home Assistant Cloud, or Tailscale Serve. **Experimental**: token and revocation routing from the container to that HTTPS origin is not yet end-to-end verified.

The value must be an origin only (scheme, hostname and optional port; no path). It must match a configured Home Assistant URL, otherwise discovery may return missing or relative metadata. For an HTTPS origin without an explicit port, the internal proxy sends `Host: hostname:443` to Core so Home Assistant identifies the HTTPS URL even though the proxy connection is HTTP. All connections through this test app are private to the selected OpenAI tunnel.

HTTP mode creates a container-only `/etc/hosts` entry and a loopback HTTP proxy, with a narrowly scoped Harpoon hostname rule. HTTPS mode uses a local MCP proxy and advertises the configured external issuer. It either reaches that HTTPS issuer directly (default, subject to Serve interface binding) or uses the opt-in loopback HTTPS bridge described below. In both modes, bearer tokens are forwarded to Home Assistant Core; no Supervisor token is supplied.

The `MCP_SERVER_URL` is derived automatically. Existing saved `MCP_SERVER_URL` values from 0.1.11/0.1.12 are accepted for compatibility but **ignored** at startup. New installations do not need to configure it. Users can remove the stale key from the app options when convenient.

**Security:** Plain HTTP is for local experiments only. Prefer HTTPS for normal use. Neither mode is production-ready until browser authorization, token exchange, refresh, and per-user access control are verified.

## Installation

1. Install **OpenAI Secure MCP Tunnel (OAuth Test)** from this repository alongside the working no-auth app.
2. Enter a separate OpenAI tunnel ID and restricted runtime API key.
3. For an external URL, set `HA_OAUTH_ORIGIN` before starting. Leave the default to retain local-HTTP behavior.
4. Start the app and inspect `oauth_setup` / `oauth_probe` logs, then try ChatGPT OAuth discovery.

## Diagnostic: private Tailscale DNS

For HTTPS origins the startup diagnostic performs **read-only** DNS lookups of the configured hostname through (a) the container default resolver and (b) Tailscale MagicDNS at `100.100.100.100`, each with a five-second timeout. It logs `oauth_dns default_resolver=ok|failed` and `oauth_dns magicdns_resolver=ok|failed`.

This does **not** change DNS routing, configure or install Tailscale, or expose tokens. If both fail, the HAOS container likely cannot access the tailnet DNS service; if only default resolution fails, a narrowly scoped DNS override may be possible. Even successful DNS resolution does not establish HTTPS reachability.

## Opt-in local HTTPS issuer bridge (v0.1.23)

Tailscale Serve v1.104+ binds its HTTPS listener to the Tailscale interface. Other containers on a Docker bridge cannot connect to that listener, even when MagicDNS resolves the advertised `.ts.net` hostname. **The OAuth test app alone** can bypass the local-network hairpin without modifying Tailscale:

1. Keep `HA_OAUTH_ORIGIN=https://dawnha.pug-gamma.ts.net`, matching Home Assistant's configured external URL.
2. Enable `HA_OAUTH_LOCAL_TLS_BRIDGE` in this **OAuth test app only** (default: `false`).
3. Restart the OAuth test app and inspect `oauth_tls bridge=enabled`, `oauth_https ... transport=loopback_tls`, and tunnel-client's discovery/Harpoon logs. Do not recreate the ChatGPT connector until discovery and registration succeed.

When enabled, the app creates a private, **loopback-only** Nginx TLS listener on port 443 for the exact configured `.ts.net` hostname. Only authorization-server metadata, token, and revocation paths are forwarded to the existing local proxy. The container alone resolves that one hostname to `127.0.0.1`. External browsers continue using the **real** Tailscale Serve listener and its publicly trusted certificate. This does **not** make Home Assistant accessible without Tailscale, nor does it solve phone-to-Serve connectivity.

At each app startup, it generates a fresh private CA and a single-host TLS certificate with SAN matching the external issuer. The CA **signing key is deleted** after issuance. The official unmodified tunnel-client trusts the generated CA through `CA_BUNDLE` (additive to normal system trust); TLS hostname validation remains enabled. This is **local certificate trust**, not proof of reaching the public CA-backed Serve endpoint. The CA and server key exist only within the running app and are regenerated on restart; the server certificate lasts up to 366 days, so a continuously running app must be restarted before expiration. The bridge is rejected for non-`.ts.net`, non-HTTPS, or non-443 origins.

**Tradeoffs:** The client deliberately uses different, privately trusted TLS termination for its internal connection to the *same logical issuer*. This trust anchor applies to outbound TLS for the process; deleting its signing key limits misuse, but it is still a nonstandard deployment choice. The app is experimental until discovery, callback, refresh and user attribution pass end-to-end testing. Do not copy this design to a public-facing proxy or install the generated CA on devices.

## HAOS Ingress Web UI

For v0.0.21, the Nginx Ingress proxy no longer rewrites JavaScript API route
literals or HTML asset URLs. Upstream now emits relative asset paths and
resolves API routes against the document's application root, which supports
HAOS's prefix-stripping Ingress layout. The `ingress_ui` access log records route and redirect categories, method,
status and timing, not session paths or OAuth credentials.

**Verified on HAOS:** On **16 November 2026**, the OAuth test app's **v0.1.20** Ingress Web UI successfully opened in Home Assistant. This confirms the UI loads, **not** that the OAuth authorization, token exchange, refresh, or per-user attribution flows work. Those are being investigated separately. The tunnel and its OAuth authentication flow remain independent of the embedded admin Web UI.

The HAOS `ingress_entry` is now the **relative** `ui/` without a leading slash. Supervisor already appends it to a URL ending in `/`; the previous `/ui/` mistakenly generated `//ui/`. This fixes the generated Ingress URL and was confirmed working for the embedded UI on HAOS v0.1.20. The safe `ingress_ui` log identifies only the route and redirect classes, not the Ingress token.

## Tailscale MagicDNS compatibility

For a configured HTTPS origin ending in `.ts.net`, the OAuth app queries
Tailscale MagicDNS at `100.100.100.100` at startup and adds the returned
tailnet IPv4 address **only for the configured hostname** to the container's
`/etc/hosts`. It accepts only CGNAT tailnet addresses (`100.64.0.0/10`).
This does not alter Home Assistant, Docker, other app DNS, or certificate
validation. The mapping is refreshed when the app restarts; an address
change requires a restart until split-DNS forwarding is implemented.

Startup logs include `oauth_dns hosts_override=enabled|skipped` and
`oauth_https auth_server_reachable=ok|failed`. Successful DNS resolution
does not guarantee that the app can reach HTTPS over the tailnet.
