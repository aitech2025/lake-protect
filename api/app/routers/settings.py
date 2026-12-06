"""The admin's configuration controls, and the field visit analysis (DECISIONS.md D-091).

Admin only:
- GET/PUT /settings/baseline              the reference image dates and the cut-off
- GET/PUT /settings/rules/{kind}          the risk score (risk) or the field report check (field_check)
- GET/POST /settings/screens              satellite pulls now; POST /settings/screens/{id}/cancel
- POST /field-analysis/run                check field reports again under the rules in force
The district officer (their districts), the senior official and the admin:
- GET /field-analysis                     every field report with its latest check; never the field officer
The satellite worker (pipeline token):
- GET /pipeline/settings                  the reference dates the admin set
- POST /pipeline/screen-requests/next     take the oldest waiting pull
- POST /pipeline/screen-requests/{id}     say how it went
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.audit import chain
from app.clock import utcnow
from app.db import get_db
from app.enums import Role
from app.models import User
from app.routers.candidates import pipeline_token
from app.security import current_user, require_roles
from app.services import settings as svc

router = APIRouter(tags=["settings"])
ADMIN = require_roles(Role.admin)


def _run(db: Session, fn):
    try:
        with db.begin_nested():  # a refusal undoes only this step
            out = fn()
    except svc.Refused as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return out


class Noted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=3, max_length=1000)


class BaselineIn(Noted):
    reference_start: str | None = None
    reference_end: str | None = None
    fallback_start: str | None = None
    fallback_end: str | None = None
    cutoff_date: str | None = None


class RulesIn(Noted):
    yaml: str = Field(min_length=10, max_length=60000)


class ScreenIn(Noted):
    scope: Literal["all", "district", "assets"]
    district: str | None = None
    asset_ids: list[int] = Field(default_factory=list, max_length=200)
    asset_keys: list[str] = Field(default_factory=list, max_length=200)


@router.get("/settings/baseline")
def get_baseline(user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return svc.baseline_view(db)


@router.put("/settings/baseline")
def put_baseline(body: BaselineIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    values = body.model_dump(exclude={"note"})
    return _run(db, lambda: svc.save_baseline(db, values, body.note, user, utcnow()))


@router.get("/settings/rules/{kind}")
def get_rules(kind: Literal["risk", "field_check"], user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return svc.rules_view(db, kind)


@router.put("/settings/rules/{kind}")
def put_rules(kind: Literal["risk", "field_check"], body: RulesIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return _run(db, lambda: svc.save_rules(db, kind, body.yaml, body.note, user, utcnow()))


@router.get("/settings/screens")
def get_screens(user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return svc.screens_view(db)


@router.post("/settings/screens", status_code=201)
def post_screen(body: ScreenIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return _run(db, lambda: svc.request_screen(db, body.scope, body.district, body.asset_ids, body.note, user, utcnow(), body.asset_keys))


@router.post("/settings/screens/{request_id}/cancel")
def cancel_screen(request_id: int, user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return _run(db, lambda: svc.cancel_screen(db, request_id, user, utcnow()))


@router.get("/field-analysis")
def field_analysis(district: str | None = None, band: Literal["high", "medium", "low"] | None = None,
                   outcome: Literal["confirmed", "false_alarm", "cannot_access"] | None = None, attention: bool = False,
                   user: User = Depends(require_roles(Role.admin, Role.senior_official, Role.district_officer)),
                   db: Session = Depends(get_db)) -> dict:
    out = svc.field_analysis(db, user, district, band, outcome, attention)
    chain.record(db, actor_id=user.id, action="view.field_analysis", entity="field_report",
                 details={"count": len(out["items"]), "district": district, "band": band})
    db.commit()
    return out


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_id: int | None = None


@router.post("/field-analysis/run")
def run_field_analysis(body: RunIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)) -> dict:
    return _run(db, lambda: svc.run_field_analysis(db, user, utcnow(), body.report_id))


@router.get("/pipeline/settings", dependencies=[Depends(pipeline_token)])
def pipeline_settings(db: Session = Depends(get_db)) -> dict:
    return svc.pipeline_settings(db)


@router.post("/pipeline/screen-requests/next", dependencies=[Depends(pipeline_token)])
def next_screen(db: Session = Depends(get_db)) -> dict:
    return {"request": _run(db, lambda: svc.claim_screen(db, utcnow()))}


class ScreenDone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    outcome: dict = Field(default_factory=dict)
    error: str | None = Field(default=None, max_length=2000)


@router.post("/pipeline/screen-requests/{request_id}", dependencies=[Depends(pipeline_token)])
def finish_screen(request_id: int, body: ScreenDone, db: Session = Depends(get_db)) -> dict:
    return _run(db, lambda: svc.finish_screen(db, request_id, body.ok, body.outcome, body.error, utcnow()))
