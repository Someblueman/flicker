# Changelog

## 0.1.0 — release candidate

* Extracted Hydra's Python terminal model and timestamped refresh analysis.
* Added PTY profiles, versioned scenarios, configurable budgets, private
  recordings, offline replay and complete Hydra observer import.
* Preserved child exit status on macOS when the last process has already exited
  and the OS denies a signal to the group. Explicit interrupts also stop
  background profiles when the launching shell ignores SIGINT.
* Added deterministic counter comparison, numeric JSON, offline HTML heatmaps
  and runnable examples for a counter, nano and watch.
