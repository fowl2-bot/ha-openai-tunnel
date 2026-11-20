# Media Stack 2.5 — current status
Updated: 2026-11-20 18:02 AEDT
Branch: `work/media-books`; remote: `dawnha` (`/data/workspace/git-remotes/ha-openai-tunnel.git`)

- Prior tested preview BookPlayer/Books work through `5640c41` is already an ancestor of the coordinator integration branch. Existing validation: pinned disposable Jellyfin 12.4 Quick Connect, M4B/MP3 chapters/authenticated downloads, two individual profiles and distinct progress surviving full server restart, plus packaged six-service SSO image and simulated WebKit (historical CI before GitHub suspension).
- Current host-only regression: 71 media-stack tests + 6 books contract tests PASS; Bash syntax and whitespace checks PASS. No Nix, Docker, ffmpeg or physical iOS runtime on DawnHA. No new actual HAOS/Jellyfin/iPhone runtime test claimed.
- This update fixes the previously unhandled exact-match library / deleted-empty-folder case: recreate only the missing persistent `audiobooks/` directory, preserving Jellyfin mapping without modifying media or triggering a scan. Both first and follow-up Jellyfin virtual-folder responses are validated; malformed listings fail closed. Added three regression tests.
- Upstream BookPlayer inspected at `ef291a7` (2026-11-13): Jellyfin listing calls request `enableUserData: false`; progress writes use `updateItemUserData`. **No proof the iOS app reads Jellyfin progress back**. Server-side per-user persistence is not evidence of BookPlayer cross-device resume. Multi-MP3 grouping, actual offline playback, iPhone/CarPlay/Watch remain unverified.
- No live HAOS/iOS changes, no release, no GitHub Actions. Existing draft PR links are historical; local Git only.

Next: Coordinator reviews the narrow Books follow-up, integrates on `work/media-integration-2026-11-19` if desired and runs local regression suites. Physical iOS and full isolated Jellyfin/Nix/Docker acceptance remain separate release gates.
