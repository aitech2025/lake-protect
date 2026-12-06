"""The check of a field report against its incident (DECISIONS.md D-087). Rule-based and explainable.

A triage aid for the officials who act on a field report: how far the report can be relied on as
evidence. Every point comes from rules/field_check.yaml and is listed beside the score, and every point
that needs a look is named in `attention`. It is never a finding, and it does not judge the place.
"""
from __future__ import annotations

from pathlib import Path

import yaml

PATH = Path(__file__).with_name("field_check.yaml")
OUTCOMES = ("confirmed", "false_alarm", "cannot_access")
SATELLITE = ("change", "no_change", "unknown")


def file_rules() -> dict:
    return yaml.safe_load(PATH.read_text(encoding="utf-8"))


def rules(db=None) -> dict:
    """The rules in force: the admin's newest version kept in the app (D-091), else the file."""
    from app.rules import store

    return store.body(db, "field_check") or file_rules()


def score(*, outcome: str, gps: bool, distance_m: float | None = None, gps_accuracy_m: float | None = None, photos: int = 0,
          photo_hours: list[float] | None = None, photo_distances_m: list[float] | None = None, photos_reused: int = 0,
          visit_before_assignment: bool = False, report_delay_days: float = 0.0, findings_words: int = 0,
          satellite: str = "unknown", satellite_strong: bool = False, satellite_basis: str | None = None,
          earlier_differs: bool = False, cfg: dict | None = None) -> dict:
    """The score (0 to 100), its band, each factor with its points, and what needs a look.

    `photo_hours`: for each photo that carried its own time, the hours between it and the visit.
    `photo_distances_m`: for each photo that carried its own position, its distance from the outline.
    `satellite`: "change" (the satellite saw one), "no_change" (clear looks saw none) or "unknown"."""
    if outcome not in OUTCOMES:
        raise ValueError(f"Unknown field outcome {outcome}")
    if satellite not in SATELLITE:
        raise ValueError(f"Unknown satellite evidence {satellite}")
    cfg = cfg or rules()
    factors: list[dict] = []
    attention: list[dict] = []

    def add(key: str, points: float, **detail) -> None:
        if points:
            factors.append({"key": key, "points": points, **detail})

    def look(key: str, **detail) -> None:
        attention.append({"key": key, **detail})

    add("base", cfg["base"])

    # Was the visit at the place?
    loc = cfg["location"]
    if not gps:
        add("no_gps", loc["no_gps"])
        look("no_gps")
    elif distance_m is not None:
        step = next((s for s in loc["distance"] if distance_m <= s["within_m"]), None)
        if step:
            add("distance", step["points"], distance_m=round(distance_m), within_m=step["within_m"])
        else:
            add("far", loc["far"], distance_m=round(distance_m))
            look("far", distance_m=round(distance_m))
    if gps and gps_accuracy_m is not None:
        if gps_accuracy_m <= loc["accuracy_good_m"]:
            add("accuracy_good", loc["accuracy_good"], accuracy_m=round(gps_accuracy_m))
        elif gps_accuracy_m > loc["accuracy_poor_m"]:
            add("accuracy_poor", loc["accuracy_poor"], accuracy_m=round(gps_accuracy_m))
            look("accuracy_poor", accuracy_m=round(gps_accuracy_m))

    # Do the photos belong to this visit?
    ph = cfg["photos"]
    if photos <= 0:
        add("no_photos", ph["none"])
        look("no_photos")
    else:
        add("photos", ph["one"] if photos == 1 else ph["two_or_more"], count=photos)
    hours = [h for h in (photo_hours or []) if h is not None]
    if hours:
        far = [h for h in hours if h > ph["taken_far_hours"]]
        if far:
            add("photo_taken_far", ph["taken_far"], count=len(far), hours=round(max(far)))
            look("photo_taken_far", count=len(far), hours=round(max(far)))
        elif any(h <= ph["taken_near_hours"] for h in hours):
            add("photo_taken_near", ph["taken_near"], hours=ph["taken_near_hours"])
    dists = [d for d in (photo_distances_m or []) if d is not None]
    if dists:
        far = [d for d in dists if d > ph["located_far_m"]]
        if far:
            add("photo_located_far", ph["located_far"], count=len(far), distance_m=round(max(far)))
            look("photo_located_far", count=len(far), distance_m=round(max(far)))
        elif any(d <= ph["located_near_m"] for d in dists):
            add("photo_located_near", ph["located_near"], within_m=ph["located_near_m"])
    if photos_reused > 0:
        add("photo_reused", ph["reused"], count=photos_reused)
        look("photo_reused", count=photos_reused)

    # When
    tm = cfg["timing"]
    if visit_before_assignment:
        add("visit_before_assignment", tm["visit_before_assignment"])
        look("visit_before_assignment")
    if report_delay_days > tm["late_report_days"]:
        add("late_report", tm["late_report"], days=round(report_delay_days))
        look("late_report", days=round(report_delay_days))

    # How much the officer wrote
    fd = cfg["findings"]
    if findings_words >= fd["detailed_words"]:
        add("detailed", fd["detailed"], words=findings_words)
    elif findings_words < fd["brief_words"]:
        add("brief", fd["brief"], words=findings_words)
        look("brief", words=findings_words)

    # Does it sit with what the satellite saw?
    sat = cfg["satellite"]
    if outcome == "confirmed" and satellite == "change":
        add("agrees_change", sat["agrees"], basis=satellite_basis)
    elif outcome == "false_alarm" and satellite == "no_change":
        add("agrees_no_change", sat["agrees"], basis=satellite_basis)
    elif outcome == "false_alarm" and satellite == "change":
        key = "disagrees_strong" if satellite_strong else "disagrees"
        add(key, sat[key], basis=satellite_basis)
        look(key, basis=satellite_basis)
    if earlier_differs:
        add("earlier_report_differs", cfg["earlier_report_differs"])
        look("earlier_report_differs")

    total = max(0.0, min(100.0, float(sum(f["points"] for f in factors))))
    if outcome == "cannot_access":
        total = min(total, float(cfg["cannot_access_max"]))
        look("cannot_access")
    band = "high" if total >= cfg["bands"]["high"] else "medium" if total >= cfg["bands"]["medium"] else "low"
    return {"score": round(total, 1), "band": band, "factors": factors, "attention": attention, "rule_version": cfg["version"]}
