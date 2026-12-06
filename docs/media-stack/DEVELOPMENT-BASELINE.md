# Development baseline — 2026-12-03 (Orch #562)

The operator authorized consolidating all media branches into main as an unreleased development baseline, with remaining issues resolved sequentially. Main is **not a release approval**. No installation, version bump, production configuration change or hardware acceptance is implied.

- Merge ancestry includes the 2.x coordinator, 3.0 release, 3.1 identity, six specialist handoffs, 2.7 ebook research, and older onboarding/sidebar/preview heads. The old onboarding and sidebar code is superseded by the newer per-profile implementation; the old preview version is not restored.
- Preserve the previously reviewed v3 runner runbook and local-app staging files. Seerr role 176 is the approved candidate; automatic import remains disabled, including the old apply CLI. The replacement native acceptance script requires explicit disposable opt-in; the retired Docker launcher still refuses before doing work. Browser Seerr remains HTTP 503.
- Retain historical GHCR workflow source, but disable its publish jobs and automatic workflow-run triggers. No use of the suspended GitHub account. Local-first delivery still requires a reviewed local build/install plan.
- Host regression: 479 tests passed after conflict resolution (138 core, 279 experience, 6 books, 35 subtitles, 21 Tizen); plugin source and bundle audit passed. Pinned TheIntroDB patch contains upstream diff-context whitespace; do not rewrite it (digest attested).
- ISSUE-13 and ISSUE-14 remain open. Full exact-head six-service Nix/OCI build, native Seerr three-session acceptance, HA ingress/WebKit, actual TV/iOS, backup/restore and rollback are outstanding. Bonfire, Seerr and profile-picker candidates are not automatically enabled. Ebooks remain research-only.
- Historical status and coordination docs preserve their original evidence and are not current ownership instructions. This baseline supersedes their separate branch ownership. Further work should use small Orch workspaces based on main.

## Accepted build baseline drift guard

`media_stack/build-baseline.json` pins the sha256 of every tracked media input under `media_stack/` and `media_stack_sso/` at the accepted evidence commit `5c437ff36a9b6ad122f25af13500b6ee2b04aee3` (suite-3 native PASS, images smoke_tested=true). Hashes come from Git blob objects, not the working tree. The guard's three files are not inputs.

`media_stack/test_build_baseline.py` runs in the host suite and in `media_stack/local-ci.sh`. It fails with the names of every changed, added and removed input. It is hermetic and skips only outside a Git worktree. Check manually with:

    python3 media_stack/build_baseline.py --check           # working tree
    python3 media_stack/build_baseline.py --check --rev REV  # a Git revision

Any change to a guarded input invalidates the accepted evidence until rebaselined:

1. Rebuild both Nix images (`mediaImage` and `ssoPrototypeImage`).
2. Re-record suites 1/2/3 evidence.
3. Run `python3 media_stack/build_baseline.py --update`. It records HEAD as `baseline_commit`. Pass `--baseline-commit EVIDENCE_COMMIT` when the evidence commit is not HEAD.
4. Review the manifest diff before committing.

Do not edit the manifest by hand or weaken the test to pass on a mismatch. Editing `media_stack/LOCAL-BUILD.md` or any other file under `media_stack/` also triggers this obligation, so this guide lives here rather than in that file.
