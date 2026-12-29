import unittest

from tests.reference import CASES

from flicker_tui.demo import demo
from flicker_tui.limits import Invalid
from flicker_tui.trace import Session, header, replay
from flicker_tui.vt import Cell, Screen


def grid(s):
    return [[tuple(getattr(c, k) for k in Cell.__slots__) for c in row] for row in s.cells]


def play(events, dimensions=None, **settings):
    source = Session(header(dimensions or [80, 24], **settings))
    for event in events:
        source.event(*event)
    return replay(source.lines({"reason": "demo", "ns": source.ns, "status": None}))


class AnalysisTests(unittest.TestCase):
    def test_four_grids(self):
        screens = []
        for (data, expected), case in zip(CASES, demo()["comparisons"].values(), strict=True):
            with self.subTest(update=data):
                session, report = play(
                    [
                        ("output", 0, b"Jobs: 7"),
                        ("phase", 10_000_000, "update"),
                        ("output", 10_000_000, data),
                    ]
                )
                s = session.analysis.screen
                screens.append(grid(s))
                self.assertEqual(s.text().rstrip(), "Jobs: 8")
                self.assertEqual((s.x, s.y, s.cursor_visible), (7, 0, True))
                self.assertEqual(report["phases"], case["phases"])
                update = report["phases"]["update"]
                self.assertEqual(
                    tuple(update[k] for k in ("writes", "unchanged", "full_clears", "rapid")),
                    expected,
                )
                self.assertEqual(update["bytes"], len(data))
                self.assertEqual(sum(n for _, n in report["heat"]), report["worst"]["unchanged"])
        for screen in screens[1:]:
            self.assertEqual(screen, screens[0])

    def test_group_boundaries_and_cursor(self):
        for ns, count in ((4999999, 1), (5000000, 1), (5000001, 2)):
            _, r = play([("output", 0, b"X"), ("output", ns, b"\x1b[1;1H")])
            p = r["phases"]["startup"]
            self.assertEqual(p["frames"], count)
            self.assertEqual(p["timeline"][-1]["idle_cursor_moves"], 1)
            if count == 2:
                self.assertIsNone(p["timeline"][-1]["unchanged_share"])
        _, r = play([("output", 0, b"X"), ("output", 2, b"Y")], gap_ns=1)
        self.assertEqual(r["phases"]["startup"]["frames"], 2)

    def test_rapid_boundary_and_phase_carry(self):
        for ns, count in ((99999999, 1), (100000000, 1), (100000001, 0)):
            _, r = play(
                [("output", 0, b"A\r\x1b[K"), ("phase", 1, "update"), ("output", ns, b"A\rA")]
            )
            self.assertEqual(r["phases"]["update"]["rapid"], count)
        _, r = play([("output", 0, b"A\r\x1b[X"), ("output", 4, b"A")], rapid_ns=3)
        self.assertEqual(r["worst"]["rapid"], 0)

    def test_history_invalidation(self):
        for event in (
            ("resize", 1, [80, 24]),
            ("output", 1, b"\x1b[2J"),
            ("output", 1, b"\x1b[?1049h\x1b[?1049l"),
            ("output", 1, b"\x1b[S"),
            ("output", 1, b"B\r"),
        ):
            _, r = play([("output", 0, b"A\r\x1b[2K"), event, ("output", 2, b"A")])
            self.assertEqual(r["phases"]["startup"]["rapid"], 0)

    def test_resizes(self):
        sizes = [[80, 24], [140, 40], [80, 24]]
        events = [
            ("output", 0, b" "),
            ("resize", 1, sizes[1]),
            ("output", 1, b" "),
            ("resize", 2, sizes[2]),
            ("output", 2, b" "),
        ]
        _, r = play(events)
        p = r["phases"]["startup"]
        self.assertEqual([f["size"] for f in p["timeline"]], sizes)
        self.assertAlmostEqual(p["mean_unchanged_per_screen"], (2 / 1920 + 1 / 5600) / 3)
        self.assertEqual(p["worst_unchanged_per_screen"], 1 / 1920)

    def test_ratios_and_zero(self):
        _, r = play([("output", 0, b" \r \r "), ("phase", 0, "idle")], [1, 1])
        self.assertEqual(r["worst"]["unchanged_share"], 1)
        self.assertEqual(r["worst"]["unchanged_per_screen"], 3)
        self.assertEqual(r["heat"], [[0, 3]])
        self.assertEqual(r["phases"]["idle"]["frames"], 0)
        self.assertIsNone(r["phases"]["idle"]["mean_unchanged_per_screen"])
        _, r = play([])
        self.assertIsNone(r["worst"])

    def test_splits_and_style(self):
        data = "\x1b[31;1m界e\u0301\x1b[0m\x1b]2;title\x1b\\".encode()
        full = Screen(20, 3)
        full.feed(data)
        self.assertEqual([c.width for c in full.cells[0][:3]], [2, 0, 1])
        self.assertEqual(full.cells[0][2].glyph, "e\u0301")
        self.assertTrue(full.cells[0][0].bold)
        self.assertEqual(full.cells[0][0].fg, 1)
        for i in range(1, len(data)):
            s, r = play(
                [("output", 0, data[:i]), ("phase", 1, "tail"), ("output", 2, data[i:])], [20, 3]
            )
            self.assertEqual(grid(s.analysis.screen), grid(full))
            self.assertEqual(s.analysis.screen.metrics, full.metrics)
        _, r = play([("output", 0, b"\x1b[38;2;1;2;3mA\r\x1b[38;2;1;2;4mA\rA")])
        self.assertEqual(r["worst"]["unchanged"], 1)

    def test_buffers_scroll_sync_and_reset(self):
        s, r = play(
            [("output", 0, b"X\x1b[?1049h\x1b[?2026hY\n\n\x1b[?2026l\x1b[?1049l\x1b[?25l")], [5, 2]
        )
        self.assertEqual(s.analysis.screen.text().rstrip(), "X")
        self.assertEqual(r["worst"]["cursor"], [1, 0, False])
        self.assertEqual(r["worst"]["switches"], 2)
        self.assertEqual(r["worst"]["scrolls"], 1)
        self.assertEqual(r["worst"]["full_clears"], 0)
        self.assertIn("synchronized output grouped by reads", r["warnings"])
        _, r = play([("output", 0, b"\x1bc\x1b[3J\x1b[2J")])
        self.assertEqual((r["worst"]["resets"], r["worst"]["full_clears"]), (1, 1))

    def test_control_limits(self):
        for data in (
            b"\x1b[999999999S",
            b"\x1b[" + b"1;" * 128 + b"m",
            b"\x1b]" + b"x" * 8193,
            b"\x1bP" + b"z" * 9000,
            b"\x1b[",
            b"\xf0",
            b"x" + b"\xcc\x81" * 64,
        ):
            with self.assertRaises(Invalid):
                play([("output", 0, data)])
        _, r = play([("output", 0, b"\x1b[65535S\x1b[1z\xffx")])
        self.assertEqual(r["worst"]["scrolls"], 24)
        self.assertIn("unsupported CSI", r["warnings"])
        self.assertIn("invalid UTF-8", r["warnings"])

    def test_maxima_and_first_evidence(self):
        events = [("output", 0, b"X\r\x1b[KX"), ("output", 6_000_000, b"\x1b[2J")]
        limits = dict(max_writes=10, max_rapid=1, max_full_clears=1, max_unchanged_per_screen=0.75)
        _, r = play(events, [4, 1], budgets={"startup": limits})
        self.assertEqual(r["failures"], [])
        _, r = play(events, [4, 1], budgets={"startup": dict.fromkeys(limits, 0)})
        self.assertEqual(len(r["failures"]), 4)
        self.assertEqual(
            {f["metric"]: f["frame"] for f in r["failures"]},
            dict(writes=1, rapid=1, full_clears=2, unchanged_per_screen=1),
        )
        with self.assertRaises(Invalid):
            play([], budgets={"startup": {"max_unchanged_per_screen": 0}})

    def test_style_visibility_and_wide_edges(self):
        s, r = play([("output", 0, b"A\r\x1b[3mA\r\x1b[9mA\r\x1b[8mA")])
        self.assertEqual(r["worst"]["unchanged"], 0)
        self.assertEqual(s.analysis.screen.text().strip(), "")
        for data, expected in [("界\x1b[2Gx", " x"), ("界\rx", "x "), ("界\x1b[2G\x1b[K", "  ")]:
            s, r = play([("output", 0, data.encode())], [2, 1])
            self.assertEqual(s.analysis.screen.text(), expected)
        s, r = play([("output", 0, b"\x1b[?7l1234")], [2, 1])
        self.assertEqual(s.analysis.screen.text(), "14")
