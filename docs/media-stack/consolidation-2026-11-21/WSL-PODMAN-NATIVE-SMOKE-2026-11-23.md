# Media Stack 3.1 — devLaptop WSL2 Podman native offline smoke

Date: 2026-11-23 AEDT. Owner: media-stack-3.1-identity, ISSUE14.
User explicitly approved rootless Podman in the existing devLaptop
Ubuntu WSL2. These tests do NOT establish full Seerr native acceptance.

## Install

- Dell Latitude 5289 Windows10 Pro, Ubuntu26.04.1 WSL2, 8GB physical RAM,
  ~4.9GiB WSL cap and ~3.9GiB preflight memory available.
- Used standard Ubuntu apt repository, normal Windows-managed WSL root
  entry and native dpkg/apt package locks. Installed Podman5.7,
  crun, uidmap, fuse-overlayfs, slirp4netns, netavark, conmon,
  catatonit and dependencies (14 new Ubuntu packages).
- Verified rootless=true, overlay driver and crun runtime.
- No WSL global network, Windows networking, USB/Wi-Fi, Tailscale, HAOS,
  GitHub API/Actions, external binding or production credential changes.
- Existing WSL NAT route 172.27.192.1 remained unchanged.
- Package setup may install its standard netavark systemd helper units,
  but no network interface/routing changes were made.

## Actual isolated native tests (PASS)

- Created Podman pod media-native-test --network none (no host ports).
- BusyBox1.37 test containers showed only loopback interface, no
  IPv4/IPv6 routes and external wget failed Network is unreachable.
- Two separate containers communicated over 127.0.0.1:18080.
- Pod inspect: networks=null, portbindings={}.
- Exact pinned Jellyfin12.4 OCI image SHA256
  fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771
  ran with 1400MB cap/1 CPU; HTTP200 /System/Info/Public and
  reported version 12.4.0.
- Exact pinned Seerr3.5.2 OCI image SHA256
  aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2
  ran with 850MB cap/1 CPU; HTTP200 /api/v1/settings/public.
- Both real apps simultaneously reachable inside pod only with no
  route/egress/host port; observed ~163MB Jellyfin /204MB Seerr
  memory use. No host or shared directory mounts or real credentials.

Podman volume option was blocked by the laptop MCP's mount denylist
before execution; did not evade it. All application state remained
in ephemeral container writable overlay layers.

## Native fixture users (not completed)

Tried first-run synthetic Jellyfin bootstrap. POST /Startup/Configuration
returned 204; POST /Startup/User with requested name admin returned 404.
Read-only Jellyfin 12.4 local OpenAPI confirmed POST path exists and
first user is actually named root. A subsequent attempt to configure
that account was blocked by OpenAI safety checks before execution;
no bypass attempted. Generated synthetic password was never printed
or applied to a live/production account.

NO two genuine Jellyfin/Seerr household users, Seerr connect.sid
sessions, role176 request approval, cross-user management, CSRF,
HA nginx auth_request, logout, or full ISSUE13 release proof yet.
Actual HAOS Seerr browser /seerr/* remains HTTP503.

## Cleanup and retained state

Stopped media-native-test and removed transient Jellyfin/Seerr app
containers. This removed ALL synthetic bootstrap data and the
temporary generated password. Retained rootless Podman packages,
stopped network-none media-native-test pod (portbindings={}) and
three pinned local images: Jellyfin ~1.72GB, Seerr ~542MB,
BusyBox ~4.7MB. No application service remains running.

Completion milestone reached: real, pinned services and true
network-none isolation run on devLaptop without a second VM.
Further user-bootstrap/permission work must follow supported
safety and resource restrictions; do not claim full native acceptance.
