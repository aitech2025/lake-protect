"""The role accounts (DECISIONS.md D-065, D-072): one sign-in account for each persona.

`data/accounts.yml` is the whole list. Loading makes the database match it:

- a listed account that is missing is created, with the areas the file gives;
- a listed account that exists keeps its contact details and areas (the admin may have changed them
  on the Officials page), but takes the file's role and is switched back on if it was off;
- every other role account (`is_demo`) is switched off: it can no longer sign in or be notified, and
  it stays in the database with its history, because the audit log and the incidents refer to it.
  An account with an open field visit is left on until the visit is reassigned.

Each change is in the audit log. Run on its own with `python -m app.seed.accounts`; the demo reset
(app.seed.reset) runs it too.
"""
from __future__ import annotations

import datetime as dt

import yaml
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.config import settings
from app.models import OfficialArea, User

SOURCE = "data/accounts.yml (D-072)"


def _open_visits(db: Session, user_id: int) -> int:
    return db.scalar(text(
        "SELECT count(*) FROM alerts al WHERE al.state IN ('FIELD_VISIT') AND (SELECT ia.field_officer_id FROM incident_assignments ia "
        "WHERE ia.alert_id = al.id ORDER BY ia.id DESC LIMIT 1) = :u"), {"u": user_id}) or 0


def load(db: Session, at: dt.datetime | None = None) -> dict:
    spec = yaml.safe_load((settings.data_dir / "accounts.yml").read_text(encoding="utf-8"))
    at = at or dt.datetime.now(dt.timezone.utc)
    listed = {s["username"] for s in spec["users"]}
    users: dict[str, User] = {}
    made, changed, retired, kept_on = [], [], [], []
    for s in spec["users"]:
        user = db.scalar(select(User).where(User.username == s["username"]))
        if user is None:
            user = User(username=s["username"], name=s["name"], role=s["role"], language=s.get("language", "en"), is_demo=True,
                        email=s.get("email"), phone=s.get("phone"), channels=s.get("channels", ["in_app", "email"]))
            db.add(user)
            db.flush()
            made.append(user.username)
            admin_id = next((u.id for u in users.values() if u.role == "admin"), None)
            for area in s.get("areas", []):
                db.add(OfficialArea(user_id=user.id, district=area["district"], mandal=area.get("mandal"), added_by=admin_id, added_at=at))
            chain.record(db, actor_id=None, action="user.created", entity="user", entity_id=user.id, at=at,
                         details={"username": user.username, "role": user.role, "areas": s.get("areas", []), "source": SOURCE})
        elif user.role != s["role"] or not user.is_active:
            before = {"role": user.role, "is_active": user.is_active}
            user.role, user.is_active = s["role"], True
            if s["role"] not in ("district_officer", "field_officer"):
                db.query(OfficialArea).filter(OfficialArea.user_id == user.id).delete()
            changed.append(user.username)
            chain.record(db, actor_id=None, action="user.role_changed", entity="user", entity_id=user.id, at=at,
                         details={"from": before, "to": {"role": user.role, "is_active": True}, "source": SOURCE})
        users[s["username"]] = user
    for user in db.scalars(select(User).where(User.is_demo.is_(True), User.is_active.is_(True)).order_by(User.id)):
        if user.username in listed:
            continue
        if _open_visits(db, user.id):
            kept_on.append(user.username)  # reassign the visit first, then load again
            continue
        user.is_active = False
        retired.append(user.username)
        chain.record(db, actor_id=None, action="user.retired", entity="user", entity_id=user.id, at=at,
                     details={"username": user.username, "role": user.role, "reason": "not in the list of role accounts", "source": SOURCE})
    db.commit()
    return {"accounts": len(users), "created": made, "changed": changed, "switched_off": retired, "left_on_with_open_visits": kept_on}


if __name__ == "__main__":
    from app.db import SessionLocal

    with SessionLocal() as session:
        print(load(session))
