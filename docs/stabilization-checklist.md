# v0.6 stabilization and release gates

Baseline: `9a80a21e4d4a2245e9cdc4118e515dd87f1fb00f`. Preserve the existing local Streamlit UI, orchestrator, semantic Codex lane, deterministic Word/Excel pipeline and the manuscript-revision skill. Do not rewrite or move modules until regression evidence warrants it.

## Required checks before integration

- Exercise the documented `python scripts/run_app.py --headless` launch path in browser CI, including confirming a stop leaves no server listening on POSIX.
- Run the full synthetic test suite with `python -m pip install -e '.[dev]'` then `python -m pytest`.
- Check exact comment coverage and hash binding before applying changes or reusing approved responses; test missing, duplicate and modified comments.
- Verify exact-text decisions, shared-reviewer approval, original manuscript hashes, marked/clean equivalence, highlight policy, workbook consistency, response evidence and release blockers.
- Exercise wizard upload persistence, failed project creation, mocked semantic runs, and reopening the application after a process restart. For synthetic final release, reopen the registered workspace in a fresh browser, download the existing ZIP, and verify its complete file list and actual bytes against the release manifest without recreating approval. This is not a crash-recovery or human visual-inspection substitute. No live AI calls or private files in CI.
- Check complex Word objects and visual rendering manually; do not claim support for unsupported mutations.
- Keep real project material outside the checkout; inspect tracked files and history independently of `.gitignore`. Synthetic fixtures only.
- Verify provider transmission approval; local storage does not imply offline inference.
- Add a small extension contract only after existing functionality passes; no new parallel runtime or UI rewrite.

Shared local JSON decisions and audit reports are staged privately in the
destination directory and replaced atomically only after serialization and
flush. A failed write leaves an existing record intact, or a new record
absent. This covers one JSON file at a time, not cross-artifact transactions
or full power-loss durability.

The non-editable wheel smoke uses fresh anonymous DOCX inputs and follows
the normal intake, plan approval, exact text and comment approval, verified
application, deterministic QA, response export, trace verification and workbook
synchronization without pre-seeding project state.
All named decisions are explicitly test-only and never a human sign-off.
It verifies that a changed approved response is rejected and release remains
blocked at an unsigned, hash-bound visual-inspection template. It performs
no visual sign-off or release. The
Windows job also opens the installed Studio dashboard in Chromium. It needs no service
credentials and starts and stops only its own local test server. This check
is not a certification of all Windows versions or live provider use.

## Evidence status

Static audit identified missing current-comment identity/coverage checks at the application and response reuse boundaries. Regression tests are included with the fix. Full CI, UI launch and real-project pilot are not certified by this document. Do not merge on the basis of documentation alone.
