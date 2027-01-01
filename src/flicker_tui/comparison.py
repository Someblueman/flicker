"""Join validated reports by phase. Presenters consume Comparison, never raw reports."""

from dataclasses import asdict, dataclass, field
from fractions import Fraction
from math import prod

from . import budget, policy
from .evidence import PEAK


@dataclass
class Row:
    phase: str
    metric: str
    unit: str
    base: int | float | None
    head: int | float | None
    allowances: dict
    delta: int | float | None = None
    percentage: float | None = None
    state: str = "unavailable"
    reasons: list[str] = field(default_factory=list)
    absolute_limit: int | float | None = None
    relative_failure: bool = False


@dataclass
class Comparison:
    base: dict | None = None
    head: dict | None = None
    compatibility: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: dict = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)
    baseline_failures: list[dict] = field(default_factory=list)
    absolute_failures: list[dict] = field(default_factory=list)
    relative_failures: list[dict] = field(default_factory=list)
    strict: bool = False
    policy: bool = False
    error: str | None = None

    @property
    def exit_code(self):
        if self.error or self.compatibility:
            return 2
        return int(bool(self.absolute_failures or self.relative_failures))

    def document(self):
        return dict(kind="flicker-comparison", version=1, exit_code=self.exit_code, **asdict(self))


def value(phase, metric):
    if phase is None:
        return None
    if metric == PEAK:
        return max(
            (Fraction(f["unchanged"], prod(f["size"])) for f in phase["timeline"]), default=None
        )
    return phase[metric]


def number(n):
    return float(n) if isinstance(n, Fraction) else n


def difference(name, metric, base, head, rule):
    row = Row(name, metric, policy.UNITS[metric], number(base), number(head), rule)
    if base is None or head is None:
        for side, operand in (("base", base), ("head", head)):
            if operand is None:
                row.reasons.append(side + " observation unavailable")
        return row
    delta = head - base
    row.delta = number(delta)
    if not delta:
        row.state, row.percentage = "unchanged", 0
    elif not base:
        row.state = "new"
        row.reasons.append("zero baseline")
    else:
        row.state = "increase" if delta > 0 else "improvement"
        row.percentage = float(100 * delta / base)
    row.relative_failure = policy.exceeds(base, head, rule)
    if row.relative_failure:
        row.reasons.append("increase exceeds policy")
    return row


def identity(report):
    meta = report.get("provenance", {})
    return {key: meta.get(key) for key in ("revision", "scenario_id", "tool_version")}


def check_pair(result, base, head, expected):
    issues = result.compatibility
    for key in ("size", "gap_ns", "rapid_ns", "budgets", "required"):
        a, b = base["settings"][key], head["settings"][key]
        if a != b:
            issues.append("different " + key)
    if base["termination"]["reason"] != head["termination"]["reason"]:
        issues.append("different measurement modes")
    for key in ("scenario_id", "tool_version"):
        if result.base[key] != result.head[key]:
            issues.append("different or missing " + key)
    if not all((*result.base.values(), *result.head.values())):
        result.notes.append("identity unverified")
    steps = [r.get("provenance", {}).get("actions") for r in (base, head)]
    if all(steps) and steps[0] != steps[1]:
        issues.append("different scenario actions")
    if not all(steps):
        result.notes.append("scenario actions unverified")
    if expected:
        for side, meta, sha in zip(("base", "head"), (result.base, result.head), expected[:2]):
            if meta["revision"] != sha or meta["scenario_id"] != expected[2]:
                issues.append(side + " identity mismatch")
        if not all(steps) or any(r["termination"]["reason"] != "exit" for r in (base, head)):
            issues.append("expected two labelled scenario tests")
    # Equal start times alone cannot prove ordering. Use refresh order within
    # each observation to break ties, never equate IDs across measurements.
    left, right = base["phases"], head["phases"]
    common = sorted(left.keys() & right.keys())
    for i, name in enumerate(common):
        for other in common[:i]:
            if direction(left, name, other) * direction(right, name, other) < 0:
                issues.append("different phase order")
                return


def direction(phases, a, b):
    x, y = phases[a], phases[b]
    if x["start_ns"] != y["start_ns"]:
        return x["start_ns"] - y["start_ns"]
    if x["frames"] and y["frames"]:
        return x["timeline"][0]["id"] - y["timeline"][0]["id"]
    return x["elapsed_ns"] - y["elapsed_ns"]


def priority(row):
    failed = row.absolute_limit is not None or row.relative_failure
    return (
        not failed,
        row.state not in ("increase", "new"),
        -abs(row.delta or 0),
        row.phase,
        row.metric,
    )


def compare(base, head, rules=None, strict=False, expected=None):
    result = Comparison(
        identity(base),
        identity(head),
        strict=strict,
        policy=bool(rules),
        baseline_failures=base["failures"],
        absolute_failures=head["failures"],
    )
    rules = rules or {}
    check_pair(result, base, head, expected)
    for side, report in (("base", base), ("head", head)):
        material = budget.material_warnings(report["warnings"])
        result.warnings[side] = dict(
            material=len(material), advisory=len(set(report["warnings"]) & budget.ADVISORY)
        )
        if strict and material:
            result.compatibility.append(side + " material warnings under strict mode")
    limits = {
        (f["phase"], PEAK if f["metric"] == "unchanged_per_screen" else f["metric"]): f["allowed"]
        for f in head["failures"]
    }
    for name in sorted(base["phases"].keys() | head["phases"].keys() | rules.keys()):
        a, b = base["phases"].get(name), head["phases"].get(name)
        for side, phase, meta in (("base", a, result.base), ("head", b, result.head)):
            meta.setdefault("frames", {})[name] = phase["frames"] if phase else None
            if phase is None:
                result.compatibility.append(side + " missing phase " + name)
        if a and b and [s["size"] for s in a["resizes"]] != [s["size"] for s in b["resizes"]]:
            result.compatibility.append("different resizes in " + name)
        for metric in policy.UNITS:
            rule = rules.get(name, {}).get(metric, {})
            row = difference(name, metric, value(a, metric), value(b, metric), rule)
            if rule and row.state == "unavailable":
                result.compatibility.append("missing policy evidence for " + name + " " + metric)
            row.absolute_limit = limits.get((name, metric))
            if row.absolute_limit is not None:
                row.reasons.append("candidate exceeds absolute budget")
            result.rows.append(row)
    result.rows.sort(key=priority)
    result.relative_failures = [
        dict(phase=r.phase, metric=r.metric) for r in result.rows if r.relative_failure
    ]
    return result
