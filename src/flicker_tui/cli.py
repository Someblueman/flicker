"""Flicker command-line interface."""

import argparse
import json
import re
import signal
import subprocess
import sys
from pathlib import Path

from . import __version__, compare_cli, evidence, hydra, scenario, trace
from .analysis import DISCLAIMER
from .budget import verdict
from .capture import capture
from .demo import demo
from .limits import Invalid, require, size
from .present import human, summary
from .report import html


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("invalid arguments (see flicker --help and subcommand --help)")


def parser():
    p = Parser(prog="flicker", description="Measure terminal repaint work. " + DISCLAIMER)
    p.add_argument("--version", action="version", version="Flicker " + __version__)
    subs = p.add_subparsers(dest="action", required=True)
    for name, description in [
        ("compare", "Compare saved BASE and HEAD measurements offline"),
        ("demo", "Compare four synthetic counter updates"),
        ("profile", "Sample a trusted executable in a PTY"),
        ("test", "Check a trusted executable against scenario budgets"),
        ("replay", "Read a complete Flicker trace offline"),
        ("import-hydra", "Convert full terminal.raw and terminal.index"),
    ]:
        live = name in ("profile", "test")
        sub = subs.add_parser(
            name,
            help=description,
            description=description + ". " + DISCLAIMER,
            allow_abbrev=False,
            epilog="Append -- EXECUTABLE [ARG ...] (no shell)." if live else None,
        )
        sub.add_argument("--json", help="report path or - for JSON stdout")
        if name == "compare":
            compare_cli.arguments(sub)
            continue
        sub.add_argument("--html", help="standalone HTML report path")
        if name in ("test", "replay"):
            sub.add_argument("--revision", metavar="FULL_SHA", help="public full commit ID")
            sub.add_argument("--scenario-id", metavar="PUBLIC_ID", help="public scenario label")
            sub.add_argument(
                "--strict", action="store_true",
                help="exit 2 for model warnings affecting cell measurements, even over budget",
            )
        if name == "replay":
            sub.add_argument("trace")
        if name == "test":
            sub.add_argument("--scenario", required=True)
        if name == "profile":
            sub.add_argument("--duration", default="2", help="sample seconds (default 2)")
        if name == "import-hydra":
            sub.add_argument("raw")
            sub.add_argument("index")
            sub.add_argument("--markers", help="JSON phase and resize markers")
        if name in ("profile", "import-hydra"):
            sub.add_argument(
                "--size", required=name == "import-hydra", default="80x24", help="COLSxROWS"
            )
        if live or name == "import-hydra":
            sub.add_argument(
                "--record",
                required=name == "import-hydra",
                help="new private JSONL path (contains raw output and may expose secrets)",
            )
            sub.add_argument("--gap-ms", default="5", help="refresh gap in ms (default 5)")
            sub.add_argument(
                "--rapid-ms", default="100", help="restoration window in ms (default 100)"
            )
    return p


def ns(text, digits, maximum):
    require(re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1," + str(digits) + "})?", text), "invalid duration")
    whole, _, fraction = text.partition(".")
    result = int(whole + fraction.ljust(digits, "0"))
    require(result <= maximum * 10**digits, "duration limit exceeded")
    return result


def run(a, command):
    require(
        bool(command) == (a.action in ("profile", "test")),
        "live commands require -- EXECUTABLE [ARG ...]",
    )
    if a.action == "demo":
        return None, demo()
    meta = None
    if a.action in ("test", "replay") and (a.revision is not None or a.scenario_id is not None):
        meta = evidence.identity(a.revision, a.scenario_id)
    if a.action == "replay":
        session, report = trace.load(a.trace)
        if meta:
            report["provenance"] = meta
        return session, report
    timing = dict(gap_ns=ns(a.gap_ms, 6, 60000), rapid_ns=ns(a.rapid_ms, 6, 60000))
    if a.record:
        human(
            "Private recording requested. Raw terminal bytes may contain secrets. Keep local.",
            sys.stderr,
        )
        require(not Path(a.record).exists(), "recording path already exists")
    if a.action == "test":
        plan, required = scenario.load(a.scenario)
        session, report = capture(
            command,
            plan["size"],
            plan["timeout_ms"] * 1_000_000,
            plan["steps"],
            plan["budgets"],
            required,
            **timing,
        )
        if meta:
            report["provenance"] = dict(meta, actions=evidence.actions(plan))
    else:
        require(re.fullmatch("[0-9]{1,3}x[0-9]{1,3}", a.size), "invalid size (use COLSxROWS)")
        dimensions = size(list(map(int, a.size.split("x"))))
        if a.action == "profile":
            duration = ns(a.duration, 9, 3600)
            require(duration > 0, "duration must be positive")
            session, report = capture(command, dimensions, duration, **timing)
        else:
            session, report = hydra.convert(a.raw, a.index, dimensions, a.markers, **timing)
    return session, report


def failure(message):
    return dict(version=1, scope=DISCLAIMER, exit_code=2, error=message, failures=[])


def interrupt(*_):
    raise KeyboardInterrupt


def write_reports(report, web, output):
    if web:
        try:
            Path(web).write_text(html(report), encoding="utf8")
        except (OSError, ValueError):
            report = failure("cannot write HTML report")
    if output and output != "-":
        try:
            Path(output).write_text(json.dumps(report) + "\n", encoding="utf8")
        except (OSError, ValueError):
            report = failure("cannot write JSON report")
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    split = argv.index("--") if "--" in argv else len(argv)
    args, command = argv[:split], argv[split + 1 :]
    output = (
        "-"
        if "--json=-" in args or any(args[i : i + 2] == ["--json", "-"] for i in range(len(args)))
        else None
    )
    web = record = None
    # Background shells may leave SIGINT ignored across exec. Handle explicit
    # interrupts just like termination requests so the owned PTY is cleaned up.
    old = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        a = parser().parse_args(args)
        if a.action == "compare":
            return compare_cli.main(a, command)
        paths = [
            Path(p).resolve()
            for key, p in vars(a).items()
            if key in ("json", "html", "record", "scenario", "trace", "raw", "index", "markers")
            and p
            and p != "-"
        ]
        require(len(set(paths)) == len(paths), "input and output paths must be distinct")
        output, web = a.json, a.html
        record = getattr(a, "record", None)
        session, report = run(a, command)
        report = verdict(report, getattr(a, "strict", False))
    except Invalid as exc:
        report = failure(str(exc))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        report = failure("file, encoding or process error")
    except KeyboardInterrupt:
        report = failure("interrupted")
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)
    if args[:1] == ["compare"]:
        return compare_cli.emit(compare_cli.Comparison(error=report["error"]), output, None)
    report = write_reports(report, web, output)
    if record and report["exit_code"] != 2:
        try:
            session.save(record, report)
        except (OSError, ValueError):
            report = write_reports(failure("cannot write private recording"), web, output)
    if output == "-":
        print(json.dumps(report))
    else:
        for line in summary(report):
            human(line, sys.stderr if report["exit_code"] == 2 else sys.stdout)
    return report["exit_code"]
