"""Analysis and reports (D-075): GET /analytics, and the report as PDF or CSV. Exports are audited."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.audit import chain
from app.bulletin import analytics_report
from app.clock import utcnow
from app.db import get_db
from app.enums import Role
from app.models import User
from app.security import require_roles
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])
READERS = (Role.admin, Role.senior_official, Role.district_officer)


def _data(db: Session, user: User, granularity: str, start: dt.date | None, end: dt.date | None, district, mandal, village, land) -> dict:
    end = end or utcnow().date()
    start = start or (end - dt.timedelta(weeks=12) if granularity == "week" else end.replace(day=1) - dt.timedelta(days=150))
    try:
        return analytics.compute(db, user, granularity=granularity, start=start, end=end, district=district, mandal=mandal,
                                 village=village, land=land)
    except analytics.AnalyticsError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("")
def get_analytics(granularity: Literal["week", "month"] = "week", start: dt.date | None = None, end: dt.date | None = None,
                  district: str | None = None, mandal: str | None = None, village: str | None = None,
                  land: Literal["lakes", "lands"] | None = None,
                  user: User = Depends(require_roles(*READERS)), db: Session = Depends(get_db)) -> dict:
    out = _data(db, user, granularity, start, end, district, mandal, village, land)
    chain.record(db, actor_id=user.id, action="view.analytics", entity="analytics",
                 details={"granularity": granularity, "from": out["from"], "to": out["to"], **out["filters"]})
    db.commit()
    return out


@router.get("/report.{fmt}")
def get_report(fmt: Literal["pdf", "csv"], granularity: Literal["week", "month"] = "week", start: dt.date | None = None,
               end: dt.date | None = None, district: str | None = None, mandal: str | None = None, village: str | None = None,
               land: Literal["lakes", "lands"] | None = None,
               user: User = Depends(require_roles(*READERS)), db: Session = Depends(get_db)) -> Response:
    out = _data(db, user, granularity, start, end, district, mandal, village, land)
    now = utcnow()
    name = f"geoguard-report-{out['from']}-to-{out['to']}-{granularity}"
    if fmt == "pdf":
        body, media = analytics_report.render_pdf(out, made=now), "application/pdf"
    else:
        body, media = analytics_report.render_csv(out), "text/csv; charset=utf-8"
    chain.record(db, actor_id=user.id, action="export.analytics", entity="analytics",
                 details={"format": fmt, "granularity": granularity, "from": out["from"], "to": out["to"], "scope": out["scope"], **out["filters"]})
    db.commit()
    disposition = "inline" if fmt == "pdf" else "attachment"
    return Response(body, media_type=media, headers={"Content-Disposition": f'{disposition}; filename="{name}.{fmt}"'})
