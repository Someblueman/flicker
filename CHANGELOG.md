# Changelog

## Unreleased

* Compare two saved v1 reports offline by phase with signed deltas, optional
  increase allowances and separate absolute and relative failures.
* Label tests and replays with explicit revisions and public scenario IDs.
  Existing unlabelled reports and v1 trace checksums continue to work.
* Add bounded GitHub summaries, a two-commit runner and downstream examples
  for read-only PR measurement and an optional trusted summary comment.

## 0.1.0 — 2026-12-30

* Extracted Hydra's Python terminal model and timestamped refresh analysis.
* Added PTY profiles, versioned scenarios, configurable budgets, private
  recordings, offline replay and complete Hydra observer import.
* Preserved child exit status on macOS when the last process has already exited
  and the OS denies a signal to the group. Explicit interrupts also stop
  background profiles when the launching shell ignores SIGINT.
* Added deterministic counter comparison, numeric JSON, offline HTML heatmaps
  and runnable examples for a counter, nano and watch.
* Counted printable ASCII REP writes, corrected wrap on CSI restore and
  preserved DEC rendition across cursor saves and mode 1049.
* Added `--strict` for tests and replays. Material model warnings take
  precedence over budget failures. The v1 recording format is unchanged.
* Kept human diagnostics usable on restricted consoles and added a delayed
  counter example for explicit observation windows.
