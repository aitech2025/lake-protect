"""D-087: the incident's outline on every picture, and the temporal analysis of what each clear look shows
inside it and around it. Synthetic bands on a synthetic grid; nothing is read from a catalogue."""
import datetime as dt
from types import SimpleNamespace

import numpy as np
from shapely.geometry import box

from lake_protect import series
from lake_protect.aoi import Grid
from lake_protect.indices import MASKED

# A 10 m grid 2 km across in UTM 44N, west edge and north edge on the pixel lattice.
GRID = Grid("EPSG:32644", 300_000.0, 1_600_000.0, 200, 200, 10.0)
CENTRE = (301_000.0, 1_599_000.0)

WATER = {"blue": 0.08, "green": 0.10, "red": 0.05, "nir": 0.03, "swir16": 0.02}
VEG = {"blue": 0.04, "green": 0.08, "red": 0.05, "nir": 0.40, "swir16": 0.15}
BARE = {"blue": 0.10, "green": 0.14, "red": 0.20, "nir": 0.22, "swir16": 0.35}


def square(side_m: float, at=CENTRE):
    x, y = at
    return box(x - side_m / 2, y - side_m / 2, x + side_m / 2, y + side_m / 2)


def bands_where(inside: np.ndarray, inner: dict, outer: dict, shape=(GRID.height, GRID.width)) -> dict:
    return {k: np.where(inside, inner[k], outer[k]).astype("float32") * np.ones(shape, "float32") for k in inner}


def look(date: str, cover: dict, around: dict | None = None) -> dict:
    return {"date": date, "scene_id": f"S2-{date}", "clear_pct": 100.0, "cover": cover, "inside": {}, "around_cover": around or {}, "around": {}}


def test_the_outline_comes_from_the_api_in_utm_or_not_at_all():
    assert series.change_of({}) is None and series.change_of({"change": {"geometry": None}}) is None
    item = {"change": {"geometry": {"type": "Polygon", "coordinates": [[[78.4, 17.4], [78.401, 17.4], [78.401, 17.401], [78.4, 17.401], [78.4, 17.4]]]},
                       "kind": "reported_spot", "last_clear_at": "2026-05-01"}}
    c = series.change_of(item)
    assert c["kind"] == "reported_spot" and c["last_clear_at"] == "2026-05-01"
    assert 10_000 < c["utm"].area < 13_000  # about 106 m by 110 m, in metres


def test_pictures_are_centred_on_the_change_on_the_places_own_pixels():
    aoi = SimpleNamespace(grid=GRID)
    small = series.focus_grid(aoi, square(40))
    assert small.width == small.height == 100  # at least 1 km across
    w, s, e, n = small.bounds
    assert abs((w + e) / 2 - CENTRE[0]) <= 10 and abs((s + n) / 2 - CENTRE[1]) <= 10
    assert small.x0 % GRID.res == 0 and small.y0 % GRID.res == 0  # every date lands on the same pixels
    large = series.focus_grid(aoi, square(1_500))
    assert large.width * large.res == series.FOCUS_MAX_M  # four times the change, but never more than 4 km


def test_the_outline_and_the_ground_around_it_are_kept_apart():
    spot, around = series.spot_masks(square(40), GRID)
    assert 12 <= spot.sum() <= 25  # 40 m by 40 m on 10 m pixels
    assert not (spot & around).any()
    # The ring starts 20 m out: no pixel next to the outline is counted as "around".
    rows, cols = np.nonzero(spot)
    assert not around[rows.min() - 1, cols.min()] and around.sum() > 10 * spot.sum()
    # A spot smaller than a pixel still has a pixel.
    tiny, _ = series.spot_masks(square(3), GRID)
    assert tiny.sum() >= 1


def test_one_look_gives_the_land_cover_inside_and_around():
    spot, around = series.spot_masks(square(60), GRID)
    clear = np.ones((GRID.height, GRID.width), bool)
    figures = series.look_figures(bands_where(spot, BARE, VEG), clear, spot, around)
    assert figures["cover"] == {"bare": 1.0} and figures["around_cover"] == {"vegetation": 1.0}
    assert figures["clear_pct"] == 100.0
    assert figures["inside"]["ndvi"] < 0.2 < 0.4 < figures["around"]["ndvi"]
    water = series.look_figures(bands_where(spot, WATER, VEG), clear, spot, around)
    assert water["cover"] == {"water": 1.0} and water["inside"]["mndwi"] > 0


def test_a_look_with_the_outline_under_cloud_is_left_out_never_read_as_no_change():
    spot, around = series.spot_masks(square(60), GRID)
    clear = np.ones((GRID.height, GRID.width), bool)
    rows, cols = np.nonzero(spot)
    clear[rows[: int(0.6 * len(rows))], cols[: int(0.6 * len(cols))]] = False  # 60% of the outline under cloud
    assert series.look_figures(bands_where(spot, BARE, VEG), clear, spot, around) is None
    # The ground around is described only when enough of it is clear.
    clear = np.ones((GRID.height, GRID.width), bool)
    clear[around] = False
    figures = series.look_figures(bands_where(spot, BARE, VEG), clear, spot, around)
    assert figures["cover"] == {"bare": 1.0} and figures["around_cover"] == {} and figures["around"] == {}
    assert MASKED == 0  # the masked class is the one _cover leaves out


def test_the_summary_says_when_the_cover_changed_and_held():
    points = [look("2026-01-05", {"water": 0.9, "other": 0.1}), look("2026-02-04", {"water": 0.8, "bare": 0.2}),
              look("2026-03-06", {"bare": 0.7, "water": 0.3}, {"vegetation": 1.0}), look("2026-04-05", {"bare": 1.0}, {"vegetation": 1.0})]
    s = series.summarise(points)
    assert s["looks"] == 4 and s["start"] == {"date": "2026-01-05", "cover": "water", "share": 0.9}
    assert s["change"] == {"from_cover": "water", "to_cover": "bare", "last_before": "2026-02-04", "since": "2026-03-06", "looks_since": 2}
    assert s["around_start"] == s["around_latest"] == "vegetation"


def test_the_summary_of_a_place_that_did_not_change_or_was_never_seen():
    same = series.summarise([look("2026-01-05", {"vegetation": 0.6, "bare": 0.4}), look("2026-02-04", {"vegetation": 0.7, "bare": 0.3})])
    assert same["change"] is None and same["latest"]["cover"] == "vegetation" and same["around_start"] is None
    # A change back to the first cover is no change from start to latest.
    back = series.summarise([look("2026-01-05", {"water": 1.0}), look("2026-02-04", {"bare": 1.0}), look("2026-03-06", {"water": 1.0})])
    assert back["change"] is None
    assert series.summarise([]) == {"looks": 0, "start": None, "latest": None, "change": None, "around_start": None, "around_latest": None}
    assert series.dominant({"bare": 0.5, "water": 0.5}) == ("bare", 0.5)  # a tie is decided the same way every time


def test_without_an_outline_there_is_no_analysis_and_a_failure_is_said(monkeypatch):
    step1 = (SimpleNamespace(grid=GRID), dt.date(2026, 9, 1), dt.date(2026, 12, 1), [], "", None)
    assert series.analysis_body({}, step1) is None  # an older API sent no outline

    def broken(*a, **k):
        raise RuntimeError("catalogue unreachable")

    monkeypatch.setattr(series, "temporal_analysis", broken)
    step1 = step1[:5] + ({"utm": square(40), "kind": "detected_change"},)
    out = series.analysis_body({}, step1, log=lambda *_: None)
    assert out["error"] == "RuntimeError: catalogue unreachable" and out["points"] == [] and out["summary"]["looks"] == 0
