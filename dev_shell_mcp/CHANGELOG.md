# Changelog

## 0.1.9 - 2026-11-30

- Expose local HA app sources to Dev Shell for ordinary Git mirror publication. Keep Supervisor API access disabled.
- Update pinned GitHub CLI from 2.104.0 to official 2.106.0 (release 2026-11-25), with independently verified SHA-256 checksums for amd64 and arm64.

## 0.1.8 - 2026-11-30

- Optional supervised Orch v3 web dashboard with HA Ingress mount support.
- Preserve T3 and relay-shell startup; no backup layout migration.

## 0.1.7 - 2026-11-30

- Fix non-login relay-shell PATH so user-installed tools such as Orch are discoverable.
- Preserve the deployed 0.1.5 T3 supervision and authenticated network options.
- Avoid duplicating the local bin entry in the T3 environment.
- Selective backup and native Orch Web changes remain separate, pending migration and acceptance.

## 0.1.5 - 2026-11-26

- feat(dev-shell): optional T3 auto startup and crash recovery
- feat(dev-shell): authenticated LAN on 3773
- chore(dev-shell): HAOS boot auto
- feat(dev-shell): independent supervision
- chore(dev-shell): retain existing persistent data and T3 Connect settings

## 0.1.4 - 2026-11-17

- fix(dev-shell): warn next agent after interrupted HA operations (#31)

## 0.1.3 - 2026-11-17

- feat(dev-shell): add cooperative HA write lock and tmux (#30)

## 0.1.2 - 2026-11-16

- fix(wsl): normalize CRLF and update pinned GitHub CLI (#25)

## 0.1.1 - 2026-11-16

- feat: persistent MCP development shell for HAOS and WSL containers (#19)
