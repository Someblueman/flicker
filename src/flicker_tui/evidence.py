"""Validate one untrusted v1 observation without interpreting terminal data."""

import math
import re
import signal
from itertools import groupby

from . import __version__, budget, trace
from .analysis import DISCLAIMER
from .limits import (
    MAX_BYTES,
    MAX_EVENTS,
    MAX_READ,
    MAX_WORK,
    Invalid,
    fields,
    integer,
    label,
    loads,
    read_file,
    require,
    size,
)

COUNTERS = "bytes writes unchanged full_clears rapid scrolls idle_cursor_moves switches resets"
PEAK = "worst_unchanged_per_screen"
MAX_REPORT = 16 * 1024 * 1024


def revision(value):
    require(
        type(value) is str
        and re.fullmatch(r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", value)
        and value.strip("0"),
        "expected full nonzero commit ID",
    )
    return value.lower()


def identity(sha, scenario):
    if scenario is not None:
        require(
            type(scenario) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", scenario),
            "invalid public scenario ID",
        )
    return dict(
        version=1,
        tool_version=__version__,
        scenario_id=scenario,
        revision=None if sha is None else revision(sha),
    )


def actions(plan):
    # Keep order and public timing only. Even hashes of short inputs can leak them.
    return [
        [key, value if key in ("phase", "observe_ms", "resize") else None]
        for step in plan["steps"]
        for key, value in step.items()
    ]


def check_identity(meta, phases):
    fields(
        meta,
        "version tool_version scenario_id revision"
        + (" actions" if type(meta) is dict and "actions" in meta else ""),
    )
    integer(meta["version"], 1, 1)
    meta["revision"] = identity(meta["revision"], meta["scenario_id"])["revision"]
    tool = meta["tool_version"]
    require(
        type(tool) is str and re.fullmatch(r"[0-9]{1,8}(\.[0-9]{1,8}){2}", tool),
        "invalid instrument version",
    )
    if "actions" not in meta:
        return
    steps = meta["actions"]
    require(type(steps) is list and 0 < len(steps) <= 512, "invalid action evidence")
    paths = {"startup": []}
    name = "startup"
    for step in steps:
        require(type(step) is list and len(step) == 2, "invalid action evidence")
        key, value = step
        if key == "phase":
            require(label(value) not in paths and name != "shutdown", "invalid phase order")
            name = value
            paths[name] = []
        elif key == "observe_ms":
            integer(value, 1, 3_600_000)
        elif key == "resize":
            paths[name].append(size(value))
        else:
            require(key in ("send", "wait_for") and value is None, "invalid action evidence")
    require(paths.keys() == phases.keys(), "action phases disagree")
    for name, path in paths.items():
        require(path == [r["size"] for r in phases[name]["resizes"]], "action resizes disagree")
    return list(paths)


def ratio(value, expected):
    if expected is None:
        require(value is None, "unexpected ratio")
    else:
        require(type(value) in (float, int) and value == expected, "inconsistent ratio")


def check_frame(f, start, stop):
    fields(f, COUNTERS + " id start_ns end_ns size cursor unchanged_share unchanged_per_screen")
    integer(f["id"], 1, MAX_EVENTS)
    integer(f["end_ns"], integer(f["start_ns"], start, stop), stop)
    cols, rows = size(f["size"])
    cursor = f["cursor"]
    require(type(cursor) is list and len(cursor) == 3 and type(cursor[2]) is bool, "invalid cursor")
    integer(cursor[0], 0, cols - 1)
    integer(cursor[1], 0, rows - 1)
    for key in COUNTERS.split():
        integer(f[key])
    writes, same = f["writes"], f["unchanged"]
    area = cols * rows
    require(
        same + f["rapid"] <= writes
        and f["full_clears"] * area + f["rapid"] <= writes <= MAX_WORK
        and 0 < f["bytes"] <= MAX_BYTES,
        "impossible refresh counts",
    )
    for key in ("resets", "switches", "idle_cursor_moves", "full_clears"):
        require(f[key] <= f["bytes"], "impossible control count")
    integer(f["scrolls"], 0, MAX_WORK)
    ratio(f["unchanged_share"], same / writes if writes else None)
    ratio(f["unchanged_per_screen"], same / area)


def check_phase(p, stop):
    fields(
        p,
        COUNTERS + " start_ns elapsed_ns frames resizes timeline mean_unchanged_per_screen " + PEAK,
    )
    start = integer(p["start_ns"], 0, stop)
    end = start + integer(p["elapsed_ns"], 0, stop - start)
    timeline, resizes = p["timeline"], p["resizes"]
    require(
        type(timeline) is list
        and len(timeline) == integer(p["frames"], 0, MAX_EVENTS)
        and type(resizes) is list
        and len(resizes) <= MAX_EVENTS,
        "invalid phase events",
    )
    last = start
    for r in resizes:
        fields(r, "ns size")
        last = integer(r["ns"], last, end)
        size(r["size"])
    last = start
    for f in timeline:
        check_frame(f, last, end)
        last = f["end_ns"]
    for key in COUNTERS.split():
        require(integer(p[key]) == sum(f[key] for f in timeline), "inconsistent phase total")
    values = [f["unchanged_per_screen"] for f in timeline]
    ratio(p[PEAK], max(values, default=None))
    # Python 3.12 changed sum(float); allow the error of naive v1 accumulation.
    mean = p["mean_unchanged_per_screen"]
    if values:
        require(
            type(mean) in (int, float)
            and 0 <= mean <= MAX_WORK
            and math.isclose(mean, math.fsum(values) / len(values), rel_tol=len(values) * 2**-52),
            "inconsistent mean",
        )
    else:
        ratio(mean, None)


def legacy_order(phases, grid):
    """Recover evidence order without relying on JSON object ordering."""

    def key(name):
        p = phases[name]
        return (p["start_ns"], name != "startup", bool(p["elapsed_ns"]))

    for _, group in groupby(sorted(phases, key=lambda n: (key(n), n)), key):
        # At a time tie only painted phases have IDs. A silent zero-length
        # phase may explain a grid change before a simultaneous paint.
        names = list(group)
        silent = [n for n in names if not phases[n]["frames"]]
        painted = [n for n in names if phases[n]["frames"]]
        for name in sorted(painted, key=lambda n: phases[n]["timeline"][0]["id"]):
            p = phases[name]
            required = p["timeline"][0]["size"]
            if p["frames"] == 1 and p["resizes"] and p["resizes"][0]["size"] == required:
                # An immediate resize makes the incoming grid immaterial.
                yield from silent
                silent.clear()
            elif required != grid:
                for other in silent:
                    path = phases[other]["resizes"]
                    if path and path[-1]["size"] == required:
                        silent.remove(other)
                        grid = required
                        yield other
                        break
            yield name
            if p["resizes"]:
                grid = p["resizes"][-1]["size"]
        for name in silent:
            yield name
            if phases[name]["resizes"]:
                grid = phases[name]["resizes"][-1]["size"]


def check_sequence(report, order):
    settings = report["settings"]
    grid = settings["size"]
    last = count = events = total = work = 0
    worst = None
    for name in order:
        p = report["phases"][name]
        require(last == p["start_ns"], "noncontiguous phases")
        last += p["elapsed_ns"]
        events += len(p["resizes"]) + int(name != "startup")
        total += p["bytes"]
        work += p["writes"]
        pending = iter(p["resizes"])
        resize = next(pending, None)
        previous = None
        for f in p["timeline"]:
            # v1 keeps resizes and frames separately. At a timestamp tie,
            # defer resizes until needed to explain a grid, split or span.
            gap = settings["gap_ns"]
            while resize and resize["ns"] <= f["start_ns"]:
                separated = previous is None or f["start_ns"] - previous > gap
                if resize["ns"] == f["start_ns"] == f["end_ns"] and grid == f["size"] and separated:
                    break
                grid = resize["size"]
                resize = next(pending, None)
                previous = None
            require(
                f["size"] == grid and (not resize or resize["ns"] >= f["end_ns"]),
                "inconsistent resize timeline",
            )
            require(previous is None or f["start_ns"] - previous > gap, "missing refresh boundary")
            previous = f["end_ns"]
            span = previous - f["start_ns"]
            require(not span or gap, "impossible refresh duration")
            reads = 1 + (span + gap - 1) // gap if gap else 1
            require(reads <= f["bytes"], "insufficient bytes for refresh duration")
            events += max(reads, (f["bytes"] + MAX_READ - 1) // MAX_READ)
            count += 1
            require(count == f["id"], "inconsistent refresh order")
            if worst is None or f["writes"] > worst["writes"]:
                worst = dict(f, phase=name)
        if p["resizes"]:
            grid = p["resizes"][-1]["size"]
    require(last == report["termination"]["ns"], "inconsistent end time")
    require(
        events <= MAX_EVENTS and total <= MAX_BYTES and work <= MAX_WORK, "capture limit exceeded"
    )
    require(trace.canonical(report["worst"]) == trace.canonical(worst), "inconsistent peak frame")
    heat = report["heat"]
    require(type(heat) is list and len(heat) <= 100_000, "invalid heatmap")
    index, repeats = -1, 0
    for pair in heat:
        require(worst and type(pair) is list and len(pair) == 2, "invalid heat entry")
        index = integer(pair[0], index + 1, math.prod(worst["size"]) - 1)
        repeats += integer(pair[1], 1, MAX_WORK)
    require(repeats == (worst["unchanged"] if worst else 0), "inconsistent heatmap")


def validate(r):
    require(type(r) is dict and "comparisons" not in r, "expected one measurement report")
    require(r.get("exit_code") != 2, "incomplete input measurement")
    fields(
        r,
        "version scope settings termination phases heat worst failures error warnings "
        "exit_code"
        + (" provenance" if "provenance" in r else "")
        + (" final" if "final" in r else ""),
    )
    integer(r["version"], 1, 1)
    require(r["scope"] == DISCLAIMER and r["error"] is None, "invalid measurement scope or error")
    trace.check_header(r["settings"])
    end = r["termination"]
    fields(end, "ns reason status")
    stop = integer(end["ns"])
    if end["reason"] == "exit":
        integer(end["status"], 0, 0)
    elif end["reason"] == "duration":
        require(
            integer(end["status"], -255, 255) in (0, -signal.SIGTERM, -signal.SIGKILL),
            "unexpected child failure",
        )
    else:
        require(
            end["reason"] in ("demo", "import") and end["status"] is None,
            "unsuccessful measurement",
        )
    if "final" in r:
        require(end["reason"] == "demo" and type(r["final"]) is str, "unexpected demo field")
    warnings = r["warnings"]
    require(
        type(warnings) is list
        and len(warnings) <= 128
        and all(type(w) is str and 0 < len(w) <= 256 for w in warnings),
        "invalid warnings",
    )
    phases = r["phases"]
    require(type(phases) is dict and "startup" in phases and len(phases) <= 128, "invalid phases")
    for name, phase in phases.items():
        label(name)
        check_phase(phase, stop)
    order = check_identity(r["provenance"], phases) if "provenance" in r else None
    check_sequence(r, order or legacy_order(phases, r["settings"]["size"]))
    for name in r["settings"]["required"]:
        require(name in phases and phases[name]["writes"], "missing required paint in " + name)
    for name in r["settings"]["budgets"]:
        require(name in phases, "missing budget phase " + name)
    failures = budget.evaluate(phases, r["settings"]["budgets"])
    require(
        trace.canonical(failures) == trace.canonical(r["failures"])
        and integer(r["exit_code"], 0, 1) == int(bool(failures)),
        "contradictory budget verdict",
    )
    return r


def load(path, side):
    try:
        data = read_file(path, MAX_REPORT)
        # Bound allocation before json.loads. Even 20k frames plus a full
        # 100k-cell heatmap fit well below these structural limits.
        require(
            data.count(b"[") + data.count(b"{") <= 220_000 and data.count(b",") <= 1_000_000,
            "report structure limit exceeded",
        )
        return validate(loads(data))
    except Invalid as exc:
        raise Invalid(side + ": " + str(exc)) from None
    except OSError:
        raise Invalid(side + ": cannot read report") from None
