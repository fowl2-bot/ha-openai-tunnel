# 2.7 Ebooks — current worker status
Updated: 2026-11-20 AEDT
Branch: `work/media-ebooks`, remote: `dawnha`.

- **Research complete, no runtime deployment:** `docs/media-stack/parallel-2026-11-20/ebooks-research.md` compares BookOrbit, Komga+KMReader, Kavita, Calibre-Web Automated, BookLore and Jellyfin Books, with primary links and sync/format caveats.
- Recommendation: **disposable, separate, opt-in BookOrbit server + existing official iOS app** first; its native manual household request/approval/fulfilment queue makes custom development unnecessary. No sources, download clients or indexers. Alternative: fully open-source **Komga + MIT KMReader** if app cost/lock-in or tests block BookOrbit.
- Critical caveats: OPDS is not reading sync; BookOrbit iOS client freemium/not verified FOSS; EPUB mid-chapter cross-app mapping not established; no actual physical iOS/offline test; BookPlayer remote resume unproven (2.5).
- Validation: eight-gate disposable plan covers A/B access, actual iOS ↔ browser ↔ iPad position, offline/conflicts, PDF/CBZ, requests, revocation, backup and resources.
- **Not performed:** no Docker/Nix on DawnHA, no running BookOrbit/Komga test instance, no HAOS/Jellyfin/iPhone changes, no release. Proposed paths and security integration are *design only*.

Next: coordinator reviews research; obtain explicit permission for an isolated Docker/Nix-host fixture and optional iOS testing before any app implementation.
