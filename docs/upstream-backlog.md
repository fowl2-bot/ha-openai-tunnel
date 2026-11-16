# Upstream discussion backlog

A parking lot for **questions, potential upstream improvements, and follow-ups** encountered while packaging and testing OpenAI's Secure MCP Tunnel with Home Assistant. **Not a commitment to file an issue or request a feature.**

Before contacting maintainers: reproduce on a current version, search existing issues/docs, identify the correct owning project, collect a minimal non-sensitive reproduction, and prefer a question to a design prescription. Move entries to "Reported/resolved" when appropriate. Do not open duplicates.

## Candidates / open questions

| Topic | Potential owner | Disposition | Notes / next evidence |
| --- | --- | --- | --- |
| Separate public OAuth issuer from private network destination | [openai/tunnel-client](https://github.com/openai/tunnel-client), possibly HAOS packaging | **Deferred — questionable upstream design fit** | For a Tailscale HTTPS issuer, tunnel-client reads protected-resource metadata locally, then resolves/fetches the advertised authorization server by its *public* URL. The HAOS container did not resolve `.ts.net` via Docker DNS even though its Tailscale MagicDNS resolver was reachable. App v0.1.22 fixed DNS by mapping only that hostname to a MagicDNS result, but HTTPS still failed with `connect: connection refused`. **Root cause confirmed by version/source match:** HAOS Tailscale app 0.30.7 runs `tailscaled` v1.104.7; starting in v1.104, Serve listeners bind to `tailscale0`, intentionally rejecting connections that arrive on a Docker bridge ([tailscale/tailscale#21737](https://github.com/tailscale/tailscale/issues/21737)). This is different from DNS or broken Serve for actual tailnet peers. A Tailscale opt-out (`TS_SERVE_ALLOW_ALL_INTERFACES=true`) exists but expands LAN reachability and is not exposed by the installed app's config schema. **Do not enable it casually.** Consider whether internal per-origin routing belongs in the tunnel-client at all; it adds complexity, trust-boundary and SSRF concerns and may be better handled by conventional DNS/network configuration. **Do not propose without a stronger general use case.** Compare [#61](https://github.com/openai/tunnel-client/issues/61), [#78](https://github.com/openai/tunnel-client/issues/78), and current documentation first. |
| OAuth callback failure with HTTP 400 | ChatGPT custom MCP connector, Home Assistant, or tunnel-client (owner **undetermined**) | **Investigate locally, not ready to report** | We previously received `stage=oauth_callback, status=400`. Preserve diagnostic ID and timestamp, capture sanitized tunnel/auth-server logs and determine whether code exchange, issuer, PKCE, client metadata, redirect, or resource mismatch is responsible. No evidence yet that this is an upstream bug. |
| Misleading ChatGPT connector creation/discovery errors | ChatGPT custom MCP connector | **Candidate if reproducible** | During OAuth setup we saw both `does not implement OAuth` while metadata was partially discoverable and an unhelpful OAuth callback `400`. Collect reproducible request and platform-facing errors, distinguish missing discovery from rejected grants, and use the product's feedback/support route if necessary. Do not assume this belongs in tunnel-client. |
| Need for Nginx around tunnel-client on HAOS | HAOS app packaging, possibly tunnel-client | **Local design review first** | Nginx currently provides isolated MCP/auth path routing and authenticated HAOS Ingress to the embedded UI. Explore whether a smaller or built-in option exists, while keeping public-issuer matching, bearer-token forwarding, Ingress isolation, and no external admin listener. Do not ask upstream to implement HAOS-specific architecture without reusable requirements. |
| Native HAOS Ingress and admin UI base path edge cases | [openai/tunnel-client](https://github.com/openai/tunnel-client) | **Watch / verify, not a new request** | Path-prefix UI support was already raised in [#108](https://github.com/openai/tunnel-client/issues/108), resolved upstream and works in our v0.0.21 setup. Capture only concrete residual incompatibilities before reopening. |

## Reported / resolved; avoid duplicate requests

| Topic | Reference | Status / takeaway |
| --- | --- | --- |
| Disable OAuth discovery for known static-credential MCP backends | [openai/tunnel-client#112](https://github.com/openai/tunnel-client/issues/112), [#109](https://github.com/openai/tunnel-client/issues/109) | Resolved by `MCP_OAUTH_DISCOVERY=disabled` in v0.0.21; standard no-auth app uses it. |
| Embedded UI behind URL prefixes | [openai/tunnel-client#108](https://github.com/openai/tunnel-client/issues/108) | Resolved upstream; the HAOS app no longer rewrites JS/HTML responses. |
| OAuth discovery/dispatch despite healthy polling | [openai/tunnel-client#113](https://github.com/openai/tunnel-client/issues/113) | Existing upstream report from another configuration. Compare symptoms before any new report; not proven equivalent to ours. |

## Local follow-up (not upstream requests)

- **Confirmed 16 November 2026:** v0.1.22 reports `oauth_dns hosts_override=enabled` and protected-resource metadata `200`, but direct HTTPS fetch of `https://dawnha.pug-gamma.ts.net` fails `100.64.66.67:443: connect: connection refused`; the latest Tailscale interface binding explains this. Prefer investigating a private/internal OAuth transport path that preserves the externally advertised issuer; avoid weakening Serve isolation solely to make sibling Docker containers work. Validate security and protocol compliance before implementing.
- If discovery succeeds, retry **ChatGPT Tunnel → OAuth**, then test one read-only MCP call and refresh/token renewal. Do not interpret a successful connector creation as proof of completed OAuth.
- Keep the functioning no-auth tunnel independent; avoid adding long-lived HA secrets to the OAuth experiment.
- Reassess this backlog after an end-to-end OAuth test. Avoid reporting speculative fixes while the system has unverified connectivity.

_Last reviewed: 16 November 2026._
