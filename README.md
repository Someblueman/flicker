<p align="center">
  <img src="https://raw.githubusercontent.com/Someblueman/flicker/main/assets/banner.svg" width="100%" alt="Flicker — See what your terminal repaints. A little firefly with a terminal for a face lights up the night.">
</p>

<p align="center">
  <a href="https://github.com/Someblueman/flicker/actions/workflows/ci.yml"><img src="https://github.com/Someblueman/flicker/actions/workflows/ci.yml/badge.svg?branch=main" alt="Flicker tests and package build on main"></a>
  <a href="https://github.com/Someblueman/flicker/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-007d69" alt="MIT license"></a>
  <a href="https://github.com/Someblueman/flicker/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-007d69" alt="Python 3.11 or newer"></a>
  <a href="https://github.com/Someblueman/flicker/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/runs%20on-Linux%20%7C%20macOS-007d69" alt="Tested on Linux and macOS"></a>
</p>

<p align="center">
  <a href="#try-it-locally"><b>Quick&nbsp;start</b></a>&nbsp;·
  <a href="#catch-the-regression"><b>Test&nbsp;a&nbsp;change</b></a>&nbsp;·
  <a href="#your-own-app"><b>Your&nbsp;own&nbsp;app</b></a>&nbsp;·
  <a href="#github-actions"><b>GitHub&nbsp;Actions</b></a>&nbsp;·
  <a href="#contributing"><b>Contributing</b></a>
</p>

**Changing `Jobs: 7` to `Jobs: 8` can take one cell write or 1,927.** A screenshot
looks the same either way. Flicker runs your terminal app, measures what it
repaints and lets you set a budget in CI. You don’t have to change your app.

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/Someblueman/flicker/main/assets/counter-small.png">
    <img src="https://raw.githubusercontent.com/Someblueman/flicker/main/assets/counter.png" width="100%" alt="Flicker demo report. Four identical Jobs: 8 screens took 1, 7, 87 and 1,927 writes. The full redraw made 1,915 unchanged writes.">
  </picture>
</p>

The last renderer blanks all 80 × 24 cells and prints the seven characters
again. The first moves straight to the digit. Both leave the cursor in the
same place.

<details>
<summary>See the terminal output from <code>flicker demo</code></summary>

```text
Jobs: 7 → Jobs: 8   ·   80×24   ·   update only at +10 ms
Renderer              writes  unchanged  clears  rapid candidates
Change one digit           1          0       0                 0
Rewrite text               7          6       0                 0
Erase line                87         75       0                 5
Clear screen            1927       1915       1                 0
```

</details>

## Try it locally

Install [Flicker v0.1.0](https://github.com/Someblueman/flicker/releases/tag/v0.1.0)
with **Python 3.11+** on Linux or macOS. Flicker uses
only the standard library at runtime. The demo comes with it.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install https://github.com/Someblueman/flicker/releases/download/v0.1.0/flicker_tui-0.1.0-py3-none-any.whl
flicker demo --html demo.html
```

You can also run `python -m flicker_tui`. The distribution name is
`flicker-tui`. The PyPI project `flicker` is unrelated.

Open `demo.html` in a browser. The report works offline. Expand the refresh
timeline to see when each burst of output arrived.

**Why is one square orange?** Find the space between `Jobs:` and `8` in the
top row. Clearing the screen writes a blank there. Printing the label writes
another blank in the same spot. Neither write changes the cell.

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/Someblueman/flicker/main/assets/heatmap-small.png">
    <img src="https://raw.githubusercontent.com/Someblueman/flicker/main/assets/heatmap.png" width="100%" alt="Unchanged writes during the full redraw at 10 ms. Two at the space in column six, one at each of 1,913 other blank cells and zero at the six nonblank characters.">
  </picture>
</p>

Flicker measures terminal bytes and their effect on a model of the screen.
A rapid erase and restore is a **candidate** for visible flicker. Flicker
can’t tell you what a person saw, the display’s frame rate, GPU work or
emulator latency.

## Catch the regression

The [counter](https://github.com/Someblueman/flicker/blob/main/examples/counter.py)
includes an efficient renderer and a wasteful one. Run the same [scenario](https://github.com/Someblueman/flicker/blob/main/examples/counter.json)
against both. Get the examples from the release tag.

```sh
git clone --depth 1 --branch v0.1.0 https://github.com/Someblueman/flicker.git
cd flicker
flicker test --scenario examples/counter.json --json good.json \
  -- python3 examples/counter.py efficient

flicker test --scenario examples/counter.json --json bad.json \
  -- python3 examples/counter.py wasteful
```

The first passes (exit 0). The second deliberately fails **both** limits
on the update (exit 1). Here’s one run, with times relative to launch.

```text
FAIL  update full_clears: observed 1, allowed 0 (first over at +11.900 ms, refresh #2)
FAIL  update writes: observed 1927, allowed 10 (first over at +11.900 ms, refresh #2)
```

The scenario’s `budgets` object limits only the `update` phase.

```json
{
  "update": {"max_full_clears": 0, "max_writes": 10}
}
```

The scenario waits for `Jobs: 7`, starts the `update` phase, sends `n` and
Enter, then waits for `Jobs: 8` on the current screen. The check works even
when the app only sends the new digit. Quitting happens in a separate
`shutdown` phase.

### Compare two reports offline (unreleased)

Use a checkout containing this change. The v0.1.0 wheel above can **produce**
the two reports, but the comparator needs the new source. Try this from the
checkout root with Python 3.11 or newer.

```sh
export PYTHONPATH="$PWD/src"
python3 -m flicker_tui test --scenario examples/counter.json --json base.json \
  -- python3 examples/counter.py efficient
status=0
python3 -m flicker_tui test --scenario examples/counter.json --json head.json \
  -- python3 examples/counter.py wasteful || status=$?
test "$status" -eq 1
python3 -m flicker_tui compare base.json head.json --strict \
  --policy examples/repaint-policy.json --json comparison.json --markdown comparison.md
```

**FAIL (exit 1)**. In `update`, writes rose from 1 to 1,927 (+1,926,
+192,600%). Of those, 1,915 were unchanged writes, up from zero. The new
full clear and the write count each breach both limits. Reverse the files
and the efficient candidate passes. The labels here are unverified because
we ran two modes of the same app.

With this checkout installed (`python -m pip install .` in a fresh venv),
use `flicker compare base.json head.json` anywhere. No network or Git checkout
is needed. Without a [policy](examples/repaint-policy.json), differences are
informational and the candidate’s existing budgets still gate the result.
Use `--json -` for one machine-readable document. Exit 2 means evidence
is incomplete or incompatible. See [comparison formats](docs/comparison.md)
and the [base-tip versus PR-head workflow](examples/ci/README.md).

### Catch a delayed redraw

`wait_for` sees a match on the current screen. The child may still repaint.
The counter’s `delayed` mode changes the digit, then clears and redraws the
screen about 60 ms later before it reads the quit command. If you move to
shutdown immediately, that clear can land outside the update budget.

[observe.json](https://github.com/Someblueman/flicker/blob/v0.1.0/examples/observe.json)
uses the following counter steps and limits `update.max_full_clears` to zero.

```json
[
  {"wait_for":"Jobs: 7"},
  {"phase":"update"},
  {"send":"n\n"},
  {"wait_for":"Jobs: 8"},
  {"observe_ms":150},
  {"phase":"shutdown"},
  {"send":"q\n"}
]
```

```sh
flicker test --scenario examples/counter.json -- python3 examples/counter.py delayed
flicker test --scenario examples/observe.json -- python3 examples/counter.py delayed
```

The first can pass with one clear in shutdown. The second should exit 1
with a clear in update. The 150 ms window is illustrative. Choose a window
that covers your application’s expected redraw and scheduling delays.
Flicker drains output during observation and adds no implicit delay.

## Your own app

Start with a short profile. Replace `python3 examples/counter.py efficient`
after `--` with your executable and its arguments.

```sh
flicker profile --size 80x24 --duration 2 --html profile.html \
  -- python3 examples/counter.py efficient
```

Flicker gives the app a controlling pseudo-terminal with `TERM=xterm-256color`.
The profile ends when the app exits or after two seconds, when Flicker stops
the process group. A `test` requires a clean exit before its deadline.

Try an app built with ncurses, Ratatui, Bubble Tea, Textual or
[Kettle](https://github.com/Someblueman/kettle). To exercise a particular
interaction, copy [counter.json](https://github.com/Someblueman/flicker/blob/main/examples/counter.json)
and change the text, keys and limits. Add a `resize` step to change the grid
or an `observe_ms` step to watch an idle interval. Silence is fine during
observation. After input, wait for a distinct new label. A missing required
update fails the test.

<details>
<summary><b>Real example</b> · Test Kettle’s counter with the <code>+</code> key</summary>

In three runs of [Kettle’s counter](https://github.com/Someblueman/kettle/blob/e2fc3a5dc38739cedadd3458752b797678f09973/examples/counter.c),
Flicker counted one full clear at startup and none when pressing `+`. Put the
limit on `increment` so the initial draw stays outside the budget.

Save this as `kettle.json`. The four spaces after `Count` are part of the
displayed label.

```json
{
  "version": 1,
  "size": [80, 24],
  "timeout_ms": 5000,
  "steps": [
    {"wait_for": "Count    0"},
    {"phase": "increment"},
    {"send": "+"},
    {"wait_for": "Count    1"},
    {"phase": "shutdown"},
    {"send": "q"}
  ],
  "budgets": {"increment": {"max_full_clears": 0}}
}
```

With a C99 compiler and GNU make, build the example in a sibling checkout.

```sh
git clone https://github.com/Someblueman/kettle.git ../kettle
make -C ../kettle build/kettle-counter
flicker test --scenario kettle.json -- ../kettle/build/kettle-counter
```

</details>

<details>
<summary><b>Record and replay</b> · Analyse a run again without launching the app</summary>

```sh
flicker profile --size 80x24 --duration 2 --record run.jsonl \
  --json live.json --html live.html -- python3 examples/counter.py efficient
flicker replay run.jsonl --json replay.json --html replay.html
```

This counter waits for input, so a noninteractive profile captures the
initial paint. Add `--record` to `flicker test` to capture an interaction and
replay its budget verdict. Use `--json -` for JSON-only stdout.

**Keep recordings private.** A trace contains unencrypted terminal output
and may include secrets. Flicker requires a new path and creates the file
with permissions at most `0600`. Keep traces and sensitive scenarios out
of Git, issue reports and CI uploads.

</details>

**Run trusted commands only.** The child inherits your environment and
privileges. Flicker passes arguments directly, disables input echo and
captures stdout and stderr together. Default reports omit command arguments,
raw bytes and screen text. Choose public phase names and review reports
before sharing. There’s no telemetry.

## GitHub Actions

For **two revisions**, see the [downstream example](examples/ci/README.md).
It runs each commit separately, writes the comparison to the Actions job
summary and optionally updates one PR comment.


Commit a synthetic scenario as `ci/counter.json` in your app. This check
installs the v0.1.0 wheel and runs `python app.py`. Replace that
last command with your own.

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
      - uses: actions/setup-python@v6
        with:
          python-version: '3.11'
      - run: python -m pip install https://github.com/Someblueman/flicker/releases/download/v0.1.0/flicker_tui-0.1.0-py3-none-any.whl
      - run: flicker test --strict --scenario ci/counter.json --json result.json -- python app.py
```

| Exit | Meaning |
| --- | --- |
| **0** | Complete measurement, all declared limits met |
| **1** | Budget exceeded, with the first offending refresh for every breach |
| **2** | Invalid input, incomplete evidence, child failure, timeout or failed scenario |

By default, warnings about unsupported complete controls are advisory.
Use `flicker test --strict` or `flicker replay --strict run.jsonl` to require
evidence free of warnings that could affect measured cells. An unknown
cursor control gives exit 2 even if a budget also failed. A title change
alone stays advisory. An ordinary recording can be checked again under
strict mode. Exit 2 produces no completed recording.

## What counts as a repaint?

| Budget | Maximum in a phase |
| --- | --- |
| `max_full_clears` | Explicit full-screen clears |
| `max_writes` | All cell writes, including erases |
| `max_rapid` | Cells erased by a partial erase and restored quickly |
| `max_unchanged_per_screen` | Worst refresh’s unchanged writes divided by its grid area |

Equality passes. Use different budgets for startup, interaction and resize.

- **Refreshes** are estimates. A gap greater than 5 ms between PTY reads
  starts another refresh. Phase changes, resizes and EOF close the current
  one. Buffering and scheduling can merge or split bursts.
- **Unchanged** means the glyph, width and modelled attributes match.
  Divide by writes for the unchanged share, or by the current grid area
  for work relative to one screen. The latter can exceed 100%. Flicker
  reports the mean and peak across refreshes. An unavailable ratio is
  `null` in JSON. The heatmap shows unchanged writes in the refresh that
  made the most writes overall.
- **Rapid restores** count non-space glyphs restored in place within 100 ms
  of a partial erase, even across refreshes. Set `--gap-ms` and `--rapid-ms`
  independently. Explicit full clears have their own count.

Flicker counts REP repeats of printable ASCII through the same paint path
as literal text. Other REP glyphs raise a model warning. CSI cursor restore
cancels pending wrap. DEC restore also restores tracked colours and styles.
Human summaries escape characters that the console cannot encode.

The model approximates Unicode widths and styles. It doesn’t provide device
replies, full grapheme shaping, exact colours or synchronized presentation.
Check report warnings and the [model limits](https://github.com/Someblueman/flicker/blob/main/docs/formats.md#bounds-and-confidence).

## Contributing

Found a control that Flicker misreads? [Open an issue](https://github.com/Someblueman/flicker/issues)
with the terminal size, a short synthetic byte sequence and the count you
expected. The [reference cases](https://github.com/Someblueman/flicker/blob/main/tests/reference.py)
show how small a useful example can be.

Run the model and real PTY tests from the checkout with
`PYTHONPATH=src python3 -m unittest -v`. See the [contribution guide](https://github.com/Someblueman/flicker/blob/main/CONTRIBUTING.md)
and [what’s next](https://github.com/Someblueman/flicker/blob/main/docs/release.md#later)
to get started.

## More examples and guides

- [GNU nano and watch](https://github.com/Someblueman/flicker/blob/main/docs/unix.md) — an intentional redraw and a genuinely silent interval.
- [Scenarios, traces and JSON reports](https://github.com/Someblueman/flicker/blob/main/docs/formats.md) — the v1 formats, timing rules and bounds.
- [Hydra migration](https://github.com/Someblueman/flicker/blob/main/docs/hydra.md) — import a full native observer recording and compare both analysers.
- [Release checklist](https://github.com/Someblueman/flicker/blob/main/docs/release.md) — build and verify the wheel and source distribution.

## License

[MIT](https://github.com/Someblueman/flicker/blob/main/LICENSE). Flicker grew out
of [Hydra’s terminal tests](https://github.com/Someblueman/hydra).
[ORIGIN.md](https://github.com/Someblueman/flicker/blob/main/ORIGIN.md) records
the original implementation and what changed.
