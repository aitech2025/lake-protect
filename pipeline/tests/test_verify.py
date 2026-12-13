"""detect-v4 verification (DECISIONS.md D-092), on synthetic look records: no satellite data is read.

They check that a lasting change is told from the place's season, the lake's level, an area-wide change and
a harvest; that a change which went back is not confirmed; the verdict table; the closer dating; and the
months the 3D scene gives each changed pixel."""
import datetime as dt

import numpy as np
import pytest

from lake_protect import scene3d, verify
from lake_protect.indices import BARE, MASKED, VEG, WATER
from lake_protect.rules import rules

H = W = 30
# Index values (ndvi, mndwi, bsi, ndbi) of each class, in hundredths, as `Record.q` holds them.
IDX = {WATER: (-30, 45, -30, -40), VEG: (60, -40, -20, -20), BARE: (12, -35, 20, 15)}


def looks(start: dt.date, end: dt.date, every: int = 15) -> list[dt.date]:
    out, d = [], start
    while d <= end:
        out.append(d)
        d += dt.timedelta(days=every)
    return out


def record(dates: list[dt.date], class_at) -> verify.Record:
    """class_at(date) -> (H, W) class map."""
    cls = np.stack([class_at(d) for d in dates]).astype(np.uint8)
    q = np.full((len(dates), 4, H, W), verify.NAN_Q, np.int8)
    for code, vals in IDX.items():
        for i, v in enumerate(vals):
            q[:, i][cls == code] = v
    return verify.Record(list(dates), [f"S-{d}" for d in dates], cls, q, [])


def block(r0=10, r1=16, c0=10, c1=16) -> np.ndarray:
    m = np.zeros((H, W), bool)
    m[r0:r1, c0:c1] = True
    return m


AS_OF = dt.date(2026, 12, 6)
LAST_CLEAR = dt.date(2025, 12, 13)
DATES = looks(dt.date(2021, 11, 1), AS_OF)


def test_the_rule_file_has_verification_and_detect_v4():
    assert rules()["rule_version"] == "detect-v4"
    v = rules()["verification"]
    assert v["enabled"] and v["version"] == "verify-v1"
    assert v["break"]["z"] == 3.0 and v["break"]["min_run"] == 4


def test_robust_fit_recovers_the_season_and_ignores_a_bad_look():
    t = np.linspace(0, 4, 100)
    y = 0.3 + 0.2 * np.cos(2 * np.pi * t) + 0.1 * np.sin(4 * np.pi * t)
    y[37] = -0.9  # a hazy look the cloud mask missed
    beta, sigma = verify.robust_fit(t, y, 2)
    assert abs(beta[0] - 0.3) < 0.01 and abs(beta[1] - 0.2) < 0.01 and sigma < 0.01


def lake_filled_at(when: dt.date):
    """Water everywhere in the middle; the block filled (bare) from `when`."""
    def at(d):
        m = np.full((H, W), VEG, np.uint8)
        m[5:25, 5:25] = WATER
        if d >= when:
            m[block()] = BARE
        return m
    return at


def test_a_lasting_fill_is_a_break_dated_closely():
    rec = record(DATES, lake_filled_at(dt.date(2026, 9, 20)))
    out = verify.break_test(rec, block(), "soil_fill", WATER, LAST_CLEAR, AS_OF, dt.date(2026, 10, 9))
    assert out["outcome"] == "supports", out
    assert out["index"] == "mndwi" and out["run"] >= 4
    assert dt.date.fromisoformat(out["break_at"]) >= dt.date(2026, 9, 20)
    assert dt.date.fromisoformat(out["last_normal_at"]) < dt.date(2026, 9, 20)


def test_a_field_bare_every_dry_season_is_as_usual_for_its_season():
    def crop(d):
        m = np.full((H, W), VEG, np.uint8)
        if d.month in (3, 4, 5, 10, 11):  # harvested and ploughed, every year
            m[block()] = BARE
        return m
    rec = record(DATES, crop)
    out = verify.break_test(rec, block(), "clearing", VEG, LAST_CLEAR, AS_OF, dt.date(2026, 10, 9))
    assert out["outcome"] == "against" and out["why"] == "as_usual_for_season", out


def test_a_change_that_went_back_is_not_confirmed():
    def back_and_forth(d):
        m = lake_filled_at(dt.date(2025, 11, 1))(d)
        if dt.date(2026, 7, 1) <= d <= dt.date(2026, 8, 31):  # water came back in the monsoon
            m[block()] = WATER
        return m
    rec = record(DATES, back_and_forth)
    out = verify.break_test(rec, block(), "soil_fill", WATER, dt.date(2024, 12, 13), AS_OF, dt.date(2025, 11, 13))
    assert out["outcome"] == "cannot_say" and out["why"] == "returned" and out["blocks"], out


def lake_level(fill: bool, low_now: bool, dry_now: bool = False):
    """A lake whose water fills from the west edge eastwards with its level (a bathtub); the block lies in its
    deeper part. Levels: high in November, low in May. `fill`: the block dry from Oct 2026 though the lake is
    as high as before. `low_now`: the lake lower in late 2026 than in earlier Novembers, the block's side bare."""
    def at(d):
        m = np.full((H, W), VEG, np.uint8)
        width = 20 if d.month in (10, 11, 12, 1) else 10 if d.month in (2, 3) else 12 if d.month in (6, 7, 8, 9) else 8
        if d >= dt.date(2026, 10, 1) and low_now:
            width = 0 if dry_now else 9
        m[5:25, 5:5 + width] = WATER
        if d >= dt.date(2026, 10, 1) and fill:
            m[block(10, 16, 9, 13)] = BARE
        return m
    return at


def primary() -> np.ndarray:
    m = np.zeros((H, W), bool)
    m[5:25, 5:25] = True
    return m


def lake_outside(mask) -> np.ndarray:
    from scipy import ndimage

    return primary() & ~ndimage.binary_dilation(mask, np.ones((3, 3), bool))


def test_water_level_tells_fill_from_a_low_lake():
    spot = block(10, 16, 9, 13)
    filled = record(DATES, lake_level(fill=True, low_now=False))
    out = verify.water_level_test(filled, spot, lake_outside(spot), primary(), LAST_CLEAR, AS_OF)
    assert out["outcome"] == "supports", out
    low = record(DATES, lake_level(fill=False, low_now=True))
    spot_low = block(10, 16, 14, 18)  # on the shore the low lake laid bare
    out = verify.water_level_test(low, spot_low, lake_outside(spot_low), primary(), LAST_CLEAR, AS_OF)
    assert out["outcome"] == "against" and out["why"] == "lake_level", out


def test_a_dry_lake_cannot_tell_fill_from_its_bed():
    spot = block(10, 16, 9, 13)
    rec = record(DATES, lake_level(fill=False, low_now=True, dry_now=True))
    out = verify.water_level_test(rec, spot, lake_outside(spot), primary(), LAST_CLEAR, AS_OF)
    assert out["outcome"] == "cannot_say" and out["why"] == "lake_dry" and out["blocks"]


def test_the_ground_around_tells_a_place_from_the_whole_area():
    spot = block()
    ring = verify.ring_of(spot, np.zeros((H, W), bool), np.ones((H, W), bool), 10.0)

    def area(all_of_it: bool):
        def at(d):
            m = np.full((H, W), VEG, np.uint8)
            if d >= dt.date(2026, 9, 20):
                if all_of_it:
                    m[:, :] = BARE
                else:
                    m[spot] = BARE
            return m
        return at
    for whole, expected in ((False, "supports"), (True, "against")):
        rec = record(DATES, area(whole))
        same = verify.same_ground(rec, ring, "clearing", LAST_CLEAR)
        out = verify.local_test(rec, spot, same, "clearing", VEG, LAST_CLEAR, AS_OF)
        assert out["outcome"] == expected, (whole, out)


def test_land_use_names_a_cropped_field():
    spot = block()
    lu = {y: np.where(spot, 5.0, 2.0) for y in range(2017, 2024)}
    assert verify.land_use_test(lu, spot, "clearing")["outcome"] == "against"
    lu = {y: np.where(spot, 2.0, 5.0) for y in range(2017, 2024)}
    assert verify.land_use_test(lu, spot, "clearing")["outcome"] == "supports"
    assert verify.land_use_test({}, spot, "clearing")["outcome"] == "cannot_say"


def test_water_history():
    spot = block()
    occ = np.where(spot, 60.0, 0.0)
    assert verify.water_history_test(occ, spot, 3600)["outcome"] == "supports"
    assert verify.water_history_test(np.zeros((H, W)), spot, 3600)["outcome"] == "against"
    assert verify.water_history_test(None, spot, 3600)["outcome"] == "cannot_say"


S, A, C = "supports", "against", "cannot_say"


@pytest.mark.parametrize("change_type, lines, expected", [
    # fill: radar and the water record show only that water became land; the water level must tell it apart
    ("soil_fill", {"break": S, "water_level": S, "local": C, "radar": S}, ("confirmed", "radar")),
    ("soil_fill", {"break": S, "water_level": S, "local": C, "radar": C}, ("supported", "water_level")),
    ("soil_fill", {"break": S, "water_level": C, "local": C, "radar": S, "water_history": S}, ("unconfirmed", "not_told_apart")),
    ("soil_fill", {"break": S, "water_level": A, "radar": S}, ("unconfirmed", "conflict")),
    ("soil_fill", {"break": S, "water_level": S, "local": A, "radar": S}, ("unconfirmed", "local")),
    ("clearing", {"break": A, "local": S}, ("explained", "break")),
    ("building", {"break": A, "local": C, "radar": S}, ("unconfirmed", "conflict")),  # radar disagrees: held, not explained
    ("soil_fill", {"break": S, "water_level": A, "radar": C}, ("explained", "water_level")),
    ("clearing", {"break": S, "local": S, "land_use": A}, ("explained", "land_use")),
    ("clearing", {"break": S, "local": S, "land_use": C, "radar": S}, ("confirmed", "radar")),
    ("clearing", {"break": C, "local": S, "radar": S}, ("unconfirmed", "break")),
    ("building", {"break": S, "local": C, "radar": S}, ("confirmed", "radar")),
    ("building", {"break": S, "local": C, "radar": C}, ("unconfirmed", "not_told_apart")),
])
def test_the_verdict(change_type, lines, expected):
    full = {k: {"outcome": v, "z_median": 4.0} for k, v in lines.items()}
    assert verify.verdict(full, change_type) == expected


def test_a_blocking_line_holds_the_verdict():
    lines = {"break": {"outcome": S}, "water_level": {"outcome": C, "why": "lake_dry", "blocks": True}, "radar": {"outcome": S}}
    assert verify.verdict(lines, "soil_fill") == ("unconfirmed", "water_level")


def test_a_strong_break_outweighs_a_field_label():
    lines = {"break": {"outcome": S, "z_median": 9.0}, "local": {"outcome": S}, "land_use": {"outcome": A}}
    assert verify.verdict(lines, "clearing")[0] == "unconfirmed"  # the field label no longer explains it, but is against


def test_apply_dates_closely_and_flags():
    cand = {"flags": ["vs_reference", "built_without_radar"], "last_clear_at": "2025-12-13", "first_changed_at": "2026-10-09",
            "sensor_basis": "optical_only", "observations": []}
    ev = {"verdict": "confirmed", "reason": "radar", "lines": {"radar": {"outcome": S}},
          "dated": {"applied": True, "last_clear_at": "2026-09-04", "first_changed_at": "2026-09-19"}}
    verify.apply(cand, {"verification": ev, "radar_after": []}, baseline=dt.date(2024, 7, 19))
    assert cand["first_changed_at"] == "2026-09-19" and cand["last_clear_at"] == "2026-09-04"
    assert cand["before_baseline"] is False
    assert {"verified_confirmed", "dated_by_record", "radar_confirmed"} <= set(cand["flags"]) and "built_without_radar" not in cand["flags"]
    assert cand["sensor_basis"] == "optical_and_radar" and cand["verification"] is ev


def test_choose_looks_takes_two_a_month_and_every_recent_look():
    from types import SimpleNamespace

    days = looks(dt.date(2025, 1, 1), AS_OF, every=5)
    scenes = [SimpleNamespace(date=d, cloud_pct=(i * 37) % 100, id=f"S{i}") for i, d in enumerate(days)]
    binned, recent = verify.choose_looks(scenes, dt.date(2025, 1, 1), AS_OF)
    assert all(len(b) <= 2 for b in binned) and all(b[0].cloud_pct <= b[-1].cloud_pct for b in binned)
    assert len(binned) == 2 * 20 + 1  # Jan 2025 to Aug 2026, two half months each, and 1-6 Sep before the last 90 days
    assert all((AS_OF - s.date).days <= 90 for s in recent) and len(recent) == 18


def test_the_3d_scene_gives_each_changed_pixel_its_month():
    spot = block(10, 12, 10, 12)

    def at(d):
        m = np.full((H, W), WATER, np.uint8)
        if d >= dt.date(2026, 3, 10):
            m[10:12, 10:11] = BARE
        if d >= dt.date(2026, 9, 20):
            m[10:12, 11:12] = BARE
        if d == dt.date(2026, 11, 2):
            m[spot] = MASKED  # a cloudy look does not break a run
        return m
    rec = record(DATES, at)
    codes = scene3d.change_months(rec, spot, (WATER,))
    months = sorted(set(int(c) for c in codes))
    assert len(codes) == 4 and months[0] >= scene3d.month_code(dt.date(2026, 3, 1)) and months[-1] >= scene3d.month_code(dt.date(2026, 9, 1))
    assert scene3d.month_code(dt.date(2015, 1, 5)) == 1
