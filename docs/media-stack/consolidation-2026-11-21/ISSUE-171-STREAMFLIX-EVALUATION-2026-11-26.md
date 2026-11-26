# ISSUE-171 — StreamFlix vs Bonfire: architecture decision gate

26 November 2026. Public documentation and release-manifest review
only. Exact StreamFlix source and binary have NOT been obtained,
executed or audited. Public web access to the source tree returned
a restricted URL error; respect this limit. No authenticated GitHub
access, GitHub/GHCR delivery, downloads or live configuration.

## Evidence

Upstream public README:
https://github.com/streamflix-dev/jellyfin-streamflix
Manifest:
https://github.com/streamflix-dev/jellyfin-streamflix/blob/main/manifest.json
Security policy:
https://github.com/streamflix-dev/jellyfin-streamflix/blob/main/SECURITY.md
All inspected 2026-11-26.

Manifest latest stable entry observed: 0.9.3.3,
2026-11-25T04:57:22Z, Jellyfin ABI 12.0.0.0, .NET 10,
declared checksum cb494f19685c08f1f568f8e6491683dd.
This is a publisher-declared checksum, not locally verified;
the artifact URL is on mutable main, not an immutable commit.
Exact source revision and actual ABI compatibility unproven.

## Compare alternatives

| Capability | StreamFlix (upstream claims) | Bonfire 2.1.1 (our evidence) |
|---|---|---|
| Netflix-like browsing/player | Broad replacement UI with mobile/TV modes | Primarily profiles integrated into native Jellyfin Web |
| Picker and separate histories | Native-user-backed tiles and profile management | Native-user-backed profiles and existing-account links; source audited |
| Household sign-in | Google, OIDC, native password, guest/pass modes | Existing native sign-in with profile PIN/link support |
| Client support | Desktop/mobile Web, TV Web layouts, native app bridges advertised | Documented per-client matrix including patched Tizen loader and supported native-client API |
| Seerr | Server-side integration advertised | Separate broker/Seerr acceptance work remains necessary |
| Runtime proof | None | Exact official DLL loaded on isolated Jellyfin12.4; 7 anonymous HTTP checks |
| License | GPL-3.0 | MIT (previous source audit) |

The upstream claims do not establish HA-specific compatibility.

## Concrete architecture conflicts from release history

- 0.9.2.3, 2026-11-16T04:11:59Z: the release notes describe
  elevating authenticated administrator household sessions to
  a native admin token during navigation into management screens.
  0.9.2.4 describes retaining separate admin credentials and
  synchronizing client state. We prohibit any native admin bearer
  entering an HA browser. This is evidence of a design mismatch,
  NOT proof of a current vulnerability.
- 0.9.2.0, 2026-11-16T01:39:36Z: describes syncing ApiClient
  tokens for browser worker playback. Our proxy instead owns native
  tokens and assigns an opaque browser binding + route generation.
  Do not assume replacing native tokens transparently is sufficient.
- 0.9.2.2, 2026-11-16T03:32:57Z: Seerr integration describes
  per-profile attribution with administrator fallback. This is
  incompatible with our fail-closed policy when user attribution
  is missing, unless current source demonstrates a safely disabled
  fallback. Keep /seerr/* HTTP503; do not introduce a second
  privileged requests path through plugin endpoints.
- Current 0.9.3.3 notes further profile/library checks in
  trailer/watch-party logic and SSO auto-linking. Review all such
  paths, not only the visible picker.
- README describes first-Google-account auto-approval when allowlist
  is empty, opt-in LAN gate bypass, guest passes, admin fallback
  and startup provisioning. None should be enabled behind HA
  without verified identity and least-privilege enforcement.
  Private proxy source addresses are not proof of a trusted user.

These are claims in README/manifest, not an audit of 0.9.3.3.

## Decision

Pause bespoke picker UI expansion. Preserve the existing offline
candidate and durable canonical profile lifecycle. Evaluate in order:

A. A standalone direct-native StreamFlix deployment with its own
   correctly scoped OIDC and verified user-level permissions, if
   this meets the HA app UX. Native tokens on direct native clients
   are a different trust boundary from HA ingress. An OIDC option
   alone does not establish support for HA as issuer, silent login,
   issuer+sub account binding, dynamic registration or WebView
   callbacks. Do not adopt a second independent account authority.

B. Reuse separable StreamFlix presentation components with the
   existing broker owning identity and session lifecycle. Determine
   if UI modules can be separated from auth, player and API token
   handling without maintaining a large permanent fork. GPL
   obligations must be assessed before distributing modified code.
   No upstream code has been copied.

C. If neither is viable, retain Bonfire for direct-native profile
   selection and our small broker-owned HA picker. Never load two
   competing injection/profile-auth stacks together without explicit
   source and runtime compatibility proof.

## Acceptance checklist for the exact source once supplied

Obtain authorized immutable source + matching artifact provenance.
Audit startup/user provisioning, authentication DTOs/controllers,
OIDC validation, session/cookie store, profile linking, admin token
handling, Seerr attribution, client auth/player and injection
modules. Establish native UID continuity, no name-only adoption,
strict ownership, PIN/parental enforcement, independent browser
and native session revocation. Confirm HA base-path and CSRF/origin
contracts, no browser native bearer or admin fallback, no proxy
LAN bypass. Prove real HLS/WS, cross-profile cutoff and Seerr
two-user authorization in isolated test environment. Verify iOS
and actual Tizen clients separately from TV browser claims.

Do not install StreamFlix or Bonfire on live HAOS. The current
admin gate remains; no production changes or new native accounts.

## 2026-11-26 — provisional implementation recommendation

Exact StreamFlix source remains unavailable for the required audit.
No matching source checkout was found in the immediate local workspace.
Do not let that uncertainty force a permanent custom replacement UI
or count the upstream claims as accepted functionality.

Recommend option C as the reversible baseline for the next isolated
acceptance: Bonfire 2.1.1 Linked Accounts for direct Jellyfin clients,
with the small existing broker-owned HA profile picker and stock
menuLinks entry. This is a proposed architecture, not authorization
to install/enable either on live services. Keep StreamFlix A/B as
deferred alternatives if an authorized pinned source and matching
artifact become available; no upstream code copied. Do not combine
the two injection stacks.

Bonfire linking is a continuing access grant, not mere decoration:
verify explicit consent, PIN/revocation, existing stable native IDs,
history and regular sign-in. Do not use Make Profile conversion on
existing users. Bonfire SwitchProfile returns a real native bearer;
never forward that API through HA ingress. The canonical broker
remains the sole HA Web session authority. Direct-client linkage
must not imply HA identity ownership, and TV/iOS remain unproven.

The next material work is shared native acceptance, not more mock UI.
ISSUE13 owns the disposable runner and supported operator bootstrap;
ISSUE14 is blocked on actual native accounts/sessions. ISSUE171
needs that same controlled environment for authenticated playback,
route generation and in-flight revocation, plus isolated Bonfire
link/switch/unlink and client compatibility. Native account setup
must use the accepted operator process; no production changes.
