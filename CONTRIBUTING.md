# Contributing

Use Python 3.11+ on Linux or macOS. From the source root:

```sh
PYTHONPATH=src python3 -m unittest -v
PYTHONPATH=src python3 -m flicker_tui demo --html demo.html
```

The suite needs only the standard library. Keep deterministic read sequences
and timestamps in model tests, and real process tests in `tests/test_live.py`.
Use synthetic data. Never attach a personal recording or log command arguments.
Prefer a failing test that demonstrates a change in cell work or evidence.
Check the optional [Unix examples](docs/unix.md) when changing PTY behavior.

Follow the event path from `capture.py` or `hydra.py` through `trace.Session`
to `analysis.py` and `vt.py`. Keep budgets in `budget.py`. Both presenters
consume the same report. The supported automated interfaces are the CLI and
documented v1 files. Python internals can evolve. Include format compatibility,
security and resource limits in reviews. See [release checks](docs/release.md).
Contributions are under the project's MIT license.
