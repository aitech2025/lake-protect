"""Incident list rows and the incident detail payload.

Who sees which incidents is decided in app.access (DECISIONS.md D-067). Owner names never appear here: the
change is described by what the satellite saw, where it is and what the records say about the
land. Each incident says plainly what changed: construction, land fill, levelling or clearing.
"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import (
    Alert,
    Asset,
    AssetDocument,
    Candidate,
    EvidencePack,
    ImageryRequest,
    IncidentReview,
    LegalCheck,
    Notification,
    Observation,
    User,
)
from app.rules import config as rules
from app.rules import legal_check
from app.services import boundaries as bsvc
from app.workflow import incidents as lifecycle

STATEMENT_EN = "Imagery shows physical change. It does not establish title or legality."
# Who sees the check of a field report (D-087): the officials who act on it, and the admin.
FIELD_CHECK_ROLES = frozenset({"district_officer", "senior_official", "admin"})
# Timeline events a field officer does not see: the check of their own report.
HIDDEN_FROM_FIELD = frozenset({"incident.field_report_checked"})

# What changed, in the words the officials use.
CHANGE_LABEL = {
    "building": "Construction",
    "small_structure": "Construction (small structure)",
    "soil_fill": "Land fill",
    "levelling": "Levelling",
    "clearing": "Clearing",
    "water_loss": "Water loss",
    "other": "Other change",
}
# What the ground was and became, from the screen's own transition rules (pipeline detect_rules.yaml,
# "transitions"): each change type is one or two land-cover changes (D-084).
COVER_CHANGE = {
    "soil_fill": ("water", "bare"),
    "clearing": ("vegetation", "bare"),
    "levelling": ("scrub", "bare"),
    "building": ("vegetation_or_bare", "built"),
    "small_structure": (None, "built"),
    "water_loss": ("water", "land"),
}


def cover_change(change_type: str | None, flags: list[str] | None) -> tuple[str | None, str | None]:
    """The land cover before and after a change the screen found."""
    if change_type == "soil_fill" and "water_to_built" in (flags or []):
        return "water", "built"
    return COVER_CHANGE.get(change_type or "", (None, None))


ZONE_LABEL = {
    "inside_ftl": "inside the boundary",
    "buffer": "in the buffer zone",
    "watch_ring": "in the 100 m watch ring",
    "outside": "outside the watched zones",
}

_LIST_SQL = """
SELECT al.id, al.code, al.state::text AS state, al.resolution, al.closed_at, al.related_alert_id,
       al.priority_score, al.is_demo, al.created_at, al.updated_at,
       a.id AS asset_id, a.name AS asset_name, a.name_te AS asset_name_te, a.cohort::text AS cohort,
       a.type::text AS asset_type, a.district, a.mandal, a.village, c.id AS candidate_id, c.change_type::text AS change_type,
       c.stage_estimate::text AS stage_estimate, c.area_sq_m, c.first_changed_at, c.last_clear_at,
       c.sensor_basis::text AS sensor_basis, c.confidence, c.flags,
       lc.zone::text AS zone, lc.alert_class::text AS alert_class, lc.boundary_status::text AS checked_boundary_status,
       lc.result::text AS legal_verdict,
       (SELECT count(*) FROM incident_reviews r WHERE r.alert_id = al.id) AS review_count,
       (SELECT r.outcome FROM incident_reviews r WHERE r.alert_id = al.id ORDER BY r.id DESC LIMIT 1) AS last_review_outcome,
       ST_X(ST_PointOnSurface(c.geom)) AS lon, ST_Y(ST_PointOnSurface(c.geom)) AS lat,
       ST_AsGeoJSON(c.geom)::json AS geometry,
       al.origin, al.report_id, cr.ref AS report_ref, cr.channel AS report_channel, cr.what AS report_what,
       cr.created_at AS report_at, cr.placed_by AS report_placed_by,
       sr.status AS review_status, sr.result AS review_result, sr.after_date AS review_after_date,
       sr.first_changed_at AS review_first_changed, sr.change_area_sq_m AS review_change_area, sr.source AS review_source,
       (SELECT count(*) FROM citizen_reports r2 WHERE r2.alert_id = al.id) AS citizen_reports,
       fo.field_officer_id, fo.field_officer,
       rk.score AS risk_score, rk.band AS risk_band, rk.confidence AS risk_confidence,
       vf.verdict AS verification_verdict
FROM alerts al
JOIN candidates c ON c.id = al.candidate_id
JOIN assets a ON a.id = c.asset_id
LEFT JOIN citizen_reports cr ON cr.id = al.report_id
LEFT JOIN satellite_reviews sr ON sr.alert_id = al.id AND sr.kind = 'automatic'
LEFT JOIN LATERAL (SELECT * FROM legal_checks l WHERE l.candidate_id = c.id ORDER BY l.id DESC LIMIT 1) lc ON true
LEFT JOIN LATERAL (SELECT ia.field_officer_id, u.name AS field_officer FROM incident_assignments ia JOIN users u ON u.id = ia.field_officer_id
                   WHERE ia.alert_id = al.id ORDER BY ia.id DESC LIMIT 1) fo ON true
LEFT JOIN LATERAL (SELECT r.score, r.band, r.confidence FROM risk_assessments r WHERE r.alert_id = al.id ORDER BY r.id DESC LIMIT 1) rk ON true
LEFT JOIN LATERAL (SELECT v.verdict FROM change_verifications v WHERE v.candidate_id = c.id ORDER BY v.id DESC LIMIT 1) vf ON true
WHERE (CAST(:alert_id AS bigint) IS NULL OR al.id = CAST(:alert_id AS bigint))
  AND {scope}
  AND (CAST(:asset_id AS bigint) IS NULL OR a.id = CAST(:asset_id AS bigint))
  AND (CAST(:include_demo AS boolean) OR NOT al.is_demo)
ORDER BY CASE al.state WHEN 'OPEN' THEN 0 WHEN 'FIELD_REPORTED' THEN 1 WHEN 'RECOMMENDED' THEN 2 WHEN 'UNDER_REVIEW' THEN 3
                       WHEN 'FIELD_VISIT' THEN 4 WHEN 'CONFIRMED' THEN 5 WHEN 'DISMISSED' THEN 6 ELSE 7 END,
         rk.score DESC NULLS LAST, al.priority_score DESC NULLS LAST, al.id DESC
"""


def describe(change_type: str, area_sq_m: float | None, zone: str | None, first_changed_at) -> str:
    """One plain sentence: what changed, how big, where, and when it was first seen."""
    what = CHANGE_LABEL.get(change_type, "Change")
    size = f" of about {area_sq_m:,.0f} sq m" if area_sq_m else ""
    where = f" {ZONE_LABEL[zone]}" if zone in ZONE_LABEL else ""
    when = f", first seen {first_changed_at:%d %b %Y}" if isinstance(first_changed_at, (dt.date, dt.datetime)) else ""
    return f"{what}{size}{where}{when}"


def citizen_summary(row: dict) -> tuple[str, str]:
    """A citizen incident in one sentence, English and Telugu: what was reported, when, and what the
    satellite review shows (D-063)."""
    from app.citizen import texts

    what = texts.REPORTED.get(row["report_what"], texts.REPORTED["other"])
    day = row["report_at"]
    en, te = f"{what['en']} reported by a citizen on {day:%d %b %Y}", f"{day:%d %b %Y}న ఒక పౌరుడు తెలిపారు: {what['te']}"
    result, status = row.get("review_result"), row.get("review_status")
    if result == "change_found":
        area = f" of about {float(row['review_change_area']):,.0f} sq m" if row.get("review_change_area") else ""
        area_te = f"సుమారు {float(row['review_change_area']):,.0f} చ.మీ. " if row.get("review_change_area") else ""
        first = row.get("review_first_changed")
        en += f"; the satellite shows a change{area}" + (f", first seen {first:%d %b %Y}" if first else "")
        te += f"; ఉపగ్రహ చిత్రంలో {area_te}మార్పు కనిపిస్తోంది" + (f", మొదట {first:%d %b %Y}న" if first else "")
    elif result == "no_change":
        after = row.get("review_after_date")
        en += "; no change visible on satellite images" + (f" up to {after:%d %b %Y}" if after else "")
        te += "; ఉపగ్రహ చిత్రాల్లో మార్పు కనిపించలేదు" + (f" ({after:%d %b %Y} వరకు)" if after else "")
    elif result == "no_clear_look":
        en += "; no clear satellite image yet"
        te += "; ఇంకా స్పష్టమైన ఉపగ్రహ చిత్రం లేదు"
    elif status == "pending":
        en += "; satellite review pending"
        te += "; ఉపగ్రహ పరిశీలన జరుగుతోంది"
    elif status == "failed":
        en += "; the satellite review could not be done"
        te += "; ఉపగ్రహ పరిశీలన జరగలేదు"
    return en, te


def _row_out(row: dict) -> dict:
    out = dict(row)
    for k in ("priority_score", "area_sq_m", "confidence", "review_change_area", "risk_score"):
        out[k] = float(out[k]) if out.get(k) is not None else None
    out["mode"] = rules.mode_for_cohort(row["cohort"]).value
    out["area_acres"] = round(out["area_sq_m"] / 4046.86, 2) if out["area_sq_m"] else None
    out["change_label"] = CHANGE_LABEL.get(row["change_type"], row["change_type"])
    out["summary"] = describe(row["change_type"], out["area_sq_m"], row["zone"], row["first_changed_at"])
    out["summary_te"] = None
    if row.get("origin") == "citizen":
        out["summary"], out["summary_te"] = citizen_summary(row)
    out["court_matter"] = row["legal_verdict"] == "HOLD_LEGAL"
    out["boundary_confirmed"] = bool(row["checked_boundary_status"]) and rules.is_confirmed_status(row["checked_boundary_status"])
    out["permit_conflict"] = "permit_conflict" in (row["flags"] or [])
    out["cover_before"], out["cover_after"] = (None, None) if row.get("origin") == "citizen" else cover_change(row["change_type"], row["flags"])
    return out


# Open and not yet decided for longer than this: "waiting" on the monthly page and the dashboard.
WAITING_DAYS = 14
# In an area filter, "-" means "not recorded": an asset with no district, mandal or village.
NOT_RECORDED = "-"


def _same(have: str | None, want: str) -> bool:
    want = "" if want == NOT_RECORDED else want
    return (have or "").strip().lower() == want.strip().lower()


def in_area(row: dict, district: str | None = None, mandal: str | None = None, village: str | None = None) -> bool:
    """Does an incident or asset row fall in an area? Names match without regard to case."""
    return all(want is None or _same(row.get(k), want) for k, want in (("district", district), ("mandal", mandal), ("village", village)))


def is_waiting(row: dict, now: dt.datetime) -> bool:
    """Not decided after more than 14 whole days: the monthly page's rule."""
    return row["state"] in lifecycle.UNDECIDED and (now - row["created_at"]).days > WAITING_DAYS


def _sql(user: User | None) -> str:
    from app import access

    return _LIST_SQL.replace("{scope}", access.alert_sql(user, "al", "a") if user is not None else "TRUE")


def list_alerts(db: Session, *, state=None, change_type=None, cohort=None, asset_id=None, district=None, mandal=None,
                village=None, origin: str | None = None, waiting: bool = False, new_in_week: str | None = None, now: dt.datetime | None = None,
                user: User | None = None, include_tests: bool = False) -> list[dict]:
    """The incidents, filtered to what `user` may see (all of them when no user is given, for internal use)."""
    # WhatsApp simulator incidents (is_demo) are listed only when asked: the desk shows them to everyone whose
    # area holds them, marked as tests (D-077); Ask GeoGuard and the published figures leave them out.
    rows = db.execute(text(_sql(user)), {"alert_id": None, "asset_id": asset_id, "include_demo": include_tests}).mappings().all()
    out = [_row_out(dict(r)) for r in rows]
    if state:
        out = [r for r in out if r["state"] in set(state.split(","))]
    if change_type:
        out = [r for r in out if r["change_type"] in set(change_type.split(","))]
    if cohort:
        out = [r for r in out if r["cohort"] in set(cohort.split(","))]
    if origin:
        out = [r for r in out if r["origin"] in set(origin.split(","))]
    if any(v is not None for v in (district, mandal, village)):
        out = [r for r in out if in_area(r, district, mandal, village)]
    if waiting:
        now = now or dt.datetime.now(dt.timezone.utc)
        out = [r for r in out if is_waiting(r, now)]
    if new_in_week:
        out = [r for r in out if r["resolution"] != "auto" and "{}-W{:02d}".format(*r["created_at"].isocalendar()[:2]) == new_in_week]
    return out


def row_for(db: Session, alert_id: int) -> dict:
    """One incident's list row: what changed, where, and its flags (for notifications)."""
    row = db.execute(text(_sql(None)), {"alert_id": alert_id, "asset_id": None, "include_demo": True}).mappings().first()
    if row is None:
        raise HTTPException(404, "Incident not found")
    return _row_out(dict(row))


def get_visible(db: Session, alert_id: int) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Incident not found")
    return alert


def _iso(v):
    return v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v


def _what_changed(db: Session, alert: Alert, cand: Candidate, observations, check) -> dict:
    """What changed at the place, in the officials' terms (D-084): the land cover before and after, how
    much, where, between which looks, and how long it has stayed. Each figure is the screen's own."""
    before, after = cover_change(cand.change_type, cand.flags)
    days = sorted({o.acquired_at.date() for o in observations})
    changed_looks = [d for d in days if d >= cand.first_changed_at]
    rechecks = db.execute(text("SELECT count(*), max(at) FROM audit_log WHERE entity = 'alert' AND entity_id = :i AND action = 'recheck.persisting'"),
                          {"i": str(alert.id)}).one()
    area = float(cand.area_sq_m)
    return {
        "change_type": cand.change_type, "cover_before": before, "cover_after": after,
        "area_sq_m": round(area), "area_acres": round(area / 4046.86, 2),
        "growth_pct": round(100 * float(cand.area_growth)) if cand.area_growth is not None else None,
        "last_clear_at": _iso(cand.last_clear_at), "first_changed_at": _iso(cand.first_changed_at),
        "latest_look_at": _iso(changed_looks[-1]) if changed_looks else None,
        "window_days": (cand.first_changed_at - cand.last_clear_at).days if cand.last_clear_at else None,
        "looks_changed": len(changed_looks),
        "seen_again": int(rechecks[0] or 0), "last_seen_again_at": _iso(rechecks[1]),
        "zone": check.zone if check is not None else None,
        "radar": cand.sensor_basis == "optical_and_radar",
        "built_without_radar": "built_without_radar" in (cand.flags or []),
        "detector_confidence": float(cand.confidence) if cand.confidence is not None else None,
        "has_images": bool(cand.before_chip and cand.after_chip),
        # The images' own dates (D-090). detect-v3 compares with the place's 2015 reference image.
        "before_image_at": _iso(cand.before_chip_at), "after_image_at": _iso(cand.after_chip_at),
        "vs_reference": "vs_reference" in (cand.flags or []),
        "reference_at": _iso(cand.before_chip_at) if "vs_reference" in (cand.flags or []) else None,
        "reference_2016": "reference_2016" in (cand.flags or []),
    }


def _verification(db: Session, alert: Alert) -> dict | None:
    from app.services import verification

    return verification.for_alert(db, alert)


def _risk(db: Session, alert_id: int) -> dict | None:
    from app.services import risk

    return risk.for_alert(db, alert_id)


def _timeline(db: Session, alert: Alert, rows, users: dict) -> list[dict]:
    """The incident's events, oldest first (D-078): its audit trail, and what each citizen report on it
    said and what the citizen was told. A note carries its text; a notification, who was told."""
    from app.models import CitizenReport, CitizenReportEvent, IncidentNote

    def who(uid):
        return (users[uid].name, users[uid].role) if uid in users else ("System", "system")

    notes = {n.id: n.text for n in db.scalars(select(IncidentNote).where(IncidentNote.alert_id == alert.id))}
    out = []
    for t in rows:
        details = dict(t["details"] or {})
        if t["action"] == "incident.note" and details.get("note_id") in notes:
            details["text"] = notes[details["note_id"]]
        if isinstance(details.get("recipients"), list):
            details["recipient_names"] = [users[i].name for i in details["recipients"] if i in users]
        name, role = who(t["actor_id"])
        out.append({"id": t["id"], "action": t["action"], "at": t["at"], "actor": name, "actor_role": role, "details": details})
    for r in db.scalars(select(CitizenReport).where(CitizenReport.alert_id == alert.id).order_by(CitizenReport.id)):
        for ev in db.scalars(select(CitizenReportEvent).where(CitizenReportEvent.report_id == r.id).order_by(CitizenReportEvent.id)):
            name, role = who(ev.actor_id)
            note = ev.public_note or {}
            out.append({"id": f"report-{ev.id}", "action": f"report.{ev.kind}", "at": ev.at, "actor": name, "actor_role": role,
                        "details": {"ref": r.ref, "report_id": r.id, "channel": r.channel, "status": ev.status,
                                    "note": note.get("en"), "note_te": note.get("te"), "internal": ev.internal_note}})
    # At the same moment, the citizen's report comes before the incident it opened.
    out.sort(key=lambda e: (e["at"], e["action"] != "report.received", isinstance(e["id"], str), str(e["id"])))
    return [{**e, "at": _iso(e["at"])} for e in out]


def _citizen_block(db: Session, alert: Alert) -> dict | None:
    """The report that opened a citizen incident (D-063): what the citizen said, never who they are."""
    from app.citizen import locate
    from app.models import CitizenReport

    if alert.report_id is None:
        return None
    r = db.get(CitizenReport, alert.report_id)
    lon, lat = db.execute(text("SELECT ST_X(geom), ST_Y(geom) FROM citizen_reports WHERE id = :i"), {"i": r.id}).one()
    asset = db.get(Asset, db.get(Candidate, alert.candidate_id).asset_id)
    area_source = None
    if asset.type == "reported_place":
        area_source = locate.AREA_SOURCE if asset.district else None
    return {
        "report_id": r.id, "ref": r.ref, "channel": r.channel, "language": r.language, "what": r.what, "description": r.description,
        "location_text": r.location_text, "placed_by": r.placed_by, "photos": len(r.photos or []), "created_at": _iso(r.created_at),
        "lon": lon, "lat": lat, "updates": r.wants_updates, "source_ref": r.source_ref, "reported_place": asset.type == "reported_place",
        "area_source": area_source,
        "survey_numbers": locate.survey_numbers(db, lon, lat) if lon is not None else [],
    }


def _review_block(db: Session, alert: Alert) -> dict | None:
    from app.models import SatelliteReview

    rv = db.scalar(select(SatelliteReview).where(SatelliteReview.alert_id == alert.id, SatelliteReview.kind == "automatic"))
    if rv is None:
        return None
    return {
        "status": rv.status, "result": rv.result, "source": rv.source, "requested_at": _iso(rv.requested_at), "done_at": _iso(rv.done_at),
        "before_date": _iso(rv.before_date), "after_date": _iso(rv.after_date), "scenes": rv.scenes, "change_type": rv.change_type,
        "change_area_sq_m": float(rv.change_area_sq_m) if rv.change_area_sq_m is not None else None,
        "first_changed_at": _iso(rv.first_changed_at), "detail": rv.detail, "attempts": rv.attempts,
        "has_images": bool(rv.after_chip),
    }


def _officer_blocks(db: Session, alert: Alert, asset: Asset, users: dict, user: User) -> dict:
    """Notes, satellite looks, legal records, documents and the weekly watch (D-064)."""
    from app.citizen import actions
    from app.models import IncidentLegalRecord, SatelliteReview

    looks = [
        {"id": r.id, "kind": r.kind, "status": r.status, "result": r.result, "look_date": _iso(r.look_date), "before_date": _iso(r.before_date),
         "after_date": _iso(r.after_date), "has_before": bool(r.before_chip), "has_after": bool(r.after_chip), "source": r.source,
         "requested_by": users[r.requested_by].name if r.requested_by in users else None, "requested_at": _iso(r.requested_at),
         "change_area_sq_m": float(r.change_area_sq_m) if r.change_area_sq_m is not None else None, "detail": r.detail}
        for r in db.scalars(select(SatelliteReview).where(SatelliteReview.alert_id == alert.id).order_by(SatelliteReview.id))
    ]
    legal = db.scalars(select(IncidentLegalRecord).where(IncidentLegalRecord.alert_id == alert.id).order_by(IncidentLegalRecord.id.desc())).all()
    docs = db.scalars(select(AssetDocument).where(AssetDocument.alert_id == alert.id).order_by(AssetDocument.id)).all()
    notes = actions.notes_of(db, alert.id)
    citizen = alert.origin == "citizen"
    return {
        "notes": notes,
        "looks": looks,
        "legal_records": None if not legal else {"id": legal[0].id, "at": _iso(legal[0].at), "by": users[legal[0].attached_by].name,
                                                 "records": legal[0].records, "snapshots": len(legal)},
        "documents_attached": [{"id": d.id, "doc_type": d.doc_type, "title": d.title, "reference": d.reference, "issued_on": _iso(d.issued_on),
                                "has_file": bool(d.file_key), "sha256": d.sha256, "added_by": users[d.added_by].name if d.added_by in users else None}
                               for d in docs],
        "watch": {"asset_id": asset.id, "name": asset.name, "monitored": asset.monitored, "reported_place": asset.type == "reported_place"},
        "officer": None if not citizen else {
            "acknowledged_by_me": any(n["kind"] == "acknowledged" and n["author"] == user.name for n in notes),
            "acknowledged_by": [n["author"] for n in notes if n["kind"] == "acknowledged"],
            "can_decide": alert.state in lifecycle.RECOMMENDABLE,
            "can_close": alert.state in (lifecycle.S.CONFIRMED.value, lifecycle.S.DISMISSED.value),
            "can_approve_imagery": user.role == "senior_official",
            "can_watch": not asset.monitored,
        },
    }


def _casework_block(db: Session, alert: Alert, users: dict, viewer: User | None = None) -> dict:
    """The field visits, field reports and recommendations on an incident (D-067), newest last. Each report
    carries its check (D-087) for the officials who act on it and the admin; never for a field officer."""
    from app.models import AssetInspection, FieldReport, IncidentAssignment, IncidentRecommendation
    from app import access

    name = lambda uid: users[uid].name if uid in users else None  # noqa: E731
    assignments = db.scalars(select(IncidentAssignment).where(IncidentAssignment.alert_id == alert.id).order_by(IncidentAssignment.id)).all()
    reports = db.scalars(select(FieldReport).where(FieldReport.alert_id == alert.id).order_by(FieldReport.id)).all()
    visits = {v.id: v for v in db.scalars(select(AssetInspection).where(AssetInspection.id.in_([r.inspection_id for r in reports] or [0])))}
    recs = db.scalars(select(IncidentRecommendation).where(IncidentRecommendation.alert_id == alert.id).order_by(IncidentRecommendation.id)).all()
    asset = access.asset_of(db, alert)
    cur = assignments[-1] if assignments else None
    checks: dict[int, dict] = {}
    if viewer is not None and viewer.role in FIELD_CHECK_ROLES:
        from app.services import field_check

        checks = field_check.for_reports(db, [r.id for r in reports])
    return {
        "assignment": None if cur is None else {
            "id": cur.id, "field_officer_id": cur.field_officer_id, "field_officer": name(cur.field_officer_id),
            "assigned_by": name(cur.assigned_by), "note": cur.note, "at": _iso(cur.at),
            "open": alert.state == lifecycle.S.FIELD_VISIT.value,
        },
        "assignments": [{"id": a.id, "field_officer": name(a.field_officer_id), "assigned_by": name(a.assigned_by), "note": a.note, "at": _iso(a.at)}
                        for a in assignments],
        "field_reports": [{
            "id": r.id, "field_officer": name(r.field_officer_id), "outcome": r.outcome, "findings": r.findings, "submitted_at": _iso(r.submitted_at),
            "inspection_id": r.inspection_id, "asset_id": asset.id,
            "observed_at": _iso(visits[r.inspection_id].observed_at) if r.inspection_id in visits else None,
            "lat": visits[r.inspection_id].lat if r.inspection_id in visits else None,
            "lon": visits[r.inspection_id].lon if r.inspection_id in visits else None,
            "photos": len(visits[r.inspection_id].photo_paths) if r.inspection_id in visits else 0,
            "gps_accuracy_m": float(visits[r.inspection_id].gps_accuracy_m)
            if r.inspection_id in visits and visits[r.inspection_id].gps_accuracy_m is not None else None,
            "check": checks.get(r.id),
        } for r in reports],
        "recommendation": None if not recs else {
            "id": recs[-1].id, "recommendation": recs[-1].recommendation, "note": recs[-1].note, "by": name(recs[-1].recommended_by),
            "at": _iso(recs[-1].at), "field_report_id": recs[-1].field_report_id, "citizen_department": recs[-1].citizen_department,
            "citizen_false_report": recs[-1].citizen_false_report, "pending": alert.state == lifecycle.S.RECOMMENDED.value,
        },
        "recommendations": len(recs),
        "district_officer_covers": not access.uncovered(db, asset),
    }


def _can(db: Session, alert: Alert, user: User) -> dict:
    """What this person may do around the lifecycle steps (D-067): the screens follow it; the server checks it."""
    who = lifecycle.Actor(db, alert, user)
    open_ = alert.state != lifecycle.S.CLOSED.value
    return {
        "act": who.officer,  # acknowledge, satellite looks, sharper images, legal records, the weekly watch
        "note": open_ and (who.officer or who.assigned),  # notes and documents: the officers and the field officer on the visit
        "approve_imagery": user.role == "senior_official",
        "field_report": who.assigned and alert.state == lifecycle.S.FIELD_VISIT.value,
    }


def detail(db: Session, alert: Alert, user: User) -> dict:
    row = _row_out(dict(db.execute(text(_sql(None)), {"alert_id": alert.id, "asset_id": None, "include_demo": True}).mappings().one()))
    cand = db.get(Candidate, alert.candidate_id)
    asset = db.get(Asset, cand.asset_id)
    bset = bsvc.current_boundary_set(db, asset.id)
    checks = db.scalars(select(LegalCheck).where(LegalCheck.candidate_id == cand.id).order_by(LegalCheck.id)).all()
    latest = checks[-1] if checks else None
    observations = db.scalars(select(Observation).where(Observation.id.in_(cand.observation_ids or [0])).order_by(Observation.acquired_at)).all()
    users = {u.id: u for u in db.scalars(select(User))}
    from app.services.satellites import names_by_key

    source_names = names_by_key(db)
    timeline = db.execute(
        text(
            "SELECT id, actor_id, action, details, at FROM audit_log WHERE entity = 'alert' AND entity_id = :i "
            "AND action NOT LIKE 'view.%' ORDER BY id"
        ),
        {"i": str(alert.id)},
    ).mappings().all()
    primary = bsvc.primary_of(bset)
    court_now = legal_check.live_court_case(db, cand.id)
    related = db.get(Alert, alert.related_alert_id) if alert.related_alert_id else None
    documents = db.scalar(select(func.count()).select_from(AssetDocument).where(AssetDocument.asset_id == asset.id))

    return {
        **row,
        **_casework_block(db, alert, users, user),
        "statement": STATEMENT_EN,
        "statement_key": "statement.imagery",
        "candidate": {
            "id": cand.id,
            "geometry": row["geometry"],
            "change_type": cand.change_type,
            "change_label": CHANGE_LABEL.get(cand.change_type, cand.change_type),
            "stage_estimate": cand.stage_estimate,
            "area_sq_m": float(cand.area_sq_m),
            "last_clear_at": _iso(cand.last_clear_at),
            "first_changed_at": _iso(cand.first_changed_at),
            "sensor_basis": cand.sensor_basis,
            "optical_confirmation_pending": cand.sensor_basis == "radar_only",
            "confidence": float(cand.confidence),
            "rule_version": cand.rule_version,
            "flags": cand.flags,
            "has_image_pair": bool(cand.before_chip and cand.after_chip),
            "observations": [
                {"id": o.id, "sensor": o.sensor, "scene_id": o.scene_id, "acquired_at": _iso(o.acquired_at),
                 "cloud_pct": float(o.cloud_pct) if o.cloud_pct is not None else None, "licence_notice": o.licence_notice, "is_demo": o.is_demo}
                for o in observations
            ],
        },
        "asset": {
            "id": asset.id, "name": asset.name, "name_te": asset.name_te, "type": asset.type, "cohort": asset.cohort,
            "mode": rules.mode_for_cohort(asset.cohort).value, "baseline_date": _iso(asset.baseline_date),
            "survey_numbers": asset.survey_numbers, "is_demo": asset.is_demo,
            "district": asset.district, "mandal": asset.mandal, "village": asset.village,
            "area_acres": float(asset.area_acres) if asset.area_acres is not None else None,
            "documents": int(documents or 0),
        },
        "boundary": {
            "status": primary["status"] if primary else None,
            "version": primary["version"] if primary else None,
            "confirmed": bool(primary) and rules.is_confirmed_status(primary["status"]),
            "source_name": primary["source_name"] if primary else None,
            "source_url": primary["source_url"] if primary else None,
            "notification_ref": primary["notification_ref"] if primary else None,
            "features": [
                {"type": "Feature", "geometry": b["geometry"], "properties": {"kind": k, "status": b["status"], "version": b["version"]}}
                for k, b in bset.items()
            ],
        },
        "legal_check": None if latest is None else {
            "zone": latest.zone, "boundary_status": latest.boundary_status, "boundary_version": latest.boundary_version,
            "mode": latest.mode, "alert_class": latest.alert_class, "verdict": latest.result, "flags": latest.flags,
            "matched_permit_id": latest.matched_permit_id, "matched_work_id": latest.matched_work_id,
            "matched_court_case_id": latest.matched_court_case_id, "rule_version": latest.rule_version,
            "checked_at": _iso(latest.checked_at), "live_court_matter_now": court_now,
            "permit_conflict": "permit_conflict" in (latest.flags or []),
            "auto_close_reason": lifecycle.AUTO_CLOSE.get(latest.result),
        },
        "reviews": [
            {"id": r.id, "reviewer": users[r.reviewer_id].name, "outcome": r.outcome, "note": r.note, "reviewed_at": _iso(r.reviewed_at)}
            for r in db.scalars(select(IncidentReview).where(IncidentReview.alert_id == alert.id).order_by(IncidentReview.id))
        ],
        "related": None if related is None else {"id": related.id, "code": related.code, "state": related.state, "resolution": related.resolution},
        "timeline": _timeline(db, alert, [t for t in timeline if user.role in FIELD_CHECK_ROLES or t["action"] not in HIDDEN_FROM_FIELD], users),
        # The risk score of every incident (D-082, D-083): officials only.
        "risk": _risk(db, alert.id),
        # What the screen saw change, for an incident it found (D-084).
        "what_changed": None if alert.origin == "citizen" else _what_changed(db, alert, cand, observations, latest),
        # The verification of the change the screen found (D-092): the evidence that it is a lasting change of the
        # place, line by line, and whether a 3D scene was made. Physical change only.
        "verification": None if alert.origin == "citizen" else _verification(db, alert),
        "allowed_actions": lifecycle.allowed_actions(db, alert, user),
        "can": _can(db, alert, user),
        # What this person was sent about the incident and has not acknowledged yet, while it is
        # still open or under review (D-059).
        "my_notifications": [] if alert.state not in lifecycle.UNDECIDED else [
            {"id": n.id, "kind": n.kind, "created_at": _iso(n.created_at)}
            for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.alert_id == alert.id,
                                                           Notification.needs_ack.is_(True), Notification.acknowledged_at.is_(None))
                                .order_by(Notification.id))
        ],
        "evidence_packs": [
            {"id": p.id, "version": p.version, "generated_at": _iso(p.generated_at), "manifest_sha256": p.manifest_sha256, "counsel_reviewed": p.counsel_reviewed}
            for p in db.scalars(select(EvidencePack).where(EvidencePack.alert_id == alert.id).order_by(EvidencePack.version))
        ],
        "citizen": _citizen_block(db, alert),
        "satellite_review": _review_block(db, alert),
        "imagery_requests": [
            {"id": r.id, "provider": r.provider, "provider_name": source_names.get(r.provider, r.provider), "area_sq_km": float(r.area_sq_km), "est_cost_usd": float(r.est_cost_usd) if r.est_cost_usd is not None else None,
             "status": r.status, "note": r.note, "requested_by": users[r.requested_by].name if r.requested_by in users else None,
             "created_at": _iso(r.created_at), "decided_by": users[r.decided_by].name if r.decided_by in users else None,
             "decided_at": _iso(r.decided_at), "decision_note": r.decision_note}
            for r in db.scalars(select(ImageryRequest).where(ImageryRequest.alert_id == alert.id).order_by(ImageryRequest.id))
        ],
        **_officer_blocks(db, alert, asset, users, user),
        "policy_cutoff_date": rules.policy_cutoff_date(db).isoformat(),
    }
