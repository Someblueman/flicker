# Flicker

Change `Jobs: 7` to `Jobs: 8`. One renderer moves to column seven and writes a digit.
Another clears 80 × 24 cells and draws the label again. A screenshot shows the
same result. **Flicker counts the repaint work that got you there.**

```text
$ flicker demo
Jobs: 7 → Jobs: 8   ·   80×24   ·   update only at +10 ms
Renderer              writes  unchanged  clears  rapid candidates
Change one digit           1          0       0                 0
Rewrite text               7          6       0                 0
Erase line                87         75       0                 5
Clear screen            1927       1915       1                 0
```

Flicker measures terminal bytes and their effect on a modelled screen. **A
candidate is not proof of visible flicker.** These measurements cannot tell
you what someone saw, display FPS, GPU work or emulator latency.

## Try it locally

On macOS or Linux with Python 3.11+, start in a fresh directory. If you
already have the checkout, start with the virtual environment step.

```sh
git clone https://github.com/Someblueman/flicker.git
cd flicker
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
flicker demo --html demo.html
```

Open `demo.html` locally. Compare the four final screens, then expand the
refresh table or inspect the heatmap. The demo is deterministic and travels
with the wheel. `python -m flicker_tui` works wherever `flicker` does. The runtime
uses only the standard library. Building uses setuptools. The provisional
distribution name is `flicker-tui`. The unrelated PyPI project `flicker` is
not this tool.

## Catch the regression

Use the same [interaction](https://github.com/Someblueman/flicker/blob/main/examples/counter.json) for both renderers:

```sh
flicker test --scenario examples/counter.json --json good.json \
  -- python3 examples/counter.py efficient
flicker test --scenario examples/counter.json --json bad.json \
  -- python3 examples/counter.py wasteful
```

The first exits 0. The second intentionally exits 1. A sample diagnostic
(the relative time varies):

```text
FAIL  update full_clears: observed 1, allowed 0 (first over at +11.900 ms, refresh #2)
FAIL  update writes: observed 1927, allowed 10 (first over at +11.900 ms, refresh #2)
```

The example waits for the initial label, marks `update`, sends `n` and Enter,
waits for the changed label on the **current grid**, then marks `shutdown` and
quits with `q` and Enter. A stale assertion, timeout or missing required paint
cannot produce a passing check.

For your app, copy that JSON, replace the visible strings and keystrokes,
and put the trusted executable and its arguments after `--`. No shell is
inserted. A PTY with `TERM=xterm-256color` captures stdout and stderr together.
Input echo starts disabled and is suppressed before writes. Use a disposable
working directory, data and credentials. The child inherits your environment
and privileges. Flicker is not a sandbox. ncurses, Ratatui, Bubble Tea, Textual
and Kettle apps can be tried without instrumenting their code. Apps that query
an emulator for capabilities or cursor positions may need configuration.

### Profile and replay

For a first look without interactions or thresholds, sample for up to two
seconds. Omit `--record` unless you need offline replay.

```sh
flicker profile --size 80x24 --duration 2 --record run.jsonl \
  --json live.json --html live.html -- python3 examples/counter.py efficient
flicker replay run.jsonl --json replay.json --html replay.html
```

Here the child waits for input, so only startup is painted. A profile labels
the entire sample `startup`. Natural exit 0 ends it early. At the planned end
Flicker stops the owned process group, with a short grace period before KILL.
A test instead needs the child to exit successfully before its deadline.
`test` also accepts `--record`. Replay uses the recorded timing, phases and
budgets and never launches the child. Use `--json -` for JSON-only stdout.

**Private by default.** Reports omit screen text, arguments, input, paths and
raw bytes (the demo contains synthetic text). Phase names are public labels.
Counts and patterns can still be sensitive. There is no telemetry. A recording
contains lossless, unencrypted output, potentially including secrets. It
requires a fresh local path, created with permissions at most 0600. Keep
recordings and scenarios private, out of Git and CI uploads. Review any
report before sharing.

### Set budgets that match your interaction

Each step has one key. Use `phase`, `send`, `wait_for`, `resize` (e.g.
`[140, 40]`) or `observe_ms` (e.g. `1200`). Give intentional redraws and exit
their own phases. A phase containing only observation may be silent. A wait
after input requires fresh paint. To test that a particular change occurred,
wait for a distinct, expected label. Phases cannot be reused.

| Maximum per phase | Meaning |
| --- | --- |
| `max_full_clears` | Explicit ED 2 clears |
| `max_writes` | Cell writes including erases |
| `max_rapid` | Rapid erase/restore candidate cells |
| `max_unchanged_per_screen` | Worst refresh's unchanged writes / grid area, e.g. 0.25 |

Equality passes. All violations include the first refresh that crossed the
limit. Exit **0** means complete and within any requested limits, **1** means
a measured violation, **2** means invalid or incomplete evidence, including
launch failure, failed assertion, unexpected child failure or timeout.

### Downstream GitHub Actions

Commit a synthetic `ci/counter.json` to your app and adjust the final
argument vector. This example checks out a pinned Flicker revision and
installs it locally. It assumes a self-contained Python app.

```yaml
name: Repaint budget
on: [pull_request]
permissions:
  contents: read
jobs:
  repaint:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false
      - uses: actions/checkout@v6
        with:
          repository: Someblueman/flicker
          ref: c685ea01cb57a289edc36c06d06038bc1d1ffaae
          path: tools/flicker
          persist-credentials: false
      - uses: actions/setup-python@v6
        with:
          python-version: '3.11'
      - run: python -m pip install ./tools/flicker
      - run: flicker test --scenario ci/counter.json --json result.json -- python app.py
```

## Read the measurements

* A refresh is an estimated burst of PTY reads. A gap **greater than** 5 ms
  starts another. Phase boundaries, resizes and EOF close a burst. No reads
  means no refresh. Buffering, scheduling and model processing can merge or
  separate paints. A control-only burst can have zero writes.
* Unchanged writes match glyph, width and modelled attributes. The unchanged
  share divides by writes. The screen-relative ratio divides by that refresh's
  columns × rows and can exceed 100% if cells are written repeatedly. The
  report averages those individual ratios and shows the maximum. Missing
  frames and undefined shares are null. The heatmap shows unchanged writes
  for the refresh with the most total writes, earliest on ties.
* A non-space glyph removed by a partial erase and restored in place within
  **100 ms inclusive** is a rapid candidate, even across refreshes. Full
  clears are counted separately. Set `--gap-ms` and `--rapid-ms` independently
  at capture or import time.
* The VT subset tracks two buffers, common cursor moves, erasure, scrolls,
  basic SGR and approximate Unicode widths. It does not implement full
  grapheme shaping, palette fidelity, graphics, scrollback reflow, terminal
  replies or synchronized presentation. Check model warnings. See the
  [formats and limits](https://github.com/Someblueman/flicker/blob/main/docs/formats.md) for exact semantics.

[Optional nano and watch runs](https://github.com/Someblueman/flicker/blob/main/docs/unix.md) · [Hydra migration and import](https://github.com/Someblueman/flicker/blob/main/docs/hydra.md)
· [Origin](https://github.com/Someblueman/flicker/blob/main/ORIGIN.md) · [Contributing](https://github.com/Someblueman/flicker/blob/main/CONTRIBUTING.md) · [Release checklist](https://github.com/Someblueman/flicker/blob/main/docs/release.md)
· [Changes](https://github.com/Someblueman/flicker/blob/main/CHANGELOG.md) · [MIT](https://github.com/Someblueman/flicker/blob/main/LICENSE)
