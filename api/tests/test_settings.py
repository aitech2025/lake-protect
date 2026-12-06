"""D-091: the admin's configuration controls and the field visit analysis.

- Rule sets (the risk score, the field report check) and the baseline are kept as new versions in the app:
  append-only, checked before they are kept, audited, and in force at once.
- A satellite pull the admin asks for is taken by the satellite worker, and its run neither moves the
  weekly schedule nor sends the week's digest.
- The field visit analysis lists field reports with their checks for the district officer (their
  districts), the senior official and the admin; never for the field officer.
"""
import datetime as dt

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.models import Asset, RuleSet, ScreenRequest
from app.rules import config as config_rules
from app.rules import field_check as field_rules
from app.rules import risk as risk_rules
from app.workflow import incidents
from tests.factories import TEST_DISTRICT, Team, auth, cover, ingest, make_asset, make_user, square
from tests.test_field_check import at, report

TOKEN = {"X-Pipeline-Token": "test-pipeline-token"}


@pytest.fixture(autouse=True)
def pipeline(monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-pipeline-token")


def risk_yaml(**changes) -> str:
    body = risk_rules.file_rules()
    body.update(changes)
    return yaml.safe_dump(body, sort_keys=False)


# --- who may use them ------------------------------------------------------------------------------

def test_only_the_admin_reaches_the_settings(db, client):
    team = Team(db)
    for user in (team.senior, team.district, team.field):
        for path in ("/settings/baseline", "/settings/rules/risk", "/settings/rules/field_check", "/settings/screens"):
            assert client.get(path, headers=auth(user)).status_code == 403, (user.role, path)
        assert client.post("/field-analysis/run", json={}, headers=auth(user)).status_code == 403
    assert client.get("/settings/rules/risk", headers=auth(team.admin)).json()["source"] == "file"
    assert client.get("/settings/rules/other", headers=auth(team.admin)).status_code == 422


# --- rule sets ---------------------------------------------------------------------------------------

def test_a_new_risk_version_is_checked_kept_audited_and_scores_every_incident(db, client):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    base = risk_rules.file_rules()["version"]
    refused = [
        (risk_yaml(), "already used"),                          # the file's own version
        ("version: [", "do not read as YAML"),
        (yaml.safe_dump({"version": "risk-x"}), "missing"),     # settings dropped
    ]
    for body, why in refused:
        r = client.put("/settings/rules/risk", json={"yaml": body, "note": "Try"}, headers=auth(team.admin))
        assert r.status_code == 422 and why in r.json()["detail"], r.json()
    wrong = risk_rules.file_rules()
    wrong["version"] = "risk-wrong"
    wrong["bands"] = "high"
    r = client.put("/settings/rules/risk", json={"yaml": yaml.safe_dump(wrong), "note": "Try"}, headers=auth(team.admin))
    assert r.status_code == 422 and "bands" in r.json()["detail"]

    r = client.put("/settings/rules/risk", json={"yaml": risk_yaml(version="risk-test-2"), "note": "Owner's weights"}, headers=auth(team.admin))
    assert r.status_code == 200, r.json()
    assert r.json()["version"] == "risk-test-2" and r.json()["source"] == "app" and r.json()["rescored"] >= 1
    assert risk_rules.rules(db)["version"] == "risk-test-2" and risk_rules.rules()["version"] == base  # the file is unchanged
    latest = db.execute(text("SELECT rule_version, stage FROM risk_assessments WHERE alert_id = :a ORDER BY id DESC LIMIT 1"),
                        {"a": alert.id}).one()
    assert tuple(latest) == ("risk-test-2", "rescored")
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'settings.risk_rules_changed'")).scalar_one()
    assert logged["from_version"] == base and logged["to_version"] == "risk-test-2"
    again = client.put("/settings/rules/risk", json={"yaml": risk_yaml(version="risk-test-2"), "note": "Again"}, headers=auth(team.admin))
    assert again.status_code == 422
    row = db.scalars(select(RuleSet)).one()
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("UPDATE rule_sets SET note = 'changed' WHERE id = :i"), {"i": row.id})


def test_a_new_field_check_version_is_used_when_reports_are_checked_again(db, client):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    report(db, alert, team)
    body = field_rules.file_rules()
    body["version"] = "field-check-test-2"
    body["base"] = body["base"] - 10
    r = client.put("/settings/rules/field_check", json={"yaml": yaml.safe_dump(body), "note": "Stricter"}, headers=auth(team.admin))
    assert r.status_code == 200, r.json()
    run = client.post("/field-analysis/run", json={}, headers=auth(team.admin)).json()
    assert run == {"checked": 1, "rule_version": "field-check-test-2"}
    checks = db.execute(text("SELECT stage, rule_version, score FROM field_report_assessments ORDER BY id")).all()
    assert [c[:2] for c in checks] == [("submitted", "field-check-v1"), ("rescored", "field-check-test-2")]
    assert float(checks[1][2]) == float(checks[0][2]) - 10


# --- baseline ----------------------------------------------------------------------------------------

def test_the_baseline_is_validated_and_a_new_cut_off_moves_the_places_that_follow_it(db, client):
    team = Team(db)
    cutoff = config_rules.policy_cutoff_date()
    follows = make_asset(db, baseline=cutoff)
    own = make_asset(db, baseline=dt.date(2025, 1, 1))
    view = client.get("/settings/baseline", headers=auth(team.admin)).json()
    assert view["source"] == "file" and view["settings"]["reference_start"] == "2015-11-01"
    for values, why in (({"reference_start": "2015-01-01"}, "first images"),
                        ({"reference_end": "2015-10-01"}, "end on or after"),
                        ({"fallback_start": "2015-12-01"}, "fallback"),
                        ({"cutoff_date": "2099-01-01"}, "cut-off"),
                        ({"cutoff_date": "19-07-2024"}, "YYYY-MM-DD")):
        r = client.put("/settings/baseline", json={**values, "note": "Try"}, headers=auth(team.admin))
        assert r.status_code == 422 and why in r.json()["detail"], (values, r.json())
    r = client.put("/settings/baseline", json={"reference_start": "2015-12-01", "cutoff_date": "2024-08-01", "note": "Owner's dates"},
                   headers=auth(team.admin))
    assert r.status_code == 200, r.json()
    assert r.json()["assets_moved"] >= 1 and r.json()["settings"]["cutoff_date"] == "2024-08-01"
    db.expire_all()
    assert db.get(Asset, follows.id).baseline_date == dt.date(2024, 8, 1) and db.get(Asset, own.id).baseline_date == dt.date(2025, 1, 1)
    assert config_rules.policy_cutoff_date(db) == dt.date(2024, 8, 1) and config_rules.policy_cutoff_date() == cutoff
    sent = client.get("/pipeline/settings", headers=TOKEN).json()
    assert sent["reference"]["start"] == "2015-12-01" and sent["reference"]["end"] == "2015-12-31"
    assert client.get("/pipeline/settings").status_code in (401, 403)


# --- satellite pulls now -----------------------------------------------------------------------------

def test_a_pull_is_taken_by_the_worker_and_kept_apart_from_the_weekly_schedule(db, client):
    team = Team(db)
    asset = make_asset(db)
    assert client.post("/settings/screens", json={"scope": "district", "district": "Nowhere", "note": "Try"},
                       headers=auth(team.admin)).status_code == 422
    assert client.post("/settings/screens", json={"scope": "assets", "asset_keys": ["no-such-place"], "note": "Try"},
                       headers=auth(team.admin)).status_code == 422
    r = client.post("/settings/screens", json={"scope": "district", "district": TEST_DISTRICT, "note": "After the rains"},
                    headers=auth(team.admin))
    assert r.status_code == 201 and r.json()["status"] == "queued"
    assert client.post("/settings/screens", json={"scope": "all", "note": "Twice"}, headers=auth(team.admin)).status_code == 409

    got = client.post("/pipeline/screen-requests/next", headers=TOKEN).json()["request"]
    assert got["id"] == r.json()["id"] and got["status"] == "running" and asset.asset_key in got["asset_keys"]
    assert client.post("/pipeline/screen-requests/next", headers=TOKEN).json()["request"] is None
    run = {"as_of": "2025-06-20", "rule_version": "test", "rules_sha256": "0" * 64, "collection": "test",
           "started_at": "2025-06-20T06:00:00+00:00", "finished_at": "2025-06-20T07:00:00+00:00", "assets": [],
           "screen_request_id": got["id"]}
    stored = client.post("/pipeline/runs", json=run, headers=TOKEN)
    assert stored.status_code == 201 and stored.json()["digests"] == 0
    assert client.get("/pipeline/last-run", headers=TOKEN).json()["last"] is None  # the weekly schedule is not moved
    done = client.post(f"/pipeline/screen-requests/{got['id']}", json={"ok": True, "outcome": {"assets": 1, "changes": 0}}, headers=TOKEN)
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert client.post(f"/pipeline/screen-requests/{got['id']}", json={"ok": False}, headers=TOKEN).status_code == 422
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("UPDATE screen_requests SET status = 'queued' WHERE id = :i"), {"i": got["id"]})
    actions = set(db.scalars(text("SELECT action FROM audit_log WHERE entity = 'screen_request'")).all())
    assert {"settings.screen_requested", "screen_request.started", "screen_request.finished"} <= actions


def test_a_waiting_pull_can_be_cancelled_and_never_runs(db, client):
    team = Team(db)
    asset = make_asset(db)
    r = client.post("/settings/screens", json={"scope": "assets", "asset_keys": [asset.asset_key], "note": "One place"},
                    headers=auth(team.admin)).json()
    assert r["asset_ids"] == [asset.id]
    out = client.post(f"/settings/screens/{r['id']}/cancel", headers=auth(team.admin)).json()
    assert out["status"] == "failed" and "Cancelled" in out["error"]
    assert client.post("/pipeline/screen-requests/next", headers=TOKEN).json()["request"] is None
    assert db.get(ScreenRequest, r["id"]).status == "failed"


# --- field visit analysis ----------------------------------------------------------------------------

def test_the_field_visit_analysis_is_for_the_officials_and_never_the_field_officer(db, client):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    report(db, alert, team, photos=[])
    for official in (team.district, team.senior, team.admin):
        body = client.get("/field-analysis", headers=auth(official)).json()
        assert body["summary"]["reports"] == 1 and body["summary"]["checked"] == 1, official.role
        item = body["items"][0]
        assert item["alert_id"] == alert.id and item["check"]["rule_version"] == "field-check-v1"
        assert "no_photos" in {a["key"] for a in item["check"]["attention"]}
        assert {"key": "no_photos", "count": 1} in body["summary"]["attention_reasons"]
    only = client.get("/field-analysis", params={"band": "high"}, headers=auth(team.admin)).json()
    assert all(i["check"]["band"] == "high" for i in only["items"])
    assert client.get("/field-analysis", headers=auth(team.field)).status_code == 403
    other = make_user(db, "district_officer")  # a district officer of another area sees none of it
    cover(db, other, "Another District")
    assert client.get("/field-analysis", headers=auth(other)).json()["summary"]["reports"] == 0
