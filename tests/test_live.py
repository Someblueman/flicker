"""Use real PTYs and disposable paths only. No network or external TUIs."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from flicker_tui import capture, trace
from flicker_tui.limits import Invalid

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "counter.py"
PLAN = EXAMPLE.with_suffix(".json")
PY = sys.executable
CLI = [PY, "-m", "flicker_tui"]


class LiveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.scenario = self.tmp / "scenario"
        self.pid = self.tmp / "pid"

    def cli(self, expected, *args):
        p = subprocess.run([*CLI, *args], capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, expected, p.stderr + p.stdout[-500:])
        self.assertNotIn("Traceback", p.stderr)
        return p

    def plan(self, steps, timeout=2500, budgets=None):
        self.scenario.write_text(
            json.dumps(
                dict(
                    version=1, steps=steps, timeout_ms=timeout, size=[80, 24], budgets=budgets or {}
                )
            )
        )
        return ["test", "--scenario", self.scenario, "--json", "-", "--", PY, "-c"]

    def assert_gone(self):
        pid = int(self.pid.read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_two_renderers(self):
        for i in range(4):
            for mode, code, writes in [("efficient", 0, 1), ("wasteful", 1, 1927)]:
                record = self.tmp / f"{mode}{i}"
                result = self.cli(
                    code,
                    "test",
                    "--scenario",
                    PLAN,
                    "--json",
                    "-",
                    "--record",
                    record,
                    "--",
                    PY,
                    EXAMPLE,
                    mode,
                )
                report = json.loads(result.stdout)
                self.assertEqual(report["phases"]["update"]["writes"], writes)
                self.assertEqual(len(report["failures"]), 2 * code)
                self.assertEqual(report["termination"]["status"], 0)
                self.assertEqual(
                    report, json.loads(self.cli(code, "replay", record, "--json", "-").stdout)
                )
                self.assertIn("secrets", result.stderr)
                self.assertNotIn("Jobs:", result.stdout + result.stderr)

    def test_tail_and_resized_controlling_tty(self):
        code = """import os,sys,signal,time
assert os.getsid(0)==os.getpid()==os.tcgetpgrp(0)
assert os.isatty(0) and os.get_terminal_size()==(80,24)
assert sys.argv[1:]==['$HOME','--json','two words']
resized=False
def changed(*_):
    global resized
    resized=True
signal.signal(signal.SIGWINCH,changed)
print('ready',flush=True)
while not resized:
    time.sleep(.001)
assert os.get_terminal_size()==(140,40)
print('changed',flush=True)
input()
print('end',end='')
"""
        args = self.plan(
            [
                {"wait_for": "ready"},
                {"phase": "grow"},
                {"resize": [140, 40]},
                {"wait_for": "changed"},
                {"phase": "shutdown"},
                {"send": "q\n"},
            ]
        )
        r = json.loads(self.cli(0, *args, code, "$HOME", "--json", "two words").stdout)
        self.assertEqual(r["phases"]["grow"]["timeline"][0]["size"], [140, 40])
        self.assertEqual(r["phases"]["shutdown"]["writes"], 3)

    def test_silent_idle(self):
        args = self.plan(
            [
                {"wait_for": "Jobs: 7"},
                {"phase": "idle"},
                {"observe_ms": 55},
                {"phase": "shutdown"},
                {"send": "q\n"},
            ],
            budgets={"idle": {"max_writes": 0}},
        )
        r = json.loads(self.cli(0, *args[:-1], EXAMPLE, "efficient").stdout)
        idle = r["phases"]["idle"]
        self.assertEqual((idle["frames"], idle["bytes"], idle["writes"]), (0, 0, 0))
        self.assertGreaterEqual(idle["elapsed_ns"], 55_000_000)

    def test_echo_and_stale_wait(self):
        for marker in ("SECRET", "ready"):
            args = self.plan(
                [
                    {"wait_for": "ready"},
                    {"phase": "change"},
                    {"send": "SECRET\n"},
                    {"wait_for": marker},
                ],
                400,
            )
            p = self.cli(2, *args, "import time;print('ready',flush=True);input();time.sleep(5)")
            r = json.loads(p.stdout)
            self.assertIn("timeout", r["error"])
            self.assertEqual(r["phases"]["change"]["bytes"], 0)
            self.assertNotIn("SECRET", p.stdout + p.stderr)

    def test_unobserved(self):
        args = self.plan(
            [{"wait_for": "ready"}, {"phase": "change"}, {"send": "x\n"}],
            budgets={"change": {"max_writes": 10}},
        )
        r = json.loads(self.cli(2, *args, "print('ready',flush=True);input()").stdout)
        self.assertIn("no observed paint", r["error"])

    def test_failure_privacy(self):
        secret = "TOKEN_DO_NOT_LOG\x1b[31m"
        for args in (
            ["profile", "--", secret],
            ["test", "--scenario", PLAN, "--", secret],
            ["profile", "--", PY, "-c", "import sys;print(sys.argv[1]);sys.exit(3)", secret],
            ["profile", "--size", secret, "--", PY],
            ["replay", self.scenario],
            ["demo", "--" + secret],
        ):
            p = self.cli(2, args[0], "--json", "-", *args[1:])
            self.assertNotIn("TOKEN_DO_NOT_LOG", p.stdout + p.stderr)
            self.assertEqual(json.loads(p.stdout)["exit_code"], 2)

    def test_long_lived_and_timeout_cleanup(self):
        code = """import os,signal,sys,time
signal.signal(signal.SIGTERM,signal.SIG_IGN)
with open(sys.argv[1],'w') as f: f.write(str(os.getpid()))
print('ready',flush=True)
time.sleep(60)
"""
        for expected, args in [
            (0, ["profile", "--duration", "0.4", "--json", "-", "--", PY, "-c"]),
            (2, self.plan([{"wait_for": "missing"}], 400)),
        ]:
            r = json.loads(self.cli(expected, *args, code, self.pid).stdout)
            self.assertEqual(r["termination"]["status"], -signal.SIGKILL)
            if expected == 0:
                self.assertEqual(r["termination"]["reason"], "duration")
            else:
                self.assertIn("timeout", r["error"])
            self.assert_gone()

    def test_interruption(self):
        self.check_interruption(signal.SIGTERM)

    def test_background_interruption(self):
        self.check_interruption(signal.SIGINT, ignore_at_launch=True)

    def check_interruption(self, sig, ignore_at_launch=False):
        code = "import time,os,sys;open(sys.argv[1],'w').write(str(os.getpid()));time.sleep(60)"
        command = [
            *CLI,
            "profile",
            "--duration",
            "10",
            "--json",
            "-",
            "--",
            PY,
            "-c",
            code,
            self.pid,
        ]
        # Model an asynchronous shell job, independent of the test runner's
        # own signal disposition. Restore the parent's handler immediately.
        if ignore_at_launch:
            old = signal.signal(sig, signal.SIG_IGN)
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            if ignore_at_launch:
                signal.signal(sig, old)
        with process as p:
            for _ in range(300):
                if self.pid.exists() and self.pid.stat().st_size:
                    break
                time.sleep(0.01)
            self.assertTrue(self.pid.exists(), "child did not start")
            p.send_signal(sig)
            out, err = p.communicate(timeout=4)
            self.assertEqual(p.returncode, 2, err)
            self.assertEqual(json.loads(out)["error"], "interrupted", err)
            self.assert_gone()

    def test_saved_screen_and_short_writes(self):
        steps = [
            {"wait_for": "Jobs: 7"},
            {"phase": "change"},
            {"send": "n\n"},
            {"wait_for": "Jobs: 8"},
            {"phase": "shutdown"},
            {"send": "q\n"},
        ]
        write = os.write
        with patch("flicker_tui.capture.os.write", side_effect=lambda fd, b: write(fd, b[:1])):
            s, r = capture.capture(
                [PY, EXAMPLE, "wasteful"],
                [80, 24],
                3_000_000_000,
                steps,
                {"change": {"max_full_clears": 0}},
                ["change"],
            )
        self.assertEqual(r["exit_code"], 1, r["error"])
        record = self.tmp / "raw"
        s.save(record, r)
        offline, report = trace.load(record)
        self.assertEqual(r, report)
        live = s.analysis.screen
        replayed = offline.analysis.screen
        self.assertEqual(
            (live.x, live.y, live.cursor_visible), (replayed.x, replayed.y, replayed.cursor_visible)
        )
        for row, other in zip(live.cells, replayed.cells, strict=True):
            for a, b in zip(row, other, strict=True):
                self.assertEqual(a, b)

    def test_live_cap(self):
        with patch("flicker_tui.trace.MAX_BYTES", 30):
            _, r = capture.capture([PY, "-c", "print('x'*99)"], [80, 24], 2_000_000_000)
        self.assertEqual(r["exit_code"], 2)
        self.assertIn("byte limit", r["error"])

    def test_permission_error_after_exit_preserves_status(self):
        # macOS can deny either group signal after all members have exited.
        for signals in ([PermissionError()], [None, PermissionError()]):
            with subprocess.Popen([PY, "-c", "raise SystemExit(7)"], start_new_session=True) as p:
                self.assertTrue(capture.exited(p, 3))
                with patch("flicker_tui.capture.os.killpg", side_effect=signals):
                    self.assertEqual(capture.stop(p), 7)
                self.assertEqual(p.returncode, 7)

    def test_permission_error_with_live_leader_is_fatal(self):
        with subprocess.Popen(
            [PY, "-c", "import time; time.sleep(10)"], start_new_session=True
        ) as p:
            with patch("flicker_tui.capture.os.killpg", side_effect=PermissionError()):
                with self.assertRaisesRegex(Invalid, "cannot signal"):
                    capture.stop(p)
            self.assertEqual(p.returncode, -signal.SIGKILL)

    def test_group_member_after_normal_exit(self):
        # A helper can close its PTY handles and outlive the leader. Its TERM
        # handler proves teardown reached the group even after a clean EOF.
        code = """import os,signal,sys,time
r,w=os.pipe()
if os.fork():
    os.close(w)
    os.read(r,1)
    sys.exit(0)
def done(*_):
    with open(sys.argv[1],'w') as f: f.write('stopped')
    os._exit(0)
signal.signal(signal.SIGHUP,signal.SIG_IGN)
signal.signal(signal.SIGTERM,done)
for fd in range(3): os.close(fd)
os.write(w,b'1')
time.sleep(4)
"""
        self.cli(0, "profile", "--duration", "2", "--", PY, "-c", code, self.pid)
        self.assertEqual(self.pid.read_text(), "stopped")

    def test_exit_and_incomplete_stream(self):
        for code, status in [("raise SystemExit(7)", 7), ("print('\\x1b[',end='')", 0)]:
            r = json.loads(self.cli(2, "profile", "--json", "-", "--", PY, "-c", code).stdout)
            self.assertEqual(r["termination"]["status"], status)
            self.assertIsNotNone(r["error"])

    def stream(self, data, cols=80, encoding="utf-8", *options):
        self.scenario.write_text(json.dumps({
            "version": 1, "size": [cols, 2], "timeout_ms": 5000,
            "steps": [{"wait_for": "X"}],
            "budgets": {"startup": {"max_writes": 10, "max_unchanged_per_screen": 0}},
        }))
        report = self.tmp / "report.json"
        p = subprocess.run(
            [*CLI, "test", "--scenario", self.scenario, "--json", report, *options,
             "--", PY, "-c", f"import os; os.write(1, {data!r})"],
            env=dict(os.environ, PYTHONIOENCODING=encoding), capture_output=True, timeout=10,
        )
        return p, json.loads(report.read_bytes())

    def check_stream(self, data, cols, encoding, expected):
        p, report = self.stream(data, cols, encoding)
        phase = report["phases"]["startup"]
        self.assertEqual((phase["writes"], phase["unchanged"], p.returncode), expected)
        self.assertEqual(report["exit_code"], p.returncode)
        self.assertEqual(report["termination"]["status"], 0)
        self.assertNotIn(b"Traceback", p.stdout + p.stderr)
        self.assertEqual(phase["bytes"], len(data))
        if p.returncode:
            metric = "writes" if expected[0] > 10 else "unchanged_per_screen"
            self.assertEqual([f["metric"] for f in report["failures"]], [metric])
            self.assertIn(metric.encode(), p.stdout)

    def test_single(self):
        self.check_stream(b"X", 80, "utf-8", (1, 0, 0))

    def test_literal_row(self):
        self.check_stream(b"X" * 80, 80, "utf-8", (80, 0, 1))

    def test_home(self):
        self.check_stream(b"XBCD\x1b[HX", 4, "utf-8", (5, 1, 1))

    def test_rep(self):
        self.check_stream(b"X\x1b[79b", 80, "utf-8", (80, 0, 1))

    def test_csi_restore(self):
        self.check_stream(b"\x1b[sXBCD\x1b[uX", 4, "utf-8", (5, 1, 1))

    def test_dec_restore(self):
        self.check_stream(b"\x1b[31m\x1b7X\x1b[32m\x1b8X", 80, "utf-8", (2, 1, 1))

    def test_ascii(self):
        self.check_stream(b"X", 80, "ascii", (1, 0, 0))

    def test_strict_live_replay(self):
        for i, (data, ordinary, strict) in enumerate([
            (b"X\x1b[1z", 0, 2),
            (b"X\x1b]2;PRIVATE_TITLE\x07", 0, 0),
            (b"X\x1b[79b", 1, 1),
            (b"X\x1b[79b\x1b[1z", 1, 2),
            (b"X\x1b]99;PRIVATE_TITLE\x07", 0, 2),
            (b"X\x1b[?9999h", 0, 2),
            ("X界\x1b[2b".encode(), 0, 2),
        ]):
            with self.subTest(case=i):
                record = self.tmp / f"ordinary{i}"
                p, r = self.stream(data, 80, "utf-8", "--record", record)
                self.assertEqual(p.returncode, ordinary)
                self.assertEqual(record.stat().st_mode & 0o177, 0)
                replay = self.cli(ordinary, "replay", record, "--json", "-")
                self.assertEqual(json.loads(replay.stdout), r)
                replay = self.cli(strict, "replay", record, "--strict", "--json", "-")
                checked = json.loads(replay.stdout)
                self.assertEqual(checked["failures"], r["failures"])
                private = self.tmp / f"strict{i}"
                web = self.tmp / "report.html"
                p, live = self.stream(data, 80, "ascii", "--strict", "--record", private,
                                      "--html", web)
                self.assertEqual(p.returncode, strict)
                self.assertEqual(live["exit_code"], strict)
                self.assertEqual(live["error"], checked["error"])
                self.assertNotIn("PRIVATE_TITLE", web.read_text(encoding="utf8") + replay.stdout)
                self.assertNotIn("os.write", replay.stdout)
                if strict == 2:
                    self.assertFalse(private.exists())
                    self.assertIn("Strict evidence incomplete", live["error"])
                    self.assertIn(live["error"].encode(), p.stderr)
                    self.assertIn(live["error"], web.read_text(encoding="utf8"))
                else:
                    again = self.cli(strict, "replay", private, "--strict", "--json", "-")
                    self.assertEqual(json.loads(again.stdout), live)

    def test_console_encodings(self):
        for encoding in ("ascii", "utf-8"):
            with patch.dict(os.environ, PYTHONIOENCODING=encoding):
                demo = self.cli(0, "demo")
                self.assertEqual("→" in demo.stdout, encoding == "utf-8")
                for data, code in [(b"X", 0), (b"X\x1b[79b", 1), (b"X\x1b[", 2)]:
                    p, r = self.stream(data, 80, encoding)
                    self.assertEqual((p.returncode, r["exit_code"]), (code, code))
                    self.assertNotIn(b"Traceback", p.stderr + p.stdout)
                    self.assertTrue(p.stderr if code == 2 else p.stdout)
                    result = self.cli(code, "test", "--scenario", self.scenario,
                                       "--json", "-", "--", PY, "-c",
                                       f"import os; os.write(1, {data!r})")
                    self.assertEqual(json.loads(result.stdout)["exit_code"], code)

    def test_report_error_skips_recording(self):
        record = self.tmp / "private"
        p, r = self.stream(b"X", 80, "utf-8", "--record", record, "--html", self.tmp)
        self.assertEqual((p.returncode, r["exit_code"]), (2, 2))
        self.assertFalse(record.exists())


class ComparisonJourney(unittest.TestCase):
    def test_real_measurements_and_replay_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / "base.json", root / "head.json"]
            shas = ["a" * 40, "b" * 40]
            for path, sha, mode, code in zip(paths, shas, ("efficient", "wasteful"), (0, 1)):
                record = path.with_suffix(".jsonl")
                labels = ["--revision", sha, "--scenario-id", "counter"]
                p = subprocess.run([*CLI, "test", "--scenario", PLAN, *labels, "--record", record,
                                    "--json", path, "--", PY, EXAMPLE, mode], capture_output=True)
                self.assertEqual(p.returncode, code, p.stderr)
                report = json.loads(path.read_bytes())
                self.assertEqual(report["provenance"]["revision"], sha)
                for private in ("Jobs:", "n\\n", str(EXAMPLE), mode):
                    self.assertNotIn(private, json.dumps(report))
                self.assertNotIn(sha, record.read_text())
                replay = subprocess.run([*CLI, "replay", record, *labels, "--json", "-"],
                                        capture_output=True)
                self.assertEqual(replay.returncode, code)
                del report["provenance"]["actions"]
                self.assertEqual(report, json.loads(replay.stdout))

            def compare(inputs, expected, code, *options):
                p = subprocess.run([*CLI, "compare", *inputs, "--strict", "--expect",
                                    *expected, "counter", "--json", "-", *options],
                                   capture_output=True, timeout=10)
                self.assertEqual(p.returncode, code, p.stderr)
                data = json.loads(p.stdout)
                self.assertEqual(data["exit_code"], code)
                return data

            result = compare(paths, shas, 1)
            self.assertFalse(result["relative_failures"])
            self.assertEqual(len(result["absolute_failures"]), 2)
            rows = {r["metric"]: r for r in result["rows"] if r["phase"] == "update"}
            for metric, values in [("writes", (1, 1927, 1926, 192600)),
                                   ("unchanged", (0, 1915, 1915, None)),
                                   ("full_clears", (0, 1, 1, None))]:
                row = rows[metric]
                self.assertEqual(tuple(row[k] for k in ("base", "head", "delta", "percentage")), values)
            policy = ["--policy", PLAN.parent / "repaint-policy.json"]
            self.assertEqual(len(compare(paths, shas, 1, *policy)["relative_failures"]), 2)
            reverse = compare(paths[::-1], shas[::-1], 0, *policy)
            self.assertEqual(len(reverse["baseline_failures"]), 2)
            self.assertEqual(reverse["rows"][0]["delta"], -1926)
            compare(paths, shas[::-1], 2)

    def test_invalid_labels_prevent_launch(self):
        for option, value in [("--revision", "deadbeef"), ("--revision", "0" * 40),
                              ("--scenario-id", "bad@name"), ("--scenario-id", "x" * 41)]:
            p = subprocess.run([*CLI, "test", "--scenario", PLAN, option, value, "--json", "-",
                                "--", PY, EXAMPLE, "efficient"], capture_output=True)
            self.assertEqual(p.returncode, 2)
            self.assertNotIn("phases", json.loads(p.stdout))
