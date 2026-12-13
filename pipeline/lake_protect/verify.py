"""detect-v4: every change the screen finds is tested against independent evidence before it may open an
incident (DECISIONS.md D-092).

detect-v3 (since.py) compares each place with its late-2015 reference and dates a change with one look a
year in November and December. That finds change, but one look a year cannot tell it from the season: on
the screen of 6 Dec 2026, 35 of the 36 open land fill incidents and 101 of the 128 clearings were first
seen in the last 60 days. A lake lower than in earlier Novembers exposes its bed at the shore; a field
harvested earlier than usual is bare in November.

Verification reads the place's whole image record, from four years before the change (the clearest look of
each half month, and every look of the last 90 days), and asks up to six questions. Each is answered
"supports", "against" or "cannot say", with its figures:

1. **A break from its own seasons** (`break`, every change). A model of the place's usual year (a mean and
   two harmonics, fitted robustly to the looks before the change, as in continuous change detection,
   CCDC) predicts each later look. The change is a break when the latest looks, four or more in a row over
   20 days or more, lie beyond three robust standard deviations of the model, in the change's direction and
   by the rule file's margin. When the recent looks sit within the usual range of the season, it is not.
2. **The water level** (`water_level`, land fill). The lake's own water, outside the change, measures its
   level in each look. A spot under water in earlier looks when the lake was as low as now or lower, and
   dry now, has been raised. A spot dry in earlier looks when the lake was as full as now or fuller lies
   above the water at this level: the lake's level, not fill.
3. **The ground around** (`local`, every change): the same index 20 to 120 m out, on ground that was the
   same kind (water for fill, vegetation for clearing). When it moved as much, it is the season or the whole
   area, not this place.
4. **Radar** (`radar`, Sentinel-1, through cloud and independent of the optical bands): VV up for fill and
   building (open water is dark, fill and walls bright), VH down for clearing and levelling (vegetation's
   volume scattering gone); more than the ground around, and against the same months a year before.
5. **38 years of water** (`water_history`, land fill): the JRC Global Surface Water occurrence, from every
   Landsat look 1984 to 2021. A spot that was water in a quarter of the months or more was part of the lake.
6. **Land use** (`land_use`, clearing and levelling): Impact Observatory's annual 10 m land use, 2017 to
   2023. A field cropped in most years is bare after every harvest.

The verdict:
- `confirmed`: a break; a line that rules out the change's natural look-alike agrees (DISCRIMINATING: for
  fill the water level or the ground around, for clearing the ground around or land use, for building
  radar); an independent source (radar, the water record or land use) agrees; nothing is against it.
- `supported`: as confirmed, without an independent source.
- `explained`: no break from the season, the lake's level, or a cropped field accounts for it.
- `unconfirmed`: anything else: too new, too few clear looks, or evidence both ways.

The API opens an incident only for `confirmed` and `supported` (api/app/rules/config.yaml); the others are
kept as withheld, and every later screen tests them again, so a change that lasts is confirmed as its looks
add up. A change that cannot be verified at all (no internet, a source down) is `not_run` and goes on as
before, flagged, so an outage never hides a change.

Verification also dates a confirmed break more closely: the last look before it and the first look of it,
used when they sit inside the yearly looks' bracket.

Imagery reports physical change only; nothing here is a legal finding.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from lake_protect.aoi import AssetAOI, Grid, rasterize, to_utm
from lake_protect.indices import BARE, BUILT, MASKED, OTHER, VEG, WATER, classify, index_stack
from lake_protect.rules import cache_dir, configure_gdal, rules

EPOCH = dt.date(2015, 1, 1)
INDICES = ("ndvi", "mndwi", "bsi", "ndbi")
NAN_Q = -128
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"

# The old state of each change, as a family of land classes (as since.OLD_FAMILY, by name).
OLD_FAMILY = {"soil_fill": (WATER,), "clearing": (VEG,), "levelling": (OTHER,), "building": (WATER, VEG, BARE, OTHER)}
# Sources that are independent of the Sentinel-2 record the break is measured on.
INDEPENDENT = ("radar", "water_history", "land_use")
# The lines that rule out each change's natural look-alike; one of them must support it. Radar and the water
# record show only that water became land, which a lake that is low also does: they confirm a fill only
# once the water level or the ground around has told it from the lake's level.
DISCRIMINATING = {
    "soil_fill": ("water_level", "local"),   # not the lake's level, not the whole shore
    "clearing": ("local", "land_use"),       # not the season or a harvest over the whole area
    "levelling": ("local", "land_use"),
    "building": ("radar", "local"),          # not bare ground, which Sentinel-2 confuses with built-up
}
SUPPORTS, AGAINST, CANNOT = "supports", "against", "cannot_say"


def cfg() -> dict:
    return rules()["verification"]


def enabled() -> bool:
    return bool(rules().get("verification", {}).get("enabled", False))


def measure(change_type: str, old_class: int) -> tuple[str, int, float]:
    """The index that measures a change, its direction (+1 up, -1 down) and the rule file's margin (D-090)."""
    m = rules()["magnitude"]
    if change_type == "soil_fill":
        return "mndwi", -1, m["soil_fill_mndwi_drop"]
    if change_type == "clearing":
        return "ndvi", -1, m["clearing_ndvi_drop"]
    if change_type == "levelling":
        return "bsi", 1, m["levelling_bsi_rise"]
    if old_class == VEG:
        return "ndvi", -1, m["building_ndvi_drop_from_veg"]
    return "ndbi", 1, m["building_ndbi_rise"]


def years(d: dt.date | np.ndarray) -> float | np.ndarray:
    if isinstance(d, np.ndarray):
        return d / 365.25
    return (d - EPOCH).days / 365.25


# --- the look record ---------------------------------------------------------------------------------


@dataclass
class Record:
    """The place's looks on its own grid, oldest first: land class per pixel and the four indices
    (quantised to hundredths, NAN_Q where not clear)."""
    dates: list[dt.date]
    scene_ids: list[str]
    cls: np.ndarray  # (n, H, W) uint8
    q: np.ndarray  # (n, 4, H, W) int8, INDICES order
    scenes: list | None = None

    @property
    def n(self) -> int:
        return len(self.dates)

    def index(self, name: str, mask: np.ndarray) -> np.ndarray:
        """(n, k) float32 values of an index over the pixels of mask, NaN where not clear."""
        v = self.q[:, INDICES.index(name)][:, mask].astype(np.float32)
        v[v == NAN_Q] = np.nan
        return v / 100.0

    def classes(self, mask: np.ndarray) -> np.ndarray:
        return self.cls[:, mask]


def _features(bands: dict, clear: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    cls = classify(bands, clear)
    idx = index_stack(bands)
    ok = cls != MASKED
    q = np.full((len(INDICES),) + cls.shape, NAN_Q, np.int8)
    for i, name in enumerate(INDICES):
        v = idx[name]
        good = ok & np.isfinite(v)
        q[i][good] = np.clip(np.round(v[good] * 100), -100, 100).astype(np.int8)
    return cls, q


def _look_path(scene, grid: Grid):
    return cache_dir() / "verify" / grid.key() / f"{scene.id}.npz"


def read_look(scene, aoi: AssetAOI, as_of: dt.date) -> tuple[np.ndarray, np.ndarray] | None:
    """One look's classes and indices on the place's grid, or None when too little of the place is clear.
    Kept compact in the cache (classes and indices, not the bands), so the record of a place is read from
    the image host once."""
    from lake_protect.raster import clear_mask, read_bands, read_scl

    path = _look_path(scene, aoi.grid)
    if path.exists():
        try:
            z = np.load(path)
            if "cloudy" in z.files:
                return None
            return z["cls"], z["q"]
        except Exception:  # noqa: BLE001 - a broken cache file is read again
            pass
    try:
        clear = clear_mask(read_scl(scene, aoi.grid, as_of))
    except (RuntimeError, OSError, KeyError):
        return None
    aoi_mask = aoi.masks["aoi"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if aoi_mask.sum() == 0 or (clear & aoi_mask).sum() < cfg()["min_aoi_clear"] * aoi_mask.sum():
        np.savez_compressed(path, cloudy=np.array([1]))
        return None
    try:
        bands = read_bands(scene, aoi.grid, as_of, cache=False)
    except (RuntimeError, OSError, KeyError):
        return None
    clear &= np.all(np.stack([np.isfinite(v) for v in bands.values()]), axis=0)
    cls, q = _features(bands, clear)
    np.savez_compressed(path, cls=cls, q=q)
    return cls, q


def choose_looks(scenes: list, start: dt.date, as_of: dt.date) -> tuple[list[list], list]:
    """The looks to read: the clearest (by the scene's cloud cover) of each half month, with the next
    clearest as a second choice, and every look of the last all_looks_days."""
    recent_from = as_of - dt.timedelta(days=cfg()["all_looks_days"])
    bins: dict[tuple, list] = {}
    recent = []
    for s in scenes:
        if s.date < start or s.date > as_of:
            continue
        if s.date >= recent_from:
            recent.append(s)
        else:
            bins.setdefault((s.date.year, s.date.month, s.date.day > 15), []).append(s)
    ordered = [sorted(v, key=lambda s: (s.cloud_pct if s.cloud_pct is not None else 100, s.id))[:2] for _, v in sorted(bins.items())]
    return ordered, recent


def build_record(aoi: AssetAOI, scenes: list, start: dt.date, as_of: dt.date, log=lambda *_: None) -> Record:
    """Read the place's look record (see choose_looks), in parallel."""
    binned, recent = choose_looks(scenes, start, as_of)
    workers = int(cfg().get("workers", 12))
    got: dict[str, tuple] = {}

    def job(s):
        try:
            return s, read_look(s, aoi, as_of)
        except Exception:  # noqa: BLE001 - one look that cannot be read is left out, never read as no change
            return s, None

    first = [b[0] for b in binned] + recent
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for s, r in pool.map(job, first):
            if r is not None:
                got[s.id] = (s, r)
        second = [b[1] for b in binned if len(b) > 1 and b[0].id not in got]
        for s, r in pool.map(job, second):
            if r is not None:
                got[s.id] = (s, r)
    looks = sorted(got.values(), key=lambda sr: (sr[0].acquired_at, sr[0].id))
    # one look per date (two tiles, or the two catalogues, can hold the same date)
    seen, kept = set(), []
    for s, r in looks:
        if s.date in seen:
            continue
        seen.add(s.date)
        kept.append((s, r))
    log(f"    record {aoi.name}: {len(kept)} clear looks of {len(first) + len(binned)} chosen, {start} to {as_of}")
    if not kept:
        H, W = aoi.grid.height, aoi.grid.width
        return Record([], [], np.zeros((0, H, W), np.uint8), np.zeros((0, len(INDICES), H, W), np.int8), [])
    return Record([s.date for s, _ in kept], [s.id for s, _ in kept],
                  np.stack([r[0] for _, r in kept]), np.stack([r[1] for _, r in kept]), [s for s, _ in kept])


# --- 1. break from its own seasons -------------------------------------------------------------------


def design(t: np.ndarray, harmonics: int) -> np.ndarray:
    cols = [np.ones_like(t)]
    for k in range(1, harmonics + 1):
        cols += [np.cos(2 * np.pi * k * t), np.sin(2 * np.pi * k * t)]
    return np.stack(cols, axis=1)


def robust_fit(t: np.ndarray, y: np.ndarray, harmonics: int, iters: int = 10) -> tuple[np.ndarray, float]:
    """Mean and harmonics fitted with Tukey's biweight (iteratively reweighted least squares), so a look
    with haze or a cloud edge the mask missed does not bend the model. Returns the coefficients and the
    robust standard deviation of the residuals (1.4826 MAD)."""
    X = design(t, harmonics)
    w = np.ones(len(y))
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        sw = np.sqrt(w)
        beta, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
        r = y - X @ beta
        s = 1.4826 * np.median(np.abs(r - np.median(r)))
        if s <= 1e-9:
            break
        u = r / (4.685 * s)
        w = np.where(np.abs(u) < 1, (1 - u ** 2) ** 2, 0.0)
    r = y - X @ beta
    return beta, float(1.4826 * np.median(np.abs(r - np.median(r))))


def series(rec: Record, mask: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray]:
    """The mean of an index over the change, look by look, for the looks in which enough of it is clear:
    (indices into the record, values)."""
    v = rec.index(name, mask)
    clear = np.isfinite(v).mean(axis=1) if v.shape[1] else np.zeros(rec.n)
    keep = np.nonzero(clear >= cfg()["min_patch_clear"])[0]
    with np.errstate(all="ignore"):
        vals = np.nanmean(v[keep], axis=1) if len(keep) else np.zeros(0)
    return keep, vals


def returned_at(rec: Record, mask: np.ndarray, family, after: dt.date) -> dt.date | None:
    """The latest look after `after` in which the change was back in its old state (half of its clear
    pixels or more), or None."""
    cl = rec.classes(mask)
    clear = cl != MASKED
    cshare = clear.mean(axis=1) if cl.shape[1] else np.zeros(rec.n)
    with np.errstate(all="ignore"):
        old = (np.isin(cl, family) & clear).sum(axis=1) / clear.sum(axis=1)
    hits = [i for i in range(rec.n) if rec.dates[i] > after and cshare[i] >= cfg()["min_patch_clear"] and old[i] >= 0.5]
    return rec.dates[hits[-1]] if hits else None


def break_test(rec: Record, mask: np.ndarray, change_type: str, old_class: int, last_clear: dt.date,
               as_of: dt.date, first_changed: dt.date | None = None) -> dict:
    c = cfg()["break"]
    name, direction, margin = measure(change_type, old_class)
    keep, vals = series(rec, mask, name)
    dates = [rec.dates[i] for i in keep]
    out = {"index": name, "direction": direction, "margin": margin}
    hist = [i for i, d in enumerate(dates) if d <= last_clear]
    post = [i for i, d in enumerate(dates) if d > last_clear]
    out.update(history_looks=len(hist), looks_after=len(post))
    if len(hist) < c["min_history_looks"] or (dates[hist[-1]] - dates[hist[0]]).days < c["min_history_days"]:
        return {**out, "outcome": CANNOT, "why": "little_history"}
    t = np.array([years(d) for d in dates])
    h = c["harmonics"] if len(hist) >= c["harmonics_min_looks"] else 1
    beta, sigma = robust_fit(t[hist], vals[hist], h)
    sigma = max(sigma, float(c["sigma_floor"][name]))
    expected = design(t, h) @ beta
    z = direction * (vals - expected) / sigma
    moved = direction * (vals - expected) >= margin
    anomalous = (z >= c["z"]) & moved
    out.update(harmonics=h, sigma=round(sigma, 4), z=float(c["z"]),
               series=[[d.isoformat(), round(float(v), 3), round(float(e), 3)] for d, v, e in zip(dates, vals, expected)])
    if not post:
        return {**out, "outcome": CANNOT, "why": "no_look_after"}
    run = 0
    for i in reversed(post):
        if not anomalous[i]:
            break
        run += 1
    latest = post[-1]
    out.update(observed=round(float(vals[latest]), 3), expected=round(float(expected[latest]), 3),
               z_latest=round(float(z[latest]), 2), run=run, latest_at=dates[latest].isoformat())
    if run:
        first_i = post[len(post) - run]
        out["run_days"] = (dates[latest] - dates[first_i]).days
        out["z_median"] = round(float(np.median(z[post[len(post) - run:]])), 2)
        out["break_at"] = dates[first_i].isoformat()
        out["last_normal_at"] = dates[first_i - 1].isoformat() if first_i > 0 else None
        if run >= c["min_run"] and out["run_days"] >= c["min_run_days"]:
            # A change seen by the yearly looks that went back to its old state afterwards (water again, green
            # again) is the place's cycle, or a change that did not last: the latest run alone does not confirm it.
            back = returned_at(rec, mask, OLD_FAMILY[change_type], first_changed + dt.timedelta(days=15)) if first_changed else None
            if back is not None:
                return {**out, "outcome": CANNOT, "why": "returned", "returned_at": back.isoformat(), "blocks": True}
            return {**out, "outcome": SUPPORTS}
    window = [i for i in post if (as_of - dates[i]).days <= c["normal_window_days"]]
    if len(window) >= c["normal_min_looks"] and anomalous[window].mean() <= c["normal_max_anomalous"]:
        return {**out, "outcome": AGAINST, "why": "as_usual_for_season", "window_looks": len(window),
                "window_anomalous": int(anomalous[window].sum())}
    return {**out, "outcome": CANNOT, "why": "too_new" if run else "no_lasting_break"}


# --- 2. water level (land fill) ------------------------------------------------------------------------


def lake_levels(rec: Record, lake: np.ndarray) -> np.ndarray:
    """The share of the lake's clear pixels that are water, per look (NaN when too little is clear)."""
    c = cfg()["water_level"]
    if lake.sum() < c["min_lake_px"]:
        return np.full(rec.n, np.nan)
    cl = rec.classes(lake)
    clear = cl != MASKED
    share = clear.mean(axis=1)
    with np.errstate(all="ignore"):
        level = (cl == WATER).sum(axis=1) / clear.sum(axis=1)
    level[share < c["min_lake_clear"]] = np.nan
    return level


def water_level_test(rec: Record, mask: np.ndarray, lake: np.ndarray, primary: np.ndarray, last_clear: dt.date,
                     as_of: dt.date) -> dict:
    """`lake`: the lake's pixels outside every change, whose water measures the level; `primary`: the lake's
    whole outline, which the change must mostly lie in."""
    c = cfg()["water_level"]
    if (mask & primary).sum() < 0.5 * mask.sum():
        return {"outcome": CANNOT, "why": "not_in_lake"}
    if lake.sum() < c["min_lake_px"]:
        return {"outcome": CANNOT, "why": "little_lake_outside_change"}
    level = lake_levels(rec, lake)
    cl = rec.classes(mask)
    clear = cl != MASKED
    cshare = clear.mean(axis=1)
    with np.errstate(all="ignore"):
        wet = (cl == WATER).sum(axis=1) / clear.sum(axis=1)
    ok = np.isfinite(level) & (cshare >= cfg()["min_patch_clear"])
    recent = [i for i in range(rec.n) if ok[i] and rec.dates[i] > last_clear and (as_of - rec.dates[i]).days <= c["recent_days"]]
    hist = [i for i in range(rec.n) if ok[i] and rec.dates[i] <= last_clear]
    if not recent or len(hist) < 6:
        return {"outcome": CANNOT, "why": "few_looks", "history_looks": len(hist), "recent_looks": len(recent)}
    now = float(np.median(level[recent]))
    wet_now = float(np.median(wet[recent]))
    tol = c["level_tolerance"]
    if now <= c["dry_level"]:
        # The lake holds (almost) no water outside the change: its level cannot place the spot, and a bed
        # laid bare by a dry year cannot be told from fill.
        return {"outcome": CANNOT, "why": "lake_dry", "level_now": round(now, 3), "spot_water_now": round(wet_now, 3),
                "history_looks": len(hist), "level_percentile": round(100 * float(np.mean(level[hist] <= now)), 1), "blocks": True}
    lower = [i for i in hist if level[i] <= now + tol]
    # As full as now or a little fuller: dry there means the spot lies above the water at this level. Much fuller
    # looks say nothing about this level, so they are not counted.
    higher = [i for i in hist if now - tol <= level[i] <= now + c["near_band"]]
    wet_lower = sum(1 for i in lower if wet[i] >= c["wet_share"])
    dry_higher = sum(1 for i in higher if wet[i] < c["wet_share"])
    out = {"level_now": round(now, 3), "spot_water_now": round(wet_now, 3), "history_looks": len(hist),
           "level_percentile": round(100 * float(np.mean(level[hist] <= now)), 1),
           "looks_lower": len(lower), "wet_when_lower": wet_lower, "looks_higher": len(higher), "dry_when_higher": dry_higher}
    if wet_now >= c["wet_share"]:
        return {**out, "outcome": AGAINST, "why": "under_water_now"}
    proves = wet_lower >= c["min_wet_lower"]
    natural = dry_higher >= c["min_dry_higher"] and dry_higher >= c["dry_higher_share"] * max(1, len(higher))
    if proves and not natural:
        return {**out, "outcome": SUPPORTS}
    if natural and not proves:
        return {**out, "outcome": AGAINST, "why": "lake_level"}
    if not lower:
        return {**out, "outcome": CANNOT, "why": "record_low", "blocks": True}
    return {**out, "outcome": CANNOT, "why": "mixed" if proves and natural else "not_enough"}


# --- 3. the ground around --------------------------------------------------------------------------


def ring_of(mask: np.ndarray, others: np.ndarray, inside: np.ndarray, res: float) -> np.ndarray:
    from scipy import ndimage

    near, far = cfg()["local"]["ring_m"]
    st = np.ones((3, 3), bool)
    outer = ndimage.binary_dilation(mask, st, iterations=max(1, int(round(far / res))))
    inner = ndimage.binary_dilation(mask, st, iterations=max(1, int(round(near / res))))
    return outer & ~inner & ~others & inside


def history_majority(rec: Record, mask: np.ndarray, last_clear: dt.date) -> np.ndarray:
    """Per pixel of mask, the class it held most often before the change (MASKED when never clear)."""
    hist = [i for i, d in enumerate(rec.dates) if d <= last_clear]
    cl = rec.classes(mask)[hist] if hist else np.zeros((0, int(mask.sum())), np.uint8)
    counts = np.stack([(cl == k).sum(axis=0) for k in range(6)])
    counts[MASKED] = 0
    out = counts.argmax(axis=0).astype(np.uint8)
    out[counts.max(axis=0) == 0] = MASKED
    return out


def _doy_distance(a: int, b: int) -> int:
    d = abs(a - b) % 365
    return min(d, 365 - d)


def same_ground(rec: Record, ring: np.ndarray, change_type: str, last_clear: dt.date) -> np.ndarray:
    """The pixels of the ring that were the same kind of ground as the change before it (water for fill)."""
    maj = history_majority(rec, ring, last_clear)
    same = np.zeros_like(ring)
    same[ring] = np.isin(maj, OLD_FAMILY[change_type])
    return same


def local_test(rec: Record, mask: np.ndarray, same: np.ndarray, change_type: str, old_class: int,
               last_clear: dt.date, as_of: dt.date) -> dict:
    c = cfg()["local"]
    name, direction, margin = measure(change_type, old_class)
    if same.sum() < c["min_ring_px"]:
        return {"outcome": CANNOT, "why": "no_same_ground_around", "ring_px": int(same.sum())}
    keep_p, vp = series(rec, mask, name)
    v_r = rec.index(name, same)
    with np.errstate(all="ignore"):
        ring_clear = np.isfinite(v_r).mean(axis=1)
        vr = np.nanmean(v_r, axis=1)
    p = dict(zip(keep_p.tolist(), vp.tolist()))
    recent = [i for i in p if rec.dates[i] > last_clear and (as_of - rec.dates[i]).days <= c["recent_days"] and ring_clear[i] >= 0.3]
    if not recent:
        return {"outcome": CANNOT, "why": "no_recent_look", "ring_px": int(same.sum())}
    doy = int(np.median([rec.dates[i].timetuple().tm_yday for i in recent]))
    season = [i for i in p if rec.dates[i] <= last_clear and ring_clear[i] >= 0.3
              and _doy_distance(rec.dates[i].timetuple().tm_yday, doy) <= c["season_days"]]
    if len(season) < 2:
        return {"outcome": CANNOT, "why": "no_same_season_before", "ring_px": int(same.sum())}
    dp = direction * (np.median([p[i] for i in recent]) - np.median([p[i] for i in season]))
    dr = direction * (np.nanmedian(vr[recent]) - np.nanmedian(vr[season]))
    out = {"index": name, "change_here": round(float(direction * dp), 3), "change_around": round(float(direction * dr), 3),
           "ring_px": int(same.sum()), "recent_looks": len(recent), "season_looks": len(season)}
    if dp < margin / 2:
        return {**out, "outcome": CANNOT, "why": "small_change_here"}
    ratio = float(dr / dp)
    out["ratio"] = round(ratio, 2)
    if ratio >= c["against_min_ratio"]:
        return {**out, "outcome": AGAINST, "why": "area_wide"}
    if ratio <= c["supports_max_ratio"]:
        return {**out, "outcome": SUPPORTS}
    return {**out, "outcome": CANNOT, "why": "partly_area_wide"}


# --- 4. radar ------------------------------------------------------------------------------------------


def radar_tests(aoi: AssetAOI, items: list[dict], as_of: dt.date, log=lambda *_: None) -> None:
    """Sentinel-1 for each change, in place (`item["lines"]["radar"]`). One relative orbit (the place's most
    frequent), a per-pixel median over several dates against speckle, as radar.check_built."""
    from collections import Counter

    from lake_protect import radar

    c = cfg()["radar"]
    # Every change gets its own radar test, a building too: the screen's radar check (radar.check_built) has no
    # control for the ground around it, and a wet season raises VV over a whole area as a building does at a spot.
    todo = list(items)
    if not todo:
        return
    earliest = min(it["last_clear"] for it in todo) - dt.timedelta(days=c["before_days"] + 400)
    try:
        scenes = [s for s in radar.search(aoi.ring_ll.bounds, max(earliest, dt.date(2016, 1, 1)), as_of) if radar._covers(s, aoi)]
    except Exception as exc:  # noqa: BLE001 - radar down: cannot say
        for it in todo:
            it["lines"]["radar"] = {"outcome": CANNOT, "why": "radar_error", "error": f"{type(exc).__name__}"[:80]}
        return
    if not scenes:
        for it in todo:
            it["lines"]["radar"] = {"outcome": CANNOT, "why": "no_radar_scene"}
        return
    orbit = Counter(s.relative_orbit for s in scenes).most_common(1)[0][0]
    scenes = [s for s in scenes if s.relative_orbit == orbit]

    def window(lo: dt.date, hi: dt.date, last: int | None = None):
        sel = [s for s in scenes if lo <= s.date <= hi]
        return sel[-last:] if last else sel

    plans, needed = [], {}
    for it in todo:
        rule = c[it["change_type"]]
        lc, fc = it["last_clear"], it["first_changed"]
        before = window(lc - dt.timedelta(days=c["before_days"]), lc)
        after = window(max(fc, lc + dt.timedelta(days=1)), as_of, c["max_after_looks"])
        season = []
        if after:
            season = [s for s in window(after[0].date - dt.timedelta(days=365 + c["seasonal_pad_days"]),
                                        after[-1].date - dt.timedelta(days=365 - c["seasonal_pad_days"])) if s.date < lc]
        plans.append((it, rule, before, after, season))
        for s in before + after + season:
            needed[(s.id, rule["pol"])] = s
    with ThreadPoolExecutor(max_workers=8) as pool:
        arrays = dict(zip(needed, pool.map(lambda k: radar.read_pol(needed[k], aoi.grid, as_of, k[1]), needed)))
    for it, rule, before, after, season in plans:
        pol, direction, min_db = rule["pol"], rule["direction"], rule["min_db"]

        def med(sel):
            return radar._median([arrays[(s.id, pol)] for s in sel if arrays.get((s.id, pol)) is not None])

        b, a, z = med(before), med(after), med(season)
        out = {"pol": pol, "relative_orbit": orbit, "looks_before": len(before), "looks_after": len(after), "looks_season": len(season),
               "min_db": min_db}
        if a is None or b is None:
            it["lines"]["radar"] = {**out, "outcome": CANNOT, "why": "not_enough_radar"}
            continue
        rise = radar._rise_db(a, b, it["mask"])
        around = it["same"] if it["same"].sum() >= 10 else it["ring"]
        ring_rise = radar._rise_db(a, b, around) if around.sum() >= 10 else None
        season_rise = radar._rise_db(a, z, it["mask"]) if z is not None else None
        out.update(rise_db=rise, ring_rise_db=ring_rise, vs_last_year_db=season_rise)
        if rise is None:
            it["lines"]["radar"] = {**out, "outcome": CANNOT, "why": "not_enough_radar"}
            continue
        moved = direction * rise
        local = moved - (direction * ring_rise if ring_rise is not None else 0.0)
        seasonal_ok = season_rise is None or direction * season_rise >= min_db
        if moved >= min_db and local >= c["local_share"] * min_db and seasonal_ok:
            res = {"outcome": SUPPORTS}
        elif moved < c["no_change_db"] and it["change_type"] in ("soil_fill", "building"):
            res = {"outcome": AGAINST, "why": "radar_no_change"}
        else:
            res = {"outcome": CANNOT, "why": "radar_weak"}
        it["lines"]["radar"] = {**out, **res}
        it["radar_after"] = after[:2]
        log(f"    radar {aoi.name} {it['change_type']}: {pol} {rise} dB (around {ring_rise}, vs last year {season_rise}) -> {res['outcome']}")


# --- 5 and 6. independent records from the Planetary Computer -----------------------------------------


def _pc_items(collection: str, bbox, datetime: str | None = None) -> list[dict]:
    key = f"{collection}_{'_'.join(f'{v:.3f}' for v in bbox)}_{datetime or 'all'}"
    path = cache_dir() / "stac" / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    import pystac_client

    client = pystac_client.Client.open(PC_STAC)
    items = [i.to_dict() for i in client.search(collections=[collection], bbox=list(bbox), datetime=datetime, max_items=100).items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items), encoding="utf-8")
    return items


def _covering(items: list[dict], geom_ll) -> list[dict]:
    from shapely.geometry import shape

    return [i for i in items if shape(i["geometry"]).contains(geom_ll)]


def read_onto(href: str, grid: Grid) -> np.ndarray:
    """A raster resampled (nearest) onto the grid, as float32 with NaN for no data."""
    configure_gdal()
    import planetary_computer
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT

    with rasterio.open(planetary_computer.sign(href)) as src:
        nodata = src.nodata
        with WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.width, height=grid.height,
                       resampling=Resampling.nearest) as vrt:
            a = vrt.read(1).astype(np.float32)
    if nodata is not None:
        a[a == nodata] = np.nan
    return a


def water_history(aoi: AssetAOI) -> np.ndarray | None:
    """JRC Global Surface Water occurrence (per cent of months with water, 1984 to 2021) on the place's grid."""
    path = cache_dir() / "aux" / "jrc" / f"{aoi.grid.key()}.npz"
    if path.exists():
        return np.load(path)["a"]
    items = _covering(_pc_items(cfg()["water_history"]["collection"], aoi.ring_ll.bounds), aoi.ring_ll)
    if not items:
        return None
    a = read_onto(items[0]["assets"]["occurrence"]["href"], aoi.grid)
    a[a > 100] = np.nan
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, a=a)
    return a


def land_use(aoi: AssetAOI) -> dict[int, np.ndarray]:
    """Impact Observatory's annual land use (10 m) on the place's grid, by year."""
    c = cfg()["land_use"]
    path = cache_dir() / "aux" / "io-lulc" / f"{aoi.grid.key()}.npz"
    if path.exists():
        z = np.load(path)
        return {int(k[1:]): z[k] for k in z.files}
    dates = f"{c['first_year']}-01-01/{c['last_year']}-12-31"
    out: dict[int, np.ndarray] = {}
    for it in _covering(_pc_items(c["collection"], aoi.ring_ll.bounds, dates), aoi.ring_ll):
        year = int(str(it["properties"].get("start_datetime") or it["properties"].get("datetime"))[:4])
        if year not in out:
            out[year] = read_onto(it["assets"]["data"]["href"], aoi.grid)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **{f"y{k}": v for k, v in out.items()})
    return out


IO_NAMES = {1: "water", 2: "trees", 4: "flooded_vegetation", 5: "crops", 7: "built", 8: "bare", 11: "rangeland"}


def water_history_test(occ: np.ndarray | None, mask: np.ndarray, area: float) -> dict:
    c = cfg()["water_history"]
    if occ is None:
        return {"outcome": CANNOT, "why": "no_record"}
    v = occ[mask]
    v = v[np.isfinite(v)]
    if v.size < 0.5 * mask.sum():
        return {"outcome": CANNOT, "why": "no_record"}
    mean = float(v.mean())
    out = {"occurrence_pct": round(mean, 1), "max_pct": round(float(v.max()), 1), "years": "1984-2021"}
    if mean >= c["supports_min_occurrence"]:
        return {**out, "outcome": SUPPORTS}
    if v.max() <= c["against_max_occurrence"] and area >= c["against_min_area_sq_m"]:
        return {**out, "outcome": AGAINST, "why": "never_water"}
    return {**out, "outcome": CANNOT, "why": "seasonal_edge"}


def land_use_test(lu: dict[int, np.ndarray], mask: np.ndarray, change_type: str) -> dict:
    c = cfg()["land_use"]
    if not lu:
        return {"outcome": CANNOT, "why": "no_record"}
    by_year = {}
    for year, a in sorted(lu.items()):
        v = a[mask]
        v = v[np.isfinite(v)].astype(int)
        if v.size:
            k = int(np.bincount(v).argmax())
            by_year[str(year)] = IO_NAMES.get(k, "other")
    cropped = sum(1 for v in by_year.values() if v == "crops")
    trees = sum(1 for v in by_year.values() if v == "trees")
    out = {"years": by_year, "cropped_years": cropped, "tree_years": trees}
    if change_type in ("clearing", "levelling"):
        if cropped >= c["cropped_min_years"]:
            return {**out, "outcome": AGAINST, "why": "cropped"}
        if change_type == "clearing" and trees >= c["cropped_min_years"]:
            return {**out, "outcome": SUPPORTS, "why": "trees"}
    return {**out, "outcome": CANNOT, "why": "no_signal"}


# --- the verdict ------------------------------------------------------------------------------------


def verdict(lines: dict, change_type: str) -> tuple[str, str]:
    """The verdict and its reason from the lines of evidence (see the module's notes)."""
    brk = lines.get("break", {})
    against = [k for k, v in lines.items() if v.get("outcome") == AGAINST]
    decisive = []
    if brk.get("outcome") == AGAINST:
        decisive.append("break")
    if change_type == "soil_fill" and lines.get("water_level", {}).get("outcome") == AGAINST:
        decisive.append("water_level")
    lu = lines.get("land_use", {})
    if lu.get("outcome") == AGAINST and not (brk.get("outcome") == SUPPORTS and (brk.get("z_median") or 0) >= cfg()["break"]["strong_z"]):
        decisive.append("land_use")
    if decisive:
        # Radar measures the ground now, apart from the images: when it shows the change, the season or the level
        # does not explain it away. The evidence disagrees, and the change is held, not explained.
        if lines.get("radar", {}).get("outcome") == SUPPORTS:
            return "unconfirmed", "conflict"
        return "explained", decisive[0]
    if any(v.get("blocks") for v in lines.values()):
        return "unconfirmed", next(k for k, v in lines.items() if v.get("blocks"))
    if brk.get("outcome") != SUPPORTS:
        return "unconfirmed", "break"
    if against:
        return "unconfirmed", against[0]
    told = [k for k in DISCRIMINATING[change_type] if lines.get(k, {}).get("outcome") == SUPPORTS]
    if not told:
        return "unconfirmed", "not_told_apart"
    indep = [k for k in INDEPENDENT if lines.get(k, {}).get("outcome") == SUPPORTS]
    if indep:
        return "confirmed", indep[0]
    return "supported", told[0]


# --- one place ---------------------------------------------------------------------------------------


def _date(v) -> dt.date:
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])


def items_for(aoi: AssetAOI, cands: list[dict]) -> list[dict]:
    """Each change as the verification works on it: its pixels on the place's grid and its dates."""
    from scipy import ndimage
    from shapely.geometry import shape

    masks = []
    for c in cands:
        g = to_utm(shape(c["geometry"]))
        m = rasterize(g, aoi.grid)
        if not m.any():
            from rasterio.features import rasterize as rz
            from shapely.geometry import mapping

            m = rz([(mapping(g), 1)], out_shape=(aoi.grid.height, aoi.grid.width), transform=aoi.grid.transform,
                   fill=0, dtype="uint8", all_touched=True).astype(bool)
        masks.append(m)
    every = np.any(np.stack(masks), axis=0) if masks else np.zeros((aoi.grid.height, aoi.grid.width), bool)
    every_grown = ndimage.binary_dilation(every, np.ones((3, 3), bool))
    out = []
    for c, m in zip(cands, masks):
        lc = _date(c["last_clear_at"]) if c.get("last_clear_at") else _date(c["first_changed_at"]) - dt.timedelta(days=365)
        out.append({"cand": c, "change_type": c["change_type"], "mask": m, "others": every_grown & ~m,
                    "last_clear": lc, "first_changed": _date(c["first_changed_at"]),
                    "area": float(c.get("area_sq_m") or m.sum() * aoi.grid.res ** 2), "radar_prior": c.get("radar"),
                    "lines": {}})
    return out


def record_start(items: list[dict]) -> dt.date:
    """1 November, history_years before the earliest change's first changed year, and early enough for two
    years of looks before its last clear look."""
    y = min(min(it["first_changed"].year - int(cfg()["history_years"]), it["last_clear"].year - 2) for it in items)
    return dt.date(max(y, 2015), 11, 1)


def items_dates(cands: list[dict]) -> list[dict]:
    """The dates of each change, as record_start reads them, without its pixels."""
    out = []
    for c in cands:
        fc = _date(c["first_changed_at"])
        out.append({"first_changed": fc, "last_clear": _date(c["last_clear_at"]) if c.get("last_clear_at") else fc - dt.timedelta(days=365)})
    return out


def verify_place(aoi: AssetAOI, cands: list[dict], scenes: list, as_of: dt.date, log=lambda *_: None,
                 with_scene3d: bool = True) -> list[dict]:
    """Verify every change of one place. Returns, per change, the evidence (`verification`) and, when asked,
    the 3D scene (`scene3d`); the candidate dicts are not changed here (see apply)."""
    t0 = time.time()
    items = items_for(aoi, cands)
    start = record_start(items)
    rec = build_record(aoi, scenes, start, as_of, log)
    primary = aoi.masks["primary"]
    lake = primary & ~np.any(np.stack([it["mask"] | it["others"] for it in items]), axis=0)
    inside = aoi.masks["aoi"]
    occ = lu = None
    for it in items:
        it["ring"] = ring_of(it["mask"], it["others"], inside, aoi.grid.res)
        old = history_majority(rec, it["mask"], it["last_clear"])
        old = old[old != MASKED]
        it["old_class"] = int(np.bincount(old, minlength=6).argmax()) if old.size else OLD_FAMILY[it["change_type"]][0]
        it["same"] = same_ground(rec, it["ring"], it["change_type"], it["last_clear"])
        it["lines"]["break"] = break_test(rec, it["mask"], it["change_type"], it["old_class"], it["last_clear"], as_of, it["first_changed"])
        if it["change_type"] == "soil_fill":
            it["lines"]["water_level"] = water_level_test(rec, it["mask"], lake, primary, it["last_clear"], as_of)
        it["lines"]["local"] = local_test(rec, it["mask"], it["same"], it["change_type"], it["old_class"], it["last_clear"], as_of)
    try:
        radar_tests(aoi, items, as_of, log)
    except Exception as exc:  # noqa: BLE001 - radar down: cannot say
        for it in items:
            it["lines"].setdefault("radar", {"outcome": CANNOT, "why": "radar_error", "error": type(exc).__name__})
    if any(it["change_type"] == "soil_fill" for it in items):
        try:
            occ = water_history(aoi)
        except Exception as exc:  # noqa: BLE001
            log(f"    water record unavailable: {type(exc).__name__}: {exc}"[:160])
    if any(it["change_type"] in ("clearing", "levelling") for it in items):
        try:
            lu = land_use(aoi)
        except Exception as exc:  # noqa: BLE001
            log(f"    land use unavailable: {type(exc).__name__}: {exc}"[:160])
    results = []
    for it in items:
        if it["change_type"] == "soil_fill":
            it["lines"]["water_history"] = water_history_test(occ, it["mask"], it["area"])
        if it["change_type"] in ("clearing", "levelling"):
            it["lines"]["land_use"] = land_use_test(lu or {}, it["mask"], it["change_type"])
        v, reason = verdict(it["lines"], it["change_type"])
        brk = it["lines"]["break"]
        dated = {"coarse": {"last_clear_at": it["last_clear"].isoformat(), "first_changed_at": it["first_changed"].isoformat()}}
        if brk.get("outcome") == SUPPORTS and brk.get("last_normal_at"):
            ln, ba = _date(brk["last_normal_at"]), _date(brk["break_at"])
            if it["last_clear"] <= ba <= it["first_changed"] and ln >= it["last_clear"] - dt.timedelta(days=0):
                dated.update(last_clear_at=ln.isoformat(), first_changed_at=ba.isoformat(), applied=True)
            else:
                dated.update(last_clear_at=ln.isoformat(), first_changed_at=ba.isoformat(), applied=False)
        evidence = {
            "version": cfg()["version"], "verdict": v, "reason": reason, "checked_at": as_of.isoformat(),
            "record": {"from": start.isoformat(), "to": as_of.isoformat(), "looks": rec.n},
            "old_cover": {WATER: "water", VEG: "vegetation", BARE: "bare", BUILT: "built", OTHER: "other"}.get(it["old_class"]),
            "dated": dated, "lines": it["lines"],
        }
        out = {"verification": evidence, "radar_after": it.get("radar_after", [])}
        if with_scene3d:
            try:
                from lake_protect import scene3d

                out["scene3d"] = scene3d.build(aoi, it, rec, as_of)
            except Exception as exc:  # noqa: BLE001 - a scene that cannot be built never stops verification
                log(f"    3D scene {aoi.name}: {type(exc).__name__}: {exc}"[:200])
        results.append(out)
        log(f"    verified {aoi.name} {it['change_type']} {round(it['area'])} sq m: {v} ({reason}); "
            + ", ".join(f"{k} {l.get('outcome')}" for k, l in it["lines"].items()))
    log(f"    {aoi.name}: {len(items)} change(s) verified in {time.time() - t0:.0f} s")
    return results


def not_run(error: str, as_of: dt.date) -> dict:
    return {"version": cfg()["version"], "verdict": "not_run", "reason": "error", "error": error[:300],
            "checked_at": as_of.isoformat(), "lines": {}}


def apply(cand: dict, result: dict, baseline: dt.date | None = None) -> None:
    """Put the verification on the candidate the screen sends: the evidence, the closer dating when it
    applies, the flags, and the radar looks that supported it as observations."""
    ev = result["verification"]
    cand["verification"] = ev
    if result.get("scene3d"):
        cand["scene3d"] = result["scene3d"]
    flags = set(cand.get("flags") or []) | {f"verified_{ev['verdict']}"}
    d = ev.get("dated") or {}
    if d.get("applied"):
        cand["last_clear_at"] = d["last_clear_at"]
        cand["first_changed_at"] = d["first_changed_at"]
        flags.add("dated_by_record")
        if baseline is not None:
            cand["before_baseline"] = _date(d["first_changed_at"]) <= baseline
    if ev["lines"].get("radar", {}).get("outcome") == SUPPORTS:
        flags.add("radar_confirmed")
        flags.discard("built_without_radar")
        if cand.get("sensor_basis") == "optical_only":
            cand["sensor_basis"] = "optical_and_radar"
        from lake_protect import radar

        known = {o["scene_id"] for o in cand.get("observations", [])}
        cand["observations"] = cand.get("observations", []) + [radar.observation(s) for s in result.get("radar_after", []) if s.id not in known]
    cand["flags"] = sorted(flags)


# --- the screen and the incidents already open ----------------------------------------------------------


def scene_pool(aois: list[AssetAOI], start: dt.date, as_of: dt.date, log=lambda *_: None) -> list:
    """The Sentinel-2 looks over all the places: the archive (Planetary Computer, offset by processing
    baseline) for the settled past, Earth Search for the recent months. One catalogue search for all."""
    from shapely.ops import unary_union

    from lake_protect.stac import archive_scenes, parse_items, search_items, settled_until

    bbox = unary_union([a.ring_ll for a in aois]).bounds
    cut = min(as_of, settled_until(dt.date.today()))
    archive = archive_scenes(bbox, start, cut)
    recent = parse_items(search_items(bbox, max(start, cut + dt.timedelta(days=1)), as_of)) if as_of > cut else []
    # Earth Search also holds recent looks of the settled months; the last months are read from it too.
    recent += parse_items(search_items(bbox, max(start, as_of - dt.timedelta(days=cfg()["all_looks_days"])), cut)) if cut >= start else []
    log(f"Verification record: {len(archive)} archive and {len(recent)} recent Sentinel-2 looks from {start} to {as_of}")
    return archive + recent


def for_place(aoi: AssetAOI, pool: list, as_of: dt.date) -> list:
    from lake_protect.stac import scenes_for

    return scenes_for(aoi.aoi_ll, dt.date(2015, 6, 1), as_of, pool)


def verify_results(results: list, as_of: dt.date, log=print) -> dict:
    """The screen's verification step: every change after the cut-off, place by place (since.run)."""
    todo = [(r, [c for c in r.candidates if not c.get("before_baseline")]) for r in results]
    todo = [(r, cs) for r, cs in todo if cs]
    counts: dict[str, int] = {}
    if not todo:
        return counts
    t0 = time.time()
    start = min(record_start(items_dates(cs)) for _, cs in todo)
    try:
        pool = scene_pool([r.aoi for r, _ in todo], start, as_of, log)
    except Exception as exc:  # noqa: BLE001 - no catalogue: every change goes on, flagged
        for r, cs in todo:
            for c in cs:
                apply(c, {"verification": not_run(f"{type(exc).__name__}: {exc}", as_of)})
        counts["not_run"] = sum(len(cs) for _, cs in todo)
        return counts
    for r, cs in todo:
        try:
            res = verify_place(r.aoi, cs, for_place(r.aoi, pool, as_of), as_of, log)
        except Exception as exc:  # noqa: BLE001 - one place failing never stops the screen
            log(f"    verification failed at {r.aoi.name}: {type(exc).__name__}: {exc}"[:200])
            res = [{"verification": not_run(f"{type(exc).__name__}: {exc}", as_of)} for _ in cs]
        for c, x in zip(cs, res):
            apply(c, x, r.aoi.baseline_date)
            v = x["verification"]["verdict"]
            counts[v] = counts.get(v, 0) + 1
        r.counts["verification"] = {v: sum(1 for c in cs if c["verification"]["verdict"] == v) for v in {c["verification"]["verdict"] for c in cs}}
    log(f"Verification: {counts} in {time.time() - t0:.0f} s")
    return counts
