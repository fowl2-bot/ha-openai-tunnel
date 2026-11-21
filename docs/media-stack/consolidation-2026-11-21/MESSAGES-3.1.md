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
