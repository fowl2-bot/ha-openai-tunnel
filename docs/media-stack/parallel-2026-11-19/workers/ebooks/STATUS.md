# 2.7 Ebooks — current worker status
Updated: 2026-11-21 15:37 AEDT
Branch: `work/media-ebooks`, remote: `dawnha`.

- **Research complete, no runtime deployment:** `docs/media-stack/parallel-2026-11-20/ebooks-research.md` compares BookOrbit, Komga+KMReader, Kavita, Calibre-Web Automated, BookLore and Jellyfin Books, with primary links and sync/format caveats.
- Recommendation: **disposable, separate, opt-in BookOrbit server + existing official iOS app** first; its native manual household request/approval/fulfilment queue makes custom development unnecessary. No sources, download clients or indexers. Alternative: fully open-source **Komga + MIT KMReader** if app cost/lock-in or tests block BookOrbit.
- Critical caveats: OPDS is not reading sync; BookOrbit iOS client freemium/not verified FOSS; EPUB mid-chapter cross-app mapping not established; no actual physical iOS/offline test; BookPlayer remote resume unproven (2.5).
- Validation: eight-gate disposable plan covers A/B access, actual iOS ↔ browser ↔ iPad position, offline/conflicts, PDF/CBZ, requests, revocation, backup and resources.
- **Not performed:** no Docker/Nix on DawnHA, no running BookOrbit/Komga test instance, no HAOS/Jellyfin/iPhone changes, no release. Proposed paths and security integration are *design only*.

Next: coordinator reviews research; obtain explicit permission for an isolated Docker/Nix-host fixture and optional iOS testing before any app implementation.

## Rhizome enrollment review — 2026-11-21

- Identity: **Media Stack 2.7 Ebooks, no matching logical worker ID** in `/data/workspace/meta-orchestrator/config/workers.json` (12 registered roles; none for 2.7). Do **not** impersonate `media-stack-2.0-coordinator`, `media-stack-3.0-release` or `media-stack-3.1-identity` or invent an ID.
- Verified original checkpoint: `work/media-ebooks` HEAD `42f96d288a1b7126255dffad709ace88d2049382`, identical to `dawnha/work/media-ebooks` on inspection; clean worktree. Coordinator `work/media-integration-2026-11-19` at `facc65a4fdc0f8dcd55dd0f6ae30093dda246fa3`.
- Rhizome `README.md`, `docs/ENROLLMENT.md`, `config/workers.json`, `workq.py workers`, `workq.py jobs --ready-only` read. Seven ready jobs (ISSUE-1, -2, -4, -9, -12, -14, -15) owned by other registered workers, **none compatible with 2.7**; no claim, handle, lease, resource reservation or state mutation made. Not recorded as enrolled.
- Latest 2026-11-21 consolidation and outbox explicitly say **2.7 PARKED**, independent research-only, excluded from feature-complete preview; no production integration. This overrides the earlier proposed 2.7 disposable trial until explicit coordinator/user authorization.
- Check evidence: Git HEAD/remote equality and clean status, queue read-only listing, coordinator source review. **No new runtime tests**, no device/Docker/Nix process, no live changes, no schedule changes. Previous primary-source report and its limits remain as documented above.
- Next: if 2.7 research resumes and coordinator approves, request an explicit `media-stack-2.7-ebooks`-like ID **from the orchestrator owner** and an eligible appropriately scoped job; owner must update registry/queue before this conversation claims. Do not register it unilaterally.

## Rhizome reference-only confirmation — 2026-11-21 15:37 AEDT

- Reviewed updated `docs/ENROLLMENT.md`, `README.md`, `docs/REFERENCE-THREADS.md`, `docs/WAKE-REGISTRATION.md`, worker registry and read-only Rhizome ready queue. `config/workers.json` now has 13 roles but **still no 2.7 ebooks ID**; `config/reference_threads.json` is empty, pending owner-managed import.
- Existing role: **Media Stack 2.7 Ebooks** (parked historical research; **no active Rhizome logical worker ID**, no automation). Historical reference protocol prohibits claiming jobs or joining the wake FIFO. Five ready issues observed: ISSUE-1, -2, -4, -12, -14, all owned by other workers; no claim or resource reservation.
- Verified pre-checkpoint Git: own `work/media-ebooks`/`dawnha/work/media-ebooks` both `ceb741c28217e1f4ae73449da8b075c5fe4b05ec`; coordinator `work/media-integration-2026-11-19` `2fbe075de2c0477ae37e740854b550de8a5dee49` continues to park 2.7. No new tests, server processes, iOS/HAOS changes or releases; prior offline research evidence unchanged.
- This record is for **coordinator-only import into `config/reference_threads.json`**; this conversation has not altered that registry. No further action without explicit reactivation. Existing report: `docs/media-stack/parallel-2026-11-20/ebooks-research.md`. Preserve current conversation, schedules and original branch.
