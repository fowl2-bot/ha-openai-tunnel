# Systemd/cgroup feasibility in Supervisor-managed HAOS apps

**Status:** default HAOS app cgroup write failed. This is not yet proof that a securely delegated setup is impossible.

## Observed test (2026-11-11)

The disposable [systemd probe](../../systemd_probe/README.md), running on x86-64 HAOS 18.4 (kernel 6.18.58-haos), reported:

- `/sys/fs/cgroup` is cgroup v2 (`cgroup2fs`) but **read-only**, including `ro`, `nsdelegate`, `memory_recursiveprot` mount options.
- `/proc/self/cgroup` reported `0::/` (within the container cgroup namespace).
- Exposed controllers included `cpuset cpu io memory hugetlb pids rdma misc`.
- `CREATE_CGROUP=failed` when trying `mkdir /sys/fs/cgroup/haos-systemd-probe-1`: **Read-only file system**.
- The recorded excerpt reaches the point of exec'ing systemd as PID 1, but **does not establish** successful systemd unit execution.

The existing probe uses Debian, not NixOS. It isolates HAOS container restrictions before NixOS activation/module complexity. See [entrypoint](../../systemd_probe/start-probe.sh), [unit](../../systemd_probe/haos-systemd-probe.service) and [manifest](../../systemd_probe/config.yaml).

## Cgroup concepts to keep separate

1. **Cgroup namespace** limits the process's view; it does **not** give write permission.
2. **Cgroup delegation** allows management of a specifically bounded subtree/controllers.
3. A **writable cgroup mount** is required to create child cgroups, but not by itself proof of safe delegation.
4. **Capabilities/seccomp/AppArmor/mounts** determine what other systemd units can do.
5. Broad Docker `--privileged` is not inherently the only way to make cgroups writable; it is not an acceptable production workaround.

Home Assistant's app manifest does not currently expose a verified way to request scoped, writable cgroup delegation (based on prior review). Confirm current Supervisor Docker-create code/aiodocker/host Docker engine API rather than relying on generic Docker or systemd advice.

References: [systemd Container Interface](https://systemd.io/CONTAINER_INTERFACE/), [Supervisor app Docker code](https://github.com/home-assistant/supervisor/blob/main/supervisor/docker/app.py), [HAOS app spec](https://contributors.home-assistant.io/apps/reference/configuration/).

## Experiment ladder

| Stage | Test | Required evidence |
| --- | --- | --- |
| 0 | Capture *complete* post-systemd logs; installed Docker, runc, Supervisor and kernel versions | Reproducible baseline, no host changes |
| 1 | Reproduce default read-only failure in a **disposable** Docker/HAOS-equivalent environment | Same cgroup mount/error |
| 2 | Read Docker OCI and Supervisor implementation for any writable/delegated cgroup facility | Specific supported API, namespace and mount flags |
| 3 | Test narrow default-off delegation in **disposable** Supervisor setup | Child cgroups only in container-owned subtree |
| 4 | Execute a real systemd unit with start/stop/restart/shutdown | Unit success markers and cleanup |
| 5 | Security negative tests | Cannot change host/sibling cgroups, bypass resource limits, or gain Docker socket/host privileges |
| 6 | Boot a NixOS-derived image with one actual service | Unit + activation + identities + persistent state work |
| 7 | Consider an upstream Supervisor patch | Maintainer precedent/issues, opt-in security review and fallback |

**Do not** alter the user's production HAOS Docker daemon/host cgroup mounts or grant all privileges to force this test to pass. If secure delegation isn't achievable, use Nix-built OCI images with s6. Portable services become interesting only if needed for reuse without systemd.

Success on **Debian systemd alone** is not success on **NixOS modules**.

## Open questions

- Which current Docker API/OCI options control read-only cgroup mounting and delegation? Are they reachable through Supervisor's container-create path?
- Does HAOS require host-side systemd/OS Agent cooperation for actual delegation?
- Which NixOS units require unavailable capabilities or an activation stage, after writable cgroups are addressed?
- Does an upstream feature already exist, or has a similar proposal been rejected? Check issues before submitting.
- Can Supervisor retain control of cleanup/resource limits on stop/restart and reboot?
