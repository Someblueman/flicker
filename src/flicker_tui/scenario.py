"""Strict, finite interaction plans. Never evaluate shell or template syntax."""

from .budget import validate
from .limits import MAX_MS, fields, integer, label, loads, read_file, require, size


def parse(plan):
    fields(plan, "version size timeout_ms steps budgets")
    integer(plan["version"], 1, 1)
    size(plan["size"])
    integer(plan["timeout_ms"], 1, MAX_MS)
    validate(plan["budgets"])
    steps = plan["steps"]
    require(type(steps) is list and 0 < len(steps) <= 512, "invalid step count")
    name = "startup"
    phases = {name: set()}
    for step in steps:
        require(type(step) is dict and len(step) == 1, "expected one action per step")
        action, value = next(iter(step.items()))
        if action == "phase":
            require(
                label(value) not in phases and name != "shutdown" and len(phases) < 128,
                "duplicate or misplaced phase",
            )
            name = value
            phases[name] = set()
            continue
        if action == "resize":
            size(value)
        elif action == "observe_ms":
            integer(value, 1, plan["timeout_ms"])
        elif action in ("wait_for", "send"):
            require(
                type(value) is str and value and len(value.encode("utf8")) <= 65536,
                "invalid action text",
            )
            if action == "wait_for":
                require(
                    all(ch.isprintable() or ch == "\n" for ch in value),
                    "wait_for needs visible text",
                )
        else:
            require(False, "unknown scenario action")
        phases[name].add(action)
    require(plan["budgets"].keys() <= phases.keys(), "missing budget phase")
    required = []
    for name, actions in phases.items():
        if name == "shutdown":
            continue
        require(actions or (name == "startup" and name not in plan["budgets"]), "empty phase")
        if actions and actions != {"observe_ms"}:
            required.append(name)
    return required


def load(path):
    plan = loads(read_file(path))
    return plan, parse(plan)
