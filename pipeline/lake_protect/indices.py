"""Spectral indices and the land classes (CONTEXT.md section 8.4; detect-v3, DECISIONS.md D-090).

Every index is a normalised difference of surface reflectance, so it lies between -1 and +1 for
physical (non-negative) reflectance. Two faults made them misread dark water (D-090):

1. **Near-zero and negative reflectance.** Sentinel-2 L2A since processing baseline 04.00 carries an
   offset of -0.1, so over dark water a band can come out at -0.02. A ratio of such numbers is noise:
   NDBI +4.1, BSI +3.6 and NDVI +1.9 were measured over open water. Reflectance is now floored at a
   small positive value before any ratio, and every index is clipped to [-1, 1].
2. **Dark water read as land.** Water that is dark in every band (deep, or with a little turbidity in
   the 20 m SWIR band from the shore) can have SWIR just above green, a negative MNDWI, and fell to
   bare soil. A pixel dark in both NIR and SWIR is now water; and bare soil and built-up, which are
   bright in SWIR, need a minimum SWIR reflectance.
"""
from __future__ import annotations

import numpy as np

from lake_protect.rules import rules

MASKED, WATER, VEG, BARE, BUILT, OTHER = 0, 1, 2, 3, 4, 5
CLASS_NAMES = {MASKED: "masked", WATER: "water", VEG: "veg", BARE: "bare", BUILT: "built", OTHER: "other"}
CLASS_CODES = {v: k for k, v in CLASS_NAMES.items()}

# The defaults when a rule set predates detect-v3 (the tests' and old reports' rules).
REFLECTANCE_FLOOR = 0.005


def _floor() -> float:
    try:
        return float(rules()["classes"].get("reflectance_floor", REFLECTANCE_FLOOR))
    except Exception:  # noqa: BLE001 - no rule file: the default
        return REFLECTANCE_FLOOR


def _ratio(a: np.ndarray, b: np.ndarray, floor: float | None = None) -> np.ndarray:
    """(a - b) / (a + b) on reflectance floored at a small positive value, clipped to [-1, 1].
    NaN where either input is NaN (no data)."""
    f = _floor() if floor is None else floor
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    a2 = np.where(np.isfinite(a), np.maximum(a, f), np.nan)
    b2 = np.where(np.isfinite(b), np.maximum(b, f), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (a2 - b2) / (a2 + b2)
    out = np.clip(out, -1.0, 1.0)
    return np.where(np.isfinite(out), out, np.nan).astype(np.float32)


def mndwi(green, swir16):
    return _ratio(green, swir16)


def ndvi(nir, red):
    return _ratio(nir, red)


def ndbi(swir16, nir):
    return _ratio(swir16, nir)


def bsi(swir16, red, nir, blue):
    f = _floor()
    s, r, n, b = (np.where(np.isfinite(x), np.maximum(np.asarray(x, np.float32), f), np.nan) for x in (swir16, red, nir, blue))
    return _ratio(s + r, n + b, floor=f)


def classify(bands: dict[str, np.ndarray], clear: np.ndarray, cfg: dict | None = None) -> np.ndarray:
    """One class per pixel. Precedence: water, vegetation, bare soil, built, other."""
    c = cfg or rules()["classes"]
    w = mndwi(bands["green"], bands["swir16"])
    v = ndvi(bands["nir"], bands["red"])
    b = bsi(bands["swir16"], bands["red"], bands["nir"], bands["blue"])
    u = ndbi(bands["swir16"], bands["nir"])
    nir = np.asarray(bands["nir"], np.float32)
    swir = np.asarray(bands["swir16"], np.float32)
    valid = clear & np.isfinite(w) & np.isfinite(v) & np.isfinite(b) & np.isfinite(u)
    out = np.full(w.shape, OTHER, dtype=np.uint8)
    water = w > c["water_mndwi_gt"]
    if "water_dark_nir_lt" in c:
        # Dark in both NIR and SWIR: open water, whatever the sign of a ratio of two tiny numbers.
        with np.errstate(invalid="ignore"):
            water |= (nir < c["water_dark_nir_lt"]) & (swir < c["water_dark_swir16_lt"])
    with np.errstate(invalid="ignore"):
        bright = swir >= c.get("land_min_swir16", -1.0)
    veg = ~water & (v > c["veg_ndvi_gt"])
    bare = ~water & ~veg & bright & (b > c["bare_bsi_gt"]) & (v < c["bare_ndvi_lt"])
    built = ~water & ~veg & ~bare & bright & (u > c["built_ndbi_gt"]) & (v < c["built_ndvi_lt"])
    out[water] = WATER
    out[veg] = VEG
    out[bare] = BARE
    out[built] = BUILT
    out[~valid] = MASKED
    return out


def index_stack(bands: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """The four indices of one look or composite, for magnitude checks and the image series."""
    return {
        "mndwi": mndwi(bands["green"], bands["swir16"]),
        "ndvi": ndvi(bands["nir"], bands["red"]),
        "bsi": bsi(bands["swir16"], bands["red"], bands["nir"], bands["blue"]),
        "ndbi": ndbi(bands["swir16"], bands["nir"]),
    }
