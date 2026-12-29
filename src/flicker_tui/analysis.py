"""Timestamped reads -> refresh deltas -> phase summaries."""

from .budget import evaluate
from .limits import require
from .vt import Screen

DISCLAIMER = (
    "Estimated from PTY reads and modelled cells. Rapid restorations are candidates only. "
    "Visibility, display FPS, GPU work and emulator latency are unknown."
)


class Analysis:
    def __init__(self, header):
        self.header = header
        self.screen = Screen(*header["size"], header["rapid_ns"])
        self.phases = {}
        self.worst = None
        self.heat = []
        self.count = 0
        self.pending = None
        self.phase(0, "startup")

    def phase(self, ns, name):
        if self.phases:
            self.close_phase(ns)
        require(
            name not in self.phases and len(self.phases) < 128,
            "duplicate phase or phase limit exceeded",
        )
        self.name = name
        self.current = self.phases[name] = dict(
            start_ns=ns,
            elapsed_ns=0,
            frames=0,
            bytes=0,
            timeline=[],
            resizes=[],
            worst_unchanged_per_screen=None,
            mean_unchanged_per_screen=None,
            **dict.fromkeys(self.screen.metrics, 0),
        )

    def resize(self, ns, size):
        self.flush()
        self.screen.resize(*size)
        self.current["resizes"].append({"ns": ns, "size": size})

    def output(self, ns, data):
        if self.pending and ns - self.pending["end_ns"] > self.header["gap_ns"]:
            self.flush()
        if not self.pending:
            self.before = self.screen.metrics.copy()
            self.pending = dict(start_ns=ns, bytes=0)
        self.pending["bytes"] += len(data)
        self.pending["end_ns"] = ns
        self.screen.now_ns = ns
        self.screen.feed(data)

    def flush(self):
        if not self.pending:
            return
        frame, self.pending = self.pending, None
        s = self.screen
        s.new_frame()
        self.count += 1
        frame.update(id=self.count, size=[s.cols, s.rows], cursor=[s.x, s.y, s.cursor_visible])
        phase = self.current
        for metric, value in s.metrics.items():
            frame[metric] = value - self.before[metric]
            phase[metric] += frame[metric]
        frame["unchanged_share"] = frame["unchanged"] / frame["writes"] if frame["writes"] else None
        frame["unchanged_per_screen"] = frame["unchanged"] / (s.cols * s.rows)
        phase["bytes"] += frame["bytes"]
        phase["frames"] += 1
        phase["timeline"].append(frame)
        if self.worst is None or frame["writes"] > self.worst["writes"]:
            self.worst = dict(frame, phase=self.name)
            self.heat = sorted(s.heat.items())
        s.heat.clear()

    def close_phase(self, ns):
        self.flush()
        p = self.current
        p["elapsed_ns"] = ns - p["start_ns"]
        ratios = [f["unchanged_per_screen"] for f in p["timeline"]]
        if ratios:
            p["worst_unchanged_per_screen"] = max(ratios)
            p["mean_unchanged_per_screen"] = sum(ratios) / len(ratios)

    def report(self, end, error=None):
        self.close_phase(end["ns"])
        failures = []
        if not error:
            self.screen.finish()
            for name in self.header["required"]:
                require(
                    name in self.phases and self.phases[name]["writes"],
                    "required phase has no observed paint",
                )
            failures = evaluate(self.phases, self.header["budgets"])
        return dict(
            version=1,
            scope=DISCLAIMER,
            settings=self.header,
            phases=self.phases,
            worst=self.worst,
            heat=[list(pair) for pair in self.heat],
            warnings=sorted(self.screen.warnings),
            termination=end,
            failures=failures,
            error=error,
            exit_code=2 if error else int(bool(failures)),
        )
