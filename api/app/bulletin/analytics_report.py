"""The analysis report (D-075): a PDF with the charts and tables of the Analysis page, and a CSV.

Charts are drawn here as SVG: stacked columns on one axis, thin marks with 4px rounded tops, a 2px
surface gap between stacked segments, a recessive grid, and the series colours of the page (the
validated default categorical order: blue, orange, aqua, yellow).
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import io
from xml.sax.saxutils import escape

from app.bulletin.render import FONTS, TEMPLATES, _env

COLOURS = {"satellite": "#257de0", "citizen": "#f47230", "confirmed": "#00b894", "dismissed": "#f2a600"}
CHANGE = {"building": "Construction", "small_structure": "Small structure", "soil_fill": "Land fill", "levelling": "Levelling",
          "clearing": "Clearing", "other": "Other change"}
CHANNEL = {"web": "Web form", "whatsapp": "WhatsApp", "helpline_1070": "1070 helpline", "praja_vani": "Praja Vani", "walk_in": "Walk-in"}


def _nice_max(v: float) -> int:
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if v <= step * 4:
            return step * 4 if v > 0 else 4
    return int(v) + 1


def stacked_columns(series: list[dict], keys: list[str], *, width: int = 720, height: int = 210) -> str:
    """Stacked columns, one per period. The value of each column is written on its cap."""
    left, right, top, bottom = 34, 8, 14, 30
    totals = [sum(r[k] for k in keys) for r in series]
    ymax = _nice_max(max(totals or [0]))
    plot_w, plot_h = width - left - right, height - top - bottom
    slot = plot_w / max(1, len(series))
    bw = max(4.0, min(28.0, slot * 0.62))
    y = lambda v: top + plot_h - plot_h * v / ymax  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="Noto Sans, sans-serif">',
           f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for i in range(5):
        v = ymax * i / 4
        yy = y(v)
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{"#9aa5a0" if i == 0 else "#e3e7e4"}" stroke-width="{1 if i == 0 else 0.7}"/>')
        out.append(f'<text x="{left - 5}" y="{yy + 3:.1f}" font-size="9" fill="#5d6762" text-anchor="end">{int(v):,}</text>')
    every = max(1, len(series) // 14)
    for i, r in enumerate(series):
        x = left + i * slot + (slot - bw) / 2
        base = 0.0
        segs = [(k, r[k]) for k in keys if r[k] > 0]
        for j, (k, v) in enumerate(segs):
            y0, y1 = y(base), y(base + v)
            last = j == len(segs) - 1
            h = max(0.0, y0 - y1 - (0 if j == 0 else 2))  # a 2px surface gap between segments
            ytop = y1
            if last and h > 4:
                rr = min(4.0, bw / 2, h / 2)
                out.append(f'<path d="M{x:.1f},{ytop + h:.1f} V{ytop + rr:.1f} Q{x:.1f},{ytop:.1f} {x + rr:.1f},{ytop:.1f} H{x + bw - rr:.1f} '
                           f'Q{x + bw:.1f},{ytop:.1f} {x + bw:.1f},{ytop + rr:.1f} V{ytop + h:.1f} Z" fill="{COLOURS[k]}"/>')
            else:
                out.append(f'<rect x="{x:.1f}" y="{ytop:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{COLOURS[k]}"/>')
            base += v
        if totals[i]:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y(totals[i]) - 4:.1f}" font-size="8.5" fill="#1c2b33" text-anchor="middle">{totals[i]}</text>')
        if i % every == 0:
            out.append(f'<text x="{left + i * slot + slot / 2:.1f}" y="{height - bottom + 13}" font-size="8.5" fill="#5d6762" text-anchor="middle">{escape(r["period"])}</text>')
    out.append("</svg>")
    return "".join(out)


def _uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def render_pdf(data: dict, *, made: dt.datetime) -> bytes:
    from weasyprint import HTML

    g = data["granularity"]
    filters = data.get("filters", {})
    area = ", ".join(filters[k] for k in ("village", "mandal", "district") if filters.get(k))
    land = {"lakes": "lakes only", "lands": "other land only"}.get(filters.get("land", ""), "")
    ctx = {
        **data,
        "title_range": f"{dt.date.fromisoformat(data['from']):%d %b %Y} to {dt.date.fromisoformat(data['to']):%d %b %Y}",
        "scope_line": "Telangana" if data["scope"] == "Telangana" else f"Areas: {data['scope']}",
        "granularity": g, "granularity_label": "Weekly" if g == "week" else "Monthly",
        "filters_line": "; ".join(x for x in (area, land) if x),
        "made": made.strftime("%d %b %Y %H:%M UTC"),
        "colours": COLOURS, "change_labels": CHANGE, "channel_labels": CHANNEL,
        "charts": {"incidents": _uri(stacked_columns(data["series"], ["satellite", "citizen"])),
                   "decisions": _uri(stacked_columns(data["series"], ["confirmed", "dismissed"]))},
        "fonts": {"regular": (FONTS / "NotoSans-Regular.ttf").as_uri(), "bold": (FONTS / "NotoSans-Bold.ttf").as_uri()},
    }
    return HTML(string=_env.get_template("analytics.html").render(**ctx), base_url=str(TEMPLATES)).write_pdf()


def render_csv(data: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["GeoGuard report", data["from"], data["to"], data["granularity"], data["scope"],
                "; ".join(f"{k}={v}" for k, v in data.get("filters", {}).items())])
    w.writerow([])
    cols = ["period", "start", "satellite", "citizen", "new_incidents", "confirmed", "dismissed", "reports", "median_days", "looks", "clear", "clear_look_pct"]
    w.writerow(cols)
    for r in data["series"]:
        w.writerow(["" if r.get(c) is None else r.get(c) for c in cols])
    for title, rows, names in (("by_district", data["by_district"], {}), ("by_change", data["by_change"], CHANGE),
                               ("by_state", data["by_state"], {}), ("by_channel", data["by_channel"], CHANNEL)):
        w.writerow([])
        w.writerow([title, "count"])
        for r in rows:
            w.writerow([names.get(r["name"], r["name"]), r["n"]])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # a byte-order mark, so Excel reads Telugu names
