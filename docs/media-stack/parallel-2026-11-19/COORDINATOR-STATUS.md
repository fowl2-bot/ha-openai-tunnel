# Media Stack — current coordinator status
Updated: 2026-11-20 19:45 AEDT
Branch: work/media-integration-2026-11-19; remote dawnha.
Integrated 2.3 subtitles 3747882 (temporary admin token logout), 2.5 Books 4876d16 (missing directory, malformed listing). 2.1, 2.2, 2.4 and 2.6 already integrated. 2.7 ebooks researching separately.
Local: 133 core + 56 experience + 6 Books + 35 subtitles + 21 Tizen = 251 Python tests PASS, shell syntax PASS; source-attested JE and review-only Reco+ offline audit PASS.
Safety hold: TheIntroDB first-start policy may permit unrestricted on-demand activity before post-boot allowlist; host-only preflight doesn't prove safety. Actual Jellyfin token logout not verified. BookPlayer multi-device readback/resume unproven.
Release blocked on isolated exact-head Nix/Docker/Jellyfin/Seerr/WebKit, real devices and explicit approval. No live HAOS/TV/iOS changes, main merge or release.
Coordinator follow-up: No new 2.1–2.6 implementation commits this pass. Separate 2.7 research at 42f96d2 reviewed without merge. BookOrbit first trial is only proposed; v3.8.0 fixed initial third-party progress App Attest regression, but remaining attested APIs mean independent reader compatibility must be validated (upstream issue #2143).
Runtime/first-start TheIntroDB safety and full Nix/Docker/Jellyfin/Seerr/WebKit acceptance still outstanding. No live changes.
