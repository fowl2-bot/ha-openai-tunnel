# Changelog

## 0.1.24 - 2026-11-16

- feat(oauth): opt-in loopback TLS bridge for Tailscale HTTPS issuer (#20)

## 0.1.23 - 2026-11-16

- feat(oauth): opt-in loopback TLS bridge for an externally advertised Tailscale HTTPS issuer
- test(oauth): validate CA/hostname verification, restricted routing, and rejection of unsafe origins
- fix(oauth): add OpenID metadata passthrough to the local proxy


## 0.1.22 - 2026-11-15

- fix(oauth): resolve configured Tailscale issuer via MagicDNS (#14)

## 0.1.21 - 2026-11-15

- docs: confirm Ingress Web UI works for both tunnel apps on HAOS

## 0.1.20 - 2026-11-15

- test: fix ingress entry smoke test syntax
- fix(ingress): use relative entry path to avoid doubled session URL slashes

## 0.1.19 - 2026-11-15

- test: check ingress log variable names without shell expansion
- fix(ingress): open canonical UI route and classify redirects safely

## 0.1.18 - 2026-11-15

- test(oauth): inspect Nginx config template before runtime rendering
- fix(ingress): stop rewriting upstream v0.0.21 admin UI routes

## 0.1.17 - 2026-11-15

- build: upgrade both tunnel apps to upstream v0.0.21

## 0.1.16 - 2026-11-15

- test(oauth): probe Docker DNS and Tailscale MagicDNS at startup (#12)

## 0.1.15 - 2026-11-11

- fix(oauth): preserve external HTTPS issuer port in upstream Host header (#9)

## 0.1.14 - 2026-11-11

- fix(oauth): accept legacy MCP_SERVER_URL in add-on options (#8)

## 0.1.13 - 2026-11-11

- feat(oauth): configure Home Assistant OAuth origin without hardcoding (#7)

## 0.1.12 - 2026-11-11

- fix(oauth): align local MCP and issuer origins for discovery (#6)
- ci: discover and release any number of HAOS apps (#5)
