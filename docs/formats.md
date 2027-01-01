# Flicker v1 formats

All files are UTF-8. JSON field names are case sensitive. In scenarios and
traces reject extra or duplicate fields, unknown actions, invalid ranges,
non-integer counts (including booleans) and unknown versions. Times use a
monotonic observer clock, relative to the session origin. Equal timestamps
keep file order.

## Scenario

See [counter.json](../examples/counter.json) for the complete v1 object.
All five fields are required. Use integer `version` 1, `size` [columns, rows],
`timeout_ms` (1–3,600,000 for the whole interaction and exit), a nonempty
`steps` list and `budgets` (an object, possibly empty). Each step is an object
with exactly one action:

| Key | Value | Effect |
| --- | --- | --- |
| `phase` | Unique public label matching `[A-Za-z][A-Za-z0-9_-]{0,39}` | Finish the prior phase. Initial label is `startup`. Optional `shutdown` must be last. |
| `send` | Nonempty literal UTF-8 string | Write to the master. Use JSON escapes like `"n\n"`, `"\u001b[A"` or `"\u0003"`. The child's line discipline still applies. |
| `wait_for` | Nonempty printable string or lines joined by LF | Find a case-sensitive substring of the current grid, blanks included. Rows are joined by LF. Wide continuations contribute no text. |
| `observe_ms` | Positive integer up to timeout | Drain output for this many ms. Early EOF fails. |
| `resize` | [columns, rows] | Apply TIOCSWINSZ to the PTY and resize both buffers before the next read. |

A phase with only observation declares an interval that can be silent.
Otherwise an active, non-shutdown phase must paint. Empty startup is allowed
before an immediate phase marker if startup is unbudgeted. Empty intermediate
phases fail. Outside shutdown, allow the app to paint after the last input
before advancing phases or ending. A wait after sending also requires a
write after the last input chunk. This establishes activity, not causality.
Use a distinct expected string and keep it visible until the next interaction.
Multiple updates in a single read can hide intermediate states. The driver
does not interpret hotkey names or inject delays between steps. After the
steps, it drains to EOF and checks child exit. Mark shutdown explicitly before
sending quit so that restoring a shell buffer doesn't affect an update.

`budgets` maps declared labels to nonempty objects with any combination of
`max_writes`, `max_full_clears`, `max_rapid` (nonnegative integer totals)
and `max_unchanged_per_screen` (finite fraction 0–1,000,000,000 applied to the
worst refresh). All maxima are inclusive. No refresh means no ratio evidence,
so use a count budget for silence. There are no implicit application thresholds.

## Trace JSON Lines

Request with `--record PATH`. Treat the entire file as sensitive. A complete
file has a header, zero or more events, then one completion. A failed test
with exit 1 can be saved. Operational errors cannot produce a valid recording.
Replay checks the entire stream including its checksum, never runs commands,
and uses the budgets already in the header. It does not repeat assertions or
authenticate the observer. Only use trusted evidence for CI.

Example header and event lines (completion omitted here):

```jsonl
{"type":"header","version":1,"size":[80,24],"gap_ns":5000000,"rapid_ns":100000000,"budgets":{},"required":[]}
{"type":"output","ns":0,"value":"Sm9iczogNw=="}
{"type":"phase","ns":10000000,"value":"update"}
{"type":"resize","ns":11000000,"value":[140,40]}
```

* Header `required` is a unique list of phases needing at least one write.
  Timing parameters are integer ns in [0, 60,000,000,000]. CLI milliseconds
  accept up to six fractional digits. Profile seconds accept up to nine,
  greater than 0 and at most 3,600.
* Every event is exactly `type`, `ns` and `value`. Output is one nonempty
  read in canonical padded standard base64. Phase and resize use scenario
  values. There are no input or command events. The first event can have a
  nonzero timestamp.
* Last object has `type` equal to `complete`, `ns` at or after the last event,
  `reason` (`exit`, `duration`, `import`, `demo`), `status` (zero for success,
  signed subprocess return code for planned sampling, null for import/demo)
  and `sha256`. Negative codes indicate signals. Only planned sampling can
  finish with a signal. The digest is lowercase hex SHA-256 over the header
  and events in order, followed by the three-field object `ns, reason, status`.
  Encode **each** as Python `json.dumps(obj, sort_keys=True, separators=(",", ":"))`
  with default ASCII escaping, UTF-8 bytes and one LF. This detects accidental
  corruption independent of JSON whitespace. It provides no authenticity.
  For synthetic fixtures see [demo.py](../src/flicker_tui/demo.py).

## Report JSON

Use `--json FILE` or `--json -`. All variants have integer `version: 1` and
`exit_code`. Demo wraps four reports under `comparisons`, keyed by renderer,
and adds synthetic `final` text to each. A preflight error may contain only
version, exit code, `scope`, `error` and `failures`. Treat any exit 2 as
incomplete even if partial totals exist.

* `scope` describes the measurement boundary. `settings` is the trace header.
  `termination` gives ns, reason and status, including `failure` or null status
  when launch or interaction fails. `warnings` lists model limitations seen,
  `error` is a safe diagnostic or null. Child output is never copied to errors.
* `phases` maps labels to `start_ns`, `elapsed_ns`, `frames` (estimated refresh
  count), `resizes` (ordered ns and size), `timeline`, totals below, and
  `mean_unchanged_per_screen` and `worst_unchanged_per_screen`. Timeline
  elements have global 1-based `id`, first and last read `start_ns`, `end_ns`,
  `size`, final `cursor` [zero-based x, y, visible], the same counters,
  `unchanged_share` and `unchanged_per_screen`. One read has zero time span.
  A control-only read still contributes bytes. Empty intervals have no frames.
* `worst` duplicates the first highest-write refresh with its `phase` or is
  null. `heat` is a sparse sorted array of [row-major cell index, unchanged
  count] for that refresh. Index = y × columns + x. Absent cells have zero
  repeats. Coordinates combine work across buffers in the same refresh.
* `failures` gives phase, metric, observed, allowed, first_ns, frame and
  at_crossing. Evidence identifies the first offending refresh's start
  and the accumulated count (or that frame's ratio), not an exact paint time.

| Counter | Unit |
| --- | --- |
| bytes | Raw read bytes, including controls |
| writes | Explicit glyph cells (including wide continuations), combining updates and erased cells |
| unchanged | Writes matching glyph, width, foreground, background and tracked style flags |
| full_clears | Explicit CSI 2 J. ED 3 clears saved lines and is ignored. ED 0 from home remains a partial command. |
| rapid | Candidate restorations charged at restore time |
| scrolls | Model scroll steps, including margin linefeeds |
| idle_cursor_moves | Explicit CSI placements or movements followed by another placement or burst end without a write |
| switches, resets | Actual alternate-buffer transitions and RIS events, separate from explicit clears |

Divide unchanged by writes for share (null at zero writes) and by current area
for screen-relative work. Average the latter with one vote per refresh. A
missing mean or peak is null. Repeated work may exceed area. Totals use zero
for observed silence. Flush pending cursor accounting before taking deltas.
CR, tabs and implicit cursor progress are not CSI placements.

A partial EL, ED or ECH removing a nonblank glyph remembers its coordinate,
glyph and read timestamp. The next non-space paint there consumes the entry.
The same glyph within the inclusive rapid window counts once regardless of
style. Expired entries cannot count. Phase and refresh boundaries preserve
history and split parser state. Full clears, resets, buffer changes, resizes,
scrolls and structural edits invalidate candidates conservatively.

## Bounds and confidence

* Up to 500 × 200 cells, 128 phases, 512 scenario steps, 256 KiB per
  scenario or marker file, 65,536 UTF-8 bytes per input or wait. Counts and
  timestamps fit nonnegative signed 64-bit integers.
* Up to 8 MiB of decoded output, 65,536 bytes per read, 20,000 events,
  16 MiB per trace and 100,000 bytes per JSONL line. A separate 8,000,000
  unit work cap charges writes, grid scans, reallocations and structural
  operations to bound small sequences that expand to large work.
* CSI parameters and intermediates below 256 bytes, at most 64 numbers up
  to 65,535. Structural repetitions are clipped to grid extents. Control
  strings allow 8,192 bytes including terminator, glyphs up to 64 code
  points. Exceeded hard limits and unfinished UTF-8 or controls at EOF fail
  with exit 2. Unsupported complete sequences can yield advisory warnings.
* Width follows Python Unicode East Asian W/F. Combining marks append to
  the preceding base. Emoji clusters, complex scripts, ambiguous width,
  bidirectional layout, unusual charsets and grapheme boundaries may differ.
  Resize copies the intersection without reflow. Scroll, insert/delete,
  wide-edge repairs and implicit buffer initialization are structural, with
  no simulated writes for shifted or allocated cells.
* Common SGR colours (indexed and semicolon RGB), bold, dim, italic, underline,
  inverse, concealed and strike are tracked by value. Actual palette, font,
  contrast, cursor shape and graphics are unknown. OSC and other control
  strings are discarded. Buffer modes are approximated. DEC 2026 synchronized
  output is annotated but grouping still follows reads. There are no device
  replies. Read timing reflects PTY buffering, the observer and OS scheduling.
  Use representative sizes and repeat live comparisons.

### Repeat and restore

CSI Ps b (REP) paints the preceding printable ASCII character Ps additional
times using the active rendition, the normal wrap and scroll rules and the
same work limit. Omitted or zero Ps means one. With no preceding graphic
(including after RIS), REP does nothing. Non-ASCII and combining predecessors
are outside this subset. Their repetitions are skipped with a material
warning, so ordinary totals can undercount. Only bytes read contribute to
`bytes`. A read boundary does not reset the parser or repeat state.

CSI s and CSI u save and restore position. ESC 7 and ESC 8 also save and
restore tracked rendition by value. Restores cancel pending wrap. The model
keeps separate saves per family and buffer, with a separate position and
rendition for return from alternate mode 1049. Resize clamps saved positions
and RIS resets them.

### Confidence policy

Ordinary tests and replays report warnings about unsupported complete
sequences and still evaluate budgets. With `--strict`, only title or icon
changes (OSC 0, 1 or 2) and synchronized output annotations remain advisory.
These do not change modelled cells or the read-based grouping rule. All
other warnings are material because they can affect placement, width,
style, erasure or subsequent counts. These include invalid UTF-8, unsupported
REP glyphs, unknown ESC or CSI commands, private modes, unsupported colours
and other discarded control strings. Diagnostics use fixed categories and
omit payloads. Strict mode cannot detect every difference from an emulator.

Exit 0 means complete under the chosen policy and within budget. Exit 1
indicates a measured breach. Exit 2 covers invalid input, operational errors
and material strict uncertainty, even when `failures` also lists breaches.
See `error` for the reason. No completed trace is saved on exit 2. Policy
is selected at evaluation time, so `flicker replay --strict FILE` can check
an ordinary v1 recording without changing its header or checksum.

## Comparing measurements

A v1 report can additionally carry versioned `provenance` when explicitly
labelled. See [saved comparisons](comparison.md) for its fields, migration
from v0.1, the policy format and the separate comparison document. Scenario
and trace formats, including the checksum domain, are unchanged.
