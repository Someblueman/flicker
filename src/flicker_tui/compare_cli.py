"""Offline comparison I/O. No Git, child processes or report-supplied paths."""

import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import evidence, policy
from .compare_present import markdown, summary
from .comparison import Comparison, compare
from .limits import Invalid, require
from .present import human


def arguments(sub):
    sub.add_argument("base", help="reference v1 report")
    sub.add_argument("head", help="candidate v1 report")
    sub.add_argument(
        "--strict", action="store_true", help="reject material warnings on either side"
    )
    sub.add_argument("--policy", help="v1 relative policy JSON (default: informational changes)")
    sub.add_argument("--markdown", help="write a bounded GitHub summary to FILE", metavar="FILE")
    sub.add_argument(
        "--expect",
        nargs=3,
        metavar=("BASE_SHA", "HEAD_SHA", "SCENARIO_ID"),
        help="require labelled tests at these exact revisions with one instrument",
    )


def destinations(a):
    inputs = [Path(p).resolve() for p in (a.base, a.head, a.policy) if p is not None]
    outputs = []
    require(a.markdown != "-", "Markdown requires a file")
    for name in (a.markdown, None if a.json == "-" else a.json):
        if name is None:
            continue
        path = Path(name)
        require(
            not path.is_symlink() and (not path.exists() or path.is_file()),
            "expected regular output file",
        )
        for other in inputs + outputs:
            require(
                path.resolve() != other
                and not (path.exists() and other.exists() and path.samefile(other)),
                "input and output paths must be distinct",
            )
        outputs.append(path.resolve())


def write(path, data):
    # Replace only completed files. Never truncate through a link.
    with NamedTemporaryFile(dir=Path(path).parent, delete=False) as f:
        try:
            f.write(data.encode("utf8"))
            f.close()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def emit(result, output, md):
    def document():
        return json.dumps(result.document(), allow_nan=False) + "\n"

    for path, render in ((md, lambda: markdown(result)), (output, document)):
        if path is None or path == "-":
            continue
        try:
            write(path, render())
        except (OSError, ValueError):
            result.error = "cannot write comparison output"
            if path == output and md:
                try:
                    write(md, markdown(result))
                except (OSError, ValueError):
                    pass
    try:
        if output == "-":
            sys.stdout.write(document())
            sys.stdout.flush()
        else:
            stream = sys.stderr if result.exit_code == 2 else sys.stdout
            for line in summary(result):
                human(line, stream)
            stream.flush()
    except (OSError, ValueError):
        return 2
    return result.exit_code


def main(a, command):
    output, md = "-" if a.json == "-" else None, None
    try:
        destinations(a)
        output, md = a.json, a.markdown
        require(not command, "compare does not accept commands")
        expected = None
        if a.expect:
            base, head, scenario = a.expect
            evidence.identity(base, scenario)
            expected = (evidence.revision(base), evidence.revision(head), scenario)
        for side, path in (("base", a.base), ("head", a.head), ("policy", a.policy)):
            if path is not None:
                require(Path(path).is_file(), side + ": expected a readable regular file")
        rules = policy.load(a.policy) if a.policy is not None else {}
        result = compare(
            evidence.load(a.base, "base"), evidence.load(a.head, "head"), rules, a.strict, expected
        )
    except Invalid as exc:
        result = Comparison(error=str(exc))
    except (OSError, ValueError, RuntimeError, OverflowError):
        result = Comparison(error="comparison file or encoding error")
    return emit(result, output, md)
