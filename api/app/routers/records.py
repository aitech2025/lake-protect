"""Records: permits, authorised works and court cases (section 9.1, 9.5; D-070).

GET  /records/{kind}                    the records in force (?removed=true adds the removed ones)
POST /records/{kind}                    admin: add one record, with its document (PDF, PNG or JPEG)
POST /records/{kind}/import             admin: import many from CSV
POST /records/{kind}/{id}/remove        admin: delete one: it is marked removed, with a reason, and kept
GET  /records/{kind}/{id}/file          the record's document; every download is logged

Every addition, import, removal and download is in the audit log.
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.audit import chain
from app.db import db_guard, get_db
from app.enums import Role
from app.models import User
from app.security import require_roles
from app.services import records as rec_svc
from app.storage import store
from app.workflow import incidents as lifecycle

router = APIRouter(prefix="/records", tags=["records"])
READERS = (Role.admin, Role.senior_official)


def _kind(kind: str) -> str:
    if kind not in rec_svc.KINDS:
        raise HTTPException(404, "Unknown record kind")
    return kind


@router.get("/{kind}")
def list_records(kind: str, removed: bool = False, user: User = Depends(require_roles(*READERS)), db: Session = Depends(get_db)) -> dict:
    items = rec_svc.list_rows(db, _kind(kind), include_removed=removed)
    chain.record(db, actor_id=user.id, action="view.records", entity=kind, details={"count": len(items), "removed": removed})
    db.commit()
    return {"kind": kind, "items": items}


@router.post("/{kind}", status_code=201)
async def add_record(
    kind: str,
    source: str | None = Form(None), ref: str | None = Form(None), permit_kind: str | None = Form(None),
    valid_from: str | None = Form(None), valid_to: str | None = Form(None),
    agency: str | None = Form(None), description: str | None = Form(None), starts_on: str | None = Form(None), ends_on: str | None = Form(None),
    court: str | None = Form(None), case_no: str | None = Form(None), status: str | None = Form(None), next_hearing: str | None = Form(None),
    asset_id: int | None = Form(None), wkt: str | None = Form(None), survey_numbers: str | None = Form(None),
    file: UploadFile | None = File(None),
    user: User = Depends(require_roles(Role.admin)), db: Session = Depends(get_db),
) -> dict:
    _kind(kind)
    values = {"source": source, "ref": ref, "kind": permit_kind, "valid_from": valid_from, "valid_to": valid_to, "agency": agency,
              "description": description, "starts_on": starts_on, "ends_on": ends_on, "court": court, "case_no": case_no,
              "status": status, "next_hearing": next_hearing}
    content = await file.read() if file is not None and file.filename else None
    with db_guard(db):
        try:
            rec = rec_svc.add_one(db, kind, values, user, asset_id=asset_id, wkt_text=wkt,
                                  survey_numbers=(survey_numbers or "").replace(",", ";").split(";"),
                                  content=content, file_name=file.filename if content else None,
                                  content_type=file.content_type if content else None)
        except rec_svc.ImportError_ as exc:  # refused before anything is written
            raise HTTPException(422, str(exc)) from exc
        court_hits = lifecycle.court_hits(db) if kind == "court-cases" else []
        db.commit()
    return {"kind": kind, "id": rec.id, "open_incidents_with_court_matter": court_hits}


@router.post("/{kind}/import", status_code=201)
async def import_records(kind: str, file: UploadFile = File(...), user: User = Depends(require_roles(Role.admin)), db: Session = Depends(get_db)) -> dict:
    _kind(kind)
    content = await file.read()
    with db_guard(db):
        try:
            ids = rec_svc.parse_and_insert(db, kind, content, actor_id=user.id)
        except rec_svc.ImportError_ as exc:
            db.rollback()
            raise HTTPException(422, str(exc)) from exc
        court = lifecycle.court_hits(db) if kind == "court-cases" else []
        chain.record(db, actor_id=user.id, action="records.imported", entity=kind, details={"ids": ids, "file": file.filename, "open_incidents_with_court_matter": court})
        db.commit()
    return {"kind": kind, "imported": len(ids), "ids": ids, "open_incidents_with_court_matter": court}


class RemoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/{kind}/{record_id}/remove")
def remove_record(kind: str, record_id: int, body: RemoveIn, user: User = Depends(require_roles(Role.admin)), db: Session = Depends(get_db)) -> dict:
    _kind(kind)
    with db_guard(db):
        try:
            rec = rec_svc.remove(db, kind, record_id, user, body.reason)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except rec_svc.ImportError_ as exc:  # refused before anything is written
            raise HTTPException(422, str(exc)) from exc
        db.commit()
    return {"kind": kind, "id": rec.id, "removed_at": rec.removed_at.isoformat(), "removed_reason": rec.removed_reason}


@router.get("/{kind}/{record_id}/file")
def record_file(kind: str, record_id: int, user: User = Depends(require_roles(*READERS)), db: Session = Depends(get_db)) -> Response:
    rec = db.get(rec_svc.MODEL[_kind(kind)], record_id)
    if rec is None or not rec.file_key or store.head_object(rec.file_key) is None:
        raise HTTPException(404, "No document is held for this record")
    data = store.get_object(rec.file_key)
    chain.record(db, actor_id=user.id, action="export.record_document", entity=kind, entity_id=rec.id, details={"sha256": rec.sha256})
    db.commit()
    name = rec.file_name or f"{kind}-{rec.id}"
    return Response(data, media_type=rec.content_type or "application/octet-stream",
                    headers={"Content-Disposition": f'inline; filename="{name}"', "X-SHA256": rec.sha256 or ""})
