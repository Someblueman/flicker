"""Bounded summaries from validated public labels, fixed reasons and numbers."""

from .evidence import PEAK

NAMES = {PEAK: "peak screens", "full_clears": "full clears"}
LIMIT = 8


def fmt(n, signed=False, percent=False):
    if n is None:
        return "n/a"
    sign = "+" if signed and n > 0 else ""
    if isinstance(n, int):
        return f"{sign}{n:,}"
    if percent:
        text = f"{n:,.2f}".rstrip("0").rstrip(".")
        if text in ("0", "-0") and n:
            return f"{n:+.3g}"
    else:
        text = f"{n:,.6g}"
    return sign + text


def limit_text(row):
    limits = []
    if row.absolute_limit is not None:
        limits.append("max " + str(row.absolute_limit))
    if row.relative_failure:
        rule = row.allowances
        parts = []
        if "max_increase" in rule:
            parts.append("+" + str(rule["max_increase"]))
        if "max_increase_pct" in rule:
            parts.append("+" + str(rule["max_increase_pct"]) + "%")
        limits.append(" / ".join(parts))
    return ", ".join(limits) or "-"


def cells(row):
    change = "new" if row.state == "new" else "n/a"
    if row.percentage is not None:
        change = fmt(row.percentage, True, True) + "%"
    return (
        row.phase,
        NAMES.get(row.metric, row.metric),
        fmt(row.base),
        fmt(row.head),
        fmt(row.delta, True),
        change,
        limit_text(row),
    )


def summary(result, markdown=False):
    verdict = ("PASS", "FAIL", "INCOMPLETE")[result.exit_code]
    title = ("### " if markdown else "") + "Flicker " + verdict
    if result.error:
        yield title
        yield result.error
        return
    a, b = result.base, result.head
    scenario = b["scenario_id"] or "unlabelled"
    yield (
        f"{title} · `{(a['revision'] or '?')[:8]}` → `{(b['revision'] or '?')[:8]}` · `{scenario}`"
    )
    absolute, relative = len(result.absolute_failures), len(result.relative_failures)
    yield (
        f"{absolute + relative} breaches ({absolute} absolute, {relative} relative)"
        + ("" if result.policy else " · no relative policy")
    )
    if result.compatibility:
        yield "Incomplete evidence · " + " · ".join(f"`{s}`" for s in result.compatibility[:4])
    if result.baseline_failures:
        yield f"Baseline had {len(result.baseline_failures)} absolute breaches."
    yield from result.notes
    for side, w in result.warnings.items():
        if any(w.values()):
            yield f"{side} warnings · {w['material']} material, {w['advisory']} advisory"
    # Avoid filling the phone-sized summary with incidental silent phases.
    relevant = [r for r in result.rows if r.delta or r.allowances or r.absolute_limit is not None]
    rows = (relevant or result.rows)[:LIMIT]
    if rows:
        phase, metric, _, _, delta, change, _ = cells(rows[0])
        if markdown:
            yield ""
        if any(r.delta for r in result.rows) or absolute:
            yield f"Top change · `{phase}` {metric} {delta} ({change})"
        else:
            yield "No change in comparable metrics."
        yield ""
        headers = ("Phase", "Metric", "Base", "Head", "Delta", "Change", "Breach")
        table = [headers, *(cells(row) for row in rows)]
        if markdown:
            yield "| " + " | ".join(headers) + " |"
            yield "|---|---|---:|---:|---:|---:|---|"
            for phase, *data in table[1:]:
                yield f"| `{phase}` | " + " | ".join(data) + " |"
        else:
            widths = [max(map(len, col)) for col in zip(*table)]
            for line in table:
                yield "  ".join(
                    t.ljust(w) if i < 2 else t.rjust(w)
                    for i, (t, w) in enumerate(zip(line, widths))
                )
        if len(result.rows) > len(rows):
            yield ""
            yield f"{len(result.rows) - len(rows)} more rows omitted."
    if markdown:
        command = "flicker compare base.json head.json"
        if result.strict:
            command += " --strict"
        if result.policy:
            command += " --policy policy.json"
        yield f"\nReproduce with `{command}`."


def markdown(result):
    return "\n".join(summary(result, True)) + "\n"
