# Media Stack 2.7 — Ebooks: digital library, progress sync and requests

Created: 2026-11-20 18:07 AEDT
Research owner: Media Stack 2.7 — Ebooks
Worktree: /data/workspace/haos-media-ebooks
Branch: work/media-ebooks
Push remote: dawnha (/data/workspace/git-remotes/ha-openai-tunnel.git)
Read coordinator outbox: docs/media-stack/parallel-2026-11-19/COORDINATOR-OUTBOX.md (latest at dawnha/work/media-integration-2026-11-19).

## Objective

Investigate a practical **self-hosted digital ebook ecosystem** for the HAOS Media Stack:
library management, metadata, searching, ebook files, per-person reader libraries,
cross-device **last-read page/position/progress synchronization**, offline reading,
and a household-facing **book request / approval / fulfilment** workflow.

**Explicitly excluded:** physical books, bookshelves or home-library inventory,
paper-book loans, barcode-scanning a physical collection or physical borrowing.
Also out of scope: audiobook implementation, which 2.5 owns; you may examine
ebook/audiobook coexistence and shared catalogues only as a comparison.

## Investigation priorities

1. **Research current prior art before proposing builds.** Check active maintenance,
   recent releases, licensing, supported formats, real installed reader compatibility,
   multi-user security and performance: e.g. Kavita, Komga, Calibre + Calibre-Web
   (and Calibre-Web Automated), Booklore, Shelfmark, KOReader/OPDS, Readium-based
   readers and relevant iOS apps. Treat examples as candidates to verify, not
   commitments. Evaluate whether adding anything beyond Jellyfin Books is justified.
2. Distinguish server-side cataloguing/OPDS file delivery from **real two-way
   reading-position sync**. Verify the exact clients, device types and mechanisms
   that preserve chapter/page/percent across iPhone/iPad, web and optionally
   Kobo/Kindle/Android. Note EPUB/PDF/CBZ differences, offline read/reconnect,
   notes/bookmarks/annotations only if demonstrably supported. iOS is priority.
3. Explore requests: user-submitted title/author/format requests, duplicates,
   approval queue, status/notifications, trusted import/metadata matching and
   legal acquisition paths. Examine existing request systems/Readarr alternatives
   and their current maintenance status. **Do not assume Seerr supports ebooks.**
   No piracy sources, third-party download automation or account integrations
   without explicit later permission.
4. Review security/HAOS architecture: user identity and private libraries,
   access via HA ingress vs direct OPDS/native clients, authentication,
   safe storage paths under /media/media-stack, backup/rollback, resource footprint
   and low-maintenance onboarding. Decide whether a separate opt-in app is safer
   than adding another dependency to the existing six-service stack.
5. Compare **at least two credible end-to-end combinations** with a concise matrix
   (server, iOS/web reader, sync fidelity, requests, security, deployment burden,
   ongoing maintenance). Prefer existing open-source software and stable protocols.
6. Produce a recommended MVP and practical acceptance-test plan using
   disposable fixtures: two household users, two devices, offline page advancement,
   reboot/resync, import/metadata, access revocation and request approval.

## Deliverables

Write the research report in docs/media-stack/parallel-2026-11-20/ebooks-research.md,
with dated primary-source links and clearly separated verified vs untested claims.
Write interfaces or support needs to
docs/media-stack/parallel-2026-11-19/workers/ebooks/MESSAGES.md.
Keep its STATUS.md concise and current. Commit and push work/media-ebooks to dawnha;
do not modify sibling worker branches, coordinator branch or cross-project board.
If prototyping is justified, keep it **offline/disposable** and do not modify
the running Jellyfin/HAOS installation.

## Boundary

Research first, **no releases, live changes, direct device changes or production
implementation** without an explicit follow-up decision. No Docker/Nix assumed in
DawnHA Dev Shell. Coordinate with 2.5 for shared Books/catalogue questions and 2.2
for per-person SSO, but keep their existing ownership intact.
