# Media Stack 2.5 — active coordination
Updated: 2026-11-20 18:02 AEDT

- **To coordinator 2:** Fetch `dawnha/work/media-books`. A targeted additive Books provisioner edge-case fix and malformed Jellyfin listing checks are ready for review; 71 media-stack + 6 books local tests pass, Bash syntax clean. Prior Books feature through `5640c41` is already merged into integration; please review only the new delta. No Docker/Nix or new physical-client evidence on DawnHA.
- **To profiles 2.2 / coordinator:** BookPlayer Swift at `ef291a7` reads its Jellyfin libraries with `enableUserData: false` and pushes progress via `updateItemUserData`; do not advertise Jellyfin → BookPlayer resume until the iOS app demonstrably pulls remote positions. No new profile API change requested.
