# Tailscale Identity Bootstrap for Passwordless SMB Kerberos — Feasibility Research

**Issue:** #576 (ha-openai-tunnel)
**Executor:** opencode:ses_dba94c47effe2I7JT4COq5Oqun
**Date:** 2026-12-05
**Repo:** ha-openai-tunnel @ `f8ef1545a91fe09b5698e951441920cc3e3717c1` (main)
**Scope:** Research only. No live networking, authentication, deployment, or credential changes were made. No test below was executed against a running KDC, Samba/KSMBD server, Windows, iOS, or a tailnet. Every "verified" claim is a source-verified statement about documented behaviour, not an executed test.
**Coordination:** #575 (KSMBD external module + Kerberos-only SMB), separate IAKerb/LocalKDC investigation.

---

## 1. Executive summary

Tailscale can attest **who/what is on the wire** (a user, a tagged device, or a node) through the local `tailscaled` LocalAPI `whois`, and `tsidp` can turn that into an **OIDC/OAuth** identity. Kerberos, however, needs a **client principal plus a key or certificate** to run PKINIT (or a keytab for a workload). There is **no native bridge** from "Tailscale whois says user X on node Y" to "Kerberos TGT for X" that a stock Windows Explorer, Linux CIFS mount, or iOS Files client will consume without a **broker** that (a) trusts whois, (b) obtains/uses a certificate or key, and (c) is reachable by that client.

The realistic conclusion:

- **Workloads / automation (Linux, containers, `kinit`, SSSD):** feasible today with a **broker-assisted PKINIT** flow (Tailscale whois/app-capability → OIDC → step-ca certificate → MIT KDC `pkinit_san`/`pkinit_cert_match`), or simply a **keytab** for the service identity. This is the smallest viable prototype and the only part that can be shown to work without native-client unknowns.
- **Native interactive clients (Windows Explorer, iOS Files):** **hard blockers.** Windows' LSA does not natively consume third-party credential caches; KfW MSLSA is documented read-write on Vista in 3.2.x-era notes, but current KfW 4.4 behaviour and native Explorer consumption are **not established** (§3.5); iOS Kerberos SSO requires **MDM + on-prem AD**, activates on HTTP 401, and its **Files/SMB** integration is not documented.
- **Service acceptor:** a **dedicated keytab** lets Samba verify tickets from an external MIT KDC, but **PAC/authorization** semantics (groups, claims) generally need AD or winbind; a dedicated keytab proves *acceptor* support, not full AD authorization. KSMBD is tracked separately in #575.
- **Revocation** is the weakest property: Kerberos tickets are valid until expiry; PKINIT CRL checking is optional and often not enforced. Short TGT lifetimes are the practical mitigation.

**Recommendation:** prefer the **conventional Kerberos baseline** (MIT KDC or Samba AD + PKINIT client certificates, or keytabs for workloads) over a bespoke Tailscale→Kerberos protocol. Treat the Tailscale-identity bootstrap as a **broker-assisted convenience layer for non-native clients only**, and do not promise passwordless native Explorer/iOS Files until those blockers are proven otherwise.

---

## 2. Identity model — what Tailscale can and cannot assert

### 2.1 User, node, and tag identity are distinct

Tailscale delegates **user** authentication to an external IdP and separately establishes **node** identity bound to a device key pair ([Tailscale identity](https://tailscale.com/docs/concepts/tailscale-identity), validated 2026-02-11). A tagged device is **not owned by a user**; "the identity used for any Tailscale connection by a tagged device is the set of tags assigned to the device." This is the crux for identity binding:

- A **user-owned node** → `whois` resolves a `UserProfile.LoginName`.
- A **tagged node** → `whois` shows **only tags**, no human. The `tailscale whois` CLI prints `Tags:` when `who.Node.IsTagged()` and otherwise prints `User: Name:` ([whois.go](https://github.com/tailscale/tailscale/blob/v1.104.1/cmd/tailscale/cli/whois.go)).

Consequence: a tagged workload (the likely shape of a cache/automation node) **cannot** be mapped to a person by whois alone. Use a **separate service identity** (its own keytab/principal) for cache automation and reserve user identities for people.

### 2.2 LocalAPI whois is node-local and trusted only on that node

The destination application reads source identity via the host's `tailscaled` LocalAPI; identity headers from Tailscale Serve are "populated only for users, not tagged devices" ([Tailscale identity](https://tailscale.com/docs/concepts/tailscale-identity)). The trust boundary is therefore **the node running `tailscaled`**: a broker must run on that node (or over a channel the node's operator controls). A compromised endpoint that can speak to the broker can claim any user the broker will map — so the broker must bind issuance to the **node key / whois result**, not to a self-asserted username.

**whois attests the node, not the process.** Any local process (including malware with code execution on the node) can call the same LocalAPI/broker and request a ticket for the mapped user. Network reachability is therefore **not** an authorization decision. A safe broker must require a **local capability or credential beyond network reachability** (e.g. a per-host secret, a hardware-backed key, or an admin-installed policy) before issuing, and must be treated as an **admin-trusted host** component. This limits the model to hosts whose operator is trusted not to mint arbitrary tickets, and it is the reason the broker cannot be a thin, unauthenticated whois→cert relay.

### 2.3 tsidp = OIDC, not Kerberos

`tsidp` is an experimental OIDC/OAuth server that uses LocalAPI `whois` to identify the caller and issues ID/access tokens ([tsidp](https://tailscale.com/docs/features/tsidp), validated 2026-03-10). App-capability grants (`tailscale.com/cap/tsidp`) support `users`, `resources`, and `extraClaims`, and grants are per-request and updated immediately ([Application capabilities](https://tailscale.com/docs/features/access-control/grants/grants-app-capabilities), validated 2025-12-01). This gives an **explicit, admin-controlled principal mapping** (via `extraClaims`) that a downstream broker can trust — but tsidp speaks OIDC, **not** Kerberos. The docs describe OIDC discovery, DCR, and MCP use; they do **not** document an RFC 8628 device-authorization grant. **Device grant is not established for tsidp** (treat as unsupported until proven).

### 2.4 App capabilities as the issuance gate

App capabilities are the supported mechanism for "explicit permitted issuance principal mapping": a grant's `src`→`dst` plus `app.tailscale.com/cap/...` value is readable from whois/LocalAPI/Serve header. A broker can require a capability (e.g. a custom `example.com/cap/krb-issue` with an explicit `principal` claim) before minting anything. This is the cleanest way to keep the trust decision in the tailnet policy file rather than in broker code.

---

## 3. Kerberos / PKINIT mechanics (existing standards)

### 3.1 MIT KDC certificate→principal mapping is built in

MIT `krb5.conf` ships a `certauth` interface (since 1.16) with three built-in modules ([krb5.conf](https://web.mit.edu/kerberos/krb5-latest/doc/admin/conf_files/krb5_conf.html)):

- `pkinit_san` — authorizes the cert if it has a PKINIT SAN for the requested principal, or a Microsoft UPN SAN matching the principal **if `pkinit_allow_upn` is true** for the realm.
- `pkinit_eku` — rejects certs lacking an EKU consistent with `pkinit_eku_checking`.
- `dbmatch` — authorizes/rejects by the per-principal `pkinit_cert_match` string attribute.

Client side, `pkinit_cert_match` selects exactly one cert (SAN/EKU/KU/Subject/Issuer rules), `pkinit_eku_checking` validates the KDC cert, and `pkinit_revoke` / `pkinit_require_crl_checking` control CRL checking (default: check available CRLs, but **absent CRL is OK unless `pkinit_require_crl_checking = true`**). `preferred_preauth_types` defaults to `17, 16, 15, 14` — SPAKE (17) first, PKINIT (16) second, then encrypted-timestamp (15) and encrypted-challenge/FAST (14) — so PKINIT is attempted **early but after SPAKE**, not strictly first. **No arbitrary SAN issuance is implied**: the KDC only trusts certs whose SAN/UPN matches the requested principal (or matches `pkinit_cert_match`); a CA that issues arbitrary SANs would break this, so the CA must be constrained (see §3.3).

### 3.2 FreeIPA external-IdP "idp" preauth = the closest OIDC→Kerberos bridge

FreeIPA's external-IdP design ([FreeIPA external IdP](https://freeipa.readthedocs.io/en/latest/designs/external-idp/external-idp.html)) implements an `idp` Kerberos pre-authentication mechanism: the KDC calls `ipa-otpd` → SSSD `oidc_child` → IdP **OAuth 2.0 Device Authorization Grant (RFC 8628)**, over a **FAST** channel; on success the KDC issues a normal TGT. Key properties:

- Requires **FAST** (any valid ticket, e.g. anonymous PKINIT, or the host keytab).
- Released in **SSSD 2.7.0**; FreeIPA/SSSD-specific.
- The client must run `kinit`/`sssd` with FAST — **not** a native Windows Explorer or iOS Files flow.
- Security: no tokens exchanged between client/KDC/FreeIPA; IdP URLs admin-set, not auto-discovered.

This is the best existing "OIDC identity → Kerberos ticket" prior art, but it is a **Linux/SSSD** mechanism, not a native-client one.

### 3.3 step-ca: OIDC → short-lived cert, with constrained identity

`step-ca`'s OIDC provisioner trusts an OIDC IdP's ID tokens and issues certs; by default the cert subject is the token `sub` and the `email` claim becomes an email SAN. **`admins` may request arbitrary SANs; non-privileged users may only request certs for their email address** ([step-ca provisioners](https://smallstep.com/docs/step-ca/provisioners/)). That is exactly the "fixed trusted identity mapping without a new KDC plugin" property: a non-admin OIDC subject cannot mint a cert for a different principal. Combine with a template that pins EKU (e.g. `id-kp-pkinit-clientAuth` / msScLogin) and a short `maxTLSCertDuration`, and the CA becomes the constrained issuer the MIT KDC's `pkinit_san`/`pkinit_cert_match` expects. (step-ca is one concrete CA; any CA that enforces the same constraints works.)

### 3.4 Heimdal bx509d: bearer→Kerberos (powerful, experimental)

Heimdal's `bx509d` exposes `/get-tgt`, `/get-tgt(s)`, and `/get-cert` endpoints that exchange a bearer credential for a Kerberos TGT via PKINIT ([bx509d.8](https://fossies.org/linux/samba/third_party/heimdal/kdc/bx509d.8)). This is a genuine "OIDC/bearer → Kerberos" bridge, but it is **experimental and an impersonation service**: whoever holds the bearer can obtain the mapped principal's TGT. Prefer **client-side key generation + PKINIT** (client proves possession of a key) unless there is a strong reason to run a central impersonation broker.

### 3.5 Windows: ksetup, KfW MSLSA, and the LSA boundary

- `ksetup` configures realm/KDC/host-to-realm/enctype attributes in the registry for a non-domain-joined Windows host ([ksetup](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/ksetup)). It **configures** Kerberos; it does not itself acquire a credential for Explorer.
- KfW MSLSA has been **read-write since Vista / krb5 1.6** ("On Vista MSLSA: krb5_ccache can be used to store tickets including TGTs for alternative principals"; `mit2ms.exe` copies MIT ccache → Microsoft LSA cache) ([KfW 3.2.1 relnotes](https://web.mit.edu/kerberos/kfw-3.2/kfw-3.2.1/relnotes.html)). Current KfW 4.4 status should be validated against its own relnotes (the 4.4 page and the 3.2.2 page were not retrievable during this research; treat 4.4 behaviour as **unverified**).
- **Blocker:** whether **native Windows Explorer** consumes a ticket that KfW/`mit2ms` placed in the LSA cache is **not established** by these docs. Windows' native Kerberos SSP and the MIT LSA cache are separate stores; the historical tickets show MSLSA is "read-only" from the LSA's perspective for third-party inserts in older notes, with later read-write extensions. Do not assume Explorer will silently use a KfW-acquired TGT.

### 3.6 iOS / macOS: Apple Kerberos SSO extension

Apple's Kerberos SSO extension ([Apple Platform Deployment](https://support.apple.com/en-gw/guide/deployment/depe6a1cda64/web), published 2026-11-03):

- Requires **MDM** with the Extensible SSO payload and an **on-premise Active Directory** domain (Windows Server 2008+); **not** intended for Entra ID.
- Supports **passwords and certificate identities (PKINIT)**; cert can be a smart card, MDM-supplied identity, or (macOS) keychain.
- **iOS/iPadOS/visionOS 1.1:** activated **only after an HTTP 401 Negotiate challenge**; does not refresh TGT or request AD site codes until challenged (battery).
- **macOS:** proactively acquires/refreshes TGT on network changes.
- Handles HTTP 401 Negotiate for websites, `NSURLSession`, and background `NSURLSession` tasks.

**Blockers for this issue:** (a) it targets **AD**, not a plain MIT KDC; (b) **Files/SMB integration is not documented** — the extension is described for websites/apps/file servers generically, not for the Files app SMB client; (c) MDM is mandatory. So "iOS Files over SMB with no prompts" is **not established**.

**Trajectory note:** Apple is steering macOS toward **Platform SSO** (with the Kerberos SSO extension payload positioned as the AD-oriented, extensible-SSO mechanism). A reviewer should treat the AD+MDM Kerberos-extension path as the current documented option but expect it to be superseded; do not build a long-lived design on it without re-checking Apple's deployment guidance.

---

## 4. Service acceptor: Samba vs KSMBD

A **dedicated keytab** lets Samba verify tickets from an external KDC: `kerberos method = dedicated keytab` + `dedicated keytab file = ...`, where "the latter method relies on kerberos to find the correct keytab entry instead of filtering based on expected principals" ([smb.conf](https://www.samba.org/samba/docs/current/man-html/smb.conf.5.html)). `kerberos encryption types = strong` restricts to AES (avoid `legacy`/RC4, CVE-2022-37966).

**But acceptor ≠ full authorization.** Samba maps SIDs→POSIX identities via idmap and, for AD semantics (group membership from the PAC, claims), generally expects `security = ads`/`domain` with winbind or an AD DC. A standalone Samba server with a dedicated keytab can **authenticate** a Kerberos client but does not by itself reproduce AD PAC/claims authorization. **Do not assume a dedicated keytab implies PAC support.** KSMBD acceptor/PAC handling is tracked separately in **#575** and must be verified against the exact HAOS kernel, not inferred from Samba.

**SPN/DNS mechanics (common acceptor failure mode).** The service keytab must contain the exact SPN the client requests — for SMB that is `cifs/<host-fqdn>@REALM` (and often `cifs/<shortname>@REALM`). Clients build the SPN from the name they dial, so **reverse-DNS / canonical name mismatches** break ticket validation even when the KDC issued a valid TGT. KDC discovery uses DNS SRV records (`_kerberos._tcp.<realm>`), and `dns_canonicalize_hostname` / `rdns` behaviour changes which host string is used. Any prototype must pin consistent forward/reverse DNS and the exact SPN, or it will fail for reasons unrelated to the identity bootstrap.

**Acceptor hardening is non-optional for interop.** Enforce SMB3 **signing and encryption** (do not weaken them to make a broken identity flow "work"), and explicitly disable NTLM (`ntlm auth = disabled`) so there is no silent NTLM fallback. Recent Windows SMB-signing defaults make this mandatory for a passwordless, Kerberos-only target; leaving NTLM enabled would undermine the entire threat model.

---

## 5. Feasibility matrix

| Client / workload | Native Kerberos consumer? | How identity arrives | Acquisition / renewal | Logout / revocation | Offline | Verdict |
|---|---|---|---|---|---|---|
| **Linux service / container (keytab)** | Yes (kinit/GSSAPI) | Static keytab principal | Long-lived keytab; `kinit -k` | `kdestroy`; revoke principal | Works until ticket expiry | **Feasible, simplest.** Separate service identity. |
| **Linux user (SSSD + FreeIPA idp preauth)** | Yes (SSSD/kinit, FAST) | OIDC device grant → FAST → TGT | SSSD auto-renew; IdP session | SSSD logout; principal disable | Needs KDC/FAST reachable | **Feasible but FreeIPA/SSSD-specific.** |
| **Linux user (broker + step-ca + MIT PKINIT)** | Yes (kinit with cert) | Tailscale whois/app-cap → OIDC → cert → PKINIT | Cert short-lived; `kinit` re-runs | Destroy ccache; revoke cert (CRL) | Needs KDC + broker reachable | **Feasible; smallest *new* prototype.** |
| **Windows Explorer (native)** | Yes (LSA/SSP) but **not third-party ccache** | ksetup realm; KfW MSLSA inject? | KfW MSLSA read-write; **Explorer consumption unproven** | `kdestroy`/`mit2ms`; LSA logoff | Cached creds until expiry | **BLOCKER:** native consumption not established. |
| **Windows (KfW Network Identity Manager)** | Yes (KfW app) | kinit with cert/pkinit | NIM renew | NIM destroy | Until expiry | Feasible **inside KfW apps**, not Explorer. |
| **iOS Files (SMB)** | Extension is PKINIT-capable | MDM + AD + HTTP 401 | Extension refresh (macOS); iOS only on 401 | Sign out; principal disable | iOS: only after challenge | **BLOCKER:** Files/SMB not documented; AD-only; MDM required. |
| **macOS Finder (SMB)** | Yes (Kerberos SSO ext) | MDM + AD + proactive TGT | Proactive refresh | Menu extra sign out | Until expiry | Feasible **with AD + MDM**, not plain MIT KDC. |
| **Samba acceptor (external MIT KDC)** | Acceptor yes | Client presents TGT | Client-side | Client-side | Client-side | **Auth feasible; PAC/authorization needs AD/winbind.** |
| **KSMBD acceptor** | Track in #575 | — | — | — | — | **Deferred to #575.** |

---

## 6. Blockers and open questions

1. **Native Windows Explorer consumption of KfW/LSA-injected tickets is unproven.** This is the single biggest blocker for "passwordless Explorer." Needs a real Windows test with KfW 4.4 + `mit2ms` against a KDC, checking whether Explorer issues SMB3 without a prompt.
2. **iOS Files + SMB is not documented.** Apple's extension is AD-oriented and MDM-gated; Files integration is unproven. Treat as a blocker, not a maybe.
3. **Revocation vs session lifetime.** Kerberos has no immediate revocation; PKINIT CRL checking is optional and frequently not enforced. Mitigation: short TGT/cert lifetimes + principal disable. A compromised endpoint keeps access until expiry.
4. **Trust boundary / compromised endpoint.** The broker must bind issuance to the **node's whois result / node key**, not a self-asserted username — and because whois attests the **node, not the process**, any local process can invoke the broker. Issuance must require a **local capability/credential beyond network reachability** (per-host secret, hardware-backed key, admin-installed policy), limiting the model to **admin-trusted hosts**. A thin unauthenticated whois→cert relay is unsafe.
5. **tsidp device grant not established.** If a headless client needs OIDC, tsidp's documented flows are browser/DCR; RFC 8628 is not documented. Do not depend on it.
6. **CA must not issue arbitrary SANs.** The whole PKINIT mapping rests on the CA constraining identity (step-ca non-admin = own email only; `pkinit_san`/`pkinit_cert_match` on the KDC). A permissive CA breaks the model.
7. **Samba dedicated keytab ≠ PAC.** Acceptor authentication is not authorization; AD group/claims need AD or winbind. Verify KSMBD separately (#575).
8. **SPN/DNS is a top acceptor failure mode.** The keytab must hold the exact `cifs/<host>@REALM` SPN the client dials; forward/reverse DNS and canonicalization must be consistent, or valid TGTs still fail. Pin this in any prototype.
9. **Acceptor hardening.** Enforce SMB3 signing/encryption and set `ntlm auth = disabled`; a passwordless Kerberos-only target must not keep an NTLM fallback.
10. **Heimdal bx509d is an impersonation service.** Avoid unless a strong reason; prefer client-side key generation.
11. **Current KfW 4.4 MSLSA behaviour unverified** (4.4/3.2.2 relnotes unreachable during this research). Re-validate before any Windows recommendation.

---

## 7. Recommendation and smallest viable prototype

**Baseline first.** For a mixed environment, the **conventional Kerberos baseline** is better understood and more likely to work natively than a bespoke Tailscale bridge:

- **Workloads/automation:** per-service **keytab** with a dedicated least-privilege principal (cache automation must not reuse a human identity).
- **Humans on Linux:** FreeIPA `idp` preauth (OIDC device grant → FAST → TGT) or broker + step-ca + MIT PKINIT.
- **Humans on macOS:** Apple Kerberos SSO with AD + MDM.
- **Windows:** validate KfW 4.4 + `mit2ms`/MSLSA against a real KDC before promising Explorer SSO; otherwise accept KfW-app-scoped SSO.
- **Acceptor:** Samba with `kerberos method = dedicated keytab` + `kerberos encryption types = strong` for authentication; add AD/winbind only if PAC authorization is required. KSMBD per #575.

**Smallest viable disposable prototype (only if a native-client blocker is later cleared):** on an isolated runner, run **step-ca (OIDC provisioner, non-admin, EKU-pinned, short-lived)** + **MIT KDC (`pkinit_san` + `pkinit_cert_match`)** + a **broker** that reads Tailscale whois/app-capability and triggers cert issuance, then verify with `kinit`/`kvno` and a **Linux CIFS** mount. This proves the *broker-assisted* path end-to-end **without** touching Windows Explorer or iOS Files, which remain the unverified blockers. No live tailnet, KDC, or production authentication is to be changed; the prototype is disposable and offline from production.

**Explicit non-goals:** no unauthenticated guest mapping, no NTLM fallback, no bespoke cryptography, no unnecessary infrastructure, no paid services, no secrets.

---

## 8. Evidence / sources

All sources were **accessed 2026-12-05**. Inline "validated" dates in §2–§3 are the **source pages' own "last validated" stamps** (e.g. Tailscale's "Last validated …"), not the access date; they are reproduced to help judge freshness.

- Tailscale identity (user/node/tag, LocalAPI, Serve headers): https://tailscale.com/docs/concepts/tailscale-identity
- tsidp (OIDC, whois, app capability `extraClaims`; no device grant documented): https://tailscale.com/docs/features/tsidp
- Tailscale app capabilities (per-request grants, principal mapping): https://tailscale.com/docs/features/access-control/grants/grants-app-capabilities
- `tailscale whois` tag-vs-user output: https://github.com/tailscale/tailscale/blob/v1.104.1/cmd/tailscale/cli/whois.go
- MIT `krb5.conf` (certauth: pkinit_san / pkinit_eku / dbmatch; PKINIT options; CRL behaviour): https://web.mit.edu/kerberos/krb5-latest/doc/admin/conf_files/krb5_conf.html
- FreeIPA external IdP (`idp` preauth, RFC 8628 device grant, FAST, SSSD 2.7.0): https://freeipa.readthedocs.io/en/latest/designs/external-idp/external-idp.html
- step-ca provisioners (OIDC; admins arbitrary SAN vs non-admin own-email; templates/EKU/durations): https://smallstep.com/docs/step-ca/provisioners/
- Heimdal bx509d (bearer→Kerberos via PKINIT; experimental impersonation): https://fossies.org/linux/samba/third_party/heimdal/kdc/bx509d.8
- Windows `ksetup`: https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/ksetup
- KfW 3.2.1 relnotes (MSLSA read-write on Vista; `mit2ms`): https://web.mit.edu/kerberos/kfw-3.2/kfw-3.2.1/relnotes.html
- KfW 4.4 series (current; MSLSA 4.4 behaviour unverified here): https://web.mit.edu/kerberos/kfw-4.4/kfw-4.4.html
- Apple Kerberos SSO extension (MDM, AD, PKINIT, HTTP 401, iOS/macOS): https://support.apple.com/en-gw/guide/deployment/depe6a1cda64/web
- Samba `smb.conf` (`kerberos method = dedicated keytab`, `dedicated keytab file`, `kerberos encryption types`): https://www.samba.org/samba/docs/current/man-html/smb.conf.5.html

### Not verified / not tested (explicit)

- No KDC, Samba/KSMBD, Windows, iOS, or tailnet was contacted or changed.
- KfW 4.4 MSLSA current behaviour (4.4 / 3.2.2 relnotes unreachable) — unverified.
- tsidp RFC 8628 device grant — not documented, treated as unsupported.
- Samba/KSMBD PAC handling with a dedicated keytab — inferred from smb.conf only; requires a live test (KSMBD in #575).
- Windows Explorer / iOS Files consumption of externally-minted credentials — unverified blockers.