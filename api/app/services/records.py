"""Records import from CSV (section 9.5 POST /records/{permits|works|court-cases}/import).

Live government integrations are out of scope (section 3), so records arrive as CSV with a WKT
geometry column. A court register import immediately puts matching open alerts on legal hold.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io

from geoalchemy2.elements import WKTElement
from shapely import wkt as shapely_wkt
from shapely.geometry import MultiPolygon
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Asset, AuthorisedWork, CourtCase, Permit, User
from app.services import boundaries as bsvc
from app.services import documents as doc_svc
from app.storage import store

KINDS = {"permits", "works", "court-cases"}
REQUIRED = {
    "permits": ["source", "ref", "kind", "valid_from", "wkt"],
    "works": ["agency", "description", "ref", "starts_on", "wkt"],
    "court-cases": ["court", "case_no", "status"],
}


class ImportError_(ValueError):
    pass


def _date(value: str | None) -> dt.date | None:
    value = (value or "").strip()
    return dt.date.fromisoformat(value) if value else None


def _geom(value: str | None, required: bool) -> WKTElement | None:
    value = (value or "").strip()
    if not value:
        if required:
            raise ImportError_("wkt is required")
        return None
    g = shapely_wkt.loads(value)
    if g.geom_type == "Polygon":
        g = MultiPolygon([g])
    if g.geom_type != "MultiPolygon" or not g.is_valid:
        raise ImportError_(f"wkt must be a valid Polygon or MultiPolygon, got {g.geom_type}")
    return WKTElement(g.wkt, srid=4326)


def _bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


def parse_and_insert(db: Session, kind: str, content: bytes, actor_id: int | None = None) -> list[int]:
    if kind not in KINDS:
        raise ImportError_(f"Unknown record kind {kind}")
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    missing = [c for c in REQUIRED[kind] if c not in (reader.fieldnames or [])]
    if missing:
        raise ImportError_(f"Missing columns: {', '.join(missing)}")
    ids = []
    for n, row in enumerate(reader, start=2):
        try:
            if kind == "permits":
                rec = Permit(source=row["source"], ref=row["ref"], kind=row["kind"], valid_from=_date(row["valid_from"]),
                             valid_to=_date(row.get("valid_to")), geom=_geom(row["wkt"], True), is_demo=_bool(row.get("is_demo")))
            elif kind == "works":
                rec = AuthorisedWork(agency=row["agency"], description=row["description"], ref=row["ref"],
                                     starts_on=_date(row["starts_on"]), ends_on=_date(row.get("ends_on")),
                                     geom=_geom(row["wkt"], True), is_demo=_bool(row.get("is_demo")))
            else:
                asset_id = None
                if (row.get("asset_key") or "").strip():
                    asset_id = db.scalar(select(Asset.id).where(Asset.asset_key == row["asset_key"].strip()))
                    if asset_id is None:
                        raise ImportError_(f"unknown asset_key {row['asset_key']}")
                geom = _geom(row.get("wkt"), False)
                surveys = [s.strip() for s in (row.get("survey_numbers") or "").split(";") if s.strip()]
                if asset_id is None and geom is None and not surveys:
                    raise ImportError_("a court case needs an asset_key, a wkt footprint or survey numbers")
                rec = CourtCase(court=row["court"], case_no=row["case_no"], status=row["status"].strip(), asset_id=asset_id,
                                survey_numbers=surveys, geom=geom, next_hearing=_date(row.get("next_hearing")),
                                last_checked_at=dt.datetime.now(dt.timezone.utc), is_demo=_bool(row.get("is_demo")))
        except (ValueError, KeyError) as exc:
            raise ImportError_(f"Row {n}: {exc}") from exc
        rec.added_by = actor_id
        db.add(rec)
        db.flush()
        ids.append(rec.id)
    return ids


# One record at a time, with its document, and removal (D-070) --------------------------------------
MODEL = {"permits": Permit, "works": AuthorisedWork, "court-cases": CourtCase}
TABLE = {"permits": "permits", "works": "authorised_works", "court-cases": "court_cases"}
# The fields a form gives for each kind; the footprint comes from a location or WKT.
FIELDS = {
    "permits": {"source": True, "ref": True, "kind": True, "valid_from": True, "valid_to": False},
    "works": {"agency": True, "description": True, "ref": True, "starts_on": True, "ends_on": False},
    "court-cases": {"court": True, "case_no": True, "status": True, "next_hearing": False},
}
DATES = {"valid_from", "valid_to", "starts_on", "ends_on", "next_hearing"}


def _footprint(db: Session, asset_id: int | None, wkt_text: str | None, required: bool) -> WKTElement | None:
    """The record's footprint: WKT if given, otherwise the location's current outline (FTL or parcel)."""
    if (wkt_text or "").strip():
        return _geom(wkt_text, True)
    if asset_id is not None:
        primary = bsvc.primary_of(bsvc.current_boundary_set(db, asset_id))
        if primary is None:
            raise ImportError_("That location has no outline to use as the footprint")
        g = bsvc.to_multipolygon(primary["geometry"])
        return WKTElement(g.wkt, srid=4326)
    if required:
        raise ImportError_("Choose the location the record covers, or give its footprint as WKT")
    return None


def _document(kind: str, content: bytes, file_name: str | None, content_type: str | None) -> dict:
    """Store the record's document with the same checks as a location's legal documents (D-057)."""
    if content_type not in doc_svc.ALLOWED_TYPES:
        raise ImportError_("Upload a PDF, PNG or JPEG file")
    if not content.startswith(doc_svc.MAGIC[content_type]):
        raise ImportError_(f"The file is not a valid {content_type}")
    if len(content) > doc_svc.MAX_BYTES:
        raise ImportError_("The file is larger than 25 MB")
    sha = hashlib.sha256(content).hexdigest()
    name = doc_svc._safe_name(file_name or f"record{doc_svc.ALLOWED_TYPES[content_type]}")
    key = store.put_object(f"records/{kind}/{sha[:16]}_{name}", content)
    return {"file_key": key, "file_name": name, "content_type": content_type, "sha256": sha, "byte_size": len(content)}


def add_one(db: Session, kind: str, values: dict, actor: User, *, asset_id: int | None = None, wkt_text: str | None = None,
            survey_numbers: list[str] | None = None, content: bytes | None = None, file_name: str | None = None,
            content_type: str | None = None, at: dt.datetime | None = None):
    """Add one permit, authorised work or court case, with its document. Audited as `records.added`."""
    if kind not in KINDS:
        raise ImportError_(f"Unknown record kind {kind}")
    row: dict = {}
    for field, required in FIELDS[kind].items():
        value = (values.get(field) or "").strip()
        if required and not value:
            raise ImportError_(f"{field.replace('_', ' ').capitalize()} is required")
        try:
            row[field] = _date(value) if field in DATES else (value or None)
        except ValueError as exc:
            raise ImportError_(f"{field.replace('_', ' ').capitalize()} must be a date (YYYY-MM-DD)") from exc
    if asset_id is not None and db.get(Asset, asset_id) is None:
        raise ImportError_("Unknown location")
    if kind == "court-cases":
        row["asset_id"] = asset_id
        row["survey_numbers"] = [s.strip() for s in (survey_numbers or []) if s.strip()]
        row["geom"] = _footprint(db, None, wkt_text, False)
        if asset_id is None and row["geom"] is None and not row["survey_numbers"]:
            raise ImportError_("A court case needs a location, a footprint or survey numbers")
        row["last_checked_at"] = at or dt.datetime.now(dt.timezone.utc)
    else:
        row["geom"] = _footprint(db, asset_id, wkt_text, True)
    if content:
        row.update(_document(kind, content, file_name, content_type))
    rec = MODEL[kind](**row, added_by=actor.id, is_demo=False)
    if at is not None:
        rec.added_at = at
    db.add(rec)
    db.flush()
    chain.record(db, actor_id=actor.id, action="records.added", entity=kind, entity_id=rec.id, at=at,
                 details={"ref": row.get("ref") or row.get("case_no"), "asset_id": asset_id, "sha256": row.get("sha256"),
                          "file": row.get("file_name")})
    return rec


def remove(db: Session, kind: str, record_id: int, actor: User, reason: str, *, at: dt.datetime | None = None):
    """Mark a record removed (the admin's delete). It stays in the database; legal checks stop using it."""
    if kind not in KINDS:
        raise ImportError_(f"Unknown record kind {kind}")
    rec = db.get(MODEL[kind], record_id)
    if rec is None:
        raise LookupError("Record not found")
    if rec.removed_at is not None:
        raise ImportError_("This record is already removed")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ImportError_("Give a reason of at least 5 characters")
    rec.removed_at, rec.removed_by, rec.removed_reason = at or dt.datetime.now(dt.timezone.utc), actor.id, reason
    db.flush()
    chain.record(db, actor_id=actor.id, action="records.removed", entity=kind, entity_id=rec.id, at=at,
                 details={"ref": getattr(rec, "ref", None) or getattr(rec, "case_no", None), "reason": reason, "sha256": rec.sha256})
    return rec


def list_rows(db: Session, kind: str, *, include_removed: bool = False) -> list[dict]:
    rows = db.execute(text(f"""
        SELECT t.*, ST_AsGeoJSON(t.geom)::json AS geometry, ua.name AS added_by_name, ur.name AS removed_by_name
        FROM {TABLE[kind]} t LEFT JOIN users ua ON ua.id = t.added_by LEFT JOIN users ur ON ur.id = t.removed_by
        WHERE NOT t.is_demo AND (CAST(:all AS boolean) OR t.removed_at IS NULL)
        ORDER BY t.removed_at NULLS FIRST, t.id DESC
    """), {"all": include_removed}).mappings().all()
    return [{k: v for k, v in r.items() if k not in ("geom", "file_key")} | {"has_file": bool(r["file_key"])} for r in rows]
