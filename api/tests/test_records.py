"""Records (D-070): the admin adds one record with its document, deletes one by marking it removed with
a reason, and every step is audited. A removed record stops counting in legal checks and is never
physically deleted."""
import datetime as dt
import hashlib

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import Alert, Candidate, Permit
from app.rules import legal_check
from tests.factories import Team, auth, ingest, make_asset

PDF = b"%PDF-1.4\n% permit\n"


def _add_permit(client, user, asset_id, **form):
    data = {"ref": "TEST-PERMIT-1", "source": "HMDA", "permit_kind": "building", "valid_from": "2025-01-01", "asset_id": str(asset_id)} | form
    return client.post("/records/permits", data=data, files={"file": ("permit.pdf", PDF, "application/pdf")}, headers=auth(user))


def test_admin_adds_a_record_with_its_document_and_the_footprint_of_a_location(db, client):
    team = Team(db)
    asset = make_asset(db)
    r = _add_permit(client, team.admin, asset.id)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    permit = db.get(Permit, rid)
    assert permit.added_by == team.admin.id and permit.sha256 == hashlib.sha256(PDF).hexdigest()
    # The footprint is the location's outline.
    assert db.scalar(text("SELECT ST_HausdorffDistance(p.geom, b.geom) < 1e-6 FROM permits p, boundaries b WHERE p.id = :p AND b.asset_id = :a AND b.kind = 'ftl'"),
                     {"p": rid, "a": asset.id})
    listed = client.get("/records/permits", headers=auth(team.senior)).json()["items"]
    row = next(x for x in listed if x["id"] == rid)
    assert row["has_file"] and row["added_by_name"] == team.admin.name and "file_key" not in row and "geom" not in row
    file = client.get(f"/records/permits/{rid}/file", headers=auth(team.senior))
    assert file.status_code == 200 and file.content == PDF
    actions = db.scalars(text("SELECT action FROM audit_log WHERE entity = 'permits' ORDER BY id")).all()
    assert "records.added" in actions and "export.record_document" in actions


def test_only_the_admin_adds_or_deletes_and_district_officers_do_not_read(db, client):
    team = Team(db)
    asset = make_asset(db)
    assert _add_permit(client, team.senior, asset.id).status_code == 403
    rid = _add_permit(client, team.admin, asset.id).json()["id"]
    assert client.post(f"/records/permits/{rid}/remove", json={"reason": "Entered twice"}, headers=auth(team.senior)).status_code == 403
    assert client.get("/records/permits", headers=auth(team.district)).status_code == 403


def test_a_record_needs_its_fields_and_a_place(db, client):
    team = Team(db)
    asset = make_asset(db)
    assert _add_permit(client, team.admin, asset.id, ref="").status_code == 422
    no_place = client.post("/records/works", data={"ref": "W-1", "agency": "Irrigation", "description": "Desilting", "starts_on": "2025-02-01"},
                           headers=auth(team.admin))
    assert no_place.status_code == 422 and "location" in no_place.json()["detail"]
    court = client.post("/records/court-cases", data={"case_no": "WP 9/2025", "court": "High Court", "status": "pending", "survey_numbers": "12, 13/A"},
                        headers=auth(team.admin))
    assert court.status_code == 201, court.text
    bad_file = client.post("/records/court-cases", data={"case_no": "WP 10/2025", "court": "High Court", "status": "pending", "asset_id": str(asset.id)},
                           files={"file": ("x.pdf", b"not a pdf", "application/pdf")}, headers=auth(team.admin))
    assert bad_file.status_code == 422


def test_deleting_marks_the_record_removed_with_a_reason_and_legal_checks_stop_using_it(db, client):
    team = Team(db)
    asset = make_asset(db)
    # A change found before the permit was entered; the permit covers its footprint and date.
    _, alert = ingest(db, asset)
    cand = db.get(Candidate, db.get(Alert, alert.id).candidate_id)
    rid = _add_permit(client, team.admin, asset.id).json()["id"]
    assert legal_check.matched_permit(db, cand) == rid
    assert client.post(f"/records/permits/{rid}/remove", json={"reason": "no"}, headers=auth(team.admin)).status_code == 422
    r = client.post(f"/records/permits/{rid}/remove", json={"reason": "Entered twice by mistake"}, headers=auth(team.admin))
    assert r.status_code == 200, r.text
    assert legal_check.matched_permit(db, cand) is None
    assert all(x["id"] != rid for x in client.get("/records/permits", headers=auth(team.admin)).json()["items"])
    shown = next(x for x in client.get("/records/permits?removed=true", headers=auth(team.admin)).json()["items"] if x["id"] == rid)
    assert shown["removed_reason"] == "Entered twice by mistake" and shown["removed_by_name"] == team.admin.name
    assert client.post(f"/records/permits/{rid}/remove", json={"reason": "Again, twice"}, headers=auth(team.admin)).status_code == 422
    audit = db.execute(text("SELECT details FROM audit_log WHERE action = 'records.removed'")).scalar_one()
    assert audit["reason"] == "Entered twice by mistake"


def test_the_database_refuses_a_delete_and_an_undone_removal(db, client):
    team = Team(db)
    rid = _add_permit(client, team.admin, make_asset(db).id).json()["id"]
    with pytest.raises(DBAPIError, match="not deleted"):
        with db.begin_nested():
            db.execute(text("DELETE FROM permits WHERE id = :i"), {"i": rid})
    client.post(f"/records/permits/{rid}/remove", json={"reason": "Wrong permit number"}, headers=auth(team.admin))
    with pytest.raises(DBAPIError, match="stays removed"):
        with db.begin_nested():
            db.execute(text("UPDATE permits SET removed_at = NULL, removed_by = NULL, removed_reason = NULL WHERE id = :i"), {"i": rid})
