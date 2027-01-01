"""Downstream example. Copy beside a pinned flicker_tui package under ci/."""

import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from flicker_tui import budget, cli, evidence, policy, scenario, trace
from flicker_tui.compare_present import markdown
from flicker_tui.comparison import Comparison, compare
from flicker_tui.limits import integer, loads, require

MAX = 96 * 1024  # also fits a single Linux environment variable
PUBLIC_ID = "counter"


def checked(data, sha, directory):
    require(len(data) <= MAX, "report too large")
    report = evidence.validate(loads(data))
    plan, required = scenario.load(directory / "counter.json")
    expected = trace.header(plan["size"], budgets=plan["budgets"], required=required)
    meta = dict(evidence.identity(sha, PUBLIC_ID), actions=evidence.actions(plan))
    require(
        report.get("provenance") == meta
        and report["settings"] == expected
        and report["termination"]["reason"] == "exit",
        "unexpected measurement",
    )
    # Never transport arbitrary warning strings, including future categories.
    report["warnings"] = sorted(
        {w if w in budget.ADVISORY else "material warning" for w in report["warnings"]}
    )
    return report


def measure(sha):
    # The app runs on a disposable, read-only job without reporting credentials.
    output = Path(os.environ["GITHUB_OUTPUT"])
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", LANG="C.UTF-8")
    with redirect_stdout(io.StringIO()) as report:
        code = cli.main(
            [
                "test",
                "--scenario",
                str(HERE / "counter.json"),
                "--revision",
                sha,
                "--scenario-id",
                PUBLIC_ID,
                "--json",
                "-",
                "--",
                sys.executable,
                "-I",
                "app.py",
            ]
        )
    require(code in (0, 1), "measurement failed")
    clean = checked(report.getvalue().encode(), sha, HERE)
    require(code == clean["exit_code"], "capture status mismatch")
    line = json.dumps(clean, separators=(",", ":"), allow_nan=False)
    require(len(line) <= MAX, "report too large")
    with output.open("a", encoding="utf8") as f:
        print("report=" + line, file=f)
    # Exit 1 is complete evidence. Only the separate comparison job gates it.
    return 0


def evaluate(pair, base, head, directory=HERE):
    a, b = (checked(data, sha, directory) for data, sha in zip(pair, (base, head), strict=True))
    result = compare(
        a,
        b,
        policy.load(directory / "repaint-policy.json"),
        strict=True,
        expected=(base, head, PUBLIC_ID),
    )
    return result, [a, b]


def summarize(env, directory=HERE):
    try:
        require(env["CAPTURES_OK"] == "true", "capture job failed")
        pair = [env[side].encode() for side in ("BASE", "HEAD")]
        result, reports = evaluate(pair, env["BASE_SHA"], env["HEAD_SHA"], directory)
    except (KeyError, OSError, ValueError, OverflowError, RecursionError):
        result = Comparison(error="Missing or invalid measurements. Check both capture jobs.")
    with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f:
        f.write(markdown(result))
    if env.get("ENABLE_COMMENT") == "true" and result.exit_code != 2:
        try:
            packet = dict(
                run=integer(int(env["GITHUB_RUN_ID"]), 1),
                attempt=integer(int(env["GITHUB_RUN_ATTEMPT"]), 1),
                pr=integer(int(env["PR"]), 1),
                reports=reports,
            )
            path = Path(env["RUNNER_TEMP"]) / "numeric.json"
            path.write_text(json.dumps(packet, separators=(",", ":")), "utf8")
            with open(env["GITHUB_OUTPUT"], "a", encoding="utf8") as f:
                print("packet=ready", file=f)
        except (KeyError, OSError, ValueError):
            print("Optional comment data unavailable.", file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    try:
        if sys.argv[1] == "measure":
            sys.exit(measure(sys.argv[2]))
        sys.exit(summarize(os.environ))
    except (KeyError, OSError, ValueError, OverflowError, RecursionError):
        print("Flicker incomplete measurement", file=sys.stderr)
        sys.exit(2)
