"""Network-free rehearsals of the downstream example and optional trusted stage."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from examples.ci import comment, repaint
from flicker_tui import evidence, scenario, trace

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
PY = sys.executable
BASE = "a" * 40
HEAD = "b" * 40
REPO = "owner/project"


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ci = self.root / "ci"
        self.ci.mkdir()
        for name in ("counter.json", "repaint-policy.json"):
            shutil.copy(EXAMPLES / name, self.ci)
        self.summary = self.root / "summary.md"

    def test_commits_and_jobs(self):
        def git(*cmd):
            return subprocess.check_output(["git", *cmd], cwd=self.root, text=True).strip()

        git("init", "-q")
        git("config", "user.email", "fixture@example.org")
        git("config", "user.name", "Fixture")
        git("config", "commit.gpgsign", "false")
        shutil.copytree(
            ROOT / "src/flicker_tui",
            self.ci / "flicker_tui",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy(EXAMPLES / "ci/repaint.py", self.ci)
        app = self.root / "app.py"
        shas = []
        for mode in ("efficient", "wasteful"):
            app.write_text((EXAMPLES / "counter.py").read_text().replace("sys.argv[1]", repr(mode)))
            git("add", "app.py", "ci")
            git("commit", "-qm", mode)
            shas.append(git("rev-parse", "HEAD"))
        self.assertEqual(git("diff", "--name-only", *shas), "app.py")
        app.write_text("raise SystemExit(42)")
        before = git("status", "--porcelain"), git("worktree", "list")
        env = dict(os.environ, TMPDIR=str(self.root.parent), PYTHONPATH=str(ROOT / "src"))
        for refs, code in ((shas, 1), (shas[::-1], 0), ([shas[0], "absent"], 2)):
            p = subprocess.run(
                [PY, EXAMPLES / "ci/commits.py", self.root, *refs],
                capture_output=True,
                timeout=20,
                env=env,
                text=True,
            )
            self.assertEqual(p.returncode, code, p.stderr)
            if code == 1:
                self.assertIn("+192,600%", p.stdout)
            self.assertEqual((git("status", "--porcelain"), git("worktree", "list")), before)
        self.assertEqual(app.read_text(), "raise SystemExit(42)")

        env.update(
            BASE_SHA=shas[0],
            HEAD_SHA=shas[1],
            CAPTURES_OK="true",
            GITHUB_STEP_SUMMARY=str(self.summary),
        )
        for side, sha in zip(("BASE", "HEAD"), shas):
            tree = self.root / side
            git("worktree", "add", "-q", "--detach", str(tree), sha)
            output = self.root / (side + ".out")
            env["GITHUB_OUTPUT"] = str(output)
            p = subprocess.run(
                [PY, "-I", self.ci / "repaint.py", "measure", sha],
                env=env,
                cwd=tree,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            env[side] = output.read_text().removeprefix("report=").strip()
        for flag, code in [("true", 1), ("false", 2)]:
            env["CAPTURES_OK"] = flag
            p = subprocess.run(
                [PY, "-I", self.ci / "repaint.py", "summarize"],
                env=env,
                cwd=self.root,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(p.returncode, code, p.stderr)
        self.assertIn("+192,600%", self.summary.read_text())
        self.assertIn("INCOMPLETE", self.summary.read_text())

    def packet(self):
        plan, required = scenario.load(self.ci / "counter.json")
        env = dict(
            RUNNER_TEMP=str(self.root),
            GITHUB_OUTPUT=str(self.root / "output"),
            GITHUB_RUN_ID="12",
            GITHUB_RUN_ATTEMPT="1",
            PR="4",
            ENABLE_COMMENT="true",
            CAPTURES_OK="true",
            BASE_SHA=BASE,
            HEAD_SHA=HEAD,
            GITHUB_STEP_SUMMARY=str(self.summary),
        )
        for key, sha in (("BASE", BASE), ("HEAD", HEAD)):
            session = trace.Session(
                trace.header(plan["size"], budgets=plan["budgets"], required=required)
            )
            session.event("output", 0, b"Jobs: 7")
            session.event("phase", 1, "update")
            session.event("output", 2, b"8")
            session.event("phase", 3, "shutdown")
            report = session.finish(4, "exit", 0)
            report["provenance"] = dict(
                evidence.identity(sha, "counter"), actions=evidence.actions(plan)
            )
            env[key] = json.dumps(report)
        with chdir(self.root):
            self.assertEqual(repaint.summarize(env, self.ci), 0)
            return json.loads(Path("numeric.json").read_bytes())

    def test_missing_comment_permission(self):
        self.packet()
        original = self.summary.read_text()
        with (
            patch.object(comment, "publish", side_effect=PermissionError),
            patch("builtins.print") as log,
        ):
            comment.main(
                dict(GITHUB_REPOSITORY=REPO, GH_TOKEN="", RUN_ID="12", ATTEMPT="1", GITHUB_SHA=BASE)
            )
            log.assert_called_once()
        self.assertEqual(self.summary.read_text(), original)

    def test_comments(self):
        packet = self.packet()
        repo = {"full_name": REPO}
        link = dict(number=4, head=dict(sha=HEAD, repo=repo), base=dict(sha=BASE, repo=repo))
        run = dict(
            id=12,
            run_attempt=1,
            repository=repo,
            head_repository=repo,
            event="pull_request",
            path=comment.WORKFLOW,
            status="completed",
            conclusion="success",
            head_sha=HEAD,
            pull_requests=[link],
            workflow_id=7,
        )
        latest = dict(id=12, run_attempt=1)
        current = dict(link, state="open")
        comments = [dict(id=5, user=dict(id=1), body=comment.MARKER + "\nforged")]
        calls = []
        files = {}

        def api(path, method="GET", body=None):
            if method != "GET":
                calls.append((method, path, body))
                return
            if path == "/actions/runs/12":
                return run
            if path == "/actions/runs/12/artifacts?per_page=100":
                return dict(
                    total_count=1,
                    artifacts=[
                        dict(
                            name="flicker-1",
                            id=9,
                            expired=False,
                            size_in_bytes=2000,
                            workflow_run=dict(id=12),
                        )
                    ],
                )
            if path == "/actions/artifacts/9/zip":
                data = io.BytesIO()
                with zipfile.ZipFile(data, "w") as z:
                    z.writestr("numeric.json", json.dumps(packet))
                    for k, v in files.items():
                        z.writestr(k, v)
                return data.getvalue()
            if path == "/issues/4/comments?per_page=100&page=1":
                return comments
            if path == "/pulls/4":
                return current
            if path == f"/actions/workflows/7/runs?event=pull_request&head_sha={HEAD}&per_page=1":
                return dict(workflow_runs=[latest])
            self.fail(path)

        def send():
            comment.publish(api, REPO, 12, 1, BASE, self.ci)

        send()
        self.assertEqual(calls[0][:2], ("POST", "/issues/4/comments"))
        self.assertEqual(calls[0][2], comment.MARKER + "\n" + self.summary.read_text())
        bot = dict(login="github-actions[bot]", id=41898282, type="Bot")
        comments.append(dict(id=6, user=bot, body=calls[0][2]))
        send()
        self.assertEqual(len(calls), 1)
        comments[-1]["body"] = comment.MARKER + "\nold"
        send()
        self.assertEqual(calls[-1][:2], ("PATCH", "/issues/comments/6"))
        for obj, key, val in [
            (run, "head_repository", {"full_name": "fork/project"}),
            (run, "event", "push"),
            (run, "path", "unrelated.yml"),
            (latest, "id", 13),
            (latest, "run_attempt", 2),
            (current, "head", dict(sha=BASE, repo=repo)),
            (packet, "pr", 5),
            (packet, "run", 11),
            (packet["reports"][1], "exit_code", 1),
            (packet["reports"][1]["phases"]["update"], "writes", 999),
        ]:
            old, obj[key] = obj[key], val
            with self.assertRaises(ValueError):
                send()
            obj[key] = old
        files["../untrusted"] = "no"
        with self.assertRaises(ValueError):
            send()
        self.assertEqual(len(calls), 2)
