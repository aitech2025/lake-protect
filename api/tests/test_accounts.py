"""The role accounts (D-072): one per persona, from data/accounts.yml, which is the whole list."""
from pathlib import Path

import yaml
from sqlalchemy import select, text

from app.config import settings
from app.models import OfficialArea, User
from app.seed import accounts
from tests.factories import auth, make_user

REPO = Path(__file__).resolve().parents[2]


def test_the_file_has_one_account_for_each_persona():
    spec = yaml.safe_load((settings.data_dir / "accounts.yml").read_text(encoding="utf-8"))
    roles = sorted(u["role"] for u in spec["users"])
    assert roles == ["admin", "district_officer", "field_officer", "senior_official"]
    for u in spec["users"]:
        if u["role"] in ("district_officer", "field_officer"):
            assert u["areas"], f"{u['username']} needs an area"


def _spec(tmp_path, monkeypatch, users: list[dict]) -> None:
    (tmp_path / "accounts.yml").write_text(yaml.safe_dump({"users": users}), encoding="utf-8")
    monkeypatch.setattr(settings, "data_dir", tmp_path)


def test_loading_creates_fixes_and_switches_off_to_match_the_file(db, client, tmp_path, monkeypatch):
    old_viewer = make_user(db, "senior_official", is_demo=True)          # a leftover persona: switched off
    wrong_role = make_user(db, "senior_official", is_demo=True)          # listed as a field officer: fixed
    person = make_user(db, "district_officer")                           # not a role account: untouched
    _spec(tmp_path, monkeypatch, [
        {"username": "t.admin", "name": "T Admin", "role": "admin"},
        {"username": wrong_role.username, "name": wrong_role.name, "role": "field_officer"},
        {"username": "t.district", "name": "T District", "role": "district_officer", "areas": [{"district": "Test District"}]},
    ])
    out = accounts.load(db)
    assert out["created"] == ["t.admin", "t.district"] and out["changed"] == [wrong_role.username]
    assert old_viewer.username in out["switched_off"] and person.username not in out["switched_off"]
    db.refresh(old_viewer)
    db.refresh(wrong_role)
    assert not old_viewer.is_active and wrong_role.role == "field_officer" and wrong_role.is_active
    district = db.scalar(select(User).where(User.username == "t.district"))
    assert [a.district for a in db.scalars(select(OfficialArea).where(OfficialArea.user_id == district.id))] == ["Test District"]
    # The sign-in page lists only the file's accounts; a switched-off one cannot sign in or use its token.
    listed = {u["username"] for u in client.get("/auth/demo-users").json()}
    assert old_viewer.username not in listed and {"t.admin", "t.district", wrong_role.username} <= listed
    assert client.get("/alerts", headers=auth(old_viewer)).status_code == 401
    actions = db.scalars(text("SELECT action FROM audit_log WHERE entity = 'user' ORDER BY id")).all()
    assert {"user.created", "user.role_changed", "user.retired"} <= set(actions)
    # Loading again changes nothing.
    again = accounts.load(db)
    assert again["created"] == [] and again["changed"] == [] and again["switched_off"] == []
