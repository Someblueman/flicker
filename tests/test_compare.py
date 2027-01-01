"""The saved-report boundary, exact allowances and presentation contract."""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from flicker_tui import comparison, evidence, policy, trace
from flicker_tui.compare_present import cells, markdown
from flicker_tui.demo import demo
from flicker_tui.limits import Invalid

SHA = "a" * 40
OTHER = "b" * 40


def observation(reads=(), *, budgets=None, path=(), start=10, name="update", gap=0):
    session = trace.Session(trace.header([80, 24], gap_ns=gap, budgets=budgets))
    session.event("phase", start, name)
    for i, dims in enumerate(path):
        session.event("resize", start + i, dims)
    for i, block in enumerate(reads, len(path)):
        session.event("output", start + i, block)
    return evidence.validate(session.finish(start + len(reads) + len(path), "exit", 0))


def writes(n, **options):
    return observation([b"x" * n] if n else [], **options)


def rule(absolute=None, percentage=None):
    limits = {}
    if absolute is not None:
        limits["max_increase"] = absolute
    if percentage is not None:
        limits["max_increase_pct"] = percentage
    return limits


class Maths(unittest.TestCase):
    def test_acceptance(self):
        for base, head, absolute, percent, delta, change, code in [
            (80, 88, None, 10, 8, "+10%", 0),
            (80, 89, None, 10, 9, "+11.25%", 1),
            (1, 3, 10, 15, 2, "+200%", 0),
            (100, 115, 10, 15, 15, "+15%", 0),
            (100, 116, 10, 15, 16, "+16%", 1),
            (0, 0, 0, None, 0, "0%", 0),
            (0, 1, 0, None, 1, "new", 1),
            (0, 2, 2, 10, 2, "new", 0),
            (0, 1, None, 10, 1, "new", 1),
            (100, 70, None, 10, -30, "-30%", 0),
            (87, 1927, None, 15, 1840, "+2,114.94%", 1),
            (1, 1927, 10, 15, 1926, "+192,600%", 1),
        ]:
            with self.subTest(base=base, head=head, absolute=absolute):
                if absolute == 0:
                    metric = "full_clears"
                    a, b = (observation([b"\x1b[2J"] * n) for n in (base, head))
                else:
                    metric = "writes"
                    a, b = writes(base), writes(head)
                result = comparison.compare(a, b, {"update": {metric: rule(absolute, percent)}})
                row = next(r for r in result.rows if r.phase == "update" and r.metric == metric)
                self.assertEqual(
                    (row.delta, cells(row)[5], result.exit_code), (delta, change, code)
                )
                self.assertFalse(result.absolute_failures)
                self.assertEqual(len(result.relative_failures), code)
                self.assertEqual(row.percentage is None, change == "new")

    def test_exact_boundaries(self):
        self.assertFalse(policy.exceeds(10**16, 11 * 10**15, rule(None, 10)))
        self.assertTrue(policy.exceeds(10**16, 11 * 10**15 + 1, rule(None, 10)))
        self.assertFalse(policy.exceeds(Fraction(1, 3), Fraction(13, 30), rule(0.1)))
        self.assertTrue(policy.exceeds(Fraction(1, 3), Fraction(13, 30), rule(0.0999999)))
        r = comparison.difference("update", "writes", 30000, 33001, rule(None, 10))
        self.assertEqual(cells(r)[5], "+10%")
        self.assertTrue(r.relative_failure)

    def test_silent_and_missing(self):
        a = writes(0)
        result = comparison.compare(a, a)
        self.assertEqual(result.exit_code, 0)
        self.assertIn("identity unverified", result.notes)
        for row in result.rows:
            if row.metric == evidence.PEAK:
                self.assertEqual((row.state, row.delta), ("unavailable", None))
                self.assertTrue(row.reasons)
            else:
                self.assertEqual((row.state, row.delta), ("unchanged", 0))
        self.assertEqual(
            comparison.compare(a, a, {"update": {evidence.PEAK: rule(1)}}).exit_code, 2
        )
        other = observation(name="extra")
        result = comparison.compare(a, other)
        self.assertIn("head missing phase update", result.compatibility)
        self.assertIn("base missing phase extra", result.compatibility)
        self.assertEqual(result.exit_code, 2)
        self.assertEqual(comparison.compare(a, a, {"absent": {"bytes": rule(1)}}).exit_code, 2)

    def test_elapsed_bursts_and_order(self):
        a = observation([b"ab"], start=100)
        b = observation([b"a", b"b"])
        a = evidence.validate(json.loads(json.dumps(a, sort_keys=True)))
        result = comparison.compare(a, b)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.head["frames"]["update"], 2)
        self.assertTrue(all(r.delta == 0 for r in result.rows if r.phase == "update"))

        def ordered(names):
            s = trace.Session(trace.header([1, 1]))
            for name in names:
                s.event("phase", 0, name)
                s.event("output", 0, b"x")
            return evidence.validate(json.loads(json.dumps(s.finish(0, "exit", 0), sort_keys=True)))

        self.assertEqual(comparison.compare(ordered("ab"), ordered("ba")).exit_code, 2)

    def test_equal_time_resize_is_a_real_boundary(self):
        s = trace.Session(trace.header([2, 2]))
        s.event("phase", 1, "z")
        s.event("output", 1, b"a")
        s.event("resize", 1, [2, 2])
        s.event("output", 1, b"b")
        s.event("phase", 1, "a")
        s.event("resize", 1, [3, 2])
        r = s.finish(1, "demo")
        reordered = evidence.validate(json.loads(json.dumps(r, sort_keys=True)))
        self.assertEqual(comparison.compare(r, reordered).exit_code, 0)
        reordered["phases"]["z"]["resizes"].clear()
        with self.assertRaises(Invalid):
            evidence.validate(reordered)

    def test_drift(self):
        a = writes(1)
        for b in [
            writes(1, gap=10),
            writes(1, budgets={"update": {"max_writes": 5}}),
            writes(1, path=([2, 2], [80, 24])),
        ]:
            self.assertEqual(comparison.compare(a, b).exit_code, 2)
        for key, val in [("required", ["update"]), ("rapid_ns", 100)]:
            b = copy.deepcopy(a)
            b["settings"][key] = val
            self.assertEqual(comparison.compare(a, evidence.validate(b)).exit_code, 2)
        a = writes(1, path=([2, 2], [3, 3], [80, 24]))
        b = writes(1, path=([3, 3], [2, 2], [80, 24]))
        self.assertEqual(comparison.compare(a, b).exit_code, 2)

    def test_budget_precedence_and_warnings(self):
        budgets = {"update": {"max_writes": 1}}
        a, b = writes(4, budgets=budgets), writes(2, budgets=budgets)
        b["warnings"] = ["ignored OSC title"]
        result = comparison.compare(a, b, strict=True)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(result.rows[0].state, "improvement")
        self.assertEqual(result.absolute_failures[0]["frame"], 1)
        self.assertFalse(result.relative_failures)
        a["warnings"] = ["@everyone <script>\x1b"]
        for first, second in [(a, b), (b, a)]:
            self.assertEqual(comparison.compare(first, second).exit_code, 1)
            result = comparison.compare(first, second, strict=True)
            self.assertEqual(result.exit_code, 2)
            self.assertEqual(len(result.absolute_failures), 1)
            self.assertNotIn("@everyone", markdown(result) + json.dumps(result.document()))

    def test_labels_and_workload(self):
        a, b = writes(1), writes(1)
        for r, sha in ((a, SHA), (b, OTHER)):
            r["provenance"] = dict(
                evidence.identity(sha, "counter"), actions=[["phase", "update"], ["wait_for", None]]
            )
            evidence.validate(r)
        self.assertEqual(comparison.compare(a, b, expected=(SHA, OTHER, "counter")).exit_code, 0)
        self.assertEqual(comparison.compare(a, b, expected=(OTHER, SHA, "counter")).exit_code, 2)
        for key, value in (
            ("tool_version", "1.0.0"),
            ("scenario_id", "different"),
            ("actions", [["phase", "update"], ["send", None]]),
        ):
            changed = copy.deepcopy(b)
            changed["provenance"][key] = value
            self.assertEqual(comparison.compare(a, evidence.validate(changed)).exit_code, 2)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base, self.head, self.policy, self.md = [self.root / x for x in "abhm"]
        self.base.write_text(json.dumps(writes(80)))
        self.head.write_text(json.dumps(writes(89)))
        self.policy.write_text(
            json.dumps({"version": 1, "phases": {"update": {"writes": rule(None, 10)}}})
        )

    def invoke(self, *args, code=2):
        command = [sys.executable, "-m", "flicker_tui", "compare", self.base, self.head, *args]
        env = dict(
            os.environ,
            PYTHONIOENCODING="ascii",
            PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
        )
        p = subprocess.run(
            command, text=True, capture_output=True, timeout=10, env=env, cwd=self.root
        )
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(p.returncode, code, p.stdout[-200:] + p.stderr)
        return p

    def test_same_verdict(self):
        out = self.root / "result"
        for opts, code, verdict in [
            ((), 0, "PASS"),
            (("--policy", self.policy), 1, "FAIL"),
            (("--policy", self.root / "missing"), 2, "INCOMPLETE"),
        ]:
            p = self.invoke(*opts, "--json", out, "--markdown", self.md, code=code)
            self.assertIn(verdict, p.stdout + p.stderr)
            self.assertIn(verdict, self.md.read_text())
            data = json.loads(out.read_text())
            self.assertEqual(data["kind"], "flicker-comparison")
            self.assertEqual(data["exit_code"], code)
            stdout = self.invoke(*opts, "--json", "-", code=code)
            self.assertEqual(json.loads(stdout.stdout), data)
            self.assertEqual(stdout.stderr, "")

    def test_paths_and_commands(self):
        original = self.base.read_bytes()
        alias = self.root / "alias"
        alias.hardlink_to(self.base)
        symlink = self.root / "link"
        symlink.symlink_to(self.base)
        for path in (alias, self.base, symlink):
            self.invoke("--json", path)
        self.invoke("--markdown", self.head)
        self.invoke("--json", self.md, "--markdown", self.md)
        self.invoke("--policy", self.policy, "--markdown", self.policy)
        self.assertEqual(self.base.read_bytes(), original)
        self.invoke("--", "touch", "surprise")
        self.assertFalse((self.root / "surprise").exists())
        result = self.invoke("--markdown", self.root / "missing" / "a", "--json", "-")
        self.assertEqual(json.loads(result.stdout)["exit_code"], 2)
        self.invoke("--markdown", self.md, "--json", self.root / "missing" / "b")
        self.assertIn("INCOMPLETE", self.md.read_text())

    def test_invalid_inputs(self):
        for data in [
            b'{"version":1,"version":1}',
            b"\xff",
            self.head.read_bytes()[:-1],
            b"[" * 3000,
            b'{"error":"@mention"}',
            b" " * (evidence.MAX_REPORT + 1),
        ]:
            self.head.write_bytes(data)
            p = self.invoke("--json", "-", "--markdown", self.md)
            self.assertEqual(json.loads(p.stdout)["exit_code"], 2)
            self.assertNotIn("@mention", p.stdout + self.md.read_text())

    def test_policies(self):
        for value in [True, -1, 1.1, None, "4", float("nan"), float("inf"), 2**63]:
            self.policy.write_text(
                json.dumps({"version": 1, "phases": {"update": {"writes": rule(value)}}})
            )
            with self.assertRaises(Invalid):
                policy.load(self.policy)
        for phases in [
            {},
            {"x": {}},
            {"x": {"bytes": {}}},
            {"@bad": {"writes": rule(1)}},
            {"update": {"unknown": rule(1)}},
            {"x": {"writes": {"rise": 1}}},
        ]:
            self.policy.write_text(json.dumps({"version": 1, "phases": phases}))
            with self.assertRaises(Invalid):
                policy.load(self.policy)
        self.policy.write_text(
            '{"version":1,"phases":{"x":{"bytes":{"max_increase":1,"max_increase":2}}}}'
        )
        with self.assertRaises(Invalid):
            policy.load(self.policy)

    def test_report_forgery(self):
        report = observation([b"x", b" y"], budgets={"update": {"max_writes": 1}})
        for key, value in [
            ("exit_code", 0),
            ("exit_code", 2),
            ("version", True),
            ("version", 2),
            ("termination.status", 1),
            ("termination.ns", 2),
            ("warnings", [None]),
            ("phases.update.writes", -1),
            ("phases.update.frames", 3),
            ("phases.update.mean_unchanged_per_screen", float("nan")),
            ("phases.update.timeline.0.writes", True),
            ("phases.update.timeline.1.id", 1),
            ("phases.update.timeline.0.unchanged", 2),
            ("phases.update.timeline.0.size", [1, 2]),
            ("phases.update.timeline.0.cursor", [0, 0, 1]),
            ("phases.update.start_ns", 9),
            ("phases.update.timeline.1.end_ns", 100),
            ("phases.update.timeline.1.bytes", 0),
            ("failures", []),
            ("failures.0.frame", True),
            ("worst", None),
            ("heat", [[1, 2]]),
            ("error", "@secret"),
            ("kind", "unexpected"),
            ("settings.version", 2),
        ]:
            with self.subTest(key=key, value=value):
                forged = copy.deepcopy(report)
                obj = forged
                *path, field = key.split(".")
                for part in path:
                    obj = obj[int(part) if part.isnumeric() else part]
                obj[field] = value
                with self.assertRaises(Invalid):
                    evidence.validate(forged)
        wrapper = demo()
        with self.assertRaises(Invalid):
            evidence.validate(wrapper)
        for case in wrapper["comparisons"].values():
            evidence.validate(case)
