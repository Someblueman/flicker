"""Compare two trusted local commits, using the BASE plan and a fixed app.py entry."""

import argparse
import subprocess
import sys
import tempfile
from contextlib import chdir
from pathlib import Path

from flicker_tui import cli
from flicker_tui.evidence import revision


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def run(repo, base, head):
    shas = [
        revision(git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"))
        for ref in (base, head)
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # All worktree bookkeeping lives in the disposable clone, even on errors.
        clone = root / "repo"
        git(repo, "clone", "-q", "--no-checkout", "--no-hardlinks", "--", repo.resolve(), clone)
        reports = []
        codes = []
        ci = root / "base" / "ci"
        for side, sha in zip(("base", "head"), shas):
            tree = root / side
            git(clone, "worktree", "add", "-q", "--detach", tree, sha)
            report = root / (side + ".json")
            reports.append(str(report))
            with chdir(tree):
                code = cli.main(
                    [
                        "test",
                        "--scenario",
                        str(ci / "counter.json"),
                        "--revision",
                        sha,
                        "--scenario-id",
                        "counter",
                        "--json",
                        str(report),
                        "--",
                        sys.executable,
                        "-I",
                        "app.py",
                    ]
                )
            codes.append(code)
        if any(code not in (0, 1) for code in codes):
            return 2
        return cli.main(
            [
                "compare",
                *reports,
                "--strict",
                "--expect",
                *shas,
                "counter",
                "--policy",
                str(ci / "repaint-policy.json"),
            ]
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("base")
    parser.add_argument("head")
    args = parser.parse_args()
    try:
        sys.exit(run(args.repository, args.base, args.head))
    except (OSError, ValueError, subprocess.CalledProcessError):
        sys.exit(2)
