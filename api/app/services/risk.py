"""The risk score of every incident (DECISIONS.md D-082, D-083).

- **A citizen's incident:** scored as soon as it opens, from what is known then (where, what was
  reported, photos, records); again when the automatic satellite check is back (a change within 150 m of
  the pin, or none, or no clear look).
- **An incident the weekly screen found:** scored when it is made, from what the screen saw (the change,
  its size and date, optical or radar, the detector's confidence); again each time a later screen sees
  it still there.
- **Either:** again when a citizen reports the place.

Each score is kept, with its factors and rule version, and audited. It is for officials only: no citizen
page or message carries it.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select, text

from app.audit import chain
from app.models import Alert, Asset, Candidate, CitizenReport, LegalCheck, RiskAssessment, SatelliteReview
from app.rules import config as config_rules
from app.rules import risk as risk_rules


def inputs(db, alert: Alert) -> dict:
    """What the score is made from, read from the incident's own records."""
    cand = db.get(Candidate, alert.candidate_id)
    asset = db.get(Asset, cand.asset_id)
    check = db.scalar(select(LegalCheck).where(LegalCheck.candidate_id == cand.id).order_by(LegalCheck.id.desc()).limit(1))
    reports = list(db.scalars(select(CitizenReport).where(CitizenReport.alert_id == alert.id).order_by(CitizenReport.id)))
    common = {
        "zone": check.zone if check is not None else None,
        "photos": any(r.photos for r in reports),
        "permit_or_work": bool(check is not None and (check.matched_permit_id or check.matched_work_id)),
        "confirmed_boundary": bool(check is not None and config_rules.is_confirmed_status(check.boundary_status)),
        "cutoff": config_rules.policy_cutoff_date(db),
    }
    if alert.origin != "citizen":
        seen_again = db.scalar(select(func.count()).select_from(text("audit_log")).where(
            text("entity = 'alert' AND entity_id = :i AND action = 'recheck.persisting'")).params(i=str(alert.id))) or 0
        return {
            **common, "origin": "satellite", "change_area_sq_m": float(cand.area_sq_m), "first_changed": cand.first_changed_at,
            "change_type": cand.change_type, "sensor_basis": cand.sensor_basis,
            "detector_confidence": float(cand.confidence) if cand.confidence is not None else None,
            "seen_again": int(seen_again), "history_partial": "seasonal_history_partial" in (cand.flags or []),
            "more_reports": len(reports),
        }
    review = db.scalar(select(SatelliteReview).where(SatelliteReview.alert_id == alert.id, SatelliteReview.kind == "automatic"))
    first = db.get(CitizenReport, alert.report_id) if alert.report_id else (reports[0] if reports else None)
    satellite = "pending" if review is None or review.status == "pending" else ("failed" if review.status == "failed" else review.result)
    return {
        **common, "origin": "citizen", "satellite": satellite,
        "change_area_sq_m": float(review.change_area_sq_m) if review is not None and review.change_area_sq_m is not None else None,
        "first_changed": review.first_changed_at if review is not None else None,
        "reported_place": asset.type == "reported_place",
        "what": first.what if first is not None else None,
        "more_reports": max(0, len(reports) - 1),
        "repeat_false_reports": bool(first is not None and "repeat_false_reports" in (first.flags or [])),
    }


def assess(db, alert: Alert, at: dt.datetime, stage: str) -> RiskAssessment:
    """Score an incident now and keep the score."""
    out = risk_rules.score(**inputs(db, alert), cfg=risk_rules.rules(db))
    row = RiskAssessment(alert_id=alert.id, at=at, stage=stage, score=out["score"], band=out["band"], confidence=out["confidence"],
                         factors={"factors": out["factors"], "confidence": out["confidence_factors"]}, rule_version=out["rule_version"],
                         is_demo=alert.is_demo)
    db.add(row)
    db.flush()
    chain.record(db, actor_id=None, action="incident.risk_scored", entity="alert", entity_id=alert.id, at=at,
                 details={"risk_id": row.id, "score": out["score"], "band": out["band"], "confidence": out["confidence"], "stage": stage,
                          "rule_version": out["rule_version"]})
    return row


def rescore_all(db, at: dt.datetime) -> int:
    """Score every incident whose latest score is not under the rules in force (D-083): once, after a
    rule change, or for incidents made before scoring began."""
    version = risk_rules.rules(db)["version"]
    ids = db.scalars(text(
        "SELECT al.id FROM alerts al LEFT JOIN LATERAL (SELECT r.rule_version FROM risk_assessments r WHERE r.alert_id = al.id "
        "ORDER BY r.id DESC LIMIT 1) rk ON true WHERE rk.rule_version IS DISTINCT FROM :v ORDER BY al.id"), {"v": version}).all()
    for i in ids:
        assess(db, db.get(Alert, i), at, "rescored")
    return len(ids)


def as_dict(r: RiskAssessment) -> dict:
    return {"id": r.id, "at": r.at.isoformat(), "stage": r.stage, "score": float(r.score), "band": r.band, "confidence": r.confidence,
            "factors": (r.factors or {}).get("factors", []), "confidence_factors": (r.factors or {}).get("confidence", []),
            "rule_version": r.rule_version}


def for_alert(db, alert_id: int) -> dict | None:
    """The latest score of an incident and the ones before it, newest first (officials only)."""
    rows = list(db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == alert_id).order_by(RiskAssessment.id.desc())))
    if not rows:
        return None
    return {**as_dict(rows[0]), "history": [{k: v for k, v in as_dict(r).items() if k in ("at", "stage", "score", "band", "confidence", "rule_version")}
                                            for r in rows]}
