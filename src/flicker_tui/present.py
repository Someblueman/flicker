"""Human-readable summaries, with no terminal content or command data."""

from .analysis import DISCLAIMER


def diagnostic(f):
    return (
        f"{f['phase']} {f['metric']}: observed {f['observed']}, allowed {f['allowed']} "
        f"(first over at +{f['first_ns'] / 1e6:.3f} ms, refresh #{f['frame']})"
    )


def safe(text):
    return "".join(c if c.isprintable() else "?" for c in text)


def summary(r):
    if "comparisons" in r:
        yield "Jobs: 7 → Jobs: 8   ·   80×24   ·   update only at +10 ms"
        yield "Renderer              writes  unchanged  clears  rapid candidates"
        for title, case in r["comparisons"].items():
            p = case["phases"]["update"]
            yield f"{title:20} {p['writes']:7} {p['unchanged']:10} {p['full_clears']:7} {p['rapid']:17}"
    else:
        if r["error"]:
            yield "ERROR  " + r["error"]
        for failure in r.get("failures", []):
            yield "FAIL  " + diagnostic(failure)
        for name, p in r.get("phases", {}).items():
            yield (
                f"{name}  {p['frames']} refreshes · {p['bytes']} B · {p['writes']} writes · "
                f"{p['unchanged']} unchanged · {p['full_clears']} clears · {p['rapid']} rapid candidates"
            )
        if w := r.get("worst"):
            yield f"Most writes  {w['phase']} +{w['start_ns'] / 1e6:.3f} ms · #{w['id']} · {w['writes']} writes"
        if end := r.get("termination"):
            yield f"End  {end['reason']} · child status {end['status'] if end['status'] is not None else 'unavailable'}"
        if r.get("warnings"):
            yield "Model notes  " + ", ".join(r["warnings"])
    yield DISCLAIMER


def human(line, stream):
    text = safe(line)
    encoding = getattr(stream, "encoding", None)
    if encoding:
        text = text.encode(encoding, errors="backslashreplace").decode(encoding)
    print(text, file=stream)
