# 3.2 — Client Acceptance handoff (deferred)

Do not create an active client session until isolated server preview
works or user separately authorizes physical-device testing.
It combines 2.4 Samsung Tizen and 2.5 BookPlayer/audiobooks.
Digital ebooks 2.7 stays independent.

Samsung QA75Q70AAWXXY / Q70A 2021, Tizen 6.0: Australian
Samsung Store had no Jellyfin. Offline community WGT and
Apps2Samsung v3.3.1 staging have payload digests validated
(1,250 author and 1,251 distributor SHA-512 references).
Signature chain, canonical #prop signatures, bundled Web JS source
and TV firmware playback capability remain UNVERIFIED.
Exact pinned WGT SHA256
9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386
and CLI SHA256
385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375
See media_stack/experiments/tizen/SIDELOAD.md. Favor vanilla
client. No developer mode, TV install, public port 8096 or
hardware changes without explicit consent.

Audiobooks: opt-in Jellyfin Books/Audiobooks mapping works in
host fixtures; historical disposable Jellyfin 12.4 tests included
Quick Connect, M4B/MP3 chapters, per-user download/progress and
restart. BookPlayer Swift at ef291a7 lists with
enableUserData:false and writes via updateItemUserData: proof
of upload, NOT proof of downloading prior remote positions.
Physically test iPhone/iPad cross-device resume, offline
downloads, chapter grouping, personal access isolation and
CarPlay/Watch if relevant. The no-silent-deferral release policy
requires explicit user decision on unresolved client limitations.

Owners: 3.0 provides isolated runnable server + go/no-go;
3.1 provides identity API/session contracts; 3.2 tests real
clients and reports exact versions/observations. Keep media
and source data untouched until authorized.
