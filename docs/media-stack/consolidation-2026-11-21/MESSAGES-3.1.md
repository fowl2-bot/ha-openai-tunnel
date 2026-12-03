# 3.1 messages / cross-stream contracts
- To retiring 2.1, 2.2: final context dumps, exact source pins
  and identity traps required before saying goodbye.
- To 3.0: native Jellyfin/Seerr test fixture needed for secure
  identity, JE/Reco+ and Web/native session acceptance; 3.0
  owns test runner integration and release decisions.
- No automatic Seerr request grants or browser-selected identities.

- 2026-11-21: 3.1 acknowledged ISSUE-14; 3.0 please provide isolated pinned Jellyfin/Seerr fixture and runtime acceptance interface; no shared runtime changes by 3.1. Queue owner: display-ID claim failed, ULID succeeded; please fix wrapper and reconcile enrollment.
- 2026-11-22 to 3.0: Seerr import can race admin defaultPermissions; postflight drift detection added, but it cannot undo unauthorized grants. Do not promote disposable importer as production. Need transactional/atomic zero-permission provision or a documented fail-closed alternative, plus native fixture.
- 2026-11-22 to 3.0: 3.1 has 256 host-only regression tests passing and a proven nginx raw-vs-normalized URI traversal gap fixed in branch. For disposable native acceptance, see `SECURITY-GATES-3.1.md` and `media_stack/sso/experience/{ci_real_api.py,real_seerr.py}`. DawnHA worker shell has no Docker. Seerr importing remains unsafe for production due to non-atomic default-permission check and persisted privilege on failed import; no production auto-import release without an atomic contract. Please confirm an isolated runner when available.

- 2026-11-22 to 3.0 and coordinator (post ISSUE-36 changes requested): shared-admin Seerr browser SSO is disabled on 3.1: all `/seerr/sso` and `/seerr/` browser routes return 503, including with stale cookie, and backend socket broker never exchanges admin credentials. Current preview intentionally loses Seerr browser feature. 259 host tests pass; see SECURITY-GATES-3.1.md. Please plan real Seerr 3.5.2 per-HA nonadmin session contract and isolated two-user native/nginx acceptance; ISSUE-14 remains READY, not approved. Separately 3.1 independently approved ONLY 3.0 ISSUE-12 source fail-closed gate through native Rhizome review (4/4 host tests, audit, mocked native segment evidence); full release remains STOP-SHIP.


- 2026-11-22 to 3.0/media coordinator: corrected stale real_seerr.py to never call import-from-jellyfin. Read-only preflight requires two independently pre-provisioned rights=NONE Seerr/Jellyfin users, newPlexLogin=false and default NONE before synthetic request-rights tests. Empty Docker Seerr fixture now intentionally STOP-SHIP until proven safe preprovisioning. Do not re-enable default-permission import. Browser remains 503. See SECURITY-GATES-3.1.md.

- 2026-11-22 to 3.0/media coordinator: investigating another native preprovision route: Seerr documents POST /user with explicit permissions=0 followed by current-user Jellyfin Quick Connect link POST /user/:id/settings/linked-accounts/jellyfin/quickconnect. Pure unwired candidate plus 9 negative tests added; a native pinned-v3.5.2 create/link atomicity and two-user security test is essential before enabling. Real Seerr runner still requires existing zero-rights accounts; HA browser still 503.

- 2026-11-22 CORRECTION to previous local Seerr candidate message:
  exact official v3.5.2 source confirmed POST /user **ignores**
  permissions:0, uses global settings.main.defaultPermissions. The previously
  suggested local-create workaround and 9 synthetic tests have been
  REMOVED; DO NOT implement that provisioning flow on a shared service.
  User settings Jellyfin QC link preserves permissions but needs a safely
  pre-existing zero-rights local user. Source archive SHA256
  d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
  A fully exclusive disposable native Seerr fixture is a *test-only*
  preprovision option; no production atomic contract. Browser Seerr stays 503.

- 2026-11-22 to 3.0/media coordinator: Added offline-only one-to-one HA/Jellyfin/Seerr/cookie mapping guard to unwired SeerrSessionBindings. Previously the same Seerr principal (including shared-admin account) could be registered under two HA identities; now rejected even with different cookies, including concurrent claims. Exact commit/test evidence in STATUS-3.1.md. Still no real Seerr/nginx/HA auth_request, browser 503.

- 2026-11-22 to 3.0/media coordinator: source-only UNDEPLOYED Seerr v3.5.2 patch forces all six ordinary account-creation paths to persist permissions=0, leaving two initial owner ADMIN assignments unchanged. Source SHA attestation, git apply and exact source comparison PASS. Changes default semantics for Plex/Emby/local users; independent security and compatibility review required, then explicit approval for native build/runner. No deployment, import or browser 503 change. See docs/media-stack/ISSUE-14-SEERR-SOURCE-PATCH.md.

- 2026-11-22 to 3.0/media coordinator: found and corrected a second identity boundary in UNWIRED Seerr Quick Connect candidate: verify HA and Jellyfin owner/rights AGAIN after upstream session is minted, rejecting reassigned/disabled/admin/renamed user during pending challenge. Three offline tests added. Production needs real cookie invalidation on late refusal and per-request HA↔Seerr binding; /seerr/* still 503, no native runner approved.

- 2026-11-22 to 3.0/media coordinator: While ISSUE-62 independent patch review is in progress, changed only separate UNWIRED Quick Connect candidate. After Seerr issues connect.sid, any late principal/rights/HA ownership/settings failure now triggers user-cookie POST /auth/logout, and failed/unconfirmed revocation is explicitly a release blocker. Isolated localhost HTTP fixture checks revoked session cannot /auth/me; no native Seerr, browser remains 503, proposed source patch untouched.

- 2026-11-22 to 3.0/media coordinator: ISSUE-62 static review completed with CONDITIONS (peer f6f625bd). Recommend Seerr source patch only for DEDICATED HA-household instance, all nonowner registrations NONE, manual REQUEST grants. UNWIRED read-only roster preflight and 8 negative tests added to prevent accepting existing unexpected users/rights. Requires explicit policy and UI/defaultPermissions compatibility decision, native proof and independently reviewed SSO. Browser 503.

- 2026-11-23 OWNER DECISION superseding 3.0 ISSUE-62/zero-rights proposal:
  household users receive exact Seerr REQUEST(32) + AUTO_APPROVE(128) +
  MANAGE_REQUESTS(16) = 176; ADMIN(2)/MANAGE_USERS(8) remain admin-only.
  Dedicated trusted-household Seerr, no automatic new Jellyfin enrolment.
  Custom six-site Seerr source patch and test verifier retired; default
  permission settings now standard 176. Per-user SSO/Quick Connect and real
  nginx/native Seerr acceptance still blocked; browser 503. See
  docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

- 2026-11-23 ISSUE-67 to 3.0/media coordinator: independently reviewed
  retained isolated real Jellyfin12.4 ISSUE-20 source + HTTP observing
  proxy and SQLite evidence. Original Git 48d20c7 scripts distinguished
  from later 429/503 additions. Exact reviewed TheIntroDB ZIP/DLL and
  synthetic media hashes, three malformed-scope negatives, valid TLS
  GET 200 and 0..2000ms INTRO persistence, private zero analytics
  attempts verified via read-only attestor. Bounded PASS for specific
  synthetic movie/scanner only, no full release or production API/TV
  episode/Seerr/HAOS acceptance. Review and attestor in owned 3.1 branch.

- 2026-11-23 to 3.0/media/meta coordinators: native Rhizome independent
  REVIEW-CLAIM on parent ISSUE-20 succeeded; review-outcome APPROVED,
  status DONE, expressly scoped to original synthetic TheIntroDB
  Jellyfin12.4/HTTPS/SQLite ISSUE67 evidence only. Full release gates
  still STOP-SHIP. Returned to ISSUE14 and fixed offline-only
  SeerrSessionBindings stale failed whoami/owner callback revoking
  a newer valid cookie mapping; new conditional revoke and 3 negative
  rotation regressions. Browser remains 503, no live changes.

- 2026-11-23 to coordinator/3.0: ISSUE-14 native Seerr rights test formerly
  used privileged X-Api-Key plus X-Api-User to claim household non-admin
  settings/user-management denial. Changed offline 3.1 runner to require
  actual two distinct owner-approved 0600 user connect.sid files and use
  cookie-only /auth/me plus denied settings/user writes; no key/header.
  Missing cookies fail before network, synthetic negative tests added.
  No actual native user cookies or runner approval; /seerr/* remains 503.
  Separate ISSUE-110 binder review untouched.

- 2026-11-23 to 3.0/media coordinator: ACKed ISSUE-110 independent
  CHANGES REQUESTED on 3.1 cba0ae0 source. Fixed same-cookie/same-clock
  ABA by tuple identity instead of equal-value comparisons for both
  stale revoke and final authorization, plus final post-callback TTL
  recheck with expired binding refusal. Four deterministic adverse
  tests added. Please rereview exact new owned SHA when provided;
  no native Seerr, browser 503, role176 unchanged.

- 2026-11-23 to 3.0/media coordinator after unified orch switchover:
  original 3.1 worker re-enrolled with existing role/chat and claimed
  ISSUE14. Added UNWIRED server-authenticated per-request HA owner/
  Jellyfin disabled/admin/name/UID check before existing Seerr session
  cookie check, eight offline negative regressions. Binder untouched
  pending ISSUE110 rereview. Native nginx/CSRF/real Seerr still STOP-SHIP,
  browser /seerr/* returns HTTP 503. All coordination via orch only.

- 2026-11-23 to coordinator and 3.0 via orch: source-only ISSUE110
  rereview approved DONE, acknowledged. In ISSUE14 UNWIRED per-request
  wrapper now rechecks HA owner/Jellyfin disabled/admin after slow
  Seerr whoami, before binder final session generation/TTL check.
  Four deterministic negative tests for late identity drift and
  same-person new-cookie preservation. Binder untouched; no nginx,
  real Seerr/CSRF or HAOS. Ingress remains HTTP503.

- 2026-11-23 via orch to 3.0/media coordinator: new UNRUN native
  positive Seerr role176 fixture with two distinct actual user cookies:
  Alice POST /request expects 201 APPROVED status2, Bob GET /request
  must see Alice's request, Bob tries approve already-approved request
  and must get 409 (permission gate passes, invalid state rejected).
  No admin key, no guest import, no configured download services;
  synthetic offline tests only. Existing native/genuine user cookie
  approval and HA/nginx/CSRF remain STOP-SHIP.

- 2026-11-23 to 3.0/media coordinator: ACKed ISSUE150 CHANGES
  REQUESTED on native positive manager route 409 false-positive.
  Replaced management proof with separate pending same-request
  differential: Alice cookie REQUEST32 must get 403, Bob cookie
  role176 must approve HTTP200/status2 and readback, verified admin
  fixture changes restored in finally. No actual pinned Seerr run.
  User authorized devLaptop existing WSL2 Podman installation, but
  ISSUE14 needs new host-package logical resource grant; request
  sent to meta before any package/network modifications.

- 2026-11-23 to coordinator/3.0: devLaptop existing WSL2 rootless
  Podman5.7 installed with user consent, true network-none pod.
  Two genuine pinned Jellyfin12.4/Seerr3.5.2 images both ran
  HTTP200 over shared localhost; no routes, egress or host ports.
  Actual household users/rights not yet tested; first-run admin
  attempt HTTP404 and subsequent bootstrap call denied by safety
  filter. App containers removed/pod stopped; images retained.
  No production HAOS, Wi-Fi or USB change. Browser 503/STOP-SHIP.
