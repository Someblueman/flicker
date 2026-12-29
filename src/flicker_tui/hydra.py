"""Import a complete raw stream and its native observer read index."""

import re

from .limits import MAX_BYTES, MAX_EVENTS, fields, integer, loads, read_file, require
from .trace import Session, header


def convert(raw_path, index_path, dimensions, markers=None, **timing):
    raw = read_file(raw_path, MAX_BYTES)
    lines = read_file(index_path, MAX_EVENTS * 100).splitlines()
    require(0 < len(lines) <= MAX_EVENTS, "missing or oversized Hydra index")
    changes = loads(read_file(markers)) if markers else []
    require(type(changes) is list, "expected marker list")
    for change in changes:
        fields(change, "after observed_ns type value")
        integer(change["after"], 0, len(lines))
        integer(change["observed_ns"])
        require(change["type"] in ("resize", "phase"), "invalid marker")
    session = Session(header(dimensions, **timing))
    offset = position = 0
    origin = None
    for seq in range(len(lines) + 1):
        while position < len(changes) and changes[position]["after"] == seq:
            item = changes[position]
            when = item["observed_ns"]
            if origin is None:
                origin = when
            session.event(item["type"], when - origin, item["value"])
            position += 1
        if seq == len(lines):
            break
        parts = lines[seq].split()
        require(
            len(parts) == 4 and all(re.fullmatch(rb"[0-9]{1,19}", p) for p in parts),
            "invalid index line",
        )
        number, when, start, length = map(int, parts)
        integer(when)
        require(
            number == seq + 1 and start == offset and 0 < length <= len(raw) - start,
            "invalid index order or range",
        )
        if origin is None:
            origin = when
        session.event("output", when - origin, raw[start : start + length])
        offset += length
    require(
        offset == len(raw) and position == len(changes), "incomplete index or unordered markers"
    )
    return session, session.finish(session.ns, "import")
