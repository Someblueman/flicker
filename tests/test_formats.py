import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flicker_tui import hydra, scenario, trace
from flicker_tui.limits import Invalid, loads
from flicker_tui.present import safe
from flicker_tui.report import html


class FormatTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def test_roundtrip(self):
        s = trace.Session(trace.header([4, 3], 2, 7, {"edit": {"max_writes": 0}}, ["edit"]))
        s.event("output", 0, b"X")
        s.event("phase", 1, "edit")
        s.event("resize", 1, [5, 3])
        s.event("output", 3, b"\r\x1b[KX")
        r = s.finish(10, "exit", 0)
        self.assertEqual(r["exit_code"], 1)
        path = self.base / "record"
        s.save(path, r)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        with self.assertRaises(FileExistsError):
            s.save(path, r)
        again, report = trace.load(path)
        self.assertEqual(report, r)
        self.assertEqual(again.analysis.screen.text(), s.analysis.screen.text())

    def test_corrupt(self):
        s = trace.Session(trace.header([2, 2]))
        s.event("output", 3, b"abc")
        h, e, c = list(s.lines(dict(ns=4, reason="exit", status=0)))
        for lines in (
            [],
            [h, e],
            [h, e, c, e],
            [h, e, e, c],
            [h, e.replace(b"YWJj", b"YmJi"), c],
            [h, e.replace(b"YWJj", b"!!!!"), c],
            [h, b'{"type":"command"}', c],
            [h, e, c[:-12]],
            [h.replace(b'"version":1', b'"version":2'), e, c],
            [h, e, e.replace(b'"ns":3', b'"ns":2'), c],
        ):
            with self.assertRaises(Invalid):
                trace.replay(lines)

    def test_limits(self):
        s = trace.Session(trace.header([2, 2]))
        with patch("flicker_tui.trace.MAX_BYTES", 3), self.assertRaisesRegex(Invalid, "byte limit"):
            s.event("output", 0, b"1234")
        with (
            patch("flicker_tui.trace.MAX_EVENTS", 0),
            self.assertRaisesRegex(Invalid, "event limit"),
        ):
            s.event("phase", 1, "a")
        with self.assertRaises(Invalid):
            trace.Session(trace.header([10000, 1]))

    def test_native_import(self):
        raw, index, markers = [self.base / n for n in ("raw", "index", "markers")]
        raw.write_bytes(b"AB")
        index.write_text("1 10 0 1\n2 25 1 1\n")
        markers.write_text(
            json.dumps(
                [
                    dict(after=1, observed_ns=15, type="phase", value="work"),
                    dict(after=1, observed_ns=20, type="resize", value=[3, 2]),
                ]
            )
        )
        session, r = hydra.convert(raw, index, [2, 2], markers)
        self.assertEqual(session.analysis.screen.text().rstrip(), "AB")
        frame = r["phases"]["work"]["timeline"][0]
        self.assertEqual((frame["size"], frame["start_ns"]), ([3, 2], 15))
        for bad in (
            "",
            "1 10 0 1",
            "1 10 1 2",
            "1 10 0 3",
            "1 10 0 1\n3 12 1 1",
            "1 10 0 1\n2 9 1 1",
            "1 10 0 1\n2 11 0 1",
            "1 3 xx 2",
        ):
            index.write_text(bad)
            with self.assertRaises(Invalid):
                hydra.convert(raw, index, [2, 2])

    def test_scenario_validation(self):
        good = dict(version=1, size=[80, 24], timeout_ms=100, steps=[{"observe_ms": 1}], budgets={})
        self.assertEqual(scenario.parse(good), [])
        for bad in (
            dict(version=True),
            dict(timeout_ms=0),
            dict(size=[False, 4]),
            dict(extra=1),
            dict(steps=[]),
            dict(steps=[{"click": 1}]),
            dict(steps=[{"phase": "a"}, {"phase": "a"}]),
            dict(steps=[{"send": ""}]),
            dict(steps=[{"phase": "<script>"}]),
            dict(steps=[{"resize": [-1, 3]}]),
            dict(budgets={"absent": {"max_writes": 1}}),
            dict(budgets={"startup": {"other": 0}}),
            dict(budgets={"startup": {"max_writes": True}}),
            dict(budgets={"startup": {"max_unchanged_per_screen": float("nan")}}),
        ):
            with self.assertRaises(Invalid):
                scenario.parse(good | bad)
        with self.assertRaises(Invalid):
            loads(b'{"a":1,"a":2}')

    def test_escape_and_heat(self):
        s = trace.Session(trace.header([10, 3]))
        s.event("output", 0, b"SECRET\rSECRET")
        r = s.finish(1, "exit", 0)
        r["warnings"].append("<script>&")
        report = html(r)
        self.assertNotIn("SECRET", report + json.dumps(r))
        self.assertIn("&lt;script&gt;&amp;", report)
        self.assertIn("columns 0–5: 1 each", report)
        self.assertNotIn("<script>", report)
        self.assertEqual(safe("\x1b\n\u202eOK"), "???OK")

    def test_multiple_failures_replay_in_stable_order(self):
        s = trace.Session(
            trace.header([2, 2], budgets={"startup": {"max_writes": 0, "max_full_clears": 0}})
        )
        s.event("output", 0, b"\x1b[2J")
        s.event("resize", 1, [4, 5])
        r = s.finish(2, "exit", 0)
        self.assertEqual(r["phases"]["startup"]["resizes"], [dict(ns=1, size=[4, 5])])
        self.assertEqual(trace.replay(s.lines(r["termination"]))[1], r)
        self.assertIn("Size changes", html(r))

    def test_console_io_error(self):
        from flicker_tui.present import human

        with open(self.base / "closed", "w", encoding="ascii") as stream:
            human("→\x1b", stream)
        self.assertEqual((self.base / "closed").read_bytes(), b"\\u2192?\n")
        with self.assertRaises(ValueError):
            human("→", stream)
