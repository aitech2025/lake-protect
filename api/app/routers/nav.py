"""The numbers beside the navigation (D-077).

- inbox: notifications waiting for my acknowledgement (as the inbox's "Waiting" tab);
- incidents: the open incidents I may see (undecided, or confirmed and still being acted on);
- reports: the citizen reports not yet closed that I may see (none for a field officer, who has no
  citizen reports page).

Each is counted with the same access rule as its page (D-067), WhatsApp tests included as the pages
list them. The desk asks every minute, so a count is not written to the audit log.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import access
from app.db import get_db
from app.enums import Role
from app.models import User
from app.notify import service as notify
from app.security import current_user
from app.workflow import incidents as lifecycle

router = APIRouter(prefix="/nav", tags=["navigation"])

# The people with a citizen reports page.
REPORT_READERS = (Role.admin.value, Role.senior_official.value, Role.district_officer.value)


@router.get("/counts")
def counts(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    incidents = db.scalar(text(
        "SELECT count(*) FROM alerts al JOIN candidates c ON c.id = al.candidate_id JOIN assets a ON a.id = c.asset_id "
        f"WHERE al.state::text = ANY(:states) AND {access.alert_sql(user, 'al', 'a')}"), {"states": sorted(lifecycle.OPEN_STATES)})
    reports = None
    if user.role in REPORT_READERS:
        reports = db.scalar(text(
            f"SELECT count(*) FROM citizen_reports cr WHERE cr.status <> 'CLOSED' AND {access.report_sql(user, 'cr')}"))
    return {"inbox": notify.unacknowledged_count(db, user), "incidents": int(incidents or 0),
            "reports": int(reports or 0) if reports is not None else None}
