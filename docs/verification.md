# Verifying a change, and the change in 3D (D-092)

The weekly screen (detect-v3, D-090) compares each watched place with its reference (late 2015, or the admin's baseline dates, D-091) and dates
a change with one look a year. One look a year cannot tell a lake drawn down for the season, a harvested
field or a wet year from fill, clearing or building. Since detect-v4 every change after the cut-off is
verified against the place's whole satellite record and independent sources before it can open an
incident. A verification describes physical change only. It is never a finding about anyone.

## What is read

| Source | What for | Where from |
|---|---|---|
| Sentinel-2 L2A, the clearest look of each half month over 4+ years, and every look of the last 90 days | The place's own record | Planetary Computer (archive), Earth Search (recent) |
| Sentinel-1 RTC, VV and VH | Radar: the ground now, apart from the images | Planetary Computer |
| JRC Global Surface Water occurrence, 1984–2021 | Whether the spot was lake | Planetary Computer |
| Impact Observatory annual land use, 2017–2023 | Whether the spot is a field that is harvested | Planetary Computer |
| Copernicus DEM GLO-30 (2011–2015) | The ground for the 3D scene | Planetary Computer |

All are open data. No government system is called. The settings are in `pipeline/lake_protect/detect_rules.yaml`
under `verification:`. They are versioned with the detection rules (`verify-v1`), and `enabled: false` turns the
stage off.

## The lines of evidence

Each line says `supports`, `against` or `cannot_say`, with its figures and, when it cannot say or is against, why.

1. **Its own record.** A robust seasonal fit (a mean and two harmonics, Tukey biweight) of the index that measures
   the change: water for fill, green cover for clearing, bare soil for levelling, built-up for building. It is
   fitted on the looks up to the last clear one. A look is out of range when it is both 3 spreads and the rule file's
   margin from what the season expects. A break is at least 4 such looks in a row, over at least 20 days, still
   out at the latest look, and not gone back since. `against` (as usual for the season) when the recent looks
   sit in the usual range.
2. **The lake's level** (fill only). This uses the share of the lake under water outside the change. If the lake
   was as low or lower before and this spot was under water, the line supports fill. If the lake was as full before
   and the spot was already dry, it is the lake's level. A dry lake, or one at its record low, cannot tell fill from
   its bed, so the change is held (`blocks`).
3. **The ground around it.** A ring 20 to 120 m out, of the same kind of ground in the reference. It asks whether
   the spot changed much more than its surroundings over the same season (`supports` below 35 %, `against` at
   60 % or more).
4. **Radar.** VV rising for fill and building, VH falling for clearing and levelling. It is controlled by the ground
   around it and by last year's season.
5. **Water since 1984.** Under water at least 25 % of the time supports that it was lake. Never water over a large
   area is against.
6. **Land use 2017–2023.** Cropland in 4 or more years is against clearing or levelling, because a harvest looks
   like this. Trees in 4 or more years supports clearing.

## The verdict

| Verdict | When | Opens an incident |
|---|---|---|
| `confirmed` | A lasting break, a line that tells it apart for its type, and an independent source (radar, the water record, land use) | Yes |
| `supported` | A lasting break and a line that tells it apart | Yes |
| `unconfirmed` | Not told apart yet, a line holds it, or the lines disagree (`conflict`) | No: withheld |
| `explained` | The season, the lake's level or a harvest explains it, and radar does not disagree | No: withheld |
| `not_run` | The test failed | Yes, as before verification |

The lines that tell a change apart are: for fill, the water level or the ground around it; for clearing and
levelling, the ground around it or land use; for building, radar or the ground around it. Radar and the water
record never confirm fill on their own, because a lake drawn down looks the same to both.

The raise list is `verification_raise` in `api/app/rules/config.yaml`. A withheld change is kept with its evidence.
It is audited on its place (`change.withheld`), shown in the location's weekly record as held back, and verified
again by every later screen. A change before the cut-off still closes as a record whatever its verdict.

When the dense record brackets the change inside the yearly bracket, its dates are used (flag `dated_by_record`).

## Where it is kept and shown

- `change_verifications` (migration 0027) is append-only and guarded by a trigger. It holds one row per
  verification: `screen`, `seen_again` (a later screen on an incident's change) or `recheck` (the worker).
  Each row keeps its rule version and the key of its 3D scene in storage (`scene3d/<asset>/<hash>.json`).
- On the incident page there is a panel with the verdict, a chart of the place's record (each look, the seasonal
  curve, the usual range, the break) and each line with its figures. It is shown to whoever may see the incident.
- The **3D** tab (`?tab=3d`) appears when there is a scene. It shows the DEM ground with the reference image (the
  baseline dates in force: late 2015 by default, or the admin's dates, D-091) or the newest image draped on it, the outlines, and each changed 10 m pixel raised and coloured by the month it changed.
  The slider replays the change month by month. The raised height is not measured, and the page says so. The
  scene comes from the incident's own file, and terrain tiles are made in the browser, so it works offline.

## Operating

- The weekly screen verifies as part of its run. Citizen reviews do not, because they must answer within a minute.
- Incidents opened before verification existed are verified by the reviewer service a few at a time
  (`GET /pipeline/verify-queue`, `POST /pipeline/verifications/{alert_id}`), or all at once with
  `lp verify-incidents --limit 300`. This never changes an incident's state.
- A place takes about a minute (recent looks come over the network); later runs reuse the cached reads.

## Not claimed

There is no accuracy figure. The scored blind backtest (M3) has not been run. The verification was tried on the
6 Dec 2026 screen's changes only to find faults in the method.
