# Media Stack 2.7 — self-hosted **digital** ebook ecosystem

**Research date:** 2026-11-20 AEDT. **Scope:** ebook files, metadata, private libraries, actual reading-position sync, offline iOS reading and household requests/approval. No physical-book inventory, book loans or scanning. Audiobook implementation belongs to 2.5.

**Evidence convention:** **Documented** means a dated project-owned source or actual app-store listing was inspected on 2026-11-20, *not* that it was reproduced on our devices. **Unverified** means an integration claim or runtime behaviour awaiting fixture/physical tests. No services were installed, started or changed in HAOS for this research.

## Decision

**Recommend an isolated, opt-in trial of BookOrbit (self-hosted server + official iOS app), without download sources or acquisition automation.** Its AGPLv3 server presently covers all four desired functions within one product: cataloguing, individual-user browser/native reader progress, documented offline download/reconnect, and a built-in **manual household request / approval / fulfilment queue**. The iOS app is available in the Australian App Store and supports free reading/progress sync and up to **seven ebooks / three audiobooks** downloaded; more offline files require optional paid Premium. The published server is FOSS; the App Store client is freemium and we have **not established** a matching FOSS iOS source/licence. Review the project's AGPLv3 **additional terms** before redistribution. [BO-repo] [BO-ios] [BO-requests] [BO-install]

**Strong all-open-source alternative: Komga (MIT) + KMReader for iOS (MIT).** Both projects publish code, and Komga's own November 10 documentation says KMReader supports EPUB/PDF reading, downloadable offline books, persisted offline progress and server reconciliation. Komga serves only **EPUB** as textual ebooks (it also serves comics/PDF; not MOBI/AZW3); requests/approval would remain separate/manual. This is the better fallback if FOSS clients, simple embedded-database operation, or predictable component boundaries matter more than integrated requests. Read progress between different clients is **not guaranteed to be exact inside an EPUB chapter**. [KG-repo] [KG-km] [KM-repo] [KG-formats] [KG-kobo]

**No code to build yet.** First validate the two systems in disposable isolated stacks; only then decide on a new HAOS app. Do not bundle ebooks into the current six-service Jellyfin stack or replace 2.5's BookPlayer/audiobook solution by inference.

## What “sync” must mean

* **OPDS v1/v2** is *catalogue/discovery/download*; it does **not itself** establish that a reader will send its in-book position back to its server. Separate integration is needed: native Komga/BookOrbit API, KOReader progress-sync API, Kobo sync, or one application's own web reader/state database. BookOrbit explicitly separates its OPDS credentials/catalogue from KOReader progress; Komga publishes per-reader progress compatibility. [BO-opds] [KG-opds]
* **EPUB locations are not stable page numbers.** Text can reflow with font/viewport, and format conversion (EPUB→KEPUB), edited files, duplicated editions, different hashes or different client location models can break matching. Accept a *same-file chapter+paragraph/CFI or closest meaningful position*, not a fictitious global numbered page. Explicitly test different font sizes and a repeated-edition import.
* **KOReader works on Kobo/Kindle (supported installs), PocketBook, Android, desktop; not a straightforward native iOS option.** Its sync account/plugin must be configured separately. Komga's guide states Kobo/KOReader EPUB handoffs may reset to **chapter start**, not the precise mid-chapter location. Kavita's KOReader docs warn that automatic syncing can overwrite progress. The iOS app FirstPage can bridge KOReader progress but documents chapter-only precision with Komga/Kavita, exact-file matching and a one-book free-plan limit. [KO-guide] [KG-kobo] [KG-koreader] [KV-koreader] [FP-sync]
* **Offline reading** requires a file actually stored on the device, a queued local position update, then an authenticated rejoin; a cached cover or OPDS catalogue is insufficient. No developer statement establishes last-write/conflicting-device safety for our versions until tested.

## Evidence-based candidate comparison

| Combination | iOS / web and formats | Position-sync path and offline | Requests and identity | Maintenance, costs, deployment | Verdict |
| --- | --- | --- | --- | --- | --- |
| **BookOrbit + official iOS + BookOrbit web** | iOS 26+; EPUB/KEPUB/MOBI/AZW*, FB2/PDF/CB*; built-in web reader | **Documented:** native↔server/web progress, offline edits queue then reconnect; native Kobo/KOReader bidirectional. Per-format/edition precision and conflict tests **unverified**. | **Built in:** title/author/medium metadata search; per-person queue; dedicated `book_request_access` / `manage_book_requests` / `manage_app_settings` permissions; approve/reject; manual file import and close, requester notified. Local/OIDC accounts + library ACL. | Server AGPLv3 + additional terms; 2026-11-11 v3.8.0 release; Postgres/pgvector + app, stated minimum **512 MB free / 1 GB recommended**; native app App Store freemium, 7 offline ebooks free. | **First disposable MVP**, strongest end-to-end fit; app lock-in and Postgres/upgrade burden. [BO-repo] [BO-release] [BO-ios] [BO-requests] [BO-users] [BO-install] |
| **Komga + KMReader iOS + Komga web** | iOS 17+ native SwiftUI, MIT; EPUB, PDF, CBZ/comics; Komga textual ebooks EPUB only | **Documented:** KMReader native server sync, offline book download and later progress upload; Komga web-reader progress; Komga↔Kobo/KOReader EPUB handoffs chapter-level. Native↔web exact location **unverified**. | Per-user roles, library/series restrictions; **no verified native household request/approval workflow** (manual message or separate UI). | Komga MIT, embedded SQLite and JVM; KMReader MIT, active iOS implementation. Komga Q1-2027 major-version break announced (pin 1.x for trial). | **FOSS-first fallback**, weaker acquisition/request UX. [KG-repo] [KG-km] [KM-repo] [KG-users] [KG-upgrade] |
| **Kavita + Kavita web / Komic or FirstPage iOS** | EPUB/PDF/CBZ built-in web; native iOS third-party readers | Web↔web server progress **documented**. KOReader integration documented, but warns automatic progress can roll back. Komic offline and progress are **Komic+ paid**; FirstPage free connects with one-book local limit and chapter-level Komga/Kavita KOReader position. | Multi-user/OIDC, library restrictions; no evidenced built-in book request/approval queue. | Kavita GPLv3 actively released in 2026; optional Kavita+ is for external metadata/social progress, **not** proof of basic cross-device sync; low server footprint. | Useful alternative if browser reading is preferred; iOS precise sync/payment must be tested. [KV-repo] [KV-koreader] [KV-komic] [FP-sync] |
| **Calibre + Calibre-Web Automated (CWA), compatible reader** | Calibre DB/edit/convert + CWA responsive reader/OPDS; readers via downloads/KOReader | Built-in KOReader progress (v4.0.7 changes cross-copy mapping); Kobo sync. Independent iOS app↔web/KOReader exact sync **not established**; separate iOS reader choice is crucial. | Individual permissions/SSO, Calibre ingestion and metadata, but no evidenced family approval queue. | GPLv3; CWA v4.0.7 on 2026-09-27, conversion pipeline and persistent Calibre DB add maintenance. Calibre 9.18 (2026-11-06) mentions serving KOReader sync itself, not proof of iPhone compatibility. | Best for file conversion/Calibre-based power users, not iOS-first MVP. [CWA-repo] [CWA-release] [CW-repo] [Calibre-news] |
| **BookLore (legacy)** | Multi-user web EPUB/PDF/CBZ, OPDS, Kobo/KOReader | Web↔KOReader sync documented; offline web/native iOS **not established**. | BookDrop imports; no verified native approval queue. | AGPLv3 + MariaDB; its own README now says **maintenance mode** and explicitly names **BookOrbit as official actively developed successor**. | **Do not choose for a new deployment** over its maintained successor. [BL-repo] [BL-sync] |
| **Existing Jellyfin Books + BookPlayer (2.5)** | Audiobook-centered iOS BookPlayer/Jellyfin Books; ebook readers not established | 2.5 confirmed server-side user data persists, but BookPlayer Swift requested listings with `enableUserData:false`; **no evidence it reads remote positions back**. No EPUB end-to-end fidelity proof. | Existing Seerr is movie/TV; **not an ebook requester by assumption**. | Zero new ebook server only if validated, but missing proof for core requirement. | **Not sufficient as ebook ecosystem today**; preserve existing audiobook work. [LOCAL-2.5] |

### Reader/app-specific caveats

* **KMReader:** published source and MIT licence; developer docs cover native EPUB reader, download policies (manual/latest/all) and offline progress reconciliation. Check whether App Store distribution changes pricing/feature access, and test identical EPUB between iPhone and Komga web before promising fine-grained location. [KM-repo] [KG-km]
* **BookOrbit iOS:** actual Australian App Store listing promises offline edits stored locally/synced later; free-tier seven ebook offline limit is clarified by developer response; iOS 26+ and server 3.0+ required. App code/licence not verified as FOSS. [BO-ios] [BO-repo]
* **FirstPage:** released iOS/Android reader supports OPDS + KOReader progress, but free plan stores **one** book at a time; chapter-level through Komga/Kavita (KOReader's own server can preserve finer location). [FP-sync] [FP-komga]
* **Panels/ComicVerse/Gutter:** appropriate comic/image readers, not substitutes for a guaranteed prose EPUB experience. Gutter's offline downloads are paid and its source uses **PolyForm Noncommercial**, not OSI open source. [KG-opds] [Gutter-repo]
* **Readium:** an EPUB reader SDK/web publication technology, not a finished multi-user OPDS+progress+requests backend; not justification to write a new reader. [Readium]
* **iBooks/Apple Books, Kindle native, arbitrary OPDS clients:** importing a file may create an isolated reader state; **do not promise self-hosted write-back** without a specific client/server handshake. [FP-sync] [BO-opds]

## Requests: existing prior art, not a new downloader

1. **BookOrbit built-in queue (recommend):** Requester searches provider *metadata* and submits title/author/format/language; can see own requests. Approver sees all, accepts/rejects, and later matches an already-held ebook in Library Dock or existing library to close the request and notify the requester. Its guide explicitly says **no download sources are bundled, and the manual workflow works without any configured source**. Disable auto-approval, auto-acquisition, indexers, trackers, torrent/Usenet and third-party accounts; only approved, legally obtained EPUB fixtures uploaded by the household admin. Already-owned works are marked rather than requested again. Test same-work/different-edition and different-medium dedup. [BO-requests]
2. **SeerrNG ≠ current Seerr:** an independently maintained *fork* advertised BookOrbit book request integration in v3.72.29 on **2026-11-10**, including linked approval/import status. Its service-credential identity is **not the individual SeerrNG user** without separate matching, which violates our default per-user attribution expectation. Do **not** switch fork or connect it at MVP; BookOrbit's queue is adequate. There is no verified book flow in the existing mainline Seerr integration. [SNG-release] [SNG-services]
3. **Readarr** formally retired and GitHub repository archived **2025-06-27**. Not a credible new foundation. Shelfmark (active search/download hub) and Bindery/other Readarr successors emphasize acquisition from configured third-party sources, not the required minimal approval-only workflow; defer entirely, given legal/security boundary. [Readarr] [Shelfmark]
4. A minimal standalone request form is a **future fallback only** if the winning ebook server proves unsatisfactory; needs authenticated requester mapping, duplicate handling, owner/moderator permissions, moderation, notification and manual fulfilment — not an anonymous form invoking an admin API.

## Proposed HAOS integration and security contract (design only)

* **Opt-in separate HAOS app**, independently pinned to a reviewed BookOrbit image digest and compatible Postgres image/version, rather than embedding in Jellyfin/Seerr/Sonarr/Radarr/Prowlarr/qBittorrent. Keep both database and ebook files on persistent volumes. Avoid ports/credentials/restart coupling with the six-service stack. First prove container/arch viability in an **isolated Docker/Nix capable host**; DawnHA Dev Shell cannot build/run Docker/Nix, and `/media` in its container is unmounted.
* Proposed media folder: `/media/media-stack/ebooks/` (separate from 2.5's `/media/media-stack/audiobooks/`), split `library/` and controlled `inbox/`; no writes to existing Jellyfin Books or folder rescans. Need to verify HAOS Supervisor mapping/permissions; **not an established path contract**. Persist separately the app state, PG data/WAL, covers and metadata. Never mount the existing `/media` root writable unnecessarily. First trial can mount ebook library read-only and use controlled admin copy/import to avoid accidental rename; full Library Dock/manual fulfilment requires scoped write permission after review.
* **Native iOS OPDS/BookOrbit login requires a directly reachable origin; HA ingress alone is not a general native-client endpoint.** Use HTTPS via an approved reverse proxy, local/Tailscale first, no new public exposure or Funnel. Test iOS local vs remote, certificate verification and native app background resync. No secrets/API keys in browser URL, ingress fragments or Git. OIDC/SSO available but not equal to existing HA→Jellyfin link; prefer dedicated BookOrbit per-person accounts for first test. Validate OIDC subject/link stability with 2.2 before automating account provisioning. Never map a browser-supplied username to another household member.
* **Least privilege:** two real non-admin test identities; distinct library ACL and independent progress/notes. Requesters get `book_request_access`; approver gets only `manage_book_requests`; only a separate app admin can set acquisition/provider credentials (`manage_app_settings`). Test forbidden source config, file browse, request cancel, other-person requests, metadata edits and direct API/OPDS with all credentials. Use separate per-device OPDS credentials and revoke independently if needed. [BO-users] [BO-opds] [BO-requests]
* **Backups:** coordinated snapshot/dump of Postgres, app configuration/state, actual ebook files and controlled inbox; verify full stop/start, restore at pinned versions, and schema migration/rollback. Postgres 16→18 requires `pg_dump`/restore (cannot simply reuse old datadir), per BookOrbit's install guide. Don't confuse HAOS add-on backup with complete `/media` file backup. [BO-install]
* **Resource limits:** BookOrbit documentation says 1 core minimum, 512 MB free RAM / 1 GB recommended, ~50 MB app files **excluding library/database/media**; real Raspberry Pi/HAOS CPU/RAM and indexing/metadata footprint unmeasured. Do not assume 2048 MB default Node heap represents idle consumption. Compare Komga's JVM memory and SQLite as lower-complexity alternative after measurement. [BO-install]
* **Licence/update:** server AGPLv3 with upstream additional terms; do not repackage or publicly release until terms and image provenance have been reviewed. Pin digest, check architecture (`aarch64` and `amd64`) and SBOM/vulnerability status, test DB schema migrations, fail-closed config, graceful stop and offline recovery. No unreviewed `latest` tags or automatic upgrades. [BO-repo] [BO-install]

## Disposable validation plan / acceptance gates

**Phase A — frozen sources, no production access:** choose BookOrbit `v3.8.0` (2026-11-11) *only as a proposed trial pin*, capture exact tested Git/tag/image digests + dependency licences; choose current 1.x Komga + identified KMReader App Store release. Run offline/static config checks, image architecture and base dependencies on disposable Docker/Nix host. No credentials/files from live HAOS. Create synthetic **public-domain** EPUB with 3 long chapters, embedded cover and deterministic unique paragraph markers; add second edition with changed file hash; small accessible PDF (5 pages), CBZ (5 images), corrupt EPUB and intentional duplicate. Two invented household accounts A/B with two libraries and denied cases.

**Phase B — actual readers, no HAOS changes:**

| Gate | Steps (record versions, device, HTTP/server evidence) | Pass criteria |
| --- | --- | --- |
| 1. Import/catalogue | Import EPUB/PDF/CBZ via controlled inbox; enrich against Open Library or manual metadata; import duplicate ISBN/edition and malformed EPUB. | Exact title/author/format, no loss or silent overwrites; recoverable metadata; unknown/corrupt held for review. |
| 2. **iOS→web→iPad sync** | Account A read a long EPUB to a specific middle-chapter *paragraph* on iPhone; quit; resume in Safari web then on iPad with different font/viewport; reverse direction. | Same exact paragraph or documented bounded fallback, stable after restart; log client location (CFI/chapter/offset) rather than page number alone. |
| 3. **Offline/reconnect conflict** | Download on iPhone, sever server/network, advance several pages and force-close/reopen; independently advance web/iPad, reconnect phone. | Offline file fully readable; queued progress survives app termination; deterministic conflict prompt/policy; **no silent rollback** to older position. Test multiple cycles and airplane mode. |
| 4. PDF/comics/formats | Repeat sequential page resume in PDF and CBZ; repeat EPUB after KEPUB conversion / changed file hash. | Page index exact when supported; no cross-edition misassociation; explicit unsupported sync if not. |
| 5. Identity and revocation | A/B read same title independently; B denied A-only library; logout/disable A, revoke OPDS credential, attempt stale native token/API/OPDS download; test offline cached copies. | Server denies further access after revocation; progress/annotations isolated; **local already-downloaded files cannot be assumed remotely erased** and documented as residual risk. |
| 6. Requests/manual fulfilment | B requests absent title/author/EPUB; duplicate request and existing-title attempt; A approves, rejects, imports a lawful public-domain EPUB, manually marks fulfilled and observes notification; negative auth and no provider config. | Correct requester and moderator attribution, dedupe, statuses/notifications and file-to-request matching; no indexer/download-client traffic; no unauthorized approve/fulfil. |
| 7. Durability/rollback | Snapshot DB+app config+ebooks; restart server twice, then restore a clean pinned version in new isolated volume; simulate unsupported DB migration. | All ebook files and A/B read positions/requests persist; restore is testable; incompatible migration prevents startup rather than overwriting. |
| 8. Resource/security | Run two readers/import scan; sample RSS/CPU/disk growth, HTTPS/OIDC direct login, API access, response to malformed tokens; inspect outbound endpoints. | Acceptable headroom on target architecture (budget to be set from actual host telemetry); no accidental public exposure/secret logging and strict per-user access. |

**Decision gate:** If BookOrbit passes exact EPUB iOS→web↔iPad and offline reconciliation, requests and ACLs, and fits HAOS resources with manageable release/licensing constraints, draft a separate opt-in HAOS app for approval. If its closed/freemium iOS client or progress accuracy fails, trial Komga+MIT KMReader; assess a *minimal* standalone request UI only if truly necessary. Do **not** report source promises as observed client tests. 2.5's independent BookPlayer cross-device evidence must remain separate.

## Sources (primary unless explicitly marked)

All accessed 2026-11-20; dates below denote upstream publication/release when visible, not independent test dates.

- [BO-repo] BookOrbit source, AGPLv3 plus additional terms, formats, API compatibility, native sync: https://github.com/bookorbit/bookorbit (read 2026-11-20).
- [BO-release] BookOrbit release **v3.8.0, 2026-11-11**: https://github.com/bookorbit/bookorbit/releases .
- [BO-ios] AU App Store BookOrbit, offline queue, limits/pricing, official developer response, current 2026: https://apps.apple.com/au/app/bookorbit-the-official-app/id6811807346 .
- [BO-requests] BookOrbit book requests/permissions/manual closing/no sources (labelled Beta): https://bookorbit.app/book-requests/ .
- [BO-users] BookOrbit per-user permissions: https://bookorbit.app/users/ .
- [BO-opds] BookOrbit OPDS vs KOReader Sync, per-app/device credentials and revocation: https://bookorbit.app/opds .
- [BO-install] BookOrbit Compose+Postgres resources, secrets, schema migration: https://bookorbit.app/installation .
- [BL-repo] BookLore README **maintenance mode**, BookOrbit announced as successor: https://github.com/booklore-app/BookLore .
- [BL-sync] BookLore KOReader ↔ browser CFI/XPointer docs: https://github.com/booklore-app/booklore-docs/blob/master/docs/integration/koreader.md .
- [KG-repo] Komga MIT / OPDS / Kobo / KOReader: https://github.com/gotson/komga .
- [KG-formats] Komga EPUB-only prose book support: https://komga.org/blog/ (EPUB 1.8.0 2023-11-29; progress 1.9.0 2023-12-15).
- [KG-km] Komga's KMReader offline/progress docs **2026-11-10**: https://komga.org/docs/guides/kmreader/ .
- [KM-repo] KMReader SwiftUI MIT source and iOS/web features: https://github.com/kmworks/kmreader .
- [KG-users] Komga per-user roles and library restrictions **2026-11-10**: https://komga.org/docs/guides/user-accounts/ .
- [KG-opds] Komga per-reader compatibility, OPDS v1/v2 **2026-11-10**: https://komga.org/docs/guides/opds/ .
- [KG-kobo] Komga Kobo sync warning on mid-chapter loss: https://komga.org/docs/guides/kobo/ .
- [KG-koreader] Komga KOReader same warning: https://komga.org/docs/guides/koreader/ .
- [KG-upgrade] Komga **2026-10-30** version 2.0.0/Java 25 compatibility warning: https://komga.org/blog/ .
- [KV-repo] Kavita GPLv3, readers/user management and optional Kavita+ distinction: https://github.com/Kareadita/Kavita and https://www.kavitareader.com/ .
- [KV-koreader] Kavita KOReader setup, rollback warning **2026-11-02**: https://wiki.kavitareader.com/guides/3rdparty/koreader/ .
- [KV-komic] Kavita Komic free/paid iOS offline and progress **2026-11-02**: https://wiki.kavitareader.com/guides/3rdparty/komic/ .
- [FP-sync] FirstPage iOS + KOReader sync/caveats **2026-11-15**: https://tryfirstpage.app/features/koreader-sync/ .
- [FP-komga] FirstPage iOS Komga, one-book free plan, chapter-only: https://tryfirstpage.app/features/komga/ .
- [CWA-repo] Calibre-Web Automated GPLv3 + KOReader workflow: https://github.com/crocodilestick/Calibre-Web-Automated .
- [CWA-release] CWA **v4.0.7, 2026-09-27**, per-Calibre-book progress mapping: https://github.com/crocodilestick/Calibre-Web-Automated/releases .
- [CW-repo] Calibre-Web OPDS/Kobo/browser/SSO: https://github.com/janeczku/calibre-web .
- [Calibre-news] Calibre **9.18, 2026-11-06**, KOReader progress sync server: https://status.calibre-ebook.com/whats-new (search-index evidence; direct page timed out; **lower confidence**).
- [KO-guide] KOReader guide, supported devices and progress plugin: https://koreader.rocks/user_guide/ .
- [Gutter-repo] Gutter PolyForm Noncommercial and paid offline downloads: https://github.com/rthaines211/gutter .
- [Readium] Readium toolkits (SDK, not integrated household backend): https://readium.org/ .
- [Readarr] Readarr's **2025-06-27** archived retirement announcement: https://github.com/Readarr/Readarr .
- [SNG-release] SeerrNG **2026-11-10** release, BookOrbit support: https://github.com/snapetech-org/seerrng/releases .
- [SNG-services] SeerrNG BookOrbit service account attribution caveat: https://github.com/snapetech-org/seerrng/blob/main/docs/using-seerr/settings/services.md .
- [Shelfmark] Shelfmark description (secondary index; reject automation scope): https://www.willet.dev/p/calibrain/shelfmark .
- [LOCAL-2.5] `git show dawnha/work/media-books:docs/media-stack/parallel-2026-11-19/workers/books/STATUS.md` (read 2026-11-20); BookPlayer Swift progress `updateItemUserData` without proven remote resume.

<!-- Link definitions intentionally separate from evidence legend. -->
[BO-repo]: https://github.com/bookorbit/bookorbit
[BO-release]: https://github.com/bookorbit/bookorbit/releases
[BO-ios]: https://apps.apple.com/au/app/bookorbit-the-official-app/id6811807346
[BO-requests]: https://bookorbit.app/book-requests/
[BO-users]: https://bookorbit.app/users/
[BO-opds]: https://bookorbit.app/opds
[BO-install]: https://bookorbit.app/installation
[BL-repo]: https://github.com/booklore-app/BookLore
[BL-sync]: https://github.com/booklore-app/booklore-docs/blob/master/docs/integration/koreader.md
[KG-repo]: https://github.com/gotson/komga
[KG-formats]: https://komga.org/blog/
[KG-km]: https://komga.org/docs/guides/kmreader/
[KM-repo]: https://github.com/kmworks/kmreader
[KG-users]: https://komga.org/docs/guides/user-accounts/
[KG-opds]: https://komga.org/docs/guides/opds/
[KG-kobo]: https://komga.org/docs/guides/kobo/
[KG-koreader]: https://komga.org/docs/guides/koreader/
[KG-upgrade]: https://komga.org/blog/
[KV-repo]: https://github.com/Kareadita/Kavita
[KV-koreader]: https://wiki.kavitareader.com/guides/3rdparty/koreader/
[KV-komic]: https://wiki.kavitareader.com/guides/3rdparty/komic/
[FP-sync]: https://tryfirstpage.app/features/koreader-sync/
[FP-komga]: https://tryfirstpage.app/features/komga/
[CWA-repo]: https://github.com/crocodilestick/Calibre-Web-Automated
[CWA-release]: https://github.com/crocodilestick/Calibre-Web-Automated/releases
[CW-repo]: https://github.com/janeczku/calibre-web
[Calibre-news]: https://status.calibre-ebook.com/whats-new
[KO-guide]: https://koreader.rocks/user_guide/
[Gutter-repo]: https://github.com/rthaines211/gutter
[Readium]: https://readium.org/
[Readarr]: https://github.com/Readarr/Readarr
[SNG-release]: https://github.com/snapetech-org/seerrng/releases
[SNG-services]: https://github.com/snapetech-org/seerrng/blob/main/docs/using-seerr/settings/services.md
[Shelfmark]: https://www.willet.dev/p/calibrain/shelfmark
