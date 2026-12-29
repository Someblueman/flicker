"""One ordered event interface for the PTY, demo, importer and JSONL replay."""

import base64
import binascii
import hashlib
import json
import os

from . import budget
from .analysis import Analysis
from .limits import (
    MAX_BYTES,
    MAX_EVENTS,
    MAX_READ,
    Invalid,
    fields,
    integer,
    label,
    loads,
    require,
    size,
)


def header(dimensions, gap_ns=5_000_000, rapid_ns=100_000_000, budgets=None, required=None):
    return dict(
        type="header",
        version=1,
        size=dimensions,
        gap_ns=gap_ns,
        rapid_ns=rapid_ns,
        budgets=budgets or {},
        required=required or [],
    )


def check_header(h):
    fields(h, "type version size gap_ns rapid_ns budgets required")
    require(
        h["type"] == "header" and type(h["version"]) is int and h["version"] == 1,
        "unsupported trace",
    )
    size(h["size"])
    for key in ("gap_ns", "rapid_ns"):
        integer(h[key], 0, 60_000_000_000)
    budget.validate(h["budgets"])
    required = h["required"]
    require(type(required) is list and len(required) <= 128, "invalid required phases")
    require(len({label(n) for n in required}) == len(required), "duplicate required phase")


def canonical(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":")).encode() + b"\n"


class Session:
    def __init__(self, h):
        check_header(h)
        self.analysis = Analysis(h)
        self.events = [h]
        self.ns = self.total = 0

    def event(self, kind, ns, value):
        require(integer(ns) >= self.ns, "out of order event")
        require(len(self.events) <= MAX_EVENTS, "event limit exceeded")
        if kind == "output":
            require(type(value) is bytes and 0 < len(value) <= MAX_READ, "invalid read size")
            self.total += len(value)
            require(self.total <= MAX_BYTES, "capture byte limit exceeded")
            self.analysis.output(ns, value)
            value = base64.b64encode(value).decode("ascii")
        elif kind == "phase":
            self.analysis.phase(ns, label(value))
        elif kind == "resize":
            self.analysis.resize(ns, size(value))
        else:
            raise Invalid("unknown event")
        self.ns = ns
        self.events.append(dict(type=kind, ns=ns, value=value))

    def finish(self, ns, reason, status=None, error=None):
        require(integer(ns) >= self.ns, "end before last event")
        end = dict(ns=ns, reason=reason, status=status)
        return self.analysis.report(end, error)

    def lines(self, end):
        digest = hashlib.sha256()
        for item in self.events:
            data = canonical(item)
            digest.update(data)
            yield data
        digest.update(canonical(end))
        yield canonical(dict(type="complete", sha256=digest.hexdigest(), **end))

    def save(self, path, report):
        require(report["exit_code"] != 2, "cannot save incomplete recording")
        with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            f.writelines(self.lines(report["termination"]))


def replay(lines):
    session = None
    end = None
    digest = hashlib.sha256()
    remaining = 16 * 1024 * 1024
    for line in lines:
        remaining -= len(line)
        require(remaining >= 0, "trace file limit exceeded")
        require(end is None and len(line) <= 100_000, "extra data or trace line limit exceeded")
        item = loads(line)
        require(type(item) is dict, "invalid trace object")
        if session is None:
            session = Session(item)
        elif item.get("type") == "complete":
            fields(item, "type ns reason status sha256")
            end = {key: item[key] for key in ("ns", "reason", "status")}
            reason, status = end["reason"], end["status"]
            require(reason in ("exit", "duration", "demo", "import"), "invalid completion reason")
            if reason == "exit":
                require(type(status) is int and status == 0, "unsuccessful child")
            elif reason == "duration":
                integer(status, -255, 255)
            else:
                require(status is None, "unexpected status")
            digest.update(canonical(end))
            require(item["sha256"] == digest.hexdigest(), "trace checksum mismatch")
            continue
        else:
            fields(item, "type ns value")
            value = item["value"]
            if item["type"] == "output":
                require(type(value) is str, "invalid output")
                try:
                    value = base64.b64decode(value, validate=True)
                except (ValueError, binascii.Error):
                    raise Invalid("invalid base64") from None
                require(base64.b64encode(value).decode() == item["value"], "noncanonical base64")
            session.event(item["type"], item["ns"], value)
        digest.update(canonical(item))
    require(end is not None, "unfinished trace")
    return session, session.finish(**end)


def load(path):
    with open(path, "rb") as f:
        return replay(iter(lambda: f.readline(100_001), b""))
