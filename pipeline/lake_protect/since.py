"""detect-v3: each place compared with how Sentinel-2 first saw it, in December 2015 (DECISIONS.md D-090).

The owner's method: take a 2015 look of every asset as the source image, compare the latest looks with
it, and report what changed. Version 3 builds a short timeline per asset:

- **Reference:** the clear looks of November and December 2015 (Planetary Computer; the first Sentinel-2
  over Hyderabad), up to three, combined per pixel (median). In 2015 the satellite recorded only part of
  the area: the clearest December scene covers 954 of the 1,550 lakes watched on 5 Dec 2026. A lake with
  no clear 2015 look takes its earliest clear looks of January to March 2016, the same dry season, and its
  changes carry the flag `reference_2016`.
- **One look a year:** the same months (November and December) of every year since, combined the same
  way. They date a change to the year it first appears, and they are the same season as the reference,
  so a lake that is low every summer is not read as filled.
- **Now:** the clear looks of the last 60 days (Earth Search, as the weekly screen always used), up to six.

Every look is shifted onto the current looks by whole pixels where that fits better (2015 images can sit
a pixel off), and classed with the same land classes as before (indices.py). A pixel has changed when its
2015 class and its class now form one of the alerting transitions in the rule file, and:

1. the 2015 class held in most of the 2015 looks (one look only is accepted and flagged);
2. the new class shows in at least two looks now, five or more days apart, and in most of them;
3. the indices moved by at least the rule file's margin (a class that flips on a hair is not a change);
4. the new class has held since it first appeared, through every yearly look after it;
5. before that, the old state held in most yearly looks (a field that is green one year and bare the
   next is a crop, not a clearing), and the new class was rare;
6. outside November and December, the latest yearly look must already show the new class (season).

Pixels left are opened by two pixels (one-pixel slivers along a shore are misregistration, not change),
grouped into patches of 1,000 sq m or more, and dated: the first yearly look (or now) from which the patch
shows the new class, and the last look before it that still showed the old one. A patch dated on or before
the asset's baseline date (HYDRAA's cut-off) is sent apart from the rest, so the app's legal check keeps
it as a closed "before the cut-off" record (D-039, D-090).

Imagery reports physical change only; nothing here is a legal finding.
"""
from __future__ import annotations

import base64
import calendar
import datetime as dt
import time
from dataclasses import dataclass, field

import numpy as np

from lake_protect import change as v2
from lake_protect import chips, radar
from lake_protect.aoi import AssetAOI
from lake_protect.detect import AssetResult, _polygon, apply_drought_control
from lake_protect.indices import BARE, BUILT, MASKED, OTHER, VEG, WATER, classify, index_stack
from lake_protect.raster import clear_mask, fetch_looks, read_bands, read_scl
from lake_protect.rules import rule_version, rules, rules_sha256
from lake_protect.stac import Scene, archive_scenes, parse_items, scenes_for, search_items

# The old state of each change, as a family of classes: building replaces anything that was not built.
OLD_FAMILY = {
    v2.SOIL_FILL: (WATER,),
    v2.CLEARING: (VEG,),
    v2.LEVELLING: (OTHER,),
    v2.BUILDING: (WATER, VEG, BARE, OTHER),
}


@dataclass
class Window:
    kind: str  # reference | year | current
    label: str
    start: dt.date
    end: dt.date


@dataclass
class Entry:
    """One point of an asset's timeline: the reference, one year, or now."""
    window: Window
    scenes: list[Scene]
    fracs: list[float]
    bands: list[dict]  # per look, registered onto the current looks
    clears: list[np.ndarray]
    look_cls: list[np.ndarray]
    shifts: list[tuple[int, int]]
    composite: dict = field(default_factory=dict)
    clear_any: np.ndarray | None = None
    cls: np.ndarray | None = None

    @property
    def first_date(self) -> dt.date:
        return min(s.date for s in self.scenes)

    @property
    def last_date(self) -> dt.date:
        return max(s.date for s in self.scenes)


def windows(as_of: dt.date) -> list[Window]:
    ref = rules()["reference"]
    start = dt.date.fromisoformat(str(ref["start"]))
    end = dt.date.fromisoformat(str(ref["end"]))
    cur_start = as_of - dt.timedelta(days=rules()["current"]["window_days"])
    out = [Window("reference", f"{end:%b %Y}", start, end)]
    m0, m1 = ref["year_months"]
    fb_end = dt.date.fromisoformat(str(ref["fallback_end"])) if ref.get("fallback_end") else end
    for year in range(max(end.year, fb_end.year) + (0 if fb_end.month < m0 else 1), as_of.year + 1):
        if year == end.year:
            continue
        ws = dt.date(year, m0, 1)
        we = dt.date(year, m1, calendar.monthrange(year, m1)[1])
        if we >= cur_start:
            break  # this year's months are (or will be) the current window
        out.append(Window("year", str(year), ws, we))
    out.append(Window("current", "now", cur_start, as_of))
    return out


def in_season(w: Window) -> bool:
    m0, m1 = rules()["reference"]["year_months"]
    months = set(range(m0, m1 + 1))
    d = w.start
    while d <= w.end:
        if d.month in months:
            return True
        d += dt.timedelta(days=7)
    return w.end.month in months


# --- registration --------------------------------------------------------------------------------


def _roll(a: np.ndarray, dy: int, dx: int, fill) -> np.ndarray:
    out = np.full_like(a, fill)
    H, W = a.shape
    ys, yd = (slice(0, H - dy), slice(dy, H)) if dy >= 0 else (slice(-dy, H), slice(0, H + dy))
    xs, xd = (slice(0, W - dx), slice(dx, W)) if dx >= 0 else (slice(-dx, W), slice(0, W + dx))
    out[yd, xd] = a[ys, xs]
    return out


def _corr(a: np.ndarray, b: np.ndarray, valid: np.ndarray) -> float | None:
    if valid.sum() < 200:
        return None
    x, y = a[valid], b[valid]
    x = x - x.mean()
    y = y - y.mean()
    d = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return float((x * y).sum() / d) if d > 0 else None


def best_shift(ref: np.ndarray, ref_valid: np.ndarray, mov: np.ndarray, mov_valid: np.ndarray,
               max_px: int, min_gain: float) -> tuple[int, int]:
    """The whole-pixel shift of `mov` that best matches `ref` (NIR), kept only if it beats no shift by
    `min_gain` in correlation."""
    base = _corr(ref, mov, ref_valid & mov_valid)
    if base is None:
        return 0, 0
    best, best_c = (0, 0), base
    for dy in range(-max_px, max_px + 1):
        for dx in range(-max_px, max_px + 1):
            if dy == 0 and dx == 0:
                continue
            m = _roll(mov, dy, dx, np.nan)
            v = ref_valid & _roll(mov_valid, dy, dx, False)
            c = _corr(ref, m, v)
            if c is not None and c > best_c:
                best, best_c = (dy, dx), c
    return best if best_c - base >= min_gain else (0, 0)


def _shift_look(bands: dict, clear: np.ndarray, dy: int, dx: int) -> tuple[dict, np.ndarray]:
    if dy == 0 and dx == 0:
        return bands, clear
    return {b: _roll(v, dy, dx, np.nan) for b, v in bands.items()}, _roll(clear, dy, dx, False)


def _median(bands_list: list[dict], clears: list[np.ndarray]) -> tuple[dict, np.ndarray]:
    names = rules()["sentinel2"]["bands"]
    out = {}
    for b in names:
        stack = np.stack([np.where(c, x[b], np.nan) for x, c in zip(bands_list, clears)])
        with np.errstate(all="ignore"):
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                out[b] = np.nanmedian(stack, axis=0).astype(np.float32)
    clear_any = np.any(np.stack(clears), axis=0) if clears else None
    return out, clear_any


# --- building the timeline -----------------------------------------------------------------------


def build_timeline(aoi: AssetAOI, picks: dict[str, list[tuple[Scene, float]]], wins: list[Window], as_of: dt.date) -> list[Entry]:
    """Read every chosen look, register it onto the current looks, combine each window's looks."""
    reg = rules()["registration"]
    entries: list[Entry] = []
    for w in wins:
        scenes, fracs, bands, clears = [], [], [], []
        for scene, frac in picks.get(w.kind + ":" + w.label, []):
            try:
                b = read_bands(scene, aoi.grid, as_of)
                c = clear_mask(read_scl(scene, aoi.grid, as_of)) & np.all(np.stack([np.isfinite(v) for v in b.values()]), axis=0)
            except (RuntimeError, OSError, KeyError):
                continue
            scenes.append(scene)
            fracs.append(frac)
            bands.append(b)
            clears.append(c)
        if scenes:
            entries.append(Entry(w, scenes, fracs, bands, clears, [], []))
    if not entries or entries[-1].window.kind != "current":
        return entries
    current = entries[-1]
    current.shifts = [(0, 0)] * len(current.scenes)
    current.composite, current.clear_any = _median(current.bands, current.clears)
    ref_nir, ref_valid = current.composite["nir"], current.clear_any & np.isfinite(current.composite["nir"])
    for e in entries[:-1]:
        for i, (b, c) in enumerate(zip(e.bands, e.clears)):
            dy, dx = best_shift(ref_nir, ref_valid, b["nir"], c & np.isfinite(b["nir"]), reg["max_shift_px"], reg["min_gain"])
            e.bands[i], e.clears[i] = _shift_look(b, c, dy, dx)
            e.shifts.append((dy, dx))
        e.composite, e.clear_any = _median(e.bands, e.clears)
    for e in entries:
        e.look_cls = [classify(b, c) for b, c in zip(e.bands, e.clears)]
        e.cls = classify(e.composite, e.clear_any)
    return entries


# --- detection -----------------------------------------------------------------------------------


@dataclass
class Patch:
    component: np.ndarray
    change_type: str
    code: int
    first: int  # timeline index from which the patch shows the new class
    last_clear: int  # the last timeline index before it that still showed the old state
    first_changed_at: dt.date
    last_clear_at: dt.date
    area_sq_m: float
    area_growth: float | None
    confidence: float
    flags: list[str]
    old_class: int
    new_class: int
    before_baseline: bool


def _majority_with_count(look_cls: list[np.ndarray], target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    seen = np.zeros(target.shape, np.int32)
    agree = np.zeros(target.shape, np.int32)
    for c in look_cls:
        inf = c != MASKED
        seen += inf
        agree += inf & (c == target)
    return seen, agree


def detect_pixels(entries: list[Entry], aoi_mask: np.ndarray, baseline: dt.date, cfg: dict | None = None) -> tuple[np.ndarray, dict, dict]:
    """Per pixel: kept change mask, and the arrays the patches need. Counts what each control removed."""
    cfg = cfg or rules()
    c = cfg["controls"]
    m = cfg["magnitude"]
    ref, cur = entries[0], entries[-1]
    X, Y = ref.cls, cur.cls
    n = len(entries)
    T = np.stack([e.cls for e in entries])
    ctype = v2.transition_table(cfg["transitions"])[X, Y]
    ctype[(X == MASKED) | (Y == MASKED)] = v2.NONE

    # 1. The reference class held in most 2015 looks.
    r_seen, r_agree = _majority_with_count(ref.look_cls, X)
    ref_ok = (r_seen >= 1) & ((r_seen == 1) | ((r_agree >= 2) & (2 * r_agree > r_seen)))
    # 2. Now: the new class in at least two looks, days apart, and in most of them.
    c_seen, c_agree = _majority_with_count(cur.look_cls, Y)
    day = np.array([(s.date - dt.date(2015, 1, 1)).days for s in cur.scenes], np.int32)
    first_d = np.full(Y.shape, 10 ** 6, np.int32)
    last_d = np.full(Y.shape, -1, np.int32)
    for i, lc in enumerate(cur.look_cls):
        hit = lc == Y
        first_d[hit] = np.minimum(first_d[hit], day[i])
        last_d[hit] = np.maximum(last_d[hit], day[i])
    persistent = (c_agree >= c["persistence_min_obs"]) & ((last_d - first_d) >= c["persistence_min_days"]) \
        & (2 * c_agree >= c_seen)
    # 3. The indices moved by at least the margin.
    i0, i1 = index_stack(ref.composite), index_stack(cur.composite)
    with np.errstate(invalid="ignore"):
        big = np.zeros(X.shape, bool)
        big |= (ctype == v2.SOIL_FILL) & ((i0["mndwi"] - i1["mndwi"]) >= m["soil_fill_mndwi_drop"])
        big |= (ctype == v2.CLEARING) & ((i0["ndvi"] - i1["ndvi"]) >= m["clearing_ndvi_drop"])
        big |= (ctype == v2.LEVELLING) & ((i1["bsi"] - i0["bsi"]) >= m["levelling_bsi_rise"])
        from_veg = (ctype == v2.BUILDING) & (X == VEG) & ((i0["ndvi"] - i1["ndvi"]) >= m["building_ndvi_drop_from_veg"])
        from_bare = (ctype == v2.BUILDING) & (X != VEG) & (
            ((i0["bsi"] - i1["bsi"]) >= m["building_bsi_drop_from_bare"]) | ((i1["ndbi"] - i0["ndbi"]) >= m["building_ndbi_rise"]))
        big |= from_veg | from_bare
    # 4. The final run of the new class, back from now.
    run_start = np.full(Y.shape, n - 1, np.int32)
    broken = np.zeros(Y.shape, bool)
    for k in range(n - 2, -1, -1):
        inf = T[k] != MASKED
        is_y = inf & (T[k] == Y) & ~broken
        run_start[is_y] = k
        broken |= inf & (T[k] != Y)
    # 5. Before it: the old state (as a family) held in most informative looks; the new class was rare.
    pre_seen = np.zeros(Y.shape, np.int32)
    pre_old = np.zeros(Y.shape, np.int32)
    pre_new = np.zeros(Y.shape, np.int32)
    fam = np.zeros((n,) + Y.shape, bool)
    for code, family in OLD_FAMILY.items():
        sel = ctype == code
        if sel.any():
            fam[:, sel] = np.isin(T[:, sel], family)
    for k in range(n - 1):
        before_run = k < run_start
        inf = (T[k] != MASKED) & before_run
        pre_seen += inf
        pre_old += inf & fam[k]
        pre_new += inf & (T[k] == Y)
    frac_old = np.divide(pre_old, pre_seen, out=np.zeros(Y.shape, float), where=pre_seen > 0)
    frac_new = np.divide(pre_new, pre_seen, out=np.zeros(Y.shape, float), where=pre_seen > 0)
    established = frac_old >= c["established_min_fraction"]
    novel = frac_new <= c["novelty_max_fraction"]
    # 6. Out of season, the latest yearly look must already show the new class.
    season_ok = np.ones(Y.shape, bool)
    if not in_season(cur.window) and n >= 3:
        season_ok = run_start <= n - 2

    in_aoi = aoi_mask.astype(bool)
    alerting = np.isin(ctype, v2.ALERTING)
    base = in_aoi & alerting
    steps = [("ref_unstable", ref_ok), ("not_persistent", persistent), ("small_index_change", big),
             ("not_established", established), ("not_new", novel), ("seasonal", season_ok)]
    counts = {"timeline_entries": n, "pixels_aoi": int(in_aoi.sum()),
              "px_changed_any": int((in_aoi & (ctype != v2.NONE)).sum()),
              "px_water_loss_only": int((in_aoi & (ctype == v2.WATER_LOSS)).sum()),
              "px_alerting_type": int(base.sum())}
    keep = base.copy()
    for name, ok in steps:
        counts[f"px_dropped_{name}"] = int((keep & ~ok).sum())
        keep &= ok
    open_px = int(c.get("open_px", 0))
    if open_px > 1:
        from scipy import ndimage

        before = int(keep.sum())
        keep = ndimage.binary_opening(keep, structure=np.ones((open_px, open_px), bool))
        counts["px_dropped_sliver"] = before - int(keep.sum())
    run_dates = np.array([e.first_date for e in entries])
    pre = np.zeros(Y.shape, bool)
    pre[keep] = np.array([d <= baseline for d in run_dates[run_start[keep]]], bool)
    counts["px_kept"] = int(keep.sum())
    counts["px_kept_before_baseline"] = int((keep & pre).sum())
    arrays = {"X": X, "Y": Y, "T": T, "ctype": ctype, "pre": pre, "r_seen": r_seen, "fam": fam}
    return keep, arrays, counts


def patches(entries: list[Entry], keep: np.ndarray, arrays: dict, baseline: dt.date, res_m: float,
            cfg: dict | None = None, shore_check: bool = True) -> tuple[list[Patch], dict]:
    from scipy import ndimage

    cfg = cfg or rules()
    c = cfg["controls"]
    X, Y, T, ctype, pre, fam = arrays["X"], arrays["Y"], arrays["T"], arrays["ctype"], arrays["pre"], arrays["fam"]
    structure = np.ones((3, 3), bool)
    min_px = int(np.ceil(c["min_area_sq_m"] / (res_m * res_m)))
    counts: dict = {}
    out: list[Patch] = []
    for want_pre in (False, True):
        mask = keep & (pre == want_pre)
        own, n_own = ndimage.label(mask, structure=structure)
        if n_own:
            sizes = ndimage.sum(mask, own, index=np.arange(1, n_own + 1))
            small = np.nonzero(sizes < min_px)[0] + 1
            counts["patches_small"] = counts.get("patches_small", 0) + int(len(small))
            mask &= ~np.isin(own, small)
        grow = int(c.get("merge_distance_m", 0) // (2 * res_m))
        grown = ndimage.binary_dilation(mask, structure=structure, iterations=grow) if grow > 0 else mask
        labels, nlab = ndimage.label(grown, structure=structure)
        labels[~mask] = 0
        for lab in range(1, nlab + 1):
            comp = labels == lab
            if comp.sum() < min_px:
                continue
            p = _patch(entries, comp, X, Y, T, ctype, fam, arrays["r_seen"], res_m, cfg, shore_check)
            if isinstance(p, str):
                counts[f"patches_dropped_{p}"] = counts.get(f"patches_dropped_{p}", 0) + 1
                continue
            p.before_baseline = p.first_changed_at <= baseline
            out.append(p)
    return out, counts


def _patch(entries, comp, X, Y, T, ctype, fam, r_seen, res_m, cfg, shore_check):
    from scipy import ndimage

    c = cfg["controls"]
    k = cfg["confidence"]
    n = len(entries)
    ys, xs = np.nonzero(comp)
    vals, cnts = np.unique(ctype[ys, xs], return_counts=True)
    main = int(vals[np.argmax(cnts)])
    y_pix = Y[ys, xs]
    cov = np.array([(T[i][ys, xs] != MASKED).mean() for i in range(n)])
    inf = [(T[i][ys, xs] != MASKED) for i in range(n)]
    frac_y = np.array([((T[i][ys, xs] == y_pix) & inf[i]).sum() / max(1, inf[i].sum()) for i in range(n)])
    frac_old = np.array([(fam[i][ys, xs] & inf[i]).sum() / max(1, inf[i].sum()) for i in range(n)])
    good = cov >= c["bracket_min_coverage"]
    agree = c["bracket_agree_fraction"]
    first = None
    for i in range(n - 1, 0, -1):
        if not good[i]:
            continue
        if frac_y[i] >= agree:
            first = i
        else:
            break
    if first is None:
        return "no_dated_start"
    last_clear = next((i for i in range(first - 1, -1, -1) if good[i] and frac_old[i] >= agree), None)
    if last_clear is None:
        return "no_clear_look_before"
    flags = ["vs_reference"]
    if entries[0].first_date.year > 2015:
        flags.append("reference_2016")
    old_class = int(np.bincount(X[ys, xs], minlength=6).argmax())
    new_class = int(np.bincount(y_pix, minlength=6).argmax())
    if main == v2.SOIL_FILL and shore_check:
        ring = ndimage.binary_dilation(comp, iterations=2) & ~comp
        rc = entries[0].cls[ring]
        rinf = (rc != MASKED) & (rc != OTHER)
        if ((rc != WATER) & rinf).sum() / max(1, rinf.sum()) < c["soil_fill_shore_land_fraction"]:
            return "not_at_shore"
    if new_class == BUILT:
        flags.append("built_without_radar")
    if old_class == WATER and new_class == BUILT:
        flags.append("water_to_built")
    if (r_seen[ys, xs] <= 1).mean() > 0.5:
        flags.append("single_reference_look")
    area = float(comp.sum() * res_m * res_m)
    n_first = int((T[first][ys, xs] == y_pix).sum())
    n_last = int((T[n - 1][ys, xs] == y_pix).sum())
    growth = round(float((n_last - n_first) / max(1, n_first)), 4) if first < n - 1 else None
    held = int(sum(1 for i in range(first, n) if good[i]))
    conf = k["base"] + k["per_obs"] * min(held, k["max_obs_counted"])
    if area >= k["large_area_sq_m"]:
        conf += k["large_area_bonus"]
    if "built_without_radar" in flags:
        conf -= k["built_without_radar_penalty"]
    if "single_reference_look" in flags:
        conf -= k["missing_season_penalty"]
    conf = round(float(min(k["cap"], max(0.05, conf))), 3)
    name = v2.CHANGE_NAMES[main]
    return Patch(comp, name, main, first, last_clear, entries[first].first_date, entries[last_clear].last_date,
                 area, growth, conf, sorted(set(flags)), old_class, new_class, False)


# --- output --------------------------------------------------------------------------------------


def _source_name(scene: Scene) -> str:
    return "planetary-computer sentinel-2-l2a" if "planetarycomputer" in scene.stac_href else f"earth-search {rules()['sentinel2']['collection']}"


def observation(scene: Scene) -> dict:
    return {
        "sensor": scene.sensor,
        "scene_id": scene.id,
        "acquired_at": scene.acquired_at.isoformat(),
        "cloud_pct": round(float(scene.cloud_pct), 2) if scene.cloud_pct is not None else None,
        "stac_href": scene.stac_href,
        "processing_version": f"{_source_name(scene)}, baseline {scene.processing_baseline}; {rule_version()}",
        "licence_notice": rules()["sentinel2"]["licence_notice"].format(year=scene.acquired_at.year),
    }


def _clear_in(clear: np.ndarray, win) -> float:
    r0, r1, c0, c1 = win
    w = clear[r0:r1, c0:c1]
    return float(w.mean()) if w.size else 0.0


def _chip_look(entry: Entry, win, newest: bool) -> int:
    """The look shown for a window of the timeline: the newest (or the clearest) clear one."""
    fr = [_clear_in(c, win) for c in entry.clears]
    good = [i for i, f in enumerate(fr) if f >= 0.9]
    if good:
        return max(good, key=lambda i: entry.scenes[i].acquired_at) if newest else max(good, key=lambda i: (fr[i], entry.scenes[i].acquired_at))
    return int(np.argmax(fr))


def payload(p: Patch, entries: list[Entry], aoi: AssetAOI, with_chips: bool) -> dict:
    from shapely.geometry import mapping

    from lake_protect.aoi import to_lonlat

    ref, cur = entries[0], entries[-1]
    utm = _polygon(p.component, aoi)
    ys, xs = np.nonzero(p.component)
    y_pix = cur.cls[ys, xs]
    shown_now = [i for i, lc in enumerate(cur.look_cls) if (lc[ys, xs] == y_pix).mean() >= 0.5]
    used: list[Scene] = list(ref.scenes)
    for idx in sorted({p.last_clear, p.first}):
        used += entries[idx].scenes
    used += [cur.scenes[i] for i in shown_now]
    seen, obs = set(), []
    for s in sorted(used, key=lambda s: s.acquired_at):
        if s.id not in seen:
            seen.add(s.id)
            obs.append(observation(s))
    out = {
        "asset_id": aoi.asset_id,
        "asset_key": aoi.asset_key,
        "geometry": mapping(to_lonlat(utm)),
        "change_type": p.change_type,
        "stage_estimate": rules()["stage_by_change"][p.change_type],
        "last_clear_at": p.last_clear_at.isoformat(),
        "first_changed_at": p.first_changed_at.isoformat(),
        "observations": obs,
        "sensor_basis": "optical_only",
        "confidence": p.confidence,
        "rule_version": rule_version(),
        "flags": list(p.flags),
        "area_growth": p.area_growth,
        "area_sq_m": p.area_sq_m,
        "looks_changed": len(shown_now),
        "latest_changed_at": max(cur.scenes[i].date for i in shown_now).isoformat() if shown_now else cur.last_date.isoformat(),
        "before_baseline": p.before_baseline,
        "reference_at": ref.last_date.isoformat(),
    }
    if with_chips:
        win = chips.window_for(p.component)
        bi, ai = _chip_look(ref, win, newest=False), _chip_look(cur, win, newest=True)
        sb, sa = ref.scenes[bi], cur.scenes[ai]
        rgb_b, rgb_a = chips.stretch_pair(ref.bands[bi], cur.bands[ai], win)
        common = dict(win=win, grid=aoi.grid, primary_utm=aoi.primary_utm, buffer_outer_utm=aoi.buffer_outer_utm, change_utm=utm)
        out["before_chip_png_b64"] = base64.b64encode(chips.render(rgb_b, label="Reference", when=sb.acquired_at, scene_id=sb.id,
                                                                   fill_change=False, **common)).decode()
        out["after_chip_png_b64"] = base64.b64encode(chips.render(rgb_a, label="Now", when=sa.acquired_at, scene_id=sa.id,
                                                                  fill_change=True, **common)).decode()
        out["before_image_at"] = sb.date.isoformat()
        out["after_image_at"] = sa.date.isoformat()
    return out


def detect_asset(aoi: AssetAOI, picks: dict, wins: list[Window], as_of: dt.date, with_chips: bool = True,
                 use_radar: bool = True, log=lambda *_: None) -> AssetResult:
    entries = build_timeline(aoi, picks, wins, as_of)
    have_ref = bool(entries) and entries[0].window.kind == "reference"
    have_cur = bool(entries) and entries[-1].window.kind == "current"
    out = AssetResult(aoi=aoi, as_of=as_of, looks=0, first_look=None, last_look=None, counts={})
    out.counts["reference_looks"] = len(entries[0].scenes) if have_ref else 0
    out.counts["current_looks"] = len(entries[-1].scenes) if have_cur else 0
    out.counts["years_with_looks"] = sum(1 for e in entries if e.window.kind == "year")
    if have_cur:
        out.first_look = entries[0].first_date
        out.last_look = entries[-1].last_date
    if not (have_ref and have_cur) or len(entries[-1].scenes) < 2:
        out.counts["not_compared"] = "no 2015 look" if not have_ref else "fewer than two clear looks now"
        if have_cur and with_chips:
            _week_image(out, entries[-1], aoi, [])
        return out
    out.looks = len(entries[-1].scenes)
    out.counts["registration_shifts"] = sorted({f"{dy},{dx}" for e in entries[:-1] for dy, dx in e.shifts if (dy, dx) != (0, 0)})
    keep, arrays, counts = detect_pixels(entries, aoi.masks["aoi"], aoi.baseline_date)
    out.counts.update(counts)
    found, pcounts = patches(entries, keep, arrays, aoi.baseline_date, aoi.grid.res)
    out.counts.update(pcounts)
    pairs = [(p, payload(p, entries, aoi, with_chips)) for p in found]
    built = [(p, d) for p, d in pairs if p.new_class == BUILT and not p.before_baseline]
    if built and use_radar:
        try:
            radar.check_built(aoi, [d for _, d in built], [p.component for p, _ in built], as_of, log=log)
        except Exception as exc:  # radar down: keep the change, say so
            for _, d in built:
                d["radar"] = {"status": "radar_error", "error": f"{type(exc).__name__}: {exc}"[:200]}
                d["flags"] = sorted(set(d["flags"]) | {"radar_unavailable"})
        dropped = [d for _, d in built if d.get("radar", {}).get("status") == "not_confirmed"]
        out.counts["candidates_dropped_radar"] = len(dropped)
        pairs = [(p, d) for p, d in pairs if d not in dropped]
    out.candidates = [d for _, d in pairs]
    out.counts["candidates"] = len(out.candidates)
    out.counts["candidates_before_baseline"] = sum(1 for d in out.candidates if d.get("before_baseline"))
    out.water = []
    primary = aoi.masks["primary"]
    for e in entries:
        share = _water_share(e.cls, primary)
        if share is not None:
            out.water.append((e.last_date, share))
    if with_chips:
        _week_image(out, entries[-1], aoi, [p for p, d in pairs])
    return out


def _water_share(cls: np.ndarray, primary: np.ndarray) -> float | None:
    if not primary.any():
        return None
    c = cls[primary]
    inf = (c != MASKED) & (c != OTHER)
    return float((c[inf] == WATER).mean()) if inf.sum() >= 0.5 * primary.sum() else None


def _week_image(out: AssetResult, cur: Entry, aoi: AssetAOI, kept: list[Patch]) -> None:
    from shapely.ops import unary_union

    full = (0, aoi.grid.height, 0, aoi.grid.width)
    i = _chip_look(cur, full, newest=True)
    scene = cur.scenes[i]
    year, week, _ = out.as_of.isocalendar()
    changes = unary_union([_polygon(p.component, aoi) for p in kept]) if kept else None
    try:
        out.week_image_png = chips.render_week(cur.bands[i], grid=aoi.grid, primary_utm=aoi.primary_utm,
                                               buffer_outer_utm=aoi.buffer_outer_utm, changes_utm=changes,
                                               when=scene.acquired_at, scene_id=scene.id, week=f"{year}-W{week:02d}")
        out.week_image_date = scene.date
        out.week_image_scene_id = scene.id
    except Exception as exc:  # an image that cannot be drawn never stops the screen; it is reported
        out.counts["week_image_error"] = f"{type(exc).__name__}: {exc}"[:200]


# --- the screen ----------------------------------------------------------------------------------


def run(aois: list[AssetAOI], as_of: dt.date, workers: int = 16, with_chips: bool = True, use_radar: bool = True,
        log=print, verify_changes: bool = True) -> tuple[list[AssetResult], dict]:
    from shapely.ops import unary_union

    t0 = time.time()
    cfg = rules()
    wins = windows(as_of)
    bbox = unary_union([a.ring_ll for a in aois]).bounds
    picks: dict[str, dict] = {a.asset_key: {} for a in aois}
    available: dict[str, int] = {}
    scenes_total = 0
    for w in wins:
        if w.kind == "current":
            scenes = parse_items(search_items(bbox, w.start, w.end))
            limits = cfg["current"]
        else:
            scenes = archive_scenes(bbox, w.start, w.end)
            limits = cfg["reference"] if w.kind == "reference" else cfg["years"]
        scenes_total += len(scenes)
        by_aoi = {a.asset_key: scenes_for(a.ring_ll, w.start, w.end, scenes) for a in aois}
        if w.kind == "current":
            available = {k: len(v) for k, v in by_aoi.items()}
        log(f"{w.kind} {w.label} ({w.start} to {w.end}): {len(scenes)} scenes")
        chosen = fetch_looks(aois, by_aoi, as_of, limits["max_looks"], limits["min_clear_fraction"], workers=workers, log=log, label=w.label)
        if w.kind == "reference" and limits.get("fallback_start"):
            # Lakes the satellite did not record clear in the reference months: the earliest clear looks
            # of the fallback months (D-090: in 2015 Sentinel-2 recorded only part of the area).
            lacking = [a for a in aois if not chosen.get(a.asset_key)]
            if lacking:
                f0 = dt.date.fromisoformat(str(limits["fallback_start"]))
                f1 = dt.date.fromisoformat(str(limits["fallback_end"]))
                fb = archive_scenes(unary_union([a.ring_ll for a in lacking]).bounds, f0, f1)
                scenes_total += len(fb)
                fb_by = {a.asset_key: sorted(scenes_for(a.ring_ll, f0, f1, fb), key=lambda s: s.acquired_at) for a in lacking}
                log(f"reference fallback ({f0} to {f1}) for {len(lacking)} assets: {len(fb)} scenes")
                got = fetch_looks(lacking, fb_by, as_of, limits["max_looks"], limits["min_clear_fraction"], workers=workers,
                                  log=log, label="fallback", earliest_first=True)
                chosen.update({k: v for k, v in got.items() if v})
        for k, v in chosen.items():
            picks[k][w.kind + ":" + w.label] = v
    results = []
    for a in aois:
        try:
            r = detect_asset(a, picks[a.asset_key], wins, as_of, with_chips, use_radar=use_radar, log=log)
            r.counts["scenes_available"] = available.get(a.asset_key, 0)
        except Exception as exc:  # one asset failing never stops the screen; it is reported
            r = AssetResult(aoi=a, as_of=as_of, looks=0, first_look=None, last_look=None, counts={"error": f"{type(exc).__name__}: {exc}"})
        results.append(r)
    if len(results) >= 4:
        apply_drought_control(results)
    verified: dict = {}
    if verify_changes:
        from lake_protect import verify

        if verify.enabled():
            # detect-v4 (D-092): every change after the cut-off is tested against the place's whole image record
            # and independent sources; the API opens an incident only for a verified one.
            verified = verify.verify_results(results, as_of, log)
    meta = {
        "as_of": as_of.isoformat(),
        "rule_version": rule_version(),
        "rules_sha256": rules_sha256(),
        "collection": cfg["sentinel2"]["collection"],
        "reference_collection": cfg["reference"]["collection"],
        "catalogue_start": wins[0].start.isoformat(),
        "scenes_in_catalogue": scenes_total,
        "seconds": round(time.time() - t0, 1),
        "verification": verified,
    }
    return results, meta
