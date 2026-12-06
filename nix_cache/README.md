# Private Nix SSH cache (experimental)
Separate from SMB. Native legacy SSH store, no HTTP server, no host Nix,
no remote shell, no HA/Supervisor API. Uses a standard Supervisor media mapping; the app
requires its own enforcing AppArmor policy to confine access. The app is
manual boot and the host port is disabled by default. Keep it disabled
until a private tailnet-only route to port 2222 is verified (HAOS port
mapping alone is not a tailnet ACL). Do not enable public forwarding.

The pinned Debian base installs Nix/OpenSSH from Debian's package repositories.
The runtime is separate from the persistent cache at
/cache-media/dawnha_storage/@nix-cache (Nix logical store /nix/store).
HAOS owns /data; the app refuses to start or accept a new production SSH
session unless the dedicated HDD mount and subvolume are present and the
custom AppArmor profile is enforcing. Host key persists in /data.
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
nix-store --store 'local?root=/cache-media/dawnha_storage/@nix-cache' --gc --max-freed 10737418240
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
client configuration and hard quota remain open. Automated publication is
now verified below.

## Native build-driver acceptance (2026-12-05)

PRs #175 (persistent runner stores), #198 (signed SSH substitution and
publication), #201 (external mount guard) and #228 (private data directory
traversal) are independently approved and merged.

- Synthetic driver smoke: op-2626-stmd0f, exit 0, both signed output paths
  substituted from SSH into a fresh Nix store, matching output hashes.
- Full-size acceptance: op-2637-z6e2zn, exit 0, source commit
  6415cf33521157cfdf07243d8c4becf4768465c9. Both actual media image outputs
  (2,087,176,723 bytes combined) published in 66 seconds including warm
  build, and retrieved into a fresh store in 84 seconds including build
  evaluation and output copy. Both output SHA-256 values matched the
  historical cold build. The historical 484-second cold build was a
  separate run, not a controlled inter-host comparison.
- Both tests used a private Podman bridge on jLap, no host ports.
  Verified teardown despite a rootless network cleanup warning.
  Cross-machine throughput, production mount persistence and quota
  enforcement are not yet proven.

## DawnHA deployment candidate (not deployed)

DawnHA's HDD is mounted at /media/dawnha_storage (Btrfs /dev/sdb1,
about 1.8 TiB available on 2026-12-04). Its HAOS /data disk is
/dev/sda8. Keep the large cache off the SSD regardless of available space,
and do not grant the app the entire media/share tree.

Read-only live preflight on 2026-12-06 confirmed the following:

- /media/dawnha_storage has a Btrfs top-level mount on /dev/sdb1
  (subvolid=5); the sysfs filesystem device matches sdb1.
- /sys/fs/btrfs/af345254-f6e1-42cf-9e3f-6f94ac2b4a0a/qgroups:
  enabled=1, mode=squota, inconsistent=0; filesystem quota_override=0.
- Existing level-0 quota groups include 0/5, 0/256, 0/257 and 0/258;
  0/256 already has a referenced-byte limit. @nix-cache is absent.
- No filesystem-wide quota enable, conversion or rescan is needed.
  Do not modify the existing subvolumes or their limits.
- Dev Shell is unprivileged and lacks btrfs/host management tools.
  A separately authorized host shell is required for provisioning.

Simple quotas charge allocation to the creating subvolume. For this
disposable cache, avoid snapshots/reflinks to other subvolumes; do not
mistake a simple-quota allocation cap for total device usage. See
https://btrfs.readthedocs.io/en/latest/Qgroups.html and
https://btrfs.readthedocs.io/en/latest/btrfs-qgroup.html.

Supervisor supports mapping media at a custom destination; its Docker
implementation uses recursive slave propagation (rslave). The supported
app configuration maps media at /cache-media, without custom host bind
mounts or custom systemd units. This does expose the whole media tree to
the container namespace. The mandatory app-specific AppArmor allowlist
permits media directory metadata at the two ancestors and file access
only inside @nix-cache. No host networking, Docker socket, new privileged
capabilities or Supervisor API grants. Parent directories must be real,
root-owned and not writable by group or others. The existing storage
guard is checked at startup and on each new external SSH session.

References:
https://contributors.home-assistant.io/apps/reference/configuration/
https://contributors.home-assistant.io/apps/guides/security/
https://github.com/home-assistant/supervisor/blob/main/supervisor/docker/app.py

The AppArmor profile is a candidate, not yet validated in enforcing mode
with a real mapped media tree. The profile name check alone does not prove
that the loaded policy matches this file. Do not deploy on production media
until the enforced positive/negative tests below pass. Do not use complain
mode on real media or disable AppArmor to work around a denial.

Provisioning checklist (operator approval and production reservation
required; these steps have NOT been executed):

1. Verify the real HDD mount and existing Btrfs quota configuration.
   Create a new dedicated @nix-cache subvolume on that filesystem;
   do not reuse, delete or alter @archive, @library or @backups.
   Apply a reviewed per-subvolume hard quota (proposed initial
   100 GiB) and verify actual enforcement with a small disposable
   fixture. Keep the already-enabled simple-quota mode unchanged.

   Once production authorization and a host shell are available, recheck
   device, top-level mount, quota mode, consistency and override before
   running the following one-time commands as root. The 100 GiB cap is a
   proposed initial allocation, not an operator-selected size.

   ```sh
   root=/media/dawnha_storage
   cache="$root/@nix-cache"
   # Confirm source /dev/sdb1, filesystem btrfs, top-level root, rw.
   findmnt -T "$root" -o TARGET,SOURCE,FSTYPE,OPTIONS
   btrfs quota status "$root"
   # Stop if the path already exists; inspect rather than reuse it.
   test ! -e "$cache" && test ! -L "$cache" || exit 1
   btrfs subvolume create "$cache" || exit 1
   btrfs qgroup limit 100G "$cache" || exit 1
   btrfs subvolume show "$cache"
   btrfs qgroup show --raw -r "$root"
   ```

   Confirm the new subvolume's own level-0 qgroup has a 107374182400-byte
   referenced limit. Do not proceed with a failed or ambiguous limit.
   Use a separate small disposable subvolume for a quota-exceeded test
   before relying on it; do not fill the production cache to test its cap.
   No snapshots or cross-subvolume reflinks of the cache.
2. The root-owned HDD and media directories must have no group/other
   write permission. Set only the newly created cache subvolume's
   ownership to numeric 10001:10001 and mode 0700. Confirm its inode is
   256 (Btrfs subvolume root), and that no nested mount or symlink
   redirects it. Do not change permissions of unrelated media paths.

   ```sh
   chown 10001:10001 "$cache"
   chmod 0700 "$cache"
   stat -c 'inode=%i owner=%u:%g mode=%a' "$cache"
   ```

3. First validate in a disposable container/VM with a synthetic Btrfs
   top-level mount, a sibling subvolume, and a distinct private /data.
   Compile and load the exact custom policy under its own name using an
   authorized test host; do not weaken existing host policy. Verify that:
   - enforcing profile is actually active (not docker-default, unconfined
     or complain); container startup refuses these other labels;
   - root and UID 10001 cannot read, create, modify, rename or unlink files
     in the synthetic sibling; root can access the intended subvolume;
   - symlinks and hardlinks cannot redirect writes or reads outside it;
   - normal SSH key verification, signing/publication, substitution and
     restart persistence work with the profile enforced;
   - absent, wrong, read-only, redirected or removed HDD fails closed;
     no new cache is created on the SSD; check per-session refusal as
     well as startup. Do not detach a mounted HDD during a real upload;
   - quota exhaustion is isolated and does not affect other apps.

   Then stage/install with manual boot, port mapping disabled and public
   SSH keys only. Supervisor handles the normal media mount. Verify
   /cache-media/dawnha_storage is a distinct writable Btrfs top-level
   mount; confirm the actual source device and quota on the host.
   Test the supported app restart and eventual host reboot. Do not
   disable the profile or storage checks if HAOS disagrees.

4. Keep host key/options in the app's small SSD private data directory.
   The legacy /data/cache backup exclusion remains as a safeguard.
   Reproducible store content is now outside the app backup, in media.
   Check the household media backup selection before enabling the cache;
   never restore cache data onto the SSD. No custom host bind mount
   cleanup is needed on app uninstall.

5. Wait for #604 (private HAOS Tailscale service gateway) native
   acceptance before configuring any cache route. The gateway PR #204
   has merged but live routing remains unverified. Candidate only:
   use the existing Tailscale app's TCP Services configuration.
   Installed 0.30.7 exposes the services option and already uses
   svc:t3-dawnha. Add a separate svc:nix-cache-dawnha TCP service
   on port 2222, targeting the private Nix app container listener
   via reachable internal address; no published host port, no
   Funnel. Verify the exact installed app/service target support
   and connectivity first (Docker DNS may not be available in the
   Tailscale host network namespace). Restrict service grants to
   the intended build identities; do not broaden existing grants.
   Confirm authorized tailnet TCP/SSH works, unauthorized tailnet
   identities and LAN/public direct connections fail, and existing
   services are unchanged. Use the pinned host key and distinct
   SSH reader/publisher credentials as described above.
6. Synthetic signature/trust, read-key write rejection, isolated
   publication and store persistence have been validated on jLap;
   full-size publication and fresh-store SSH substitution also passed.
   Repeat with actual builder identities after private routing and
   storage are validated. Measure cross-machine reuse and confirm
   that quota exhaustion fails safely without affecting other apps.

The mount guard does not prove the physical disk identity or the quota:
the operator must validate both. Per-session checks narrow the window for
mount-loss failures; they are not an atomic guarantee during an existing
RPC. Do not unmount the disk while the service is running.
For disposable local container tests only, set
require_external_store=false in the fixture options JSON and bind a
private fixture /data. This option is absent from the Supervisor schema;
the fallback is refused if the media mapping exists. The production
AppArmor policy also denies legacy /data/cache access.

2026-12-06 regression evidence: 15 host unit tests and shell syntax
passed. The final profile compiled on jLap with apparmor_parser
-Q -T -K (without loading it). Rebuilt app image f6b46f9895429aa3dd3596f46e3f7650b2fc0dbe3106c6bf0c74e2a5b456c7bf
passed private-store signed publication and fresh SSH substitution
(op-3195-8pgsrt, exit 0, log SHA256
0b8251c7e4814f6dbfe0f0444361402dcca9d46197db23e1824905b26b7dc1d9).
The disposable network and container were confirmed absent after teardown.
A separate native --check-store probe refused the noncustom profile.
This is not evidence that the custom enforcing profile permits the
real external store or denies sibling access; the enforced fixture
tests remain mandatory before deployment.
