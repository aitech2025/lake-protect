"""D-092: a change the screen finds opens an incident only when its verification shows a lasting change of the
place; the evidence is kept append-only, shown on the incident, and its 3D scene served to whoever may see it."""
import datetime as dt

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.models import Alert, Candidate, ChangeVerification
from app.services import ingest as ingest_svc
from tests.factories import Team, auth, candidate_in, make_asset, square

T0 = dt.datetime(2025, 6, 20, 6, tzinfo=dt.timezone.utc)
TOKEN = {"X-Pipeline-Token": "test-pipeline-token"}


def evidence(verdict: str = "confirmed", reason: str = "radar", **lines) -> dict:
    base = {
        "break": {"outcome": "supports", "index": "mndwi", "z_median": 7.1, "run": 6, "run_days": 40,
                  "series": [["2024-11-08", 0.41, 0.4], ["2025-06-10", -0.2, 0.38]]},
        "water_level": {"outcome": "supports", "looks_lower": 9, "wet_when_lower": 7},
        "radar": {"outcome": "supports", "pol": "vv", "rise_db": 5.2},
    }
    base.update(lines)
    return {"version": "verify-v1", "verdict": verdict, "reason": reason, "checked_at": "2025-06-20",
            "record": {"from": "2021-11-01", "to": "2025-06-20", "looks": 120}, "lines": base}


SCENE = {"version": 1, "window": {"corners": [[81.5, 14.5], [81.51, 14.5], [81.51, 14.49], [81.5, 14.49]]},
         "pixels": {"type": "FeatureCollection", "features": []}, "outlines": {"type": "FeatureCollection", "features": []},
         "textures": {}, "dem": None, "months": {"first": None, "last": None, "unresolved": 0}}


def test_a_confirmed_change_opens_an_incident_with_its_verification(db):
    asset = make_asset(db)
    out = ingest_svc.ingest(db, candidate_in(asset, verification=evidence(), scene3d=SCENE), at=T0)
    assert out["outcome"] == "created"
    row = db.scalar(select(ChangeVerification))
    assert (row.alert_id, row.stage, row.verdict, row.reason) == (out["alert_id"], "screen", "confirmed", "radar")
    assert row.scene3d and row.scene3d.startswith("scene3d/")
    actions = db.execute(text("SELECT action FROM audit_log WHERE entity = 'alert' AND entity_id = :i"), {"i": str(out["alert_id"])}).scalars().all()
    assert "incident.change_verified" in actions


@pytest.mark.parametrize("verdict, reason", [("unconfirmed", "lake_dry"), ("explained", "water_level")])
def test_an_unverified_change_is_withheld_not_opened(db, verdict, reason):
    asset = make_asset(db)
    out = ingest_svc.ingest(db, candidate_in(asset, verification=evidence(verdict, reason)), at=T0)
    assert out["outcome"] == "withheld_unverified" and out["alert_id"] is None
    assert out["verification"] == {"verdict": verdict, "reason": reason}
    assert db.scalar(select(Alert)) is None
    cand = db.get(Candidate, out["candidate_id"])
    row = db.scalar(select(ChangeVerification).where(ChangeVerification.candidate_id == cand.id))
    assert row.alert_id is None and row.verdict == verdict
    withheld = db.execute(text("SELECT details FROM audit_log WHERE action = 'change.withheld' AND entity_id = :a"), {"a": str(asset.id)}).scalars().all()
    assert len(withheld) == 1 and withheld[0]["verdict"] == verdict
    # No notification for a withheld change.
    assert not db.execute(text("SELECT 1 FROM notifications")).first()


def test_an_older_screen_without_verification_and_a_failed_verification_still_open(db):
    asset = make_asset(db)
    plain = ingest_svc.ingest(db, candidate_in(asset), at=T0)
    assert plain["outcome"] == "created"
    other = make_asset(db, geometry=square(lon=81.6))
    failed = ingest_svc.ingest(db, candidate_in(other, geometry=square(lon=81.6, side_m=60),
                                                verification={**evidence("not_run", "error"), "lines": {}}), at=T0)
    assert failed["outcome"] == "created"


def test_a_change_before_the_cut_off_is_closed_as_a_record_even_when_unverified(db):
    asset = make_asset(db, baseline=dt.date(2025, 6, 15))
    out = ingest_svc.ingest(db, candidate_in(asset, first_changed=dt.date(2025, 6, 10), last_clear=dt.date(2025, 6, 1),
                                             verification=evidence("unconfirmed", "too_new")), at=T0)
    assert out["outcome"] == "closed_by_legal_check"


def test_seen_again_adds_its_verification_to_the_incident(db):
    asset = make_asset(db)
    first = ingest_svc.ingest(db, candidate_in(asset, verification=evidence()), at=T0)
    again = ingest_svc.ingest(db, candidate_in(asset, verification=evidence("explained", "water_level")), at=T0 + dt.timedelta(days=7))
    assert again["outcome"] == "recorded_on_open_incident" and again["alert_id"] == first["alert_id"]
    rows = db.scalars(select(ChangeVerification).where(ChangeVerification.alert_id == first["alert_id"]).order_by(ChangeVerification.id)).all()
    assert [(r.stage, r.verdict) for r in rows] == [("screen", "confirmed"), ("seen_again", "explained")]
    assert rows[1].seen_candidate_id == again["candidate_id"]
    alert = db.get(Alert, first["alert_id"])
    assert rows[1].candidate_id == alert.candidate_id


def test_bad_evidence_is_refused(db):
    asset = make_asset(db)
    for bad in ({**evidence(), "verdict": "illegal"}, {**evidence(), "checked_at": "2099-01-01"},
                {**evidence(), "lines": {"owner": {"outcome": "supports"}}}, {**evidence(), "lines": {"radar": {"outcome": "maybe"}}}):
        with pytest.raises(ingest_svc.IngestRefused):
            ingest_svc.ingest(db, candidate_in(asset, verification=bad), at=T0)


def test_verifications_are_append_only_and_stay_on_their_incident(db):
    asset = make_asset(db)
    out = ingest_svc.ingest(db, candidate_in(asset, verification=evidence()), at=T0)
    row = db.scalar(select(ChangeVerification))
    for sql in ("UPDATE change_verifications SET verdict = 'explained' WHERE id = :i", "DELETE FROM change_verifications WHERE id = :i"):
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(text(sql), {"i": row.id})
    other = make_asset(db, geometry=square(lon=81.6))
    stray = ingest_svc.ingest(db, candidate_in(other, geometry=square(lon=81.6, side_m=60)), at=T0)
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("INSERT INTO change_verifications (candidate_id, alert_id, stage, verdict, reason, evidence, rule_version, at) "
                            "VALUES (:c, :a, 'recheck', 'confirmed', 'radar', '{}', 'v', now())"),
                       {"c": stray["candidate_id"], "a": out["alert_id"]})


def test_the_worker_verifies_incidents_opened_before_verification(client, db, monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-pipeline-token")
    asset = make_asset(db)
    old = ingest_svc.ingest(db, candidate_in(asset), at=T0)
    db.commit()
    resp = client.get("/pipeline/verify-queue", headers=TOKEN)
    assert resp.status_code == 200, resp.text
    queue = resp.json()
    item = next(i for i in queue["incidents"] if i["alert_id"] == old["alert_id"])
    assert item["change"]["change_type"] == "soil_fill" and "ftl" in item["asset"]["boundaries"]
    r = client.post(f"/pipeline/verifications/{old['alert_id']}", headers=TOKEN,
                    json={"candidate_id": item["candidate_id"], "verification": evidence("explained", "water_level"), "scene3d": SCENE})
    assert r.status_code == 201, r.text
    assert r.json()["verdict"] == "explained" and r.json()["scene3d"] is True
    assert old["alert_id"] not in [i["alert_id"] for i in client.get("/pipeline/verify-queue", headers=TOKEN).json()["incidents"]]
    # It changes nothing else: the incident stays as it was.
    assert db.get(Alert, old["alert_id"]).state == "OPEN"
    wrong = client.post(f"/pipeline/verifications/{old['alert_id']}", headers=TOKEN,
                        json={"candidate_id": item["candidate_id"] + 999, "verification": evidence()})
    assert wrong.status_code == 404
    assert client.get("/pipeline/verify-queue").status_code == 401


def test_the_desk_sees_the_verification_and_the_3d_scene_by_access(client, db):
    team = Team(db)
    asset = make_asset(db)
    out = ingest_svc.ingest(db, candidate_in(asset, verification=evidence(), scene3d=SCENE), at=T0)
    elsewhere = make_asset(db, geometry=square(lon=81.6), district="Another District")
    far = ingest_svc.ingest(db, candidate_in(elsewhere, geometry=square(lon=81.6, side_m=60), verification=evidence(), scene3d=SCENE), at=T0)
    db.commit()
    detail = client.get(f"/alerts/{out['alert_id']}", headers=auth(team.district)).json()
    v = detail["verification"]
    assert v["verdict"] == "confirmed" and v["has_scene3d"] and v["lines"]["break"]["series"]
    scene = client.get(f"/alerts/{out['alert_id']}/scene3d", headers=auth(team.district))
    assert scene.status_code == 200 and scene.json()["window"]["corners"]
    assert client.get(f"/alerts/{far['alert_id']}/scene3d", headers=auth(team.district)).status_code in (403, 404)
    assert client.get(f"/alerts/{out['alert_id']}/scene3d").status_code == 401
