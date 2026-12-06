"""The risk score of every incident (DECISIONS.md D-082, D-083). Rule-based, owner-blind and explainable.

A triage aid for officials: how strongly the evidence points to a physical change on watched public land
that needs review. One scale for every incident, whether a citizen reported the place or the weekly
screen found the change. Every point comes from rules/risk.yaml and is listed beside the score. It is
never a finding and never shown to the citizen.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import yaml

RISK_PATH = Path(__file__).with_name("risk.yaml")
SATELLITE = ("change_found", "no_change", "no_clear_look", "pending", "failed")


def file_rules() -> dict:
    return yaml.safe_load(RISK_PATH.read_text(encoding="utf-8"))


def rules(db=None) -> dict:
    """The rules in force: the admin's newest version kept in the app (D-091), else the file."""
    from app.rules import store

    return store.body(db, "risk") or file_rules()


def score(*, origin: str = "citizen", satellite: str | None = None, change_area_sq_m: float | None = None,
          first_changed: dt.date | None = None, zone: str | None = None, reported_place: bool = False, what: str | None = None,
          more_reports: int = 0, photos: bool = False, permit_or_work: bool = False, repeat_false_reports: bool = False,
          confirmed_boundary: bool = False, cutoff: dt.date | None = None, change_type: str | None = None,
          sensor_basis: str | None = None, detector_confidence: float | None = None, seen_again: int = 0,
          history_partial: bool = False, cfg: dict | None = None) -> dict:
    """The score (0 to 100), its band, how sure it is, and every factor with its points.

    `origin` "citizen": a citizen's incident, with `satellite` the automatic check's answer.
    `origin` "satellite": an incident the weekly screen found, with what it saw (`change_type`,
    `sensor_basis`, `detector_confidence`, `seen_again`, `history_partial`)."""
    cfg = cfg or rules()
    detected = origin != "citizen"
    if not detected and satellite not in SATELLITE:
        raise ValueError(f"Unknown satellite result {satellite}")
    factors: list[dict] = []

    def add(key: str, points: float, **detail) -> None:
        if points:
            factors.append({"key": key, "points": points, **detail})

    changed = detected or satellite == "change_found"
    if detected:
        d = cfg["detected"]
        add("detected_change", d["change"])
        if sensor_basis == "optical_and_radar":
            add("radar_confirmed", d["radar_confirmed"])
        if detector_confidence:
            add("detector_confidence", round(d["detector_confidence"] * float(detector_confidence)), confidence=round(float(detector_confidence), 2))
        if change_type:
            add("changed", d["changed"].get(change_type, d["changed"]["other"]), change_type=change_type)
        if seen_again > 0:
            add("seen_again", min(d["seen_again"]["max"], d["seen_again"]["per_screen"] * seen_again), count=seen_again)
        if history_partial:
            add("history_partial", d["history_partial"])
    else:
        add(f"satellite_{satellite}", cfg["satellite"][satellite])
    if changed:
        if change_area_sq_m:
            step = next((s for s in cfg["change_area"] if change_area_sq_m >= s["at_least_sq_m"]), None)
            if step:
                add("change_area", step["points"], area_sq_m=round(float(change_area_sq_m)))
        if first_changed and cutoff:
            after = first_changed >= cutoff
            add("change_after_cutoff" if after else "change_before_cutoff",
                cfg["change_after_cutoff"] if after else cfg["change_before_cutoff"], cutoff=cutoff.isoformat())
    if reported_place:
        add("reported_place", cfg["reported_place"])
    elif zone in cfg["zone"]:
        add(f"zone_{zone}", cfg["zone"][zone])
        if cfg["zone"][zone] > 0 and not confirmed_boundary:
            add("boundary_unconfirmed", -round(cfg["zone"][zone] * cfg["boundary_unconfirmed_share"]))
    if what and not detected:
        add("reported", cfg["reported"].get(what, cfg["reported"]["other"]), what=what)
    if more_reports > 0:
        c = cfg["corroboration"]
        add("citizen_reports" if detected else "corroboration", min(c["max"], c["per_report"] * more_reports), count=more_reports)
    if photos:
        add("photos", cfg["photos"])
    if permit_or_work:
        add("permit_or_work", cfg["permit_or_work"])
    if repeat_false_reports:
        add("repeat_false_reports", cfg["repeat_false_reports"])
    total = max(0.0, min(100.0, float(sum(f["points"] for f in factors))))
    band = "high" if total >= cfg["bands"]["high"] else "medium" if total >= cfg["bands"]["medium"] else "low"

    cc = cfg["confidence"]
    sure: list[dict] = []
    checks = (
        ("satellite_answer", detected or satellite in ("change_found", "no_change")),
        ("radar", detected and sensor_basis == "optical_and_radar"),
        ("detector", detected and detector_confidence is not None and float(detector_confidence) >= cc["detector_min"]),
        ("confirmed_boundary", confirmed_boundary and not reported_place),
        ("photos", photos),
        ("corroborated", more_reports > 0),
    )
    for key, on in checks:
        if on:
            sure.append({"key": key, "points": cc[key]})
    n = sum(f["points"] for f in sure)
    confidence = "high" if n >= cc["levels"]["high"] else "medium" if n >= cc["levels"]["medium"] else "low"
    return {"score": round(total, 1), "band": band, "confidence": confidence, "factors": factors, "confidence_factors": sure,
            "rule_version": cfg["version"]}
