"""Version 1 opt-in allowances. Compare exact quantities before rendering."""

import json
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from .evidence import PEAK
from .limits import MAX_NS, Invalid, fields, integer, label, read_file, require, unique

UNITS = dict(
    writes="cells",
    unchanged="cells",
    full_clears="clears",
    rapid="candidates",
    bytes="bytes",
    worst_unchanged_per_screen="screens",
)


def load(path):
    try:
        policy = json.loads(
            read_file(path).decode("utf8"), object_pairs_hook=unique, parse_float=Decimal
        )
    except (ValueError, RecursionError, OverflowError, InvalidOperation):
        raise Invalid("invalid policy JSON") from None
    fields(policy, "version phases")
    integer(policy["version"], 1, 1)
    phases = policy["phases"]
    require(type(phases) is dict and 0 < len(phases) <= 128, "invalid policy phases")
    for name, metrics in phases.items():
        label(name)
        require(type(metrics) is dict and metrics, "empty or invalid phase policy")
        for metric, rule in metrics.items():
            require(metric in UNITS, "unknown policy metric")
            require(
                type(rule) is dict and rule and rule.keys() <= {"max_increase", "max_increase_pct"},
                "invalid policy rule",
            )
            for key, value in rule.items():
                if key == "max_increase" and metric != PEAK:
                    integer(value)
                elif type(value) is Decimal:
                    # Allow only decimals we can echo faithfully as JSON numbers.
                    require(
                        0 <= value <= MAX_NS and Decimal(str(float(value))) == value,
                        "invalid or overprecise policy allowance",
                    )
                    rule[key] = float(value) or 0
                else:
                    integer(value)
    return phases


def exceeds(base, head, rule):
    if not rule or head <= base:
        return False
    delta = head - base
    if "max_increase" in rule and delta <= Fraction(str(rule["max_increase"])):
        return False
    return "max_increase_pct" not in rule or delta * 100 > base * Fraction(
        str(rule["max_increase_pct"])
    )
