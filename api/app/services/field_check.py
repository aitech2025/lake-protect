"""The check of a field report against its incident (DECISIONS.md D-087).

Made as soon as the assigned field officer submits a report: where the visit was against the incident's
outline, whether the photos belong to the visit (their own time and position, read before they are
removed, and whether the same file is already held elsewhere), when the visit was against the
assignment, how much the officer wrote, and whether the report sits with what the satellite saw (the
weekly screen, the citizen report's satellite check, and any image series' temporal analysis).

Each check is kept, with its factors, what needs a look, its inputs and the rule version, and audited. It
is for the district officer, the senior official and the admin: the field officer does not see it, and
no citizen page, message or endpoint carries it. Only figures derived from a photo's metadata (hours and
metres) are kept; never the metadata itself.
"""
from __future__ import annotations

import datetime as dt
import io

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Alert, AssetInspection, Candidate, FieldReport, FieldReportAssessment, ImageSeries, IncidentAssignment, SatelliteReview
from app.rules import field_check as rules

# A photo whose metadata gives a time but no zone was taken on a phone set to local time (Telangana).
LOCAL = dt.timezone(dt.timedelta(hours=5, minutes=30))
SERIES_MIN_LOOKS = 3  # an image series' analysis "saw no change" only over at least this many clear looks


def photo_facts(raw: bytes) -> dict:
    """The time and position a photo's own metadata (EXIF) gives, if any. Read before the photo is cleaned;
    only what the check derives from them is kept."""
    from PIL import Image

    try:
        exif = Image.open(io.BytesIO(raw)).getexif()
    except Exception:  # noqa: BLE001 - an unreadable photo is refused later, when it is cleaned
        return {}
    if not exif:
        return {}
    out: dict = {}
    sub = exif.get_ifd(0x8769)  # the Exif sub-directory
    stamp = sub.get(36867) or exif.get(306)  # DateTimeOriginal, else DateTime
    if stamp:
        try:
            taken = dt.datetime.strptime(str(stamp).strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S")
            zone = str(sub.get(36881) or "").strip("\x00 ")  # OffsetTimeOriginal, such as +05:30
            if len(zone) == 6 and zone[0] in "+-":
                sign = 1 if zone[0] == "+" else -1
                tz = dt.timezone(sign * dt.timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6])))
            else:
                tz = LOCAL
            out["taken_at"] = taken.replace(tzinfo=tz)
        except (ValueError, TypeError):
            pass
    gps = exif.get_ifd(0x8825)  # GPSInfo
    try:
        lat, lon = _degrees(gps.get(2), gps.get(1)), _degrees(gps.get(4), gps.get(3))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0):
            out["lat"], out["lon"] = lat, lon
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return out


def _degrees(dms, ref) -> float | None:
    if not dms or len(dms) != 3:
        return None
    d, m, s = (float(x) for x in dms)
    value = d + m / 60 + s / 3600
    return -value if str(ref or "").strip("\x00 ").upper() in ("S", "W") else value


def _distance_m(db: Session, candidate_id: int, lon: float, lat: float) -> float:
    """Metres from a point to the incident's outline; 0 inside it."""
    return float(db.scalar(text(
        "SELECT ST_Distance(c.geom::geography, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) FROM candidates c WHERE c.id = :c"),
        {"c": candidate_id, "lon": lon, "lat": lat}))


def _satellite(db: Session, alert: Alert, cand: Candidate) -> tuple[str, bool, str | None]:
    """What the satellite saw at the place: "change", "no_change" or "unknown"; whether a change held on radar
    or later weekly screens; and which source said so."""
    if alert.origin != "citizen":
        seen_again = db.scalar(select(func.count()).select_from(text("audit_log")).where(
            text("entity = 'alert' AND entity_id = :i AND action = 'recheck.persisting'")).params(i=str(alert.id))) or 0
        return "change", cand.sensor_basis == "optical_and_radar" or seen_again > 0, "weekly_screen"
    review = db.scalar(select(SatelliteReview).where(SatelliteReview.alert_id == alert.id, SatelliteReview.kind == "automatic"))
    if review is not None and review.status == "done" and review.result == "change_found":
        return "change", False, "satellite_review"
    series = series_evidence(db, alert.id)
    if series == "changed":
        return "change", False, "image_series"
    if review is not None and review.status == "done" and review.result == "no_change":
        return "no_change", False, "satellite_review"
    if series == "unchanged":
        return "no_change", False, "image_series"
    return "unknown", False, None


def series_evidence(db: Session, alert_id: int) -> str | None:
    """The newest image series' temporal analysis (D-087): "changed" when the land cover inside the outline
    changed and held, "unchanged" when it held over enough clear looks, None when there is no answer."""
    for s in db.scalars(select(ImageSeries).where(ImageSeries.alert_id == alert_id).order_by(ImageSeries.id.desc())):
        summary = (s.analysis or {}).get("summary") or {}
        if summary.get("change") and (summary["change"].get("looks_since") or 0) >= 2:
            return "changed"
        if not summary.get("change") and (summary.get("looks") or 0) >= SERIES_MIN_LOOKS:
            return "unchanged"
    return None


def _reused(db: Session, visit: AssetInspection) -> int:
    """How many of the visit's photos are the same file as one already held on another visit or a citizen's report."""
    hashes = list(visit.photo_sha256 or [])
    if not hashes:
        return 0
    held = set(db.scalars(text(
        "SELECT DISTINCT h FROM asset_inspections ai, unnest(ai.photo_sha256) h WHERE ai.id <> :v AND h = ANY(:hs) "
        "UNION SELECT DISTINCT p->>'sha256' FROM citizen_reports cr, jsonb_array_elements(cr.photos) p WHERE p->>'sha256' = ANY(:hs)"),
        {"v": visit.id, "hs": hashes}).all())
    return sum(1 for h in hashes if h in held)


def inputs(db: Session, report: FieldReport, facts: list[dict] | None = None) -> dict:
    """What the check is made from, from the report's own records and its photos' metadata (`facts`, read
    at submission). Kept with the check, so it can be explained and made again."""
    alert = db.get(Alert, report.alert_id)
    cand = db.get(Candidate, alert.candidate_id)
    visit = db.get(AssetInspection, report.inspection_id)
    assignment = db.get(IncidentAssignment, report.assignment_id)
    gps = visit.lat is not None and visit.lon is not None
    hours, dists = [], []
    for f in facts or []:
        if f.get("taken_at"):
            hours.append(round(abs((f["taken_at"] - visit.observed_at).total_seconds()) / 3600, 1))
        if f.get("lat") is not None:
            dists.append(round(_distance_m(db, cand.id, f["lon"], f["lat"])))
    grace = dt.timedelta(minutes=rules.rules(db)["timing"]["assignment_grace_minutes"])
    earlier = db.scalars(select(FieldReport.outcome).where(FieldReport.alert_id == alert.id, FieldReport.id < report.id)).all()
    satellite, strong, basis = _satellite(db, alert, cand)
    return {
        "outcome": report.outcome,
        "gps": gps,
        "distance_m": round(_distance_m(db, cand.id, visit.lon, visit.lat), 1) if gps else None,
        "gps_accuracy_m": float(visit.gps_accuracy_m) if visit.gps_accuracy_m is not None else None,
        "photos": len(visit.photo_paths or []),
        "photo_hours": hours,
        "photo_distances_m": dists,
        "photos_reused": _reused(db, visit),
        "visit_before_assignment": bool(assignment and visit.observed_at < assignment.at - grace),
        "report_delay_days": round(max(0.0, (report.submitted_at - visit.observed_at).total_seconds() / 86400), 1),
        "findings_words": len((report.findings or "").split()),
        "satellite": satellite,
        "satellite_strong": strong,
        "satellite_basis": basis,
        "earlier_differs": any(o != report.outcome for o in earlier if o != "cannot_access" and report.outcome != "cannot_access"),
    }


def assess(db: Session, report: FieldReport, at: dt.datetime, *, facts: list[dict] | None = None, stage: str = "submitted") -> FieldReportAssessment:
    """Check a field report now and keep the check.

    Checked again (D-091), the photos' times and positions are no longer at hand: they are read once, at
    submission, and never kept. The hours and metres derived from them then come from the earlier check."""
    data = inputs(db, report, facts)
    if facts is None:
        prior = db.scalars(select(FieldReportAssessment).where(FieldReportAssessment.field_report_id == report.id)
                           .order_by(FieldReportAssessment.id.desc()).limit(1)).first()
        if prior is not None:
            data["photo_hours"] = list((prior.inputs or {}).get("photo_hours") or [])
            data["photo_distances_m"] = list((prior.inputs or {}).get("photo_distances_m") or [])
    out = rules.score(**data, cfg=rules.rules(db))
    row = FieldReportAssessment(field_report_id=report.id, alert_id=report.alert_id, at=at, stage=stage, score=out["score"], band=out["band"],
                                factors=out["factors"], attention=out["attention"], inputs=data, rule_version=out["rule_version"],
                                is_demo=report.is_demo)
    db.add(row)
    db.flush()
    chain.record(db, actor_id=None, action="incident.field_report_checked", entity="alert", entity_id=report.alert_id, at=at,
                 details={"field_report_id": report.id, "check_id": row.id, "score": out["score"], "band": out["band"],
                          "attention": [a["key"] for a in out["attention"]], "rule_version": out["rule_version"]})
    return row


def as_dict(r: FieldReportAssessment) -> dict:
    return {"id": r.id, "at": r.at.isoformat(), "stage": r.stage, "score": float(r.score), "band": r.band,
            "factors": r.factors or [], "attention": r.attention or [], "rule_version": r.rule_version}


def for_reports(db: Session, report_ids: list[int]) -> dict[int, dict]:
    """The latest check of each report."""
    out: dict[int, dict] = {}
    for r in db.scalars(select(FieldReportAssessment).where(FieldReportAssessment.field_report_id.in_(report_ids or [0]))
                        .order_by(FieldReportAssessment.id)):
        out[r.field_report_id] = as_dict(r)
    return out
