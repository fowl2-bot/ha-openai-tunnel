# Private Nix SSH cache (experimental)
Separate from SMB. Native legacy SSH store, no HTTP server, no host Nix,
no remote shell, no HA/Supervisor API or shared media mounts. The app is
manual boot and the host port is disabled by default. Keep it disabled
until a private tailnet-only route to port 2222 is verified (HAOS port
mapping alone is not a tailnet ACL). Do not enable public forwarding.

The pinned Debian base installs Nix/OpenSSH from Debian's package repositories.
The runtime is separate from the persistent cache at /data/cache (Nix
logical store /nix/store). HAOS owns /data; verify actual disk placement and
capacity, especially before moving to an HDD. Host key persists in /data.
Use a dedicated Ed25519 key for each read and publisher identity; only raw
public keys go in app options. Verify the host fingerprint locally before
pinning the public host key in clients' known_hosts. Do not disable strict
host-key verification. Publisher keys are highly trusted: legacy
nix-store --serve --write permits imports and build RPCs, not merely file
upload. max-jobs=0, no builders/substituters and the separate non-root store
account limit ordinary build activity, but this is not a multi-tenant
security boundary. Do not grant publisher keys to untrusted devices.
No private Nix signing key is stored on the server. Sign on the trusted
builders and keep the public Nix keys in each consumer's
extra-trusted-public-keys, preserving the upstream public key. Never use
trusted=true or --no-check-sigs on consumers. Legacy import RPCs may skip
signature checks on the server, so clients must verify signatures.
Use SSH config aliases with Port 2222, User nixcache, IdentityFile,
IdentitiesOnly yes, BatchMode yes, StrictHostKeyChecking yes and verified
UserKnownHostsFile. Example native commands (Nix 2.28):
```
nix store sign --key-file /private/builder-signing-key --recursive /nix/store/OUTPUT
nix copy --to ssh://nix-cache-publish /nix/store/OUTPUT
nix copy --from ssh://nix-cache-read /nix/store/OUTPUT
nix build --option extra-substituters 'ssh://nix-cache-read?priority=10' ...
```
The read-only key uses --serve without --write; the publisher uses --write.
Test actual signature verification and SSH protocol interoperability before
deployment. Retention: reject new publisher sessions below min_free_gib
(default 15 GiB), no automatic deletion. During a maintenance window with
no connected clients, run as nixcache:
```
nix-store --store 'local?root=/data/cache' --gc --max-freed 10737418240
```
All cache objects are disposable. The free-space guard is not a hard
quota, and concurrent/large uploads can exceed it. An explicit storage
quota or dedicated filesystem is required for a hard cap. No cache
service has been installed or exposed yet.

## Native prototype evidence (2026-12-03)

On reserved jLap, Debian-based cache image built and ran on an isolated
internal Podman network, without publishing any host port. Nix 2.28.5
client generated a synthetic non-content-addressed derivation, signed it,
and uploaded over native ssh:// with the publisher key. Read-only query
succeeded. The cache container was removed/recreated with the same
/data: pinned host key and signed path survived. Fresh client rejected
the path before trusting the synthetic builder signing key and accepted
it after trust was configured. Unauthorized SSH key, read-key upload and
arbitrary shell command all rejected. Named /nix volume retained the
probe across client replacement. The first sshd launch exposed an
absolute argv[0] requirement (fixed); rootless podman restart hit
network namespace cleanup permission error, so replacement was used.
This is an isolated synthetic test, not live HAOS or cross-machine
acceptance. Actual tailnet routing, app installation, storage placement,
client configuration, hard quota and automated publication remain open.
