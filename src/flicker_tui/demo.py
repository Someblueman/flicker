"""Synthetic comparison through the versioned replay path."""

from .trace import Session, header, replay

UPDATES = {
    "Change one digit": b"\x1b[1;7H8",
    "Rewrite text": b"\rJobs: 8",
    "Erase line": b"\r\x1b[2KJobs: 8",
    "Clear screen": b"\x1b[2J\x1b[HJobs: 8",
}


def demo():
    reports = {}
    for title, update in UPDATES.items():
        source = Session(header([80, 24]))
        source.event("output", 0, b"Jobs: 7")
        source.event("phase", 10_000_000, "update")
        source.event("output", 10_000_000, update)
        session, report = replay(source.lines(dict(ns=10_000_000, reason="demo", status=None)))
        reports[title] = dict(report, final=session.analysis.screen.text().rstrip())
    return dict(version=1, comparisons=reports, exit_code=0)
