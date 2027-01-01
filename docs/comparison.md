# Comparing saved repaint measurements

BASE is the reference and HEAD is the candidate. These commands read files
only. They need neither an application nor access to Git or GitHub.

```sh
flicker compare base.json head.json
flicker compare base.json head.json --json -
flicker compare base.json head.json --strict --policy ci/repaint-policy.json \
  --json comparison.json --markdown comparison.md
```

Use regular files with distinct destinations. JSON stdout contains one
document. Without JSON stdout, the terminal shows up to eight rows, putting
breaches first, then increases, ordered within groups by magnitude. Comparing
magnitudes across units is a display heuristic. The full JSON preserves all
metrics. A sample [PR summary](../examples/ci/README.md) shows both limits.

## Migration and identity

Existing [v1 reports](formats.md) need no conversion. Use one complete
measurement, including its timelines and heatmap. A whole demo is a wrapper.
An individual demo case works and its synthetic final text is discarded.
Two old reports have an explicit **identity unverified** note. Compare
unlabelled files together, or recapture both with matching scenario and
instrument metadata. The tool does not inspect the current checkout.

```sh
# In each clean checkout, use that checkout's full commit ID for SHA.
flicker test --revision "$SHA" --scenario-id counter --scenario "$TRUSTED/counter.json" \
  --json "$OUTPUT" -- python3 -I app.py
# Require the expected labels and direct test evidence for CI.
flicker compare base.json head.json --expect "$BASE_SHA" "$HEAD_SHA" counter \
  --strict --policy "$TRUSTED/repaint-policy.json"
```

Supplying either label adds `provenance` with integer `version: 1`,
`tool_version` (three numeric components), `revision` (40 or 64 nonzero-as-a-whole
hex digits normalized to lowercase) and `scenario_id` (same public ASCII
syntax as a phase). Missing labels are null. Labelled tests include ordered
`actions` pairs of action name and value. Phase, resize and observe_ms retain
public values. Send and wait_for have null values. Never put secrets in labels.
The labels are claims. Neither the labels nor visible action structure can
authenticate the run or distinguish changed private inputs. Use the same
trusted scenario, dependency set, instrument build and observation plan.

A v1 trace retains the timing parameters, phases, reads, resizes, required
list and budgets. It has no provenance or interaction plan. Supply known
labels explicitly with `flicker replay capture.jsonl --revision "$SHA"
--scenario-id counter --json base.json`. Replay comparisons note missing
action evidence and cannot satisfy `--expect`. The checksum is unchanged.

## Evidence and verdict

The loader limits each report to 16 MiB and a policy to 256 KiB. Use UTF-8,
unique keys, finite numbers, exact v1 fields and the [capture bounds](formats.md).
It checks refresh IDs and intervals within each report, totals, ratios, peak
frame, heat, termination, required paint and recomputed budget evidence.
It rejects exit 2, failed children, incomplete records and unknown fields.
A planned profile stop can have a termination signal. Use matching measurement
modes. Timing and grouping may differ. No frame identity is shared across runs.

Phases join by name. Changed initial grid, ordered per-phase resize sizes,
gap, rapid window, phase order where observable, required list, absolute
budgets, scenario ID, instrument version or conflicting known actions make
the comparison incomplete. JSON object order is irrelevant. Unlabelled v1
reports may lack evidence of the order of simultaneous silent events.
Counts for a present silent interval are zero. Its peak and mean are unavailable.
A missing phase has no observations, even for counts.

* **0** — complete and passing. A failed baseline alone is historical.
* **1** — candidate absolute failure, configured increase breach, or both.
  Even a large improvement can leave the candidate above budget.
* **2** — invalid, missing or incompatible evidence, output error, or material
  warnings on either side under `--strict`. This takes precedence over 1.
  Title/icon changes and synchronized output annotations remain advisory.
  Unknown warnings count as material. An already invalid input stays invalid.

Read timing, PTY buffering and machine load can change the grouping and peak.
Choose explicit `observe_ms` windows long enough for delayed redraws, repeat
trials on comparable runners, and check variability before choosing limits.
A single comparison establishes neither significance nor visible flicker.

## Increase policy v1

[Example file](../examples/repaint-policy.json)

```json
{
  "version": 1,
  "phases": {
    "update": {
      "writes": {"max_increase": 10, "max_increase_pct": 15},
      "full_clears": {"max_increase": 0},
      "rapid": {"max_increase": 2}
    }
  }
}
```

Each named phase and metric needs a nonempty rule. Counts use integer
`max_increase` in native units. Peak screens and `max_increase_pct` accept
decimals that round-trip through a JSON float. All limits are nonnegative
and at most 2^63 − 1. Use 15 for 15%. A positive delta fails only if it
exceeds **every** provided allowance. Equality passes. At base zero, new work
exceeds any percentage allowance, so an absolute allowance decides when
present. Missing evidence for a requested metric produces exit 2. Nothing
is implicitly gated beyond the existing budgets.

## Comparison JSON v1

`kind` is `flicker-comparison`. Integer `version` is 1. Consumers should
check `exit_code` first. The typed `Comparison` from `comparison.compare`
and its `document()` are the integration boundary for a future HTML viewer.
Render the ordered rows and stored verdict directly. Never recompute policy
in a presenter.

* `base` and `head` include revision, scenario_id, tool_version and a phase
  map of `frames`. `compatibility` lists blocking findings. `notes` contains
  nonblocking caveats. `warnings` gives material and advisory counts per side.
  `strict` and `policy` indicate enabled checks. A load failure can leave both
  identities null and rows empty, with a fixed `error`.
* Each `rows` entry has `phase`, `metric`, `unit`, `base`, `head`, `delta`,
  `percentage`, `state`, `allowances`, `reasons`, `absolute_limit` (when
  breached) and `relative_failure`. Metrics are writes and unchanged (cells),
  full_clears (clears), rapid (candidates), bytes and worst_unchanged_per_screen
  (maximum unchanged cells divided by that refresh’s grid area, in screens).
  Unchanged count differs from share, which would be total unchanged divided
  by total writes. We omit share and do not average refresh percentages.
* Delta is head minus base. For positive base, percentage is 100 × delta / base.
  Positive is `increase`, negative is `improvement`, equality is `unchanged`
  (including 0 → 0 at 0%). Zero → positive is `new` with null percentage.
  Missing operands produce `unavailable`, null delta and percentage, with
  reasons. Thresholds use exact counts or fractions of screen areas and
  decimal allowances. Human percentages are normally rounded to two places.
* `baseline_failures` and `absolute_failures` hold verified v1 budget failures
  for base and head respectively. Only these locate first offending refreshes.
  `relative_failures` references rows by phase and metric. Phase-wide changes
  cannot identify a causal frame.
