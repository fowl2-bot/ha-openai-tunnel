# Bonfire 2.1.1 / Jellyfin 12.4 actual native loader evidence

2026-11-25, ISSUE-171. Native plugin startup verified in
a disposable zero-egress container; no live HAOS or account access.

## Exact inputs and isolation

- Jellyfin OCI digest:
  docker.io/jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771
- Bonfire public git v2.1.1 commit:
  ad536d51295c5f5c970dbfd0c24ee82fb87572c0
- Official Bonfire release archive: 2,745,978 bytes, SHA256
  77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be,
  matches GitHub release API. Exactly one DLL (5,297,152 bytes),
  archive CRC valid.
- Rootless devLaptop Podman, --network none, zero published ports,
  no shared production volumes, no host credentials, no Jellyfin
  user bootstrap. Copied DLL into disposable container at
  /config/plugins/Bonfire_2.1.1.0/Jellyfin.Profiles.dll and restarted
  that container only.

## Actual plugin/runtime findings

1. Actual Jellyfin logs on restart:
   "Loaded plugin: Bonfire 2.1.1.0"
   and "Bonfire 2.1.1 on Jellyfin 12.4.0.0, .NET 10.0.14.
   0 households, 0 profiles".
   Bonfire sign-in session listener also started.
   No Bonfire-specific startup exceptions found.
2. Jellyfin's generated plugin metadata says Active,
   targetAbi 12.4.0.0 and version 2.1.1.0.
   Jellyfin startup wizard was not completed.
3. Actual HTTP inside the zero-network pod:
   - GET /System/Info/Public — 200, Jellyfin12.4.0.
   - GET /plugins/profiles/profiles.js — 200, 1,010,345 bytes.
   - GET /plugins/profiles/info — 200: Bonfire version2.1.1,
     ApiVersion2, ClientPinLogin and ClientProfileList true,
     RequireMainPin true, Disabled true.
   - GET /plugins/profiles/startup — 401.
   - GET /plugins/profiles/list — 401.
   - GET /plugins/profiles/accounts/links — 401.
   - GET /plugins/profiles/bonfire/status — 401.
4. Disabled=true is expected for a fresh Bonfire install:
   exact tag source Configuration/Plugin.cs explicitly sets
   BonfireOn=false until administrator opt-in, and sets
   RequireMainPin=true. This is not evidence of a load failure.

Thus this **proves baseline plugin loading compatibility** and
basic anonymous authorization boundaries. It does NOT establish
enabled-mode, linked-account, playback or switcher acceptance.

## Reproducible runner and current limit

New TEST-ONLY source-controlled
media_stack/sso/experience/native-bonfire-211-load-smoke.sh
accepts the original official release ZIP. It checks SHA256,
DLL size/CRC and pinned cached OCI image before installing the
DLL in its own disposable rootless --network none Podman pod,
then checks plugin load logs, metadata and seven HTTP statuses.
The EXIT trap is intended to remove the pod and temp data;
no real credentials are used.

The script passed bash syntax checking and the steps above were
executed individually with the documented results. Two attempts
to execute the entire wrapper through the devLaptop remote
job runner returned job_status=lost, without a completion record
or full captured output. Do not claim the end-to-end wrapper
passed until rerun on a stable terminal and cleanup is verified.
This is a harness execution limitation, not a Bonfire loader error.

## Remaining STOP-SHIP gates

- Bonfire remains off by default; no real or synthetic users
  have been enrolled via first-run.
- Linked Accounts consent/PIN, stable Jellyfin IDs/history,
  actual client UI and logout/revocation remain untested.
- Bonfire client switch returns a real native bearer, which
  must not escape the HA browser's server-only bearer broker.
- Real authenticated Jellyfin HLS and WebSocket101 lifecycle,
  generation switch in-flight cutoff, and Seerr two-user
  role/CSRF/logout remain untested; /seerr/* remains HTTP503.
