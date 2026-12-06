"""The admin's configuration controls (DECISIONS.md D-091).

- **Baseline:** the dates of the reference image each place is compared with (the weekly screen's
  detect-v3, D-090), and HYDRAA's cut-off (D-039) that decides which changes are kept as closed
  "before the cut-off" records.
- **Rule sets:** the risk score (D-082, D-083) and the field report check (D-087), kept as new versions
  in the app. A version is checked before it is kept: it must parse, keep every setting of the file with
  the same kind of value, carry a new version string, and score sample cases without error.
- **Satellite pulls now:** a screen of every watched place, one district or chosen places, outside the
  weekly schedule. The satellite worker runs it.

Every change is attributable and audited. Thresholds of the detection itself stay in the pipeline's
versioned rule file (AGENTS.md); only the reference dates are set here.
"""
from __future__ import annotations

import datetime as dt

import yaml
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Alert, FieldReport, RuleSet, ScreenRequest, User
from app.rules import config as config_rules
from app.rules import field_check as field_rules
from app.rules import risk as risk_rules
from app.rules import store

# Sentinel-2A's first images (23 June 2015): no reference can be older.
FIRST_IMAGE = dt.date(2015, 6, 27)
REFERENCE_DEFAULTS = {"reference_start": "2015-11-01", "reference_end": "2015-12-31",
                      "fallback_start": "2016-01-01", "fallback_end": "2016-03-31"}


class Refused(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _user_name(db: Session, user_id: int | None) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.name if u else None


def _row(db: Session, r: RuleSet) -> dict:
    return {"id": r.id, "version": r.version, "note": r.note, "created_at": r.created_at.isoformat(),
            "created_by": _user_name(db, r.created_by)}


# --- rule sets (risk score, field report check) ---------------------------------------------------

RULE_FILES = {"risk": risk_rules, "field_check": field_rules}


def rules_view(db: Session, kind: str) -> dict:
    mod = RULE_FILES[kind]
    row = store.active(db, kind)
    body = dict(row.body) if row is not None else mod.file_rules()
    history = [_row(db, r) for r in db.scalars(select(RuleSet).where(RuleSet.kind == kind).order_by(RuleSet.id.desc()).limit(50))]
    return {"kind": kind, "version": body.get("version"), "source": "app" if row is not None else "file",
            "yaml": yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=110), "body": body,
            "file_version": mod.file_rules().get("version"), "history": history}


def _same_shape(base, new, path: str = "") -> list[str]:
    """Every setting of the file is still there with the same kind of value."""
    problems = []
    if isinstance(base, dict):
        if not isinstance(new, dict):
            return [f"{path or 'the rules'} must be a section of settings"]
        for k, v in base.items():
            here = f"{path}.{k}" if path else str(k)
            if k not in new:
                problems.append(f"{here} is missing")
            else:
                problems += _same_shape(v, new[k], here)
        return problems
    if isinstance(base, bool):
        return [] if isinstance(new, bool) else [f"{path} must be true or false"]
    if isinstance(base, (int, float)):
        return [] if isinstance(new, (int, float)) and not isinstance(new, bool) else [f"{path} must be a number"]
    if isinstance(base, list):
        return [] if isinstance(new, list) else [f"{path} must be a list"]
    if isinstance(base, str):
        return [] if isinstance(new, str) else [f"{path} must be text"]
    return []


def _samples(kind: str):
    if kind == "risk":
        return [dict(origin="citizen", satellite="change_found", change_area_sq_m=2500, first_changed=dt.date(2026, 10, 1),
                     zone="inside_ftl", photos=True, more_reports=1, cutoff=dt.date(2024, 7, 19)),
                dict(origin="citizen", satellite="no_change", reported_place=True, cutoff=dt.date(2024, 7, 19)),
                dict(origin="satellite", change_type="soil_fill", sensor_basis="optical_only", detector_confidence=0.7,
                     change_area_sq_m=1500, first_changed=dt.date(2026, 11, 1), zone="buffer", seen_again=1,
                     cutoff=dt.date(2024, 7, 19)),
                dict(origin="satellite", change_type="building", sensor_basis="optical_and_radar", detector_confidence=0.9,
                     change_area_sq_m=5000, first_changed=dt.date(2025, 1, 1), zone="watch_ring", cutoff=dt.date(2024, 7, 19))]
    return [dict(outcome="confirmed", gps=True, distance_m=12, gps_accuracy_m=8, photos=3, photo_hours=[0.5], photo_distances_m=[40],
                 findings_words=40, satellite="change", satellite_strong=True, satellite_basis="weekly_screen"),
            dict(outcome="false_alarm", gps=False, photos=0, findings_words=3, satellite="change", satellite_strong=False),
            dict(outcome="cannot_access", gps=True, distance_m=900, photos=1, report_delay_days=10, visit_before_assignment=True)]


def save_rules(db: Session, kind: str, text_yaml: str, note: str, user: User, at: dt.datetime) -> dict:
    mod = RULE_FILES[kind]
    try:
        new = yaml.safe_load(text_yaml)
    except yaml.YAMLError as exc:
        raise Refused(f"The rules do not read as YAML: {str(exc).splitlines()[0]}") from exc
    if not isinstance(new, dict):
        raise Refused("The rules must be a set of named settings")
    version = str(new.get("version") or "").strip()
    if not version or len(version) > 60:
        raise Refused("Give the rules a version, such as risk-v3 (at most 60 characters)")
    new["version"] = version
    used = {mod.file_rules().get("version")} | set(db.scalars(select(RuleSet.version).where(RuleSet.kind == kind)).all())
    if version in used:
        raise Refused(f"Version {version} is already used: give the changed rules a new version")
    problems = _same_shape(mod.file_rules(), new)
    if problems:
        raise Refused("These settings are missing or of the wrong kind: " + "; ".join(problems[:8]))
    for sample in _samples(kind):
        try:
            out = mod.score(**sample, cfg=new)
        except Exception as exc:  # noqa: BLE001 - any failure means the rules cannot be used
            raise Refused(f"The rules fail on a sample case: {type(exc).__name__}: {exc}") from exc
        if not (0 <= out["score"] <= 100):
            raise Refused("The rules give a score outside 0 to 100")
    before = mod.rules(db).get("version")
    row = RuleSet(kind=kind, version=version, body=new, note=note.strip(), created_by=user.id, created_at=at)
    db.add(row)
    db.flush()
    chain.record(db, actor_id=user.id, action=f"settings.{kind}_rules_changed", entity="rule_set", entity_id=row.id, at=at,
                 details={"from_version": before, "to_version": version, "note": row.note})
    rescored = 0
    if kind == "risk":
        from app.services import risk

        rescored = risk.rescore_all(db, at)  # the incident list is ordered by the score: every incident at once (D-083)
    return {**rules_view(db, kind), "rescored": rescored}


# --- baseline: reference image dates and the cut-off ----------------------------------------------


def baseline_view(db: Session) -> dict:
    row = store.active(db, "baseline")
    body = {**REFERENCE_DEFAULTS, "cutoff_date": config_rules.policy_cutoff_date(None).isoformat()}
    if row is not None:
        body.update({k: v for k, v in row.body.items() if v})
    history = [_row(db, r) | {"body": r.body} for r in
               db.scalars(select(RuleSet).where(RuleSet.kind == "baseline").order_by(RuleSet.id.desc()).limit(50))]
    following = db.scalar(text("SELECT count(*) FROM assets WHERE NOT is_demo AND baseline_date = :d"),
                          {"d": dt.date.fromisoformat(body["cutoff_date"])})
    return {"settings": body, "source": "app" if row is not None else "file", "history": history,
            "assets_on_cutoff": int(following or 0), "first_image": FIRST_IMAGE.isoformat()}


def save_baseline(db: Session, values: dict, note: str, user: User, at: dt.datetime) -> dict:
    current = baseline_view(db)["settings"]
    new = {**current, **{k: v for k, v in values.items() if v is not None}}
    try:
        d = {k: dt.date.fromisoformat(str(new[k])) for k in ("reference_start", "reference_end", "fallback_start", "fallback_end", "cutoff_date")}
    except ValueError as exc:
        raise Refused("Dates are written YYYY-MM-DD") from exc
    today = at.date()
    if d["reference_start"] < FIRST_IMAGE:
        raise Refused(f"Sentinel-2's first images are from {FIRST_IMAGE:%d %B %Y}: the reference cannot start earlier")
    if not d["reference_start"] <= d["reference_end"]:
        raise Refused("The reference must end on or after it starts")
    if (d["reference_end"] - d["reference_start"]).days > 120:
        raise Refused("The reference covers at most 120 days, so it shows one season")
    if not d["reference_end"] < d["fallback_start"] <= d["fallback_end"]:
        raise Refused("The fallback months come after the reference, and end on or after they start")
    if (d["fallback_end"] - d["reference_start"]).days > 366:
        raise Refused("The fallback ends within a year of the reference's start")
    if d["fallback_end"] > today - dt.timedelta(days=365):
        raise Refused("The reference and its fallback must be at least a year old, so there is a change to see")
    if not FIRST_IMAGE <= d["cutoff_date"] <= today:
        raise Refused("The cut-off is a date between Sentinel-2's first images and today")
    body = {k: v.isoformat() for k, v in d.items()}
    if body == current and store.active(db, "baseline") is not None:
        raise Refused("Nothing changed")
    n = db.scalar(text("SELECT count(*) FROM rule_sets WHERE kind = 'baseline'")) or 0
    row = RuleSet(kind="baseline", version=f"baseline-{n + 1}", body=body, note=note.strip(), created_by=user.id, created_at=at)
    db.add(row)
    db.flush()
    moved = 0
    if body["cutoff_date"] != current["cutoff_date"]:
        # The places that follow the cut-off take the new one. A location the admin added with its own
        # baseline keeps it. Incidents already made keep their legal check (it records the date it used).
        moved = db.execute(text("UPDATE assets SET baseline_date = :new WHERE NOT is_demo AND baseline_date = :old"),
                           {"new": d["cutoff_date"], "old": dt.date.fromisoformat(current["cutoff_date"])}).rowcount
    chain.record(db, actor_id=user.id, action="settings.baseline_changed", entity="rule_set", entity_id=row.id, at=at,
                 details={"from": current, "to": body, "assets_moved_to_new_cutoff": moved, "note": row.note})
    return {**baseline_view(db), "assets_moved": moved}


def pipeline_settings(db: Session) -> dict:
    """What the satellite worker applies over its rule file: the reference dates, when the admin set them."""
    row = store.active(db, "baseline")
    if row is None:
        return {}
    b = row.body
    return {"reference": {"start": b["reference_start"], "end": b["reference_end"],
                          "fallback_start": b["fallback_start"], "fallback_end": b["fallback_end"]},
            "version": row.version}


# --- satellite pulls now --------------------------------------------------------------------------


def _screen_out(db: Session, r: ScreenRequest) -> dict:
    return {"id": r.id, "scope": r.scope, "district": r.district, "asset_ids": list(r.asset_ids or []), "note": r.note,
            "requested_at": r.requested_at.isoformat(), "requested_by": _user_name(db, r.requested_by), "status": r.status,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None, "outcome": r.outcome or {}, "error": r.error}


def watched_districts(db: Session) -> list[dict]:
    rows = db.execute(text("SELECT district, count(*) n FROM assets WHERE monitored AND NOT is_demo AND district IS NOT NULL "
                           "GROUP BY 1 ORDER BY 1")).all()
    return [{"district": d, "watched": int(n)} for d, n in rows]


def screens_view(db: Session) -> dict:
    rows = db.scalars(select(ScreenRequest).order_by(ScreenRequest.id.desc()).limit(30)).all()
    last = db.execute(text("SELECT as_of, finished_at, rule_version FROM screen_runs WHERE NOT is_demo AND screen_request_id IS NULL "
                           "ORDER BY finished_at DESC NULLS LAST, id DESC LIMIT 1")).mappings().first()
    watched = db.scalar(text("SELECT count(*) FROM assets WHERE monitored AND NOT is_demo")) or 0
    return {"items": [_screen_out(db, r) for r in rows], "districts": watched_districts(db), "watched": int(watched),
            "last_run": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in last.items()} if last else None}


def request_screen(db: Session, scope: str, district: str | None, asset_ids: list[int], note: str, user: User, at: dt.datetime,
                   asset_keys: list[str] | None = None) -> dict:
    if db.scalar(select(ScreenRequest.id).where(ScreenRequest.status.in_(("queued", "running"))).limit(1)):
        raise Refused("A satellite pull is already waiting or running: wait for it to finish", 409)
    if scope == "district":
        if not district or district not in {d["district"] for d in watched_districts(db)}:
            raise Refused("Choose a district with watched places")
        asset_ids = []
    elif scope == "assets":
        keys = sorted({k.strip() for k in asset_keys or [] if k.strip()})
        if keys:
            by_key = dict(db.execute(text("SELECT asset_key, id FROM assets WHERE asset_key = ANY(:k) AND NOT is_demo"), {"k": keys}).all())
            unknown = [k for k in keys if k not in by_key]
            if unknown:
                raise Refused(f"No place has the ID {', '.join(unknown[:10])}")
            asset_ids = list(asset_ids) + list(by_key.values())
        ids = sorted({int(i) for i in asset_ids})
        if not ids or len(ids) > 200:
            raise Refused("Choose between 1 and 200 places")
        found = db.scalars(text("SELECT id FROM assets WHERE id = ANY(:ids) AND monitored AND NOT is_demo"), {"ids": ids}).all()
        missing = sorted(set(ids) - set(found))
        if missing:
            raise Refused(f"These places are not watched: {', '.join(map(str, missing[:10]))}. Start watching them first")
        asset_ids, district = ids, None
    else:
        scope, district, asset_ids = "all", None, []
    row = ScreenRequest(scope=scope, district=district, asset_ids=asset_ids, note=note.strip(), requested_by=user.id, requested_at=at)
    db.add(row)
    db.flush()
    chain.record(db, actor_id=user.id, action="settings.screen_requested", entity="screen_request", entity_id=row.id, at=at,
                 details={"scope": scope, "district": district, "assets": len(asset_ids), "note": row.note})
    return _screen_out(db, row)


def cancel_screen(db: Session, request_id: int, user: User, at: dt.datetime) -> dict:
    row = db.get(ScreenRequest, request_id)
    if row is None:
        raise Refused("No such satellite pull", 404)
    if row.status != "queued":
        raise Refused("Only a pull still waiting can be cancelled")
    row.status, row.finished_at, row.error = "failed", at, f"Cancelled by {user.name}"
    chain.record(db, actor_id=user.id, action="settings.screen_cancelled", entity="screen_request", entity_id=row.id, at=at, details={})
    return _screen_out(db, row)


def claim_screen(db: Session, at: dt.datetime) -> dict | None:
    """The satellite worker takes the oldest waiting pull."""
    row = db.scalars(select(ScreenRequest).where(ScreenRequest.status == "queued").order_by(ScreenRequest.id)
                     .limit(1).with_for_update(skip_locked=True)).first()
    if row is None:
        return None
    row.status, row.started_at = "running", at
    chain.record(db, actor_id=None, action="screen_request.started", entity="screen_request", entity_id=row.id, at=at, details={})
    out = _screen_out(db, row)
    if row.scope == "district":
        out["asset_keys"] = db.scalars(text("SELECT asset_key FROM assets WHERE monitored AND NOT is_demo AND district = :d"),
                                       {"d": row.district}).all()
    elif row.scope == "assets":
        out["asset_keys"] = db.scalars(text("SELECT asset_key FROM assets WHERE id = ANY(:ids)"), {"ids": list(row.asset_ids)}).all()
    else:
        out["asset_keys"] = []
    return out


def finish_screen(db: Session, request_id: int, ok: bool, outcome: dict, error: str | None, at: dt.datetime) -> dict:
    row = db.get(ScreenRequest, request_id)
    if row is None:
        raise Refused("No such satellite pull", 404)
    if row.status != "running":
        raise Refused("This pull is not running")
    row.status, row.finished_at, row.outcome, row.error = ("done" if ok else "failed"), at, outcome or {}, (error or None)
    chain.record(db, actor_id=None, action="screen_request.finished", entity="screen_request", entity_id=row.id, at=at,
                 details={"status": row.status, "outcome": row.outcome, "error": row.error})
    return _screen_out(db, row)


# --- field visit analysis -------------------------------------------------------------------------


def field_analysis(db: Session, user: User, district: str | None = None, band: str | None = None, outcome: str | None = None,
                   attention: bool = False, demo: bool = True) -> dict:
    """Every field report this person may see, with its latest check (D-087): the field visit analysis page.
    For the district officer, the senior official and the admin; never the field officer (the router refuses)."""
    from app import access

    rows = db.execute(text(f"""
        SELECT fr.id, fr.alert_id, al.code, al.state, fr.outcome, fr.findings, fr.submitted_at, ai.observed_at,
               a.id AS asset_id, a.name AS asset_name, a.district, a.mandal, a.village, u.name AS officer, al.is_demo,
               chk.score, chk.band, chk.attention, chk.factors, chk.rule_version, chk.at AS checked_at, chk.stage, chk.inputs
        FROM field_reports fr
        JOIN alerts al ON al.id = fr.alert_id
        JOIN candidates c ON c.id = al.candidate_id
        JOIN assets a ON a.id = c.asset_id
        JOIN asset_inspections ai ON ai.id = fr.inspection_id
        LEFT JOIN users u ON u.id = fr.field_officer_id
        LEFT JOIN LATERAL (SELECT * FROM field_report_assessments x WHERE x.field_report_id = fr.id ORDER BY x.id DESC LIMIT 1) chk ON true
        WHERE {access.alert_sql(user, "al", "a")} {"" if demo else "AND NOT al.is_demo"}
        ORDER BY fr.submitted_at DESC, fr.id DESC
    """)).mappings().all()
    items = []
    for r in rows:
        if district and r["district"] != district:
            continue
        if band and r["band"] != band:
            continue
        if outcome and r["outcome"] != outcome:
            continue
        att = r["attention"] or []
        if attention and not att:
            continue
        inputs = r["inputs"] or {}
        items.append({
            "id": r["id"], "alert_id": r["alert_id"], "code": r["code"], "state": r["state"], "outcome": r["outcome"],
            "submitted_at": r["submitted_at"].isoformat(), "visited_at": r["observed_at"].isoformat() if r["observed_at"] else None,
            "asset_id": r["asset_id"], "asset_name": r["asset_name"], "district": r["district"], "mandal": r["mandal"],
            "village": r["village"], "officer": r["officer"], "is_demo": r["is_demo"],
            "check": None if r["score"] is None else {
                "score": float(r["score"]), "band": r["band"], "attention": att, "factors": r["factors"] or [],
                "rule_version": r["rule_version"], "at": r["checked_at"].isoformat(), "stage": r["stage"]},
            "distance_m": inputs.get("distance_m"), "photos": inputs.get("photos"), "satellite": inputs.get("satellite"),
        })
    checked = [i for i in items if i["check"]]
    summary = {
        "reports": len(items), "checked": len(checked),
        "bands": {b: sum(1 for i in checked if i["check"]["band"] == b) for b in ("high", "medium", "low")},
        "outcomes": {o: sum(1 for i in items if i["outcome"] == o) for o in field_rules.OUTCOMES},
        "needs_a_look": sum(1 for i in checked if i["check"]["attention"]),
        "average": round(sum(i["check"]["score"] for i in checked) / len(checked), 1) if checked else None,
        "attention_reasons": _reasons(checked),
        "rule_version": field_rules.rules(db).get("version"),
    }
    districts = sorted({i["district"] for i in items if i["district"]})
    return {"items": items, "summary": summary, "districts": districts}


def _reasons(checked: list[dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for i in checked:
        for a in i["check"]["attention"]:
            counts[a["key"]] = counts.get(a["key"], 0) + 1
    return [{"key": k, "count": n} for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]


def run_field_analysis(db: Session, user: User, at: dt.datetime, report_id: int | None = None) -> dict:
    """Check field reports again under the rules in force (append-only: each check is a new row)."""
    from app.services import field_check

    q = select(FieldReport).order_by(FieldReport.id)
    if report_id is not None:
        q = q.where(FieldReport.id == report_id)
    reports = db.scalars(q).all()
    if report_id is not None and not reports:
        raise Refused("No such field report", 404)
    for r in reports:
        field_check.assess(db, r, at, stage="rescored")
    version = field_rules.rules(db).get("version")
    chain.record(db, actor_id=user.id, action="settings.field_analysis_run", entity="field_report",
                 entity_id=report_id, at=at, details={"reports": len(reports), "rule_version": version})
    return {"checked": len(reports), "rule_version": version}


def alert_exists(db: Session, alert_id: int) -> bool:
    return db.get(Alert, alert_id) is not None
