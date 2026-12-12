# PCBai handoff — 2026-12-12 (post-closeout)

This handoff describes the state after the run-3 closeout session on Riyansh's
Intel Mac. It supersedes the 2026-12-11 handoff, which described a world where
run-3 lived in unmerged stacked PRs; that world no longer exists.

## Repository state

- `main` is the single source of truth. All run-3 PRs (#22-#30 consolidated in
  #40, plus #30) and the closeout fix PRs (#41-#44, #46, #47) are merged.
- The repository is public. Secret scan before publication: 798 commits /
  53.15 MB with gitleaks, no leaks; the large supplier snapshot is not and must
  never be committed.
- Open PRs at handoff time — check their state before doing anything:
  - #48 `fix/atomic-command-batches` — atomic rollback for multi-command API
    batches; rebased onto current main, CI re-running.
  - #49 `fix/router-bridge-pnpm10` — pnpm 10 `--legacy` deploy fix; required
    before the desktop-release matrix can pass.
  - #50 `fix/ci-kicad-container` — moves kicad-dependent ubuntu CI jobs into
    the official `kicad/kicad:10.0-full` container.
  Merge order that minimizes rebase work: #49, then #50 (rebase), then #48.
- Local checkout note: `/Users/deepakdiwan/PCBai` is on `main` matching
  `origin/main`; `/tmp/pcbai-merge-work` is a second worktree used for PR
  assembly; `/tmp/pcbai-run3-verify` holds CI logs and verification evidence.

## What is verified (evidence in docs/progress.md, closeout section)

- Full local suite green on this Mac: 648 passed / 30 skipped / 0 failed,
  ruff+mypy clean, web lint + 37 vitest + build green, viewer 29/29, autosave
  green, gallery 8/8, third-party KiCad corpus 7/7.
- macOS x64 unsigned dmg installed-app proof: generate → insert C90 → sync +
  autoroute (copper present) → honest ERC errors → undo to clean board → 3D →
  gate `ready_for_signoff` → release `ready_for_jlcpcb_upload` → reopen
  persistence. Driven by `packages/desktop/scripts/verify-installed-macos.mjs`
  over CDP; screenshots in `docs/screenshots/macos/`.
- Performance on this Intel Mac (520-component board): PCB load 1.15 s, steady
  frames 16.8/17.5 ms median/p95, one initial 861 ms jank frame, warm graph API
  16 ms.

## Known unresolved items, in priority order

1. **Hosted CI is not fully green yet.** ubuntu kicad jobs are being fixed by
   #50 (official container). Root cause of the PPA failure, extensively
   bisected in throwaway PR #45 (closed, unmerged): the ubuntu-latest 26.04
   runner image's kicad build cannot load pcbai-written files (exit 3), while
   clean noble/resolute docker installs of the identical PPA version pass.
   Do not reopen that investigation unless #50's python-and-docs job still
   fails — then the difference is inside the container jobs, not the PPA.
2. **desktop-e2e-linux** failed on the pre-container-fix branches for two
   independent reasons: the pnpm-10 staging failure (fixed in #49) and the
   generation environment (fixed in #50). Only the combination proves it.
3. **e2e web-capture** timed out waiting for `Created rp2040-usbc-breakout`.
   It already ran in the kicad container, so investigate as a real failure if
   it persists: check capture timeouts vs generation cost on shared runners.
4. **Installer matrix (desktop-release)**: rerun `gh workflow run
   desktop-release` after #49+#50 merge; expect unsigned artifacts for
   macos-15 (arm64), macos-15-intel (x64), windows, ubuntu. Then smoke the
   Windows/Linux artifacts at least to `--version`/launch level and attach
   everything to a draft release for v0.1.0.
5. **Docs commits**: the progress.md closeout rewrite and CHANGELOG.md are
   local-only at handoff time; commit them on a docs branch and merge.
6. **Engineering gaps documented in progress.md closeout section:** (a)
   hand-routing preservation, (b) schematic net highlight, (c) inner-layer
   routing, (e) console tab, (f) degraded-environment browser evidence, (g)
   initial viewer jank. All are honestly documented as not implemented; (a)
   and (c) are deep CAD work, not closeout-sized tasks.
7. **Human-only steps** unchanged: JLC Open API live credentials, JLCPCB
   preview upload, separate-agent host transcripts. See docs/questions.md.

## Environment notes for this Mac

- Node 22 via nvm (`nvm use 22`); CI uses Node 24. pnpm 9.15.9 locally vs
  pnpm 10 in CI — the staging script handles both.
- Python 3.12 venv at `.venv`; KiCad 10.0.4 installed locally.
- Docker via colima works for ubuntu reproduction (`docker start` needed after
  reboot). `/tmp` is NOT shareable into docker on macOS — mount paths under
  `$HOME` instead.
- Disk pressure is real (~29 GB free at handoff). Biggest consumers: docker
  images (`docker system prune`), old dmgs in `packages/desktop/dist`, the
  816 MB parts snapshot (needed — do not delete), PyInstaller/electron caches.
- Two orphaned `devin -r` processes spinning at 100% CPU were killed during
  the session; if the machine feels slow, check `ps aux | grep devin` first.

## First commands for the next session

```bash
cd /Users/deepakdiwan/PCBai && git status && git fetch -q origin && git log --oneline -3
gh pr list --repo Riyu-D1/PCBai
gh api repos/Riyu-D1/PCBai/actions/runs?per_page=6 --jq '.workflow_runs[] | "\(.name) \(.head_branch): \(.conclusion // .status)"'
```
