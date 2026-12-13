"""The verification of each change the weekly screen finds, and its 3D scene (D-092).

The satellite worker tests every change found after the cut-off against the place's whole image record and
independent sources (pipeline `verify.py`) and sends the evidence with the change. Here:

- **The rule:** an incident opens only for a verdict in `verification_raise` (config.yaml): `confirmed`,
  `supported`, and `not_run` (verification could not be made, so an outage never hides a change). A change
  `unconfirmed` or `explained` is withheld: kept, with its evidence, on the place's weekly record and in the
  audit log, and verified again by every later screen.
- **Kept:** append-only in `change_verifications`, the newest of a change in force. A later screen that
  sees the change again on an incident adds its verification to that incident (stage `seen_again`); an
  incident opened before verification existed is verified by the worker (stage `recheck`).
- **What it is not:** physical change only, with the figures behind it. Officials decide what it means.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Alert, Asset, Candidate, ChangeVerification
from app.rules import config as rules
from app.storage import store

VERDICTS = ("confirmed", "supported", "unconfirmed", "explained", "not_run")
LINES = ("break", "water_level", "local", "radar", "water_history", "land_use")
OUTCOMES = ("supports", "against", "cannot_say")
MAX_EVIDENCE_BYTES = 400_000
MAX_SCENE_BYTES = 4_000_000


class VerificationIn(BaseModel):
    """The evidence as the worker sends it. Its figures are kept as sent; the shape is checked."""
    model_config = ConfigDict(extra="allow")
    version: str = Field(min_length=1, max_length=40)
    verdict: str
    reason: str = Field(min_length=1, max_length=60)
    checked_at: dt.date
    lines: dict = {}


def parse(body: dict | None, *, today: dt.date) -> VerificationIn | None:
    """The evidence checked, or None when the screen sent none. Refused (ValueError): an unknown verdict,
    an unknown line or outcome, a date in the future, or more than MAX_EVIDENCE_BYTES."""
    if body is None:
        return None
    if len(json.dumps(body)) > MAX_EVIDENCE_BYTES:
        raise ValueError(f"The verification is larger than {MAX_EVIDENCE_BYTES // 1000} kB")
    v = VerificationIn.model_validate(body)
    if v.verdict not in VERDICTS:
        raise ValueError(f"Unknown verification verdict {v.verdict!r}")
    if v.checked_at > today:
        raise ValueError("A verification cannot be dated in the future")
    for name, line in v.lines.items():
        if name not in LINES or not isinstance(line, dict) or line.get("outcome") not in OUTCOMES:
            raise ValueError(f"Unknown verification line {name!r} or outcome")
    return v


def raises(verdict: str | None) -> bool:
    """Whether a change with this verdict may open an incident (None: an older screen sent no verification)."""
    return verdict is None or verdict in rules.rules().get("verification_raise", list(VERDICTS))


def store_scene(asset: Asset, scene: dict | None) -> str | None:
    """Keep the 3D scene as a file; its key goes on the verification. Refused (ValueError) when it is not
    one, or too large."""
    if not scene:
        return None
    for k in ("window", "pixels", "outlines"):
        if k not in scene:
            raise ValueError(f"The 3D scene has no {k}")
    data = json.dumps(scene, separators=(",", ":")).encode()
    if len(data) > MAX_SCENE_BYTES:
        raise ValueError(f"The 3D scene is larger than {MAX_SCENE_BYTES // 1_000_000} MB")
    digest = hashlib.sha256(data).hexdigest()
    return store.put_object(f"scene3d/{asset.asset_key}/{digest[:16]}.json", data)


def record(db: Session, *, candidate: Candidate, alert: Alert | None, stage: str, v: VerificationIn,
           scene_key: str | None, at: dt.datetime, is_demo: bool = False, seen: Candidate | None = None) -> ChangeVerification:
    """Keep a verification (append-only) and audit it on the incident, or on the place when withheld."""
    row = ChangeVerification(
        candidate_id=candidate.id, alert_id=alert.id if alert else None, stage=stage, verdict=v.verdict, reason=v.reason,
        evidence=v.model_dump(mode="json"), scene3d=scene_key, rule_version=v.version,
        seen_candidate_id=seen.id if seen else None, at=at, is_demo=is_demo,
    )
    db.add(row)
    db.flush()
    details = {"verification_id": row.id, "candidate_id": candidate.id, "stage": stage, "verdict": v.verdict, "reason": v.reason,
               "rule_version": v.version, "lines": {k: l.get("outcome") for k, l in v.lines.items()}}
    if seen is not None:
        details["seen_candidate_id"] = seen.id
    if alert is not None:
        chain.record(db, actor_id=None, action="incident.change_verified", entity="alert", entity_id=alert.id, details=details, at=at)
    else:
        chain.record(db, actor_id=None, action="change.withheld", entity="asset", entity_id=candidate.asset_id,
                     details={**details, "change_type": candidate.change_type, "area_sq_m": float(candidate.area_sq_m)}, at=at)
    return row


def latest(db: Session, candidate_id: int) -> ChangeVerification | None:
    return db.scalar(select(ChangeVerification).where(ChangeVerification.candidate_id == candidate_id)
                     .order_by(ChangeVerification.id.desc()).limit(1))


def for_alert(db: Session, alert: Alert) -> dict | None:
    """The verification in force on an incident, for the desk: the verdict, each line with its figures, and
    whether there is a 3D scene; with how many times it has been verified."""
    rows = db.scalars(select(ChangeVerification).where(ChangeVerification.candidate_id == alert.candidate_id)
                      .order_by(ChangeVerification.id)).all()
    if not rows:
        return None
    row = rows[-1]
    scene = next((r for r in reversed(rows) if r.scene3d), None)
    ev = row.evidence or {}
    return {
        "verdict": row.verdict, "reason": row.reason, "stage": row.stage, "at": row.at.isoformat(), "rule_version": row.rule_version,
        "checked_at": ev.get("checked_at"), "record": ev.get("record"), "dated": ev.get("dated"), "old_cover": ev.get("old_cover"),
        "lines": ev.get("lines") or {}, "error": ev.get("error"),
        "times": len(rows), "history": [{"at": r.at.isoformat(), "verdict": r.verdict, "stage": r.stage} for r in rows[-8:]],
        "has_scene3d": scene is not None,
    }


def scene_bytes(db: Session, alert: Alert) -> bytes:
    row = db.scalar(select(ChangeVerification).where(ChangeVerification.candidate_id == alert.candidate_id,
                                                     ChangeVerification.scene3d.is_not(None))
                    .order_by(ChangeVerification.id.desc()).limit(1))
    if row is None or store.head_object(row.scene3d) is None:
        raise HTTPException(404, "No 3D scene for this incident")
    return store.get_object(row.scene3d)
