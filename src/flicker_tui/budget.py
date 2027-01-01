"""Turn phase totals into actionable CI evidence."""

import math

from .limits import integer, label, require

LIMITS = {
    "max_full_clears": "full_clears",
    "max_writes": "writes",
    "max_rapid": "rapid",
    "max_unchanged_per_screen": "unchanged_per_screen",
}


def validate(budgets):
    require(type(budgets) is dict and len(budgets) <= 128, "invalid budgets")
    for name, limits in sorted(budgets.items()):
        label(name)
        require(type(limits) is dict and limits, "empty or invalid budget")
        for key, value in limits.items():
            require(key in LIMITS, "unknown budget")
            if key == "max_unchanged_per_screen":
                require(
                    type(value) in (int, float) and 0 <= value <= 10**9 and math.isfinite(value),
                    "invalid ratio",
                )
            else:
                integer(value)


def evaluate(phases, budgets):
    failures = []
    for name, limits in sorted(budgets.items()):
        require(name in phases, "missing budget phase")
        phase = phases[name]
        for key, limit in sorted(limits.items()):
            metric = LIMITS[key]
            relative = metric == "unchanged_per_screen"
            observed = phase["worst_unchanged_per_screen" if relative else metric]
            require(observed is not None, "missing refresh for ratio budget")
            if observed <= limit:
                continue
            total = 0
            for frame in phase["timeline"]:
                total = frame[metric] if relative else total + frame[metric]
                if total > limit:
                    failures.append(
                        dict(
                            phase=name,
                            metric=metric,
                            observed=observed,
                            allowed=limit,
                            first_ns=frame["start_ns"],
                            frame=frame["id"],
                            at_crossing=total,
                        )
                    )
                    break
    return failures


# New model warnings need explicit review before strict runs can ignore them.
ADVISORY = {"ignored OSC title", "synchronized output grouped by reads"}


def material_warnings(warnings):
    return set(warnings) - ADVISORY


def verdict(report, strict):
    if strict and not report["error"]:
        material = sorted(material_warnings(report["warnings"]))
        if material:
            reason = "Strict evidence incomplete: " + ", ".join(material)
            reason += ". Check terminal output or use supported controls."
            return dict(report, exit_code=2, error=reason)
    return report
