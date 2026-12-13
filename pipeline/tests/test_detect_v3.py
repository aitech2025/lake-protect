"""detect-v3 (DECISIONS.md D-090): each place compared with its 2015 reference, dated by yearly looks.

Synthetic timelines only; no satellite data is read. They check the index fixes over dark water, the
registration, the timeline windows, and that a change is kept, dated, and set before or after the
cut-off, while a class that flips on a hair is not a change."""
import datetime as dt
from types import SimpleNamespace

import numpy as np

from lake_protect import since
from lake_protect.indices import BARE, VEG, WATER, classify, index_stack, mndwi
from lake_protect.rules import rule_version, rules

H = W = 24
CUTOFF = dt.date(2024, 7, 19)

WATER_PX = {"blue": 0.07, "green": 0.08, "red": 0.05, "nir": 0.03, "swir16": 0.02}
DARK_WATER_PX = {"blue": -0.02, "green": -0.01, "red": -0.03, "nir": -0.04, "swir16": -0.05}  # offset -0.1 over deep water
VEG_PX = {"blue": 0.04, "green": 0.08, "red": 0.05, "nir": 0.35, "swir16": 0.18}
BARE_PX = {"blue": 0.10, "green": 0.12, "red": 0.15, "nir": 0.20, "swir16": 0.28}


def bands_of(classes: np.ndarray, palette: dict, noise: float = 0.003) -> dict:
    """Bands for a class map: each pixel takes the reflectance of its class, with a little noise."""
    rng = np.random.default_rng(int(classes.sum()) % 1000)
    out = {}
    for b in ("blue", "green", "red", "nir", "swir16"):
        arr = np.zeros(classes.shape, np.float32)
        for code, px in palette.items():
            arr[classes == code] = px[b]
        out[b] = arr + rng.normal(0, noise, classes.shape).astype(np.float32)
    return out


def scene(day: dt.date):
    return SimpleNamespace(date=day, acquired_at=dt.datetime.combine(day, dt.time(5, 30), tzinfo=dt.timezone.utc), id=f"S-{day}")


def entry(kind: str, label: str, days: list[dt.date], class_maps: list[np.ndarray], palette=None, noise: float = 0.003) -> since.Entry:
    palette = palette or {WATER: WATER_PX, VEG: VEG_PX, BARE: BARE_PX}
    w = since.Window(kind, label, min(days), max(days))
    bands = [bands_of(c, palette, noise) for c in class_maps]
    clears = [np.ones((H, W), bool) for _ in class_maps]
    e = since.Entry(w, [scene(d) for d in days], [1.0] * len(days), bands, clears, [], [(0, 0)] * len(days))
    e.composite, e.clear_any = since._median(bands, clears)
    e.look_cls = [classify(b, c) for b, c in zip(bands, clears)]
    e.cls = classify(e.composite, e.clear_any)
    return e


def lake_with_fill(fill_from: int | None, block=(slice(8, 14), slice(12, 18))) -> list[since.Entry]:
    """A lake on the right half, land (vegetation) on the left; the block at the shore is water until
    `fill_from` (a year), then bare ground. None: never filled."""
    base = np.full((H, W), WATER, np.uint8)
    base[:, :12] = VEG
    filled = base.copy()
    filled[block] = BARE
    ents = [entry("reference", "Dec 2015", [dt.date(2015, 11, 21), dt.date(2015, 12, 21)], [base, base])]
    for year in range(2016, 2026):
        cls = filled if fill_from is not None and year >= fill_from else base
        ents.append(entry("year", str(year), [dt.date(year, 11, 25)], [cls]))
    now = filled if fill_from is not None else base
    ents.append(entry("current", "now", [dt.date(2026, 10, 15), dt.date(2026, 11, 5), dt.date(2026, 11, 25)], [now, now, now]))
    return ents


# --- the rules --------------------------------------------------------------------------------------

def test_the_rules_are_detect_v3_and_compare_with_late_2015():
    assert rule_version() == "detect-v4" and rules()["method"] == "since_reference"  # detect-v4 keeps v3's detection (D-092)
    ref = rules()["reference"]
    assert str(ref["start"]) == "2015-11-01" and str(ref["end"]) == "2015-12-31"
    assert str(ref["fallback_start"]) == "2016-01-01" and ref["year_months"] == [11, 12]


def test_the_timeline_is_the_reference_one_look_a_year_and_now():
    wins = since.windows(dt.date(2026, 12, 5))
    assert (wins[0].kind, wins[0].start, wins[0].end) == ("reference", dt.date(2015, 11, 1), dt.date(2015, 12, 31))
    years = [w.label for w in wins if w.kind == "year"]
    assert years == [str(y) for y in range(2016, 2026)]  # 2026's months are the current window
    assert (wins[-1].kind, wins[-1].start, wins[-1].end) == ("current", dt.date(2026, 10, 6), dt.date(2026, 12, 5))
    assert since.in_season(wins[-1]) and not since.in_season(since.Window("current", "now", dt.date(2026, 6, 1), dt.date(2026, 7, 30)))


# --- the indices ------------------------------------------------------------------------------------

def test_dark_water_with_negative_reflectance_is_water_and_ratios_stay_in_range():
    cls = np.full((4, 4), WATER, np.uint8)
    b = bands_of(cls, {WATER: DARK_WATER_PX})
    assert (classify(b, np.ones((4, 4), bool)) == WATER).all()
    idx = index_stack(b)
    for name, arr in idx.items():
        assert np.nanmin(arr) >= -1 and np.nanmax(arr) <= 1, name
    # A ratio of two tiny numbers no longer explodes: 0.001 against 0.0005 is floored, not 0.33 or -1e3.
    assert abs(float(mndwi(np.float32([0.001]), np.float32([-0.0005]))[0])) < 1e-6


def test_dim_wet_ground_is_not_bare_soil():
    """Bare soil and built-up are bright in SWIR: a dark, wet pixel is neither."""
    wet = {"blue": 0.03, "green": 0.04, "red": 0.06, "nir": 0.07, "swir16": 0.08}
    cls = classify(bands_of(np.zeros((4, 4), np.uint8), {0: wet}), np.ones((4, 4), bool))
    assert not (cls == BARE).any()


# --- registration -----------------------------------------------------------------------------------

def test_a_look_a_pixel_or_two_off_is_shifted_back_onto_now():
    rng = np.random.default_rng(7)
    ref = rng.random((40, 40)).astype(np.float32)
    moved = since._roll(ref, 1, -2, np.nan)
    valid = np.ones((40, 40), bool)
    assert since.best_shift(ref, valid, moved, np.isfinite(moved), max_px=2, min_gain=0.02) == (-1, 2)
    # Nothing to gain: no shift.
    assert since.best_shift(ref, valid, ref.copy(), valid, max_px=2, min_gain=0.02) == (0, 0)


# --- detection --------------------------------------------------------------------------------------

def detect(entries):
    aoi = np.ones((H, W), bool)
    keep, arrays, counts = since.detect_pixels(entries, aoi, CUTOFF)
    found, _ = since.patches(entries, keep, arrays, CUTOFF, 10.0)
    return found, counts


def test_a_fill_after_the_cut_off_is_found_dated_by_the_yearly_looks_and_flagged():
    found, counts = detect(lake_with_fill(2024))
    assert len(found) == 1, counts
    p = found[0]
    assert p.change_type == "soil_fill" and p.area_sq_m == 3600.0 and not p.before_baseline
    assert (p.last_clear_at, p.first_changed_at) == (dt.date(2023, 11, 25), dt.date(2024, 11, 25))
    assert "vs_reference" in p.flags and "reference_2016" not in p.flags


def test_a_fill_already_there_by_the_cut_off_is_kept_as_before_it():
    found, _ = detect(lake_with_fill(2021))
    assert len(found) == 1 and found[0].before_baseline and found[0].first_changed_at == dt.date(2021, 11, 25)


def test_no_change_and_a_class_flipping_on_a_hair_are_not_changes():
    assert detect(lake_with_fill(None))[0] == []
    # Water that only just reads as water, then only just as bare: the indices barely move.
    hair_water = {"blue": 0.10, "green": 0.14, "red": 0.12, "nir": 0.12, "swir16": 0.124}  # MNDWI about 0.06
    hair_bare = {"blue": 0.09, "green": 0.125, "red": 0.16, "nir": 0.13, "swir16": 0.135}  # MNDWI about -0.04: a drop of 0.1
    base = np.full((H, W), WATER, np.uint8)
    base[:, :12] = VEG
    now = base.copy()
    now[8:14, 12:18] = BARE
    pal_then = {WATER: WATER_PX, VEG: VEG_PX, BARE: BARE_PX, 9: hair_water}
    then = base.copy()
    then[8:14, 12:18] = 9
    ents = [entry("reference", "Dec 2015", [dt.date(2015, 11, 21), dt.date(2015, 12, 21)], [then, then], pal_then, 0.0)]
    for year in range(2016, 2026):
        ents.append(entry("year", str(year), [dt.date(year, 11, 25)], [then], pal_then, 0.0))
    pal_now = {WATER: WATER_PX, VEG: VEG_PX, BARE: hair_bare}
    ents.append(entry("current", "now", [dt.date(2026, 10, 15), dt.date(2026, 11, 5), dt.date(2026, 11, 25)], [now] * 3, pal_now, 0.0))
    assert (ents[0].cls[8:14, 12:18] == WATER).all() and (ents[-1].cls[8:14, 12:18] == BARE).all()
    found, counts = detect(ents)
    assert found == [] and counts["px_dropped_small_index_change"] > 0


def test_a_change_seen_in_one_look_of_now_only_is_not_persistent():
    ents = lake_with_fill(None)
    filled = ents[-1].look_cls[0].copy()
    cur = ents[-1]
    once = np.full((H, W), WATER, np.uint8)
    once[:, :12] = VEG
    once_filled = once.copy()
    once_filled[8:14, 12:18] = BARE
    ents[-1] = entry("current", "now", [s.date for s in cur.scenes], [once_filled, once, once])
    found, counts = detect(ents)
    assert found == [] and filled is not None


def test_the_admins_reference_dates_reach_the_rules_and_the_runs_hash():
    """D-091: the dates set on the Settings page are applied over the rule file and change rules_sha256."""
    from lake_protect.rules import rules_sha256, set_settings

    before = rules_sha256()
    try:
        lines = set_settings({"reference": {"start": "2015-12-01", "end": "2015-12-31", "fallback_start": "2016-01-01",
                                            "fallback_end": "2016-02-29"}, "version": "baseline-1"})
        assert "baseline-1" in lines[0]
        assert str(rules()["reference"]["start"]) == "2015-12-01" and str(rules()["reference"]["fallback_end"]) == "2016-02-29"
        assert rules()["reference"]["collection"] == "sentinel-2-l2a"  # the rest of the section stays the file's
        assert rules_sha256() != before
        assert since.windows(dt.date(2026, 12, 5))[0].start == dt.date(2015, 12, 1)
    finally:
        set_settings({})
    assert rules_sha256() == before and str(rules()["reference"]["start"]) == "2015-11-01"
