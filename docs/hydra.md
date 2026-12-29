# Hydra migration note

Keep the native observer, existing U6 and local application checks running.
There is no dependency change to Hydra in this release candidate.

## Compare a single controlled run

1. In Hydra at the [reference revision](../ORIGIN.md), run
   `make test-acceptance` in the intended disposable fixture environment at
   both 80×24 and 140×40. While the observer directory still exists, retain
   the **full** `terminal.raw`, `terminal.index`, original dimensions, U6
   results, phase marks and resize marks locally. Require observer success,
   no overflow, matching byte total and final sequence. A self-consistent
   prefix alone cannot prove completeness. Clipped `recording-<phase>.raw`
   files have neither read timing nor starting state. Never time them by
   guessing, sleeping between chunks or assigning a single timestamp.
2. Feed those same complete bytes and reads to both original
   `Recording.analyse` and Flicker. Use original (start, end] read sequence
   boundaries. Create a local marker file as below. Add distinct gap
   phases after each measured end so navigation bytes stay out. Keep
   all prelude and gap reads to reconstruct the screen.
3. Compare each phase's byte total and size history first, then per-refresh
   deltas and cursor traces. Reconcile differences listed below against
   controls before changing a threshold. Keep U6.f retention/completeness
   assertions in Hydra. Repeat on controlled busy and idle runs. Do not
   replace duplicate code until unexplained differences are resolved.
4. After review and publication, pin the chosen Flicker wheel by exact
   release version and SHA-256 in Hydra's test tooling. Install with
   `python -m pip install --require-hashes -r <locked-test-requirements>`
   in a dedicated test environment. For local comparison today use the
   built wheel by path. Keep native setup, app actions and U6 assertions
   in Hydra. Consume report v1, require exit 0 and check the version
   before comparing metrics. The importer itself sets no U6 thresholds.

## Convert native evidence

```sh
flicker import-hydra terminal.raw terminal.index --size 80x24 \
  --markers marks.json --record imported.jsonl --json imported.json
flicker replay imported.jsonl --html imported.html
```

The index has one decimal `sequence observed_ns offset length` tuple per
line. Sequences start at 1 and advance by 1, timestamps never decrease,
offsets start at 0 and lengths are positive, contiguous and cover the file.
An empty index is not evidence. Initial size is required. The observer's
32 MiB cap exceeds Flicker's 8 MiB output cap. Oversized runs must be
recaptured within limits, never clipped. There are also event and work
[bounds](formats.md).

Optional `marks.json` is a JSON array in application order. Synthetic shape:

```json
[
  {"after": 2, "observed_ns": 15000000, "type": "phase", "value": "resize"},
  {"after": 2, "observed_ns": 16000000, "type": "resize", "value": [140,40]},
  {"after": 5, "observed_ns": 40000000, "type": "phase", "value": "shutdown"}
]
```

`after` is the number of complete reads before applying the event, including
zero. Use actual observer-clock ns between the adjacent reads (ties follow
array order). For a resize in the original replay, count reads with timestamps
strictly less than the recorded resize time. If a controller-side phase mark
lags the next read, use a known matching observer snapshot time or omit that
marker and flag the segment as unavailable. No invented precision. The
first known read or marker defines zero and the last defines the end.
With no markers the importer reports one `startup` phase at the supplied
dimensions. Do not infer idle duration from missing trailing events.

## Keep Hydra's policy

| Phase | Controlled action and local assertions |
| --- | --- |
| idle / U6.a | Observe Work for 30 s. Check saved selection before/after, cursor hidden in every refresh, zero idle cursor moves, clears and rapid candidates. |
| stream / U6.b | Attach, emit 300 paced lines, check zero clears, rapid and idle cursor moves. |
| poll / U6.c | Trigger local spawn and outcome, verify visible resulting state, enforce stream limits. |
| switch / U6.d | Cycle focus six times with Tab and visit screens 3, 4, 2, 1. Check clears, rapid and idle moves as above. Report ratios without limiting them. |
| resize / U6.e | Change to the other grid and back. Allow at most two explicit clears across the combined phase and zero rapid candidates. |

For idle, stream and poll, Hydra's reference bounds are 0.25 worst and 0.05
mean. Use the per-phase JSON fields below and retain the mean check in
Hydra. Silent idle has no ratio or cursor samples. Accept that absence only
with independent evidence of the full observed interval and unchanged
selection. For stream and poll, require evidence that the workload occurred.

| Hydra field | Flicker v1 |
| --- | --- |
| frames, bytes, writes, full_clears, scrolls, idle_cursor_moves | Same phase keys |
| identical_rewrites | unchanged |
| worst_identical_fraction, mean_identical_fraction | worst_unchanged_per_screen, mean_unchanged_per_screen |
| blinks | rapid (candidate cells) |
| cursor_positions, cursor_hidden_throughout | Derive from each timeline cursor triple, null for no samples |
| retained_bytes | Confirm complete observer totals and trace integrity separately |

Flicker closes refreshes before resize and charges trailing idle moves to
the correct refresh. It uses each grid's actual area, reports missing ratios
as null and treats ED 3, buffer activation and RIS separately from explicit
ED 2 clears. It models additional styles, marks and ECH, and clears stale
candidate history after structural changes. The 100 ms candidate window
is independent of the 5 ms burst boundary, following the original code.
