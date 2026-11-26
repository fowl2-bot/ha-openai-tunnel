# ISSUE-13 — isolated native operator UI acceptance (not a deployment approval)

Status 2026-11-26: operator explicitly approved an ephemeral, rootless devLaptop WSL Podman test fixture with only high unused `127.0.0.1` host ports. No other host, LAN, Tailscale, HAOS, or public exposure is authorized. At last preflight, Laptop WSL MCP returned `Session terminated` **before any command was run**; this checklist is not evidence of a working runtime.

## Ownership / prerequisites

- Release worker `media-stack-3.0-release` (ChatGPT `6b021bf2-2560-83ec-ad79-6adf651f0329`) holds sole reviewed Orch role grant and must claim/guard `ISSUE-13` before provisioning or cleaning up the fixture. Orch runner resource is `laptop-runner:disposable-rootless-pod`, not an OS process or blanket privilege.
- `media-stack-3.1-identity` owns the 3.1 source-matched native Seerr acceptance via `media_stack/sso/experience/real_seerr.py`, after real operator-provisioned fixtures exist. It must not alter the release runner without coordination.
- Confirm WSL logical session health, no other active heavy build/pod or conflicting service, available memory/CPU/storage, rootless Podman/crun, exact cached image IDs/digests for Jellyfin 12.4 and Seerr 3.5.2 **without pulls**. Read-only previous cache IDs `995797bf8759`/`7d1119e0cbe4` are hints, **not verified pinnable image digests**.
- Prefer the existing scripts and signed-off test fixtures where appropriate; retired 3.0 `docker-jellyfin.sh` explicitly stops itself and is **not a supported launcher**. No GH/GHCR.

## Before an operator uses any UI

1. Select two currently unused high host ports, one for the Jellyfin in-pod port 8096 and one for Seerr in-pod port 5055. These are dynamically selected **test host ports**, never use host 8096/5055 unless independently approved.
2. Use one fresh, named disposable rootless Podman pod for the two pinned images and isolated writable container layers. Limit each container memory, CPU and PIDs. Disable restart policies. No `--privileged`, host PID/IPC/network, Tailscale, host/shared mounts, production tokens, or real household data. Never reuse an existing stopped pod or image tag without digest verification.
3. The explicit localhost exception replaces `--network none` only for this controlled pod. Publish exclusively `127.0.0.1:<temporary-high-port>:8096/tcp` and `127.0.0.1:<temporary-high-port>:5055/tcp`. A network-none pod with published host ports is **not** an acceptable plan. Verify whether the chosen rootless network driver permits *only* those binds and that external egress is restricted or otherwise understood; do not claim outbound isolation without proof.
4. Immediately inspect Podman pod/container configuration and actual `ss -ltn` listeners, including any IPv6 listener. Abort and remove only the newly created pod if any port binds `0.0.0.0`, `::`, LAN/Tailscale IP, if mounts or capabilities exceed scope, or if expected process resource limits are absent. Verify Windows browser reachability via `http://localhost:<verified-port>` without configuring LAN forwarding. Stop if localhost forwarding is unavailable; never loosen binding automatically.
5. Report **only** exact safe localhost URLs and redacted pod health. Do not output environment secrets, native session cookies, API keys or request bodies to chat/Orch/logs.

## Manual synthetic bootstrap (trusted operator, never automation that retries the denied password operation)

- Through the supported Jellyfin first-run UI, create a disposable synthetic administrator then independent Alice/Bob **nonadmin** Jellyfin identities. Check the pinned 12.4 initial `root` user behavior before assuming usernames or user IDs.
- Through native Seerr setup, connect to the isolated in-pod Jellyfin. Disable unknown-user auto import; enrol *existing* native Alice/Bob with exact household permissions 176, not 32 and not administrator, and demonstrate two distinct native Jellyfin IDs. Do not share passwords or cookies via chat, files committed to Git, or Orch mail.
- Set `network.csrfProtection=true` using supported native admin settings, **restart Seerr** within the disposable pod, then independently log into three browsers/sessions: Alice1, Alice2 and Bob. Confirm three different `connect.sid` and native CSRF cookie/header pairs; store fixture values only in local restricted `0600` files, protected by `0700` temporary fixture directory, never in shell trace/output. Note any Seerr cookie Secure/HTTPS problem before asserting success.
- Only once those identities and native sessions are real should the 3.1 owner run the existing disposable `real_seerr.py` with its required private fixture files, exact native 3.5.2 roles, CSRF, pending request status, logout of Alice2, and proof that Alice1/Bob remain authorized. Native Jellyfin device/token and playback/session revocation are separately required; the Seerr postlogout 403 alone cannot prove them.

## Stop and cleanup / release gates

- Teardown uses the exact newly created disposable Podman pod ID recorded in the private operator session. Verify all child containers gone, all temporary localhost listeners gone and no leftover test secrets/storage; never remove any other pre-existing pods, containers, images or volumes. Log only non-secret SHA/digest, port exposure and exit/cleanup evidence to Orch.
- On connector disconnect after pod creation, **do not claim cleanup occurred**. Record the resource IDs securely and arrange a bounded operator recovery/cleanup. Do not create a duplicate runner.
- Actual native HLS and WebSocket access/revocation, isolated six-service image build, HA ingress/browser/iOS/TV, and full HAOS backup remain independent gates. `/seerr/*` remains HTTP 503 and release STOP-SHIP; no HAOS install or production service change is authorized by this localhost test approval.
