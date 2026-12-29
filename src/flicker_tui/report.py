"""Static HTML with no external assets, scripting, or raw screen content."""

from html import escape as esc

from .analysis import DISCLAIMER
from .present import diagnostic

STYLE = """
*{box-sizing:border-box}
:root{--ink:#142c33;--mute:#48636b;--line:#cbd9d8;--teal:#00695d;--rust:#a43516}
body{margin:0;background:#f4f7f4;color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main,header div{margin:auto;width:min(1120px,92%)}
header{background:var(--ink);color:white;padding:22px 0}
header div, .row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
header b{font-size:22px;letter-spacing:-1px}
header b:before{content:"▐";color:#72ebbd;margin-right:9px}
small,.tag,th{font:600 12px/1.6 ui-monospace,monospace;text-transform:uppercase;letter-spacing:.08em}
header small{color:#a2dfd3}
h1{font-size:clamp(30px,5vw,52px);line-height:1.1;letter-spacing:-.05em;margin:36px 0 14px}
h2{font-size:22px;letter-spacing:-.03em;margin:0 0 10px}
p{color:var(--mute);margin:6px 0 16px;max-width:84ch}
article,section{border:1px solid var(--line);border-radius:12px;padding:22px;background:white;margin:18px 0;min-width:0}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
article{margin:0;padding:18px}
article h2{font-size:18px;margin:12px 0}
code{display:block;border-radius:6px;padding:12px 14px;background:var(--ink);color:#fff;font:600 17px monospace}
code:after{content:"▉";color:#72ebbd}
.tag{color:var(--teal)}
strong{font-size:34px;letter-spacing:-.04em}
dl{font-size:14px;display:grid;grid-template-columns:1fr auto;margin:12px 0 0;gap:6px}
dd{margin:0;font-weight:bold}
dd,td,strong{font-variant-numeric:tabular-nums}
.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;text-align:right;white-space:nowrap}
td,th{border-bottom:1px solid #e0e9e6;padding:10px;font-size:14px}
th{font-size:11px;color:var(--mute);background:#f5f8f6}
td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:white;min-width:106px;max-width:145px;white-space:normal;overflow-wrap:anywhere}
summary{cursor:pointer;color:var(--teal);font-weight:600;padding:10px 0}
.bad{border-left:5px solid var(--rust);overflow-wrap:anywhere}
.bad b,.bad h2{color:var(--rust)}
figure{margin:16px 0 0}
svg{display:block;width:100%;max-height:460px;margin:10px auto}
figcaption,footer,details{font-size:14px;color:var(--mute)}
i{display:inline-block;width:12px;height:12px;border-radius:2px;margin:0 5px 0 10px}
.track{display:flex;gap:1px;align-items:end;height:64px;background:#eef4f2;border-bottom:1px solid var(--line);overflow:hidden}
.track span{flex:1;min-width:0;background:var(--teal)}
footer{margin:30px 0;border-top:1px solid var(--line);padding:18px 0}
@media(max-width:930px){.grid{grid-template-columns:1fr 1fr}}
@media(max-width:540px){.grid{grid-template-columns:1fr}section{padding:14px}header small{font-size:10px}h2{overflow-wrap:anywhere}}
"""
PALETTE = ("#dce7e6", "#178475", "#f5ac48", "#ac3918")


def pct(value):
    return "—" if value is None else f"{value:.2%}"


def heatmap(report):
    w = report["worst"]
    if not w:
        return "<p>No output reads. No refresh to map.</p>"
    cols, rows = w["size"]
    counts = report["heat"]
    title = f"{esc(w['phase'])} · #{w['id']} at +{w['start_ns'] / 1e6:.3f} ms · {cols} × {rows}"
    # Join adjacent identical counts into one vector rectangle per horizontal run.
    runs = []
    for key, count in counts:
        y, x = divmod(key, cols)
        if runs and runs[-1][1:3] == [y, count] and runs[-1][0] + runs[-1][3] == x:
            runs[-1][3] += 1
        else:
            runs.append([x, y, count, 1])
    shapes = []
    text = []
    for x, y, count, length in runs:
        desc = f"row {y}, columns {x}–{x + length - 1}: {count} each"
        text.append(desc)
        shapes.append(
            f'<rect x="{x}" y="{y}" width="{length}" height="1" fill="{PALETTE[min(count, 3)]}"><title>{desc}</title></rect>'
        )
    legend = "".join(
        f'<span style="white-space:nowrap"><i style="background:{c}"></i>{n}</span>'
        for c, n in zip(PALETTE, ["0", "1", "2", "3+"])
    )
    return f"""<figure><b>{title}</b>
    <p>{w["writes"]:,} writes · {w["unchanged"]:,} unchanged across {len(counts):,} cells ·
    {pct(w["unchanged_share"])} of writes · {pct(w["unchanged_per_screen"])} of screen area</p>
    <svg role="img" aria-label="Unchanged writes by cell" viewBox="0 0 {cols} {rows}">
    <defs><pattern id="grid" width="1" height="1" patternUnits="userSpaceOnUse">
    <path d="M0 1V0H1" stroke="#fff" stroke-width=".105" fill="none"/></pattern></defs>
    <rect width="100%" height="100%" fill="{PALETTE[0]}"/>{"".join(shapes)}
    <rect width="100%" height="100%" fill="url(#grid)"/></svg>
    <figcaption>Unchanged writes per cell {legend}</figcaption>
    <details><summary>Cell counts in text (zero-based)</summary>{"<br>".join(text) or "No repeats."}
    All other cells have zero repeats.</details></figure>"""


def table(headings, rows):
    head = "".join(f"<th>{x}</th>" for x in headings.split("|"))
    body = "".join(
        "<tr>" + "".join(f"<td>{esc(str(x))}</td>" for x in row) + "</tr>" for row in rows
    )
    return f'<div class="scroll" tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def timeline(r):
    frames = [(name, f) for name, p in r["phases"].items() for f in p["timeline"]]
    if not frames:
        return ""
    peak = max(1, r["worst"]["writes"])
    stride = (len(frames) + 159) // 160
    bars = []
    for i in range(0, len(frames), stride):
        name, f = max(frames[i : i + stride], key=lambda x: x[1]["writes"])
        color = "#ac3918" if f["full_clears"] else "#00695d"
        title = f"{esc(name)} #{f['id']} +{f['start_ns'] / 1e6:.3f} ms · {f['writes']} writes"
        bars.append(
            f'<span title="{title}" style="height:{max(2, 100 * f["writes"] / peak)}%;background:{color}"></span>'
        )
    rows = (
        (
            name,
            f["id"],
            f["start_ns"],
            f["end_ns"],
            "×".join(map(str, f["size"])),
            f["bytes"],
            f["writes"],
            f["unchanged"],
            pct(f["unchanged_share"]),
            pct(f["unchanged_per_screen"]),
            f["full_clears"],
            f["rapid"],
        )
        for name, f in frames
    )
    return f"""<section><h2>Refresh timeline</h2><p>Read order → {"one bar per refresh" if stride == 1 else f"peak writes per {stride} refreshes"}.
    Orange marks a peak with a full clear. Scale up to {peak:,} writes.</p>
    <div class="track">{"".join(bars)}</div><details><summary>Inspect {len(frames)} refreshes</summary>
    {table("Phase|#|Start ns|End ns|Size|Bytes|Writes|Unchanged|/ writes|/ area|Clears|Rapid", rows)}</details></section>"""


def detail(r):
    body = ""
    if r["error"] or r["failures"]:
        body += '<section class="bad"><h2>Check failed</h2>' + esc(r["error"] or "")
        body += "".join(f"<p>{esc(diagnostic(f))}</p>" for f in r["failures"]) + "</section>"
    if "phases" not in r:
        return body
    rows = (
        (
            name,
            p["writes"],
            p["unchanged"],
            p["frames"],
            p["bytes"],
            f"{p['elapsed_ns'] / 1e6:.3f}",
            p["full_clears"],
            p["rapid"],
            pct(p["mean_unchanged_per_screen"]),
            pct(p["worst_unchanged_per_screen"]),
        )
        for name, p in r["phases"].items()
    )
    body += (
        "<section><h2>Phases</h2>"
        + table(
            "Phase|Writes|Unchanged|Refreshes|Bytes|ms|Clears|Rapid|Mean / area|Peak / area", rows
        )
        + "</section>"
    )
    resizes = [
        (name, event["ns"], "×".join(map(str, event["size"])))
        for name, p in r["phases"].items()
        for event in p["resizes"]
    ]
    if resizes:
        body += (
            "<details><summary>Size changes · "
            + str(len(resizes))
            + "</summary>"
            + table("Phase|Time ns|New size", resizes)
            + "</details>"
        )
    body += timeline(r) + "<section><h2>Most writes in one refresh</h2>" + heatmap(r) + "</section>"
    h, end = r["settings"], r["termination"]
    body += f"""<p>Gap {h["gap_ns"] / 1e6:g} ms · rapid window {h["rapid_ns"] / 1e6:g} ms ·
    end {esc(end["reason"])} · child status {end["status"] if end["status"] is not None else "unavailable"}</p>"""
    if r["warnings"]:
        body += "<p>Model notes · " + esc(", ".join(r["warnings"])) + "</p>"
    return body


def comparison(reports):
    body = '<p>Each renderer starts at Jobs: 7 on an 80 × 24 screen. The cards count only the update at +10 ms.</p><div class="grid">'
    notes = [
        "Move straight to column 7 and replace the digit.",
        "Return to the start and print all seven characters.",
        "Blank 80 cells, then restore the label and change the digit.",
        "Blank 1,920 cells, move home and print the full counter.",
    ]
    for i, (name, r) in enumerate(reports.items(), 1):
        p = r["phases"]["update"]
        body += f"""<article><span class="tag">0{i} / update</span><h2>{esc(name)}</h2>
        <code>{esc(r["final"])}</code><strong>{p["writes"]:,}</strong> {"write" if p["writes"] == 1 else "writes"}
        <dl><dt>Unchanged</dt><dd>{p["unchanged"]:,}</dd><dt>Full clears</dt><dd>{p["full_clears"]}</dd>
        <dt>Rapid candidates</dt><dd>{p["rapid"]}</dd></dl><p style="font-size:14px;margin:14px 0 0">{notes[i - 1]}</p></article>"""
    worst = max(reports.values(), key=lambda r: r["worst"]["writes"])
    return (
        body
        + '</div><h2 style="margin-top:30px">Costliest renderer · clear screen</h2>'
        + detail(worst)
    )


def html(r):
    demo = "comparisons" in r
    title = (
        "One digit, four paint paths"
        if demo
        else ["Session complete", "Budget exceeded", "Incomplete session"][r["exit_code"]]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Flicker · {title}</title><style>{STYLE}</style></head><body>
    <header><div><b>Flicker</b><small>Terminal repaint report / v1</small></div></header>
    <main><h1>{title}</h1>{comparison(r["comparisons"]) if demo else detail(r)}
    <footer>Rapid counts are candidate cell restorations. Area uses each refresh’s own grid and can exceed 100%.
    A dash means unavailable. {DISCLAIMER}</footer></main></body></html>"""
