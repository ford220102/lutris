# Lutris QA / Repair Status Register

Last verified: 2026-12-24 (UTC) against fork `ford220102/lutris` and upstream `lutris/lutris`.

This is an internal fork QA register. It is intentionally **not** part of any upstream PR or official Lutris issue report. Status values use: TODO, IN PROGRESS, REPRODUCED, FIX IMPLEMENTED, TESTING, PASS, WARN, FAIL, REVIEW PENDING, BLOCKED, READY FOR REVIEW, UPSTREAM MERGED.

Rule: local tests run with stubs/shims are explicitly labelled and are never counted as full dependency or GUI validation. Clean GitHub Actions results on the exact commit are the authoritative validation evidence.

## 1. Environment and worktree safety

| Item | Location | State | Notes |
|---|---|---|---|
| Main fork worktree | `/home/ford22/lutris` | WARN (preserved) | Branch `master` at `833d15bb2` tracking `origin/master`. Staged `lutris.code-workspace` (61 insertions) preserved untouched; not committed. |
| Permanent PR #34 worktree | `/home/ford22/lutris-worktrees/pr34-repair` | PASS | Branch `work/pr34-repair`, tracks `origin/p0-steam-incomplete-scan-6890`, head `316dec83f`. Linked to main `.git`. |
| Permanent PR #10 worktree | `/home/ford22/lutris-worktrees/pr10-node24` | PASS | Branch `fix/node24-all-workflows`, head `889b3b555`. Linked to main `.git`. |
| QA register worktree | `/home/ford22/lutris-worktrees/qa-status` | PASS | Branch `quality/qa-status-20261224`. |
| Temporary PR #34 worktree | `/tmp/opencode/pr34` | REMOVED | Removed after recreating permanent worktree; no code remains only in `/tmp`. |
| Pre-existing worktrees | `/home/ford22/lutris-*` (audit, preview, validation, wine-log) | PASS (untouched) | Not modified; `.git/worktrees` prunable entries for old `/tmp` paths left untouched. |
| Local WebKit shim | `/tmp/opencode/stub/sitecustomize.py` | WARN (local only) | Host lacks WebKit 6.0 typelib. Stub mocks `WebConnectDialog` import. Not committed; no global `PYTHONPATH`/`VIRTUAL_ENV`. Only active when explicitly prepended. |

## 2. Fork PRs and active work

| Repo | PR/Issue | Priority | Status | Branch / SHA | Problem / change | Validation / review |
|---|---|---|---|---|---|---|
| fork | #34 (draft, base `milestone-upstream-base-20261224-mupen`) | P0 | REVIEW PENDING | `p0-steam-incomplete-scan-6890` @ `316dec83fd8104b286bcf4d793d43b486d81f2e6` | Prevent Steam library scan from removing configs/shortcuts when libraries unavailable/incomplete. Retains readable imports, reports `ServiceReloadIncomplete`, validates VDF/ACF completeness, device/inode identities, config read failures, missing compat paths, manifest-listing race before cleanup, and finishes uninstall+delete after duplicate uninstall starts. | **PASS (clean CI):** push run [51533720220](https://github.com/ford220102/lutris/actions/runs/51533720220) and PR run [51533728552](https://github.com/ford220102/lutris/actions/runs/51533728552), all 6 jobs each on exact head `316dec83f` (Syntax 3.10, Mypy, Translation files, Annotation, Ruff, UnitTest). Local focused: 70 tests in 6 modules passed **with explicit WebKit stub caveat**; Ruff check/format passed on changed files. **CodeRabbit:** old review on `8620332`; re-review requested, pending. |
| fork | #10 (open, base `master`) | P1 | READY FOR REVIEW | `fix/node24-all-workflows` @ `889b3b5556f79d8c8b927a9fa831ba8180f523f9` | All workflow actions pinned to verified Node 24 releases (`checkout` v7.0.1, `setup-python` v7.1.0, `upload-artifact` v7.0.2), least-privilege permissions, `persist-credentials: false`, apt noninteractive/update fixes, pip cache in mypy/unit-test jobs, general `.coderabbit.yaml` (assertive, auto-review enabled, drafts true, all base branches). Existing Python 3.10–3.13 matrix, test gates and release triggers preserved. | **PASS (clean CI):** static PR run [51533720334](https://github.com/ford220102/lutris/actions/runs/51533720334) and push run [51533730267](https://github.com/ford220102/lutris/actions/runs/51533730267) all 6 jobs each PASS; daily quality run [51533730300](https://github.com/ford220102/lutris/actions/runs/51533730300) all 11 jobs PASS (Python 3.10–3.14 + arch/fedora/debian/ubuntu). YAML parse PASS, no unpinned `@v` action refs remain. CodeRabbit check skipped on branch because config is not yet on default branch; manual review request pending/optional. |
| fork | #33, #32, #31, #30, #29, #28, #27, #26–#15, #13–#4 | various | REVIEW PENDING (not audited in this pass) | existing head SHAs | Pre-existing open drafts/PRs from DOT/previous sessions left untouched. | No new validation in this pass; do not duplicate. |
| fork | #11, #12, #13 | Steam/WebKit/po | REVIEW PENDING (existing) | existing head SHAs | Pre-existing audit chain; not modified. | Existing checks/status need separate review; no duplicate work created. |
| fork branch (DOT/other session) | `qualify-6849-devcontainer-runtime-20261224` | P1 (PR #6849) | PASS (qualification branch) / REVIEW PENDING upstream | `9e10e6c952cfe74ef2e222922b85068edc8d42ed` | Devcontainer configuration addressing maintainer requests: default headless Codespaces + `linux-gui` profile (Wayland/X11 forwarding), `.venv` on PATH, `make install-hooks`, pyproject deps, GTK4/WebKit6.0; qualification workflow `.github/workflows/devcontainer-qualification-6849.yml`; GTK settings portal/SVG support added. | Clean CI: Static Analysis run [51529189465](https://github.com/ford220102/lutris/actions/runs/51529189465) PASS; Devcontainer qualification 6849 run [51529189453](https://github.com/ford220102/lutris/actions/runs/51529189453) PASS. Predecessor `a331c4f61` Static Analysis run 51524524159 PASS. Not pushed to upstream PR #6849: requires confirmation before updating official PR branch; do not duplicate this work. |
| fork branch (DOT/other session) | `qualify-static-ci-node24-20261224` | P1 (CI/CodeRabbit) | PASS (qualification branch) | `0d4fc0e4e` | Node24 static workflow qualification + general assertive CodeRabbit config. Overlaps fork PR #10 (which consolidates Node24, permissions, persist-credentials, cache and general CodeRabbit config on master). | Static Analysis runs 51530496629 and 51530186066 PASS. Do not create competing duplicate PR; PR #10 is the canonical fork PR. |

### Other recently observed DOT/upstream-linked branches (verified via CI list; not modified)

- `fix-vulkan-wow64` @ `2916a66ae` (upstream #6850), `fix/webconnect-callback-order-upstream` @ `ad57f61cb` (upstream #7083), `fix/gtk4-tray-active-host` @ `455fc139e` (upstream #7092): all have upstream PR heads matching these SHAs and Static Analysis runs 51525067028 / 51525034598 / 51525033952 PASS; upstream checks are 6/6 SUCCESS. Already tracked above; no duplicate work created.
- `.devcontainer` is absent from fork `master` (`833d15bb2`); its implementation lives on the DOT qualification branch above and upstream PR #6849 head `e19877a2b`. Do not treat `/home/ford22/lutris/.devcontainer` as an existing main-worktree path until PR #6849 or a fork integration lands.

## 3. Upstream PRs and issue #6890

| Repo | PR/Issue | State | Head SHA | Checks | Notes / remaining risk |
|---|---|---|---|---|---|
| upstream | #6852 | OPEN, MERGEABLE/CLEAN | `0160167fbe529a315d87ad385f423aadd5779e18` | 6/6 SUCCESS | Maintainer comment (2026-12-12) rejects current approach ("I don't think we can take this approach"; bundle path issue). WARN – needs redesign/coordination before any upstream update; no new upstream PR created. |
| upstream | #6850 | OPEN, MERGEABLE/CLEAN | `2916a66ae0f53d90884191069dde7c01a3d519a9` | 6/6 SUCCESS | READY FOR REVIEW on CI; upstream decision pending. |
| upstream | #7083 | OPEN draft, MERGEABLE/CLEAN | `ad57f61cbb22fe12db191ecf578d48f3228022d9` | 6/6 SUCCESS | Draft; review pending. |
| upstream | #7092 | OPEN draft, MERGEABLE/CLEAN | `455fc139e58df739a0bb2e0739546f5d058dec6d` | 6/6 SUCCESS | Draft; review pending. |
| upstream | #6849 | OPEN, MERGEABLE/CLEAN | `e19877a2b2af1ab3746f4d44b0a9799b36f81002` | 6/6 SUCCESS | Maintainer requests contributors run checks and devcontainer work (comment 2026-12-12); WARN – follow-up needed, not merged. |
| upstream | #6890 | OPEN (label: Next release) | n/a | n/a | PR #34 addresses only the partial-scan/data-loss aspect. Remaining: game-details privacy vs empty-library API distinction, offline import of never-cached games. Issue remains open; do not claim fixed. |
| upstream | #7051, #7068, #7057, #7094, #7104, #7034, #1218 | OPEN (tracked queue) | existing | not rechecked | Queue: Epic update loop, GOG Cloudflare verification, GOG download error filtering, GOG support files, Flatpak socket config, startup migration timeout, runtime checksum checks. |

## 4. GitHub Actions and CodeRabbit audit

Audited all six workflows in `/home/ford22/lutris/.github/workflows/`:

- `static.yml` – Python 3.10 syntax, mypy, translation/po, annotation compatibility, Ruff, UnitTest. Updated via PR #10: pinned Node24 action SHAs, top-level `contents: read`, six checkouts with `persist-credentials: false`, pip cache on mypy/unit-test, `apt-get update` + `-y`. All required checks preserved; no `continue-on-error` added.
- `daily-quality.yml` – push + PR path filters + schedule + dispatch; Python 3.10–3.14 compileall and arch/fedora/debian/ubuntu containers. Updated via PR #10 to pinned Node24 actions; existing `permissions: contents: read`, concurrency, `persist-credentials: false` preserved. Run 51533730300 all jobs PASS.
- `publish-appimage.yml` – release/workflow_dispatch; pinned checkout v7.0.1 + upload-artifact v7.0.2, `persist-credentials: false`, job-level `contents: write` preserved for release upload.
- `publish-obs.yml` – release/workflow_dispatch; pinned checkout, `persist-credentials: false`, top-level `contents: read`.
- `publish-ppa.yml` – reusable workflow; previously `actions/checkout@v3`, now pinned v7.0.1, `persist-credentials: false`, `contents: read`.
- `publish-lutris-ppa.yml` – reusable caller; top-level `contents: read`; reusable workflow changes validated in PR #10 CI.
- Validation: all six YAML files parse with PyYAML; no unpinned `uses: ...@vN` refs remain on PR #10 head; no publishing workflow triggered.
- CodeRabbit config: PR #10 adds general `.coderabbit.yaml` (`inheritance: true`, `reviews.profile: assertive`, `auto_review.enabled: true`, `drafts: true`, `base_branches: ['.*']`) intended for fork default branch after review/merge. PR #34 branch carries a narrow copy with `base_branches: ['^milestone-upstream-base-20261224-mupen$']` because its base is a pinned milestone branch without config. No paid CodeRabbit features; allowance/rate limit not bypassed. PR #34 code review re-requested on new SHA; status pending.

## 5. Test / stub impact verification

- Host Python validation venv: `/home/ford22/lutris-vscode-validation/.venv` (Python 3.14.10, gi/yaml/requests/nose2/ruff 0.12.1/mypy 1.16.1).
- Host lacks WebKit 6.0 typelib (`Namespace WebKit not available`); has only WebKit2 4.1 typelib. Importing GUI/WebConnect chain needs local shim.
- `/tmp/opencode/stub/sitecustomize.py` injects a fake `WebConnectDialog` module only when `PYTHONPATH=/tmp/opencode/stub` is explicitly passed. No global `PYTHONPATH`/`VIRTUAL_ENV` is set; only `PYTHONSTARTUP` is set by VS Code. Not committed, not part of repo or CI.
- PR #34 local focused command used:
  `PYTHONPATH=/tmp/opencode/stub python -m nose2 tests.services._test_steam_installed_games tests.services._test_steam_scan_integrity tests.util._test_steam_config tests.util._test_steam_appmanifest_integrity tests.util._test_steam_vdfutils tests.services._test_service_reload`
  Result: **70 tests OK**. This is a synthetic/unit check with a stub; not real GTK/WebKit validation.
- Clean GitHub Actions runs (no stub, real Ubuntu deps, real GTK/WebKit packages from workflow apt install) passed on PR #34 and PR #10 heads; those are counted as authoritative CI validation, but not as manual real Steam/GUI physical-mount validation.
- Full local test suite was not re-run in this pass to avoid heavy load on PLASMA-PC; prior session claims are not repeated as freshly verified here.

## 6. Next tasks queue

1. PR #34: inspect CodeRabbit re-review on `316dec83f`; fix verified findings with tests + new commit, re-run CI, request review again; resolve threads only after fix/evidence. Keep draft until review complete; do not merge upstream.
2. PR #10: request/verify CodeRabbit review if allowance allows; update PR body with green run links; consider whether `LUTRIS_QA_STATUS.md` stays internal on fork branch (not upstream).
3. Audit `.devcontainer/devcontainer.json` and related setup against maintainer requests in upstream PR #6849; ensure reproducible GTK4/Wayland/X11 dev environment without Docker on PLASMA-PC.
4. Continue upstream issue/PR triage with pagination; prioritize P0 data-preservation correctness; avoid duplicate upstream PRs and automatic upstream actions.
5. Record any BLOCKED items (CodeRabbit allowance, real Steam/bind-mount/GUI manual tests) and continue independent tasks.
