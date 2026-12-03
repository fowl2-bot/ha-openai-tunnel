# 3.0 — Release & Integration handoff

Branch work/media-3.0-release; isolated worktree
/data/workspace/haos-media-3.0-release. New active coordinator,
merging old 2.0 coordinator, 2.3 subtitles/intro/metadata, 2.6
plugin runtime/release. Owns all final release gates in
RELEASE-GATES.md and review/merges of 3.1's tested updates.
Read predecessor FINAL-HANDOFF-2026-11-21.md files after posted.

FIRST PRIORITY: TheIntroDB startup policy race. The pinned 1.3.1.0
plugin can load with SelectedLibraryIds empty and EnableOnDemandFetch
true BEFORE post-start onboarding config. Current pre-boot
--validate-options checks scope names but DOES NOT seal config.
Prevent unscoped scan/fetch before Jellyfin loads the plugin;
demonstrate safe initial boot and errors/restart. A no-op or
delayed config after plugin initialization is not sufficient.

Next: test temporary admin token POST /Sessions/Logout with real
Jellyfin 12.4 on success/failure/429; retain safe --validate-options.
Enable Reco+ only after genuine source-attested DLL load, no browser
JS, two-user native recommendations, Seerr rights, startup and
restart. Source audit passing is necessary but insufficient.
Hardened JE 12.16 patch SHA256:
35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309
Hardened JE ZIP SHA256:
08575302182128f95944897d9bd83ca087ea0cc4e606e37870f974ccba8ad660
Reco+ candidate-only ZIP SHA256:
484b915057f2fd54252ade911ed8f329a92e20321223a79c172053670da0e7eb
The latter remains outside selectable plugin manifest until accepted.

Recreate **exact HEAD** Nix/Docker full six-service SSO preview and
genuine Jellyfin/Seerr/WebKit tests; include script-route denial,
JE server-side public-config JSON, per-user permissions, plugin
rollback, full image upgrade/backups and no accidental raw port.
Run scoped OpenSubtitles provider downloads, TheIntroDB actual
intro segments, metadata, and user-visible skip functionality.
3.1 owns identity/experience implementations; 3.2 owns physical
TV/iOS client acceptance. Do not mark feature complete if those
acceptance gates still fail.

Starting code:
media_stack/flake.nix
media_stack/plugins/manifest.json
media_stack/plugins/release_audit.py
media_stack/experiments/subtitles/onboarding.py
media_stack/experiments/subtitles/docker-smoke.sh
media_stack/sso/smoke-test.sh
media_stack/sso/experience/
media_stack/plugins/candidates/
media_stack/sso/web-sso-docker-smoke.sh
media_stack/sso/profiles-docker-smoke.sh

Last coordinator local tests:
bash media_stack/local-ci.sh (251 Python tests total).
bash media_stack/local-plugin-ci.sh.
python3 media_stack/plugins/release_audit.py.
All passed for then-current HEAD. This is NOT current
Nix/Jellyfin/WebKit/TV/iOS acceptance. DawnHA Dev Shell has no
Docker/Nix; the existing WSL laptop tunnel and local Git-over-SSH
dawnha-transfer are candidates for a disposable runner. First
measure WSL capability, no blind privileged host changes.

Safety:
Preview/stable both use persistent /media/media-stack and must never
run together. No production media mounted for disposable testing.
No auto-updating source-pinned plugins, browser-injected JS, implicit
Seerr permissions or native 8096/public exposure. No live HAOS,
devices, main, release, or origin changes without explicit approval.
Do not merge 3.1 untested work or modify 3.1 worktree.
