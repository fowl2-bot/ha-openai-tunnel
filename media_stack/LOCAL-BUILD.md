# Local media images (pre-release)

Build both flake targets locally from a Git snapshot. No HAOS host,
private registry, GitHub account, credentials, privileged container or
host networking is required. Public upstream dependencies and the Nix
binary cache must be reachable. Use a reserved AMD64 Linux build host
(jLap preferred) and rootless Podman; Python 3.12+ is required. This is a
build procedure, not evidence of a successful native image build.

## Build

From the committed checkout on DawnHA:

    commit=$(git rev-parse HEAD)
    git archive --format=tar.gz -o /path/to/media-source.tar.gz "$commit" media_stack
    sha256sum /path/to/media-source.tar.gz

Transfer that archive and this exact revision's build_local_images.py
to the reserved runner over the existing authenticated SSH transport.
Confirm the checksum against DawnHA's result. The archive is trusted
source from our own canonical repository, not an arbitrary upload.

The official public Nix 2.28.5 Linux/AMD64 manifest digest below was
verified against the Docker Hub registry on 2026-12-03. The build driver
requires a digest rather than a floating tag.

    python3 build_local_images.py \
      --archive media-source.tar.gz \
      --commit EXACT_GIT_COMMIT \
      --archive-sha256 EXACT_ARCHIVE_SHA256 \
      --runner docker.io/nixos/nix@sha256:005629f814b9c13543fc3a66c7b3d81704757e15e5088491a02f7afcbd4df9b5 \
      --output /existing/parent/new-build

The command extracts only the media tree into a temporary directory,
mounts it read-only, builds both targets using the unchanged lock file,
and creates the destination only after both images exist. Nix's internal
sandbox is required (no fallback to unsandboxed builds) inside the
rootless container; the runner must support nested Linux namespaces.
The strict minimal sandbox derivation passed on jLap only after adding
container-scoped SYS_ADMIN (within the rootless user namespace) and
unmasking /proc for nested PID/mount/UTS namespace setup. These relax
the outer container's default restrictions; only trusted source is
supported. No privileged container, host-root capability, host networking,
host configuration change, or sandbox fallback is used.
The initial minimal test allowed fallback and was insufficient; the
full strict retry op-2139-75ynz9 failed the namespace check before these
two settings were added.
The initial unsandboxed full build failed the /homeless-shelter purity
check after dependency resolution (Orch op-2135-v7batz).
The container is disposable but its Nix store persists in a named
Podman volume keyed by the full pinned runner digest. Reserve the runner
before use; use --no-cache for an independent cold build. First-time
downloads can be large. Inspect volume usage with podman system df -v;
never prune shared volumes blindly. The separate nix_cache app provides
optional shared SSH store access (see its README). The output contains two archives, Nix version and BUILD-MANIFEST.json
with the Git commit, source/lock/runner pins and image digests. It does
not import images or modify any existing container tags.

## Acceptance and staging

Inspect the manifest and verify both image SHA256s. Import into a reserved
isolated engine only after checking that the fixed tags
haos-media-stack:ci and haos-media-stack:sso-ci will not overwrite images
used by another job. Existing media_stack/smoke-test.sh and
media_stack/sso/smoke-test.sh use Docker CLI and synthetic directories.
They accept an opt-in local rootless Podman engine, with fixture ownership
and cleanup inside the Podman user namespace. Native compatibility
still requires validation on the reserved runner. From the repository root
(after importing and inspecting the local image tags):

    MEDIA_STACK_CONTAINER_ENGINE=podman IMAGE_TAG=localhost/haos-media-stack:ci bash media_stack/smoke-test.sh
    MEDIA_STACK_CONTAINER_ENGINE=podman MEDIA_STACK_TEST_WITH_ADMIN_PASSWORD=true IMAGE_TAG=localhost/haos-media-stack:ci bash media_stack/smoke-test.sh
    MEDIA_STACK_CONTAINER_ENGINE=podman RUN_BROWSER_SSO=false IMAGE_TAG=localhost/haos-media-stack:sso-ci bash media_stack/sso/smoke-test.sh

The opt-in rejects rootful/remote Podman and WebKit mode; Docker-based
WebKit acceptance remains separate. Run only one suite at a time on a
reserved runner with unused loopback test ports and network subnet.
Do not bind real media or publish any non-loopback ports.

Use scripts/prepare_local_apps.py on the exact committed checkout to stage
local app manifests with disabled host ports, manual boot and explicit
local image tags. Staging is not image import, installation, or release
acceptance. The full six-service build/smoke issue #563 and native
acceptance #13/#14 remain separate from deployment. The Seerr fail-closed
route must remain disabled until its native household security gate passes.
