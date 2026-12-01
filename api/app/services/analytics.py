"""Analysis and reports (D-075): weekly or monthly figures, with filters, for charts and reports.

Every figure comes from the records, counted with the same rules as the Overview and the monthly page:
- **New incidents** by the date they were opened, by origin (satellite screen or citizen); incidents
  closed automatically (resolution `auto`) are not counted, as on the monthly page.
- **Decisions** by the date the senior official confirmed or dismissed, from the audit log; the days to
  decision run from the incident's opening.
- **Citizen reports** by the date received, by channel.
- **Clear looks**: the share of watched locations the weekly screen saw clearly.

Scope follows app.access: a district officer's figures cover their own areas. Area (district, mandal,
village) and land (lakes or other land) filters narrow every figure. Simulator test records
(`is_demo`) are never counted.
"""
from __future__ import annotations

import datetime as dt
import statistics

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import access
from app.models import User
from app.notify import routing

GRANULARITIES = ("week", "month")
MAX_PERIODS = 60
CLEAR = ("no_candidate", "candidate_found")


class AnalyticsError(ValueError):
    pass


def period_start(day: dt.date, g: str) -> dt.date:
    return day - dt.timedelta(days=day.weekday()) if g == "week" else day.replace(day=1)


def next_period(start: dt.date, g: str) -> dt.date:
    if g == "week":
        return start + dt.timedelta(days=7)
    return dt.date(start.year + (start.month == 12), start.month % 12 + 1, 1)


def label(start: dt.date, g: str) -> str:
    if g == "week":
        y, w, _ = start.isocalendar()
        return f"{y}-W{w:02d}"
    return start.strftime("%Y-%m")


def periods(start: dt.date, end: dt.date, g: str) -> list[dt.date]:
    out, p = [], period_start(start, g)
    while p <= end:
        out.append(p)
        p = next_period(p, g)
        if len(out) > MAX_PERIODS:
            raise AnalyticsError(f"Choose a shorter range: at most {MAX_PERIODS} {g}s")
    return out


def _filters(alias: str, land: str | None) -> str:
    """SQL on an `assets` alias: the area and the kind of land."""
    area = " ".join(
        f"AND (CAST(:{k} AS text) IS NULL OR lower(btrim(coalesce({alias}.{k}, ''))) = lower(btrim(CAST(:{k} AS text))))"
        for k in ("district", "mandal", "village"))
    kind = {"lakes": f"AND {alias}.type::text = 'lake'", "lands": f"AND {alias}.type::text <> 'lake'"}.get(land or "", "")
    return f"{area} {kind}"


def compute(db: Session, user: User, *, granularity: str, start: dt.date, end: dt.date, district: str | None = None,
            mandal: str | None = None, village: str | None = None, land: str | None = None) -> dict:
    if granularity not in GRANULARITIES:
        raise AnalyticsError("Choose weekly or monthly")
    if start > end:
        raise AnalyticsError("The start date is after the end date")
    if land not in (None, "", "lakes", "lands"):
        raise AnalyticsError("Land is lakes or lands")
    starts = periods(start, end, granularity)
    lo = dt.datetime.combine(starts[0], dt.time(0), tzinfo=dt.timezone.utc)
    hi = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(0), tzinfo=dt.timezone.utc)
    params = {"lo": lo, "hi": hi, "district": district or None, "mandal": mandal or None, "village": village or None}
    where = _filters("a", land)

    incidents = db.execute(text(f"""
        SELECT al.id, al.created_at, al.state::text AS state, al.origin, c.change_type::text AS change_type,
               a.id AS asset_id, a.name AS asset_name, coalesce(nullif(btrim(a.district), ''), '-') AS district
        FROM alerts al JOIN candidates c ON c.id = al.candidate_id JOIN assets a ON a.id = c.asset_id
        WHERE NOT al.is_demo AND coalesce(al.resolution::text, '') <> 'auto'
          AND al.created_at >= :lo AND al.created_at < :hi AND {access.alert_sql(user, 'al', 'a')} {where}
    """), params).mappings().all()

    decisions = db.execute(text(f"""
        SELECT al.id, al.created_at, l.at AS decided_at, l.details->>'to' AS outcome
        FROM audit_log l JOIN alerts al ON al.id = CAST(l.entity_id AS bigint)
        JOIN candidates c ON c.id = al.candidate_id JOIN assets a ON a.id = c.asset_id
        WHERE l.entity = 'alert' AND l.action = 'alert.transition' AND l.details->>'to' IN ('CONFIRMED', 'DISMISSED')
          AND NOT al.is_demo AND l.at >= :lo AND l.at < :hi AND {access.alert_sql(user, 'al', 'a')} {where}
    """), params).mappings().all()

    # A report is placed at a location once its place is known; with an area or land filter, only placed
    # reports in it count, without one every report does.
    narrowed = any((district, mandal, village, land))
    reports = db.execute(text(f"""
        SELECT cr.created_at, cr.channel
        FROM citizen_reports cr {"JOIN" if narrowed else "LEFT JOIN"} assets a ON a.id = cr.asset_id
        WHERE NOT cr.is_demo AND cr.created_at >= :lo AND cr.created_at < :hi AND {access.report_sql(user, 'cr')}
          {where if narrowed else ""}
    """), params).mappings().all()

    looks = db.execute(text(f"""
        SELECT r.as_of, s.status
        FROM asset_screens s JOIN screen_runs r ON r.id = s.run_id JOIN assets a ON a.id = s.asset_id
        WHERE NOT r.is_demo AND NOT a.is_demo AND a.monitored AND r.as_of >= :lo_d AND r.as_of <= :hi_d
          AND {access.asset_sql(user, 'a')} {where}
    """), {**params, "lo_d": starts[0], "hi_d": end}).mappings().all()

    def bucket(when) -> dt.date:
        day = when.date() if isinstance(when, dt.datetime) else when
        return period_start(day, granularity)

    rows = {p: {"period": label(p, granularity), "start": p.isoformat(), "satellite": 0, "citizen": 0, "confirmed": 0, "dismissed": 0,
                "reports": 0, "looks": 0, "clear": 0, "days": []} for p in starts}
    for i in incidents:
        r = rows.get(bucket(i["created_at"]))
        if r:
            r["citizen" if i["origin"] == "citizen" else "satellite"] += 1
    for d in decisions:
        r = rows.get(bucket(d["decided_at"]))
        if r:
            r["confirmed" if d["outcome"] == "CONFIRMED" else "dismissed"] += 1
            r["days"].append((d["decided_at"] - d["created_at"]).total_seconds() / 86400)
    for rep in reports:
        r = rows.get(bucket(rep["created_at"]))
        if r:
            r["reports"] += 1
    for lk in looks:
        r = rows.get(bucket(lk["as_of"]))
        if r:
            r["looks"] += 1
            r["clear"] += lk["status"] in CLEAR
    series = []
    for p in starts:
        r = rows[p]
        days = r.pop("days")
        r["new_incidents"] = r["satellite"] + r["citizen"]
        r["median_days"] = round(statistics.median(days), 1) if days else None
        r["clear_look_pct"] = round(100 * r["clear"] / r["looks"], 1) if r["looks"] else None
        series.append(r)

    def counts(values, top: int | None = None) -> list[dict]:
        out: dict[str, int] = {}
        for v in values:
            out[v] = out.get(v, 0) + 1
        ranked = sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))
        return [{"name": k, "n": n} for k, n in (ranked[:top] if top else ranked)]

    all_days = [(d["decided_at"] - d["created_at"]).total_seconds() / 86400 for d in decisions]
    total_looks = sum(r["looks"] for r in series)
    places: dict[int, dict] = {}
    for i in incidents:
        p = places.setdefault(i["asset_id"], {"id": i["asset_id"], "name": i["asset_name"], "district": i["district"], "n": 0})
        p["n"] += 1
    areas = [] if access.statewide(user) else routing.areas_of(db, user.id)
    return {
        "granularity": granularity, "from": starts[0].isoformat(), "to": end.isoformat(),
        "filters": {k: v for k, v in (("district", district), ("mandal", mandal), ("village", village), ("land", land)) if v},
        "scope": "Telangana" if not areas else "; ".join(f"{a['mandal']}, {a['district']}" if a.get("mandal") else a["district"] for a in areas),
        "totals": {
            "new_incidents": len(incidents), "satellite": sum(r["satellite"] for r in series), "citizen": sum(r["citizen"] for r in series),
            "confirmed": sum(r["confirmed"] for r in series), "dismissed": sum(r["dismissed"] for r in series),
            "reports": len(reports), "median_days": round(statistics.median(all_days), 1) if all_days else None,
            "clear_look_pct": round(100 * sum(r["clear"] for r in series) / total_looks, 1) if total_looks else None,
            "open_now": sum(1 for i in incidents if i["state"] in ("OPEN", "UNDER_REVIEW", "FIELD_VISIT", "FIELD_REPORTED", "RECOMMENDED")),
        },
        "series": series,
        "by_district": counts(i["district"] for i in incidents),
        "by_change": counts(i["change_type"] for i in incidents),
        "by_state": counts(i["state"] for i in incidents),
        "by_channel": counts(r["channel"] for r in reports),
        "top_locations": sorted(places.values(), key=lambda p: (-p["n"], p["name"]))[:10],
    }
