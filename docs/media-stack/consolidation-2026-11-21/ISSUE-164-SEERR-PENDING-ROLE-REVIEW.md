# ISSUE-164 — independent review: genuine-cookie Seerr pending-request differential

**2026-11-23 AEDT — BOUNDED SOURCE-ONLY PASS.** This review addresses the
previous ISSUE-150 `MANAGE_REQUESTS` acceptance-evidence defect, **not** any
production Seerr security approval. The 3.1 test code is still **UNRUN**
against genuine authenticated native Seerr 3.5.2 household accounts.
`/seerr/*` remains HTTP 503; full release STOP-SHIP.

## Exact version and scope

- Read-only reviewed peer `work/media-3.1-identity` at exact commit
  `df7f2176ffb59bad10a9cbc6caa8d021ca7de2db`. Its subsequent
  `de98ff73ebacabd20f6ed29ac9ff155e4b70497f` adds documentation of
  an **airgapped native Jellyfin/Seerr HTTP smoke test**, not Seerr identity
  or permissions proof. Peer worktree unmodified by this reviewer.
- Primary source: `media_stack/sso/experience/real_seerr.py:148-293`,
  `test_real_seerr_cookie_boundary.py:110-335`, plus genuine user-cookie
  preflight `real_seerr.py:95-145`. The policy remains exactly
  `REQUEST32 | AUTO_APPROVE128 | MANAGE_REQUESTS16 = 176`, without ADMIN or
  MANAGE_USERS.

## Previously requested remediation verified in source

1. `verify_native_household_request_rights` labels Bob's already-approved
   HTTP409 **only a state conflict**, not management authorization evidence;
   returned result explicitly says `management_authorization_checked=False`
   (`real_seerr.py:192-201`). This removes ISSUE-150's unsound inference.
2. New `verify_native_pending_management` (`:204-293`) temporarily sets
   Alice to **REQUEST32** via isolated operator-supplied setter, verifies
   actual cookie `/auth/me` returns Alice ID/role32 and Bob ID/role176,
   demands an **Alice-owned pending status1** new request, requires Alice's
   *own* cookie approval to fail with **403**, then Bob's *distinct* role176
   cookie successfully approves **that same request** with HTTP200,
   status2, original requester Alice. It checks a further Bob-cookie GET
   readback with the same request ID and approved status.
3. The setter uses the administrator credential separately from browser
   test requests. The source's `finally` attempts restoring Alice role176
   even if the initial role-change API reported an error after applying it;
   it checks Alice's user-cookie role176 again on success. No browser test
   call passes X-Api-Key or X-Api-User.
4. Under these response requirements, the earlier hypothetical
   *REQUEST32 Bob gets listing200 and duplicate-approve409* case **cannot
   produce a positive manager-proof result**. A successful state mutation
   and follow-up readback are now necessary.

## Repeatable independent offline evidence

- Host-only existing source tests:
  `python3 -B -m unittest -q test_real_seerr_cookie_boundary
  test_real_seerr_preprovision` **30/30 PASS** under `orch test` (command
  SHA256 `bb9be86dea7297789e8d5da3f99e00b9b799d7a5c4dd4f6e4b88abfc1adb286d`).
- Eight independently scripted hostile callback scenarios **PASS**:
  success with Alice role32/Bob role176/pending request/readback/restoration;
  applied-then-transport-failed role mutation still restores Alice176;
  Bob `/auth/me` returning only role32 aborts **before request creation**;
  Alice's already-approved 409 does not masquerade as a permission denial;
  Bob conflict409 or forbidden403 cannot count as positive approval;
  Bob approval with stale pending readback fails; Alice creating an
  autoapproved request instead of pending fails. No real network calls,
  account changes or file modifications to the peer worktree.
  Audited `orch test` command SHA256
  `6c8e13c8f2814220c05b0ae661b555d8a9600beea432730eb3cb9d03588b13e8`,
  stdout SHA256
  `d67e8e9b55aba006de277ebf2bc5734ee72e2ebbd8a4cf5f54a0be0b2d4abceb`.

## Residual native gates (not accepted)

- All result status codes and session handling above are **mocked** in
  source tests. No actual Jellyfin household login, Seerr real 3.5.2
  browser cookie, actual role32/176, pending→approved mutation, native
  CSRF verdict, or backend authorization ordering is proven yet.
- Alice's failure403 could conceivably arise from CSRF or a different
  failure reason; the Bob200 positive management action + readback is
  stronger source-designed proof of *ability*, but actual backend
  causal permissions enforcement still needs native verification.
- The disposable fixture must ensure no Sonarr/Radarr downloads, fresh
  dedicated media/request IDs, complete restoration/disposal after errors.
  If the final admin permission restore itself fails, the helper raises;
  a disposable fixture may remain at role32 until explicitly reset.
- HA Supervisor/nginx trusted principal, per-request Jellyfin owner,
  upstream logout/local revocation, multiworker continuity, genuine user
  browser state, path/CSRF and six-service ISSUE-13 preview remain separate
  STOP-SHIP dependencies. A Podman `network=none` HTTP 200 smoke alone
  cannot satisfy them.

## Verdict

**PASS — bounded code-level remediation of ISSUE-150 only**, exact
`df7f217`. Recommend independent review closure of ISSUE-164, and
continue ISSUE-14's *real native* role176/cookie/CSRF gates before browser
routing activation. No 3.1 or live edits, no GitHub, WSL, Podman, HAOS,
secrets or real account access during this review.
