"""Shared limits and safe, fixed diagnostics."""

import json
import re

MAX_BYTES = 8 * 1024 * 1024
MAX_EVENTS = 20_000
MAX_READ = 65536
MAX_NS = 2**63 - 1
MAX_MS = 3_600_000
MAX_WORK = 8_000_000


class Invalid(ValueError):
    """All messages must be safe to print without exposing input."""


def require(condition, message="invalid data"):
    if not condition:
        raise Invalid(message)


def integer(n, low=0, high=MAX_NS):
    require(type(n) is int and low <= n <= high, "invalid integer or limit exceeded")
    return n


def size(value):
    require(type(value) is list and len(value) == 2, "expected [columns, rows]")
    return [integer(value[0], 1, 500), integer(value[1], 1, 200)]


def label(name):
    require(
        type(name) is str and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}", name),
        "invalid phase label",
    )
    return name


def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names.split()), "missing or unknown field")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def loads(data):
    try:
        return json.loads(data.decode("utf8"), object_pairs_hook=unique)
    except (ValueError, RecursionError, OverflowError):
        raise Invalid("invalid JSON") from None


def read_file(path, limit=256 * 1024):
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    require(len(data) <= limit, "file size limit exceeded")
    return data
