# Provenance

Source: [Someblueman/hydra at e091595c88ccc103274597e0e6791c7fbc792c22](https://github.com/Someblueman/hydra/tree/e091595c88ccc103274597e0e6791c7fbc792c22).
The original [MIT notice](LICENSE) is preserved verbatim, including
Copyright (c) 2025 Sebastian Widlund-Stone.

* Copied `LICENSE` and `scripts/acceptance/vt.py` (to `src/flicker_tui/vt.py`)
  unchanged in the baseline commit. Before editing, ran the four synthetic
  [reference cases](tests/reference.py) against the original module with its
  directory on PYTHONPATH. All count tuples, grids, attributes and cursor
  states agreed. The optional script entry point targets that original file.
  The permanent suite imports only the literal cases.
* Adapted the phase replay, consecutive-read grouping, counter deltas and
  ratios of `scripts/acceptance/flicker.py` (`Recording.analyse`) into
  `analysis.py`, `trace.py` and `budget.py`. Removed the Case driver, Hydra
  navigation, application thresholds, excerpts and screen dumps. Added
  resize-aware ratios, per-cell heat, explicit empty values, cursor flushing,
  validation and first-crossing evidence.
* Changed the VT model to compare full styles and width, preserve RGB
  values, handle combining marks, separate implicit transitions, constrain
  work, report unsupported features and invalidate stale erase history.
  Replaced raw-screen HTML rendering with numeric evidence.
* Consulted `tests/c/test_tui_measure_session.inc`, `tests/c/test_tui_measure.inc`
  and `scripts/bench_i1_pty.py` for observer lifecycle, private files and the
  one-based read index (`hydra.py`). Used `scripts/visual_review/driver.py`
  for sizing, draining, waiting and shutdown patterns (`capture.py`).
  The new Python driver feeds the same incremental model without subprocess
  screen conversion.
* Reviewed `scripts/visual_review/render.py`, `report.py` and `lint.py` in
  that directory, and `docs/TUI-REVIEW.md` for compact runs, presentation,
  checks and limitations. The report uses numeric horizontal runs and
  self-contained HTML. No Kettle cell schema, native code, private captures,
  UI-specific lints or Hydra automation were imported.
