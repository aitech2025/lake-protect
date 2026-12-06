# Asset creation engine (M11)

Built 24 November 2026. It turns government records into assets and boundary versions, following the plan in `docs/asset-load.md`.

No data-sharing agreement exists yet, so this is a **template implementation**:
- every connector, rule and table is real;
- no government system is called;
- files arrive from an officer's drop folder or from fictional samples;
- the API transport refuses to run until an agreement is recorded.

Since D-088 two more connectors read files the owner supplied, and they are the lake register's
source: `irrigation_inventory` (the Irrigation and CAD tank inventory layer, GeoJSON) and
`hydraa_orr` (HYDRAA's ORR tanks layer, KML). They come only through the drop folder: no sample,
no API. Section 7 covers them.

## 1. The design compared with the code

| Design element (`asset-load.md`) | Before M11 | M11 adds | Still to build |
|---|---|---|---|
| **1. Lake list and department IDs** | 99 OpenStreetMap lakes, no department IDs | `asset_source_links`: each asset keeps the ID every source uses for it. Records match by their own ID, by another department's ID they cite, or by outline overlap | A tool for the boundary desk to merge or unlink assets |
| **2. Collect the files** | One GeoJSON file from OpenStreetMap | Four template connectors, each with a data contract. File drop and samples work; the official-API transport is a template | Real field names once agreements fix them; GeoPackage and shapefile reading |
| **3. Georeference scans** | None | Not done in the app: scans are georeferenced in QGIS before the drop. Each outline's positional error is stored, and outlines worse than 25 m are refused | A georeferencing checklist for the boundary desk |
| **4. Trace and check** | Geometry validity only | Validity, location (Telangana for real data, open sea for samples), positional error, and drawn area against recorded extent for parcels | Gap and overlap checks between neighbouring parcels |
| **5. Join the records** | Court register by CSV | Record of Rights joined to village parcels by survey number. Land category mapped from the recorded classification. Personal fields removed on arrival | Section 22A list; CCMS court cases |
| **6. Reconcile** | None | A boundary is never replaced by a weaker one. When two sources give the same status but different outlines, the current one is kept and a conflict is reported. Overlap, largest offset and area change are measured | A boundary-desk screen to resolve conflicts |
| **7. Certify** | `certified_by` field | Certification is carried from the source. A notified boundary must cite its notification reference and date, and a recovered parcel its order | Sign-off by Irrigation and Revenue, which needs the `revenue_officer` and `irrigation_officer` roles |
| **8. Publish** | Append-only versions; the cohort follows the status | The same, plus every boundary row records the file it came from and its positional error | Frozen reference image per asset |
| **Keep in sync** | Manual | Re-running the same files changes nothing; changed files add versions | Scheduled pulls once an API exists |
| **Core (lake bed)** | None | Tank and shikam parcels inside the boundary, with the lake-bed area, on the asset's register | A `core` boundary kind, used by the legal check for the government-land class |
| **Edge band** | None | Positional error stored on every boundary | The `near_edge` flag in the legal check |
| **Survey-number file** (CONTEXT.md 17.4) | Not built | For each asset: the survey numbers it touches, their Bhudhaar numbers, land category, extent and zone | Mutations, Section 22A entries and court cases by survey number |
| **No owner names** (17.10) | Detection is owner-blind | Personal columns are removed before a file is stored, and the parcels table has no column for a name | |

## 2. How a run works

```
transport ──► files ──► privacy filter ──► snapshot (hash, stored) ──► connector reads records
                                                                             │
   publish ◄── reconcile ◄── match to an asset ◄── validate ◄─────────────────┘
      │
      └─► new asset or new boundary version (append-only), links, parcels, survey numbers, legal documents
          tagged from the files it came from (M12), run record, audit log
```

| Part | File |
|---|---|
| Types, data contracts, reading helpers | `api/app/sources/base.py` |
| The connectors: four templates and the two State files (D-088) | `api/app/sources/connectors.py` |
| District and mandal from OpenStreetMap's boundaries (D-088) | `api/app/sources/places.py` |
| File drop, samples and the official-API template | `api/app/sources/transports.py` |
| Removing personal fields | `api/app/sources/privacy.py` |
| The engine | `api/app/sources/engine.py` |
| Settings: limits, areas, API blocks, per-source matching and watch area, outline precedence | `api/app/sources/sources.yaml` |
| Fictional samples and their generator | `api/app/sources/samples/` |
| Tables: snapshots, runs, links, parcels | `api/migrations/versions/0005_source_engine.py` |
| API | `api/app/routers/sources.py` |
| Desk page | `web/src/desk/Sources.tsx`; the register panel on `web/src/desk/Assets.tsx` |
| Command line | `python -m app.sources` |

**Status rules.**
- The Lake Protection Committee's notification is the only thing that gives a lake boundary a notified status.
- An Irrigation outline loads as `derived` (watch only).
- A HYDRAA recovered parcel is `physically_marked`, but only with its order reference and marking date.

**Never mixed.**
- Sample IDs are stored as `sample:<id>`, so a fictional record can never claim a real asset.
- Sample assets are demo assets: `is_demo`, with asset keys that start `sample-`.

**Dry run first.** A run is a preview unless it is applied. The preview runs every step inside a savepoint and rolls it back, so it shows exactly what loading would do.

## 3. Data contracts

Dates are `YYYY-MM-DD`. Geometry is WGS 84 Polygon or MultiPolygon. Lists inside a CSV cell are separated by `;`. `certified_by` names an office, never a person.

| Source | File | Required fields | Optional fields |
|---|---|---|---|
| HMDA Lake Protection Committee | `lakes.csv` | lake_id, lake_name, district, mandal, village, survey_numbers, area_ha, notification_status (final, preliminary or none) | lake_name_te, notification_ref, notification_date, notification_url, certified_by, positional_accuracy_m |
| | `ftl.geojson` | lake_id | positional_accuracy_m, method |
| Irrigation and CAD | `tanks.csv` | tank_id, tank_name, district, mandal, village | tank_name_te, hmda_lake_id, survey_numbers, ftl_level_m, weir_crest_m, surveyed_by |
| | `tank_outlines.geojson` (optional file) | tank_id | method, positional_accuracy_m, survey_date |
| CCLA, Survey Settlement and Land Records (Bhu Bharati) | `village_parcels.geojson` | district, mandal, village, survey_no | sub_division, positional_accuracy_m |
| | `ror_extract.csv` | district, mandal, village, survey_no, land_classification, extent_acres | sub_division, bhudhaar |
| HYDRAA | `ftl_layer.geojson` (optional file) | hmda_lake_id, lake_name, status | lake_ref, notification_ref, notification_date, positional_accuracy_m |
| | `recovered_parcels.geojson` (optional file) | parcel_ref, name, district, mandal, village, marked_on, order_ref | name_te, survey_numbers, recovered_on, positional_accuracy_m |

Each drop folder also needs a `manifest.yml`:

```yaml
source_date: 2026-12-01            # the date the department's data is as of
reference: "HMDA letter no. ..."   # the covering letter
agreement_ref: null                # once a data-sharing agreement exists
```

**Recorded classifications and the land category each maps to.**

| Recorded as | Land category |
|---|---|
| Sarkari, Government, Poramboke | government |
| Kunta, Cheruvu, Tank | tank |
| Shikam | shikam |
| Patta | patta |
| Assigned, Lavani patta | assigned |
| Inam | inam |
| Endowment, Devadaya | endowment |
| Wakf | wakf |
| Forest | forest |

Anything else loads as `unknown`, with a warning. Survey numbers are unique only within a village, which the register keeps in mind.

## 4. Running it

```bash
docker compose exec api python -m app.sources list                                    # the data contracts
docker compose exec api python -m app.sources run hmda_lpc --transport sample --items  # dry run, every record
docker compose exec api python -m app.sources samples --apply                          # all four samples, in order
docker compose cp ./my-drop/. api:/var/lp/storage/source-drops/hmda_lpc/               # an officer's files
docker compose exec api python -m app.sources run hmda_lpc --transport file_drop        # preview the drop
```

**API endpoints:**
- `GET /sources`;
- `POST /sources/{name}/runs` with `{"transport": "sample" | "file_drop" | "api", "dry_run": true}` (admin or nodal officer only);
- `GET /sources/runs`;
- `GET /assets/{id}/register`.

**On the desk:**
- The **Sources** page previews and loads each source. Admins and nodal officers can run loads; analysts, auditors and senior officers can view.
- On the **Assets** page, selecting an asset shows where its record came from and the survey numbers it touches.

The samples are not loaded into the development database. They sit about 15 km from the demo world, so loading them would widen the demo map. Load them when wanted with `samples --apply`; a demo reset removes them.

**What the samples show, in order (HMDA, Irrigation, HYDRAA, Bhu Bharati):**
1. Three lakes are created in cohorts B, C and D.
2. One lake is refused because it has no notification reference, and one waits because it has no outline.
3. An Irrigation outline does not replace a notified one.
4. A new Irrigation tank is created.
5. A tank that overlaps a lake but draws it differently is reported as a conflict.
6. An outline with 40 m error is refused.
7. HYDRAA's final notification moves lake B from cohort C to B as a new version.
8. A recovered parcel is created in cohort A.
9. 180 parcels load with the owner name and phone columns removed. Two extent mismatches and one unrecognised classification are reported, and the lakes' survey numbers are filled.

## 5. Switching on a real source

1. When the agreement is signed, set `agreement_ref`, `base_url` and `paths` in `sources.yaml`, and put the credential in `.env` under the named variable (for example `LP_SRC_HMDA_LPC_TOKEN`).
2. If the department's field names differ from the contract, change only that connector's mapping, and add a test with a small fixture.
3. Preview, read the conflicts and refusals with the boundary desk, then apply.

The API transport reads only the formats in the connector's contract (CSV, GeoJSON or KML). It stops on an HTML page, because GeoGuard does not read portal pages.

## 6. Tests

- **API:** `api/tests/test_sources.py`, 16 tests. Together with the earlier suites, 284 API tests pass.
- **Browser:** `e2e/tests/m11-sources.spec.ts`, 2 tests. It uses previews only, so it runs without a database reset.

## 7. The State's tank files (D-088)

The owner supplied two layers and asked for them to be the source of truth for lakes. Both load as
`derived` outlines: neither is a notification, so a real detection on them stops at `WATCH_LIST`
until an official boundary is loaded, as for the OpenStreetMap lakes before them.

| Connector | File | One record is | ID |
|---|---|---|---|
| `hydraa_orr` | `hydra_orr_tanks.kml` | a tank: its parts (placemarks with the same `ID`) joined into its whole recorded extent | `ID` |
| `irrigation_inventory` | `tg_waterbodies.geojson` | a tank polygon | `OBJECTID` |

**What is read.**
- Name, district, mandal and village. With no name, "Unnamed tank, <village>".
- District and mandal come from OpenStreetMap's boundaries (`data/areas/admin_orr.geojson`) where the
  app has them, so an official's area matches whichever source a tank came from. Elsewhere the file's
  own names, with the inventory's 2016 district names changed to today's (`INVENTORY_DISTRICTS`).
  Mulugu and Narayanpet were formed in 2019; their tanks keep the older district (Jayashankar
  Bhupalpally, Mahabubnagar) until district boundaries for them are loaded.
- An outline that crosses itself is repaired and the repair reported as a warning. A tank with no
  outline is refused.
- HYDRAA's assessment fields (its 2014 and 2023 status of each part, and the part's class) are not
  read. They stay only in the stored file: not on screens, not in detection.
- The privacy filter removes personal fields from KML (`SimpleField`, `SimpleData`, `Data`) as it does
  from CSV and GeoJSON. The inventory's `UID` column is removed by it.

**Matching (per source, in `sources.yaml`).** Besides the overlap test (IoU 0.5), an outline that lies
at least 80% inside one asset's outline, or holds at least 80% of it, is the same place
(`match_contained_share`), as long as it touches no other asset. One that touches two assets, or one
in part, goes to the boundary desk as a conflict. The overlap query finds outlines through the spatial
index first, so a run stays quick with tens of thousands of assets.

**Which outline is current (`outline_precedence`).** At the same status, HYDRAA's outline wins over
the inventory's, and both win over the OpenStreetMap outlines loaded before source runs. The winner
becomes a new boundary version; the earlier outline stays as a past version. A record that loses is
linked to the asset (`kept_preferred`) and changes nothing else. Two sources not in the list still go
to the boundary desk, as before. Within one run, a second record that would replace an outline
another record of the same file just gave is a conflict.

**Watched or listed (`watch_within`).** A new tank inside the ORR watch area
(`[78.22, 17.20, 78.72, 17.62]`, from `data/case_lake_search.yml`) is watched from the start. A tank
outside it is created not watched and waits in the tank register (`docs/locations.md`), where the
admin can start watching it. Its area in acres is measured from its outline.

**What a load of this size needs.**
- About 20 minutes for the inventory, in one transaction. The run's audit entries are written
  together at its end (`chain.defer`), so the audit lock is held for seconds and the desk keeps
  working.
- A larger lock table: each new boundary locks its asset until the transaction ends, so PostgreSQL
  runs with `max_locks_per_transaction=1024` (`docker-compose.yml`).
- The command line, not the Sources page: the page sends a run as one request, which a load of this
  size outlasts.

**Loading them.** HYDRAA first, then the inventory, so HYDRAA's outlines are in place when the
inventory is matched (the result is the same either way; the order only saves boundary versions).

```bash
docker compose exec api sh -c 'mkdir -p /var/lp/storage/source-drops/hydraa_orr /var/lp/storage/source-drops/irrigation_inventory'
docker compose cp source-data/hydra_orr_tanks.kml api:/var/lp/storage/source-drops/hydraa_orr/
docker compose cp source-data/tg_waterbodies.geojson api:/var/lp/storage/source-drops/irrigation_inventory/
# each folder also needs manifest.yml: source_date (YYYY-MM-DD) and reference
docker compose exec api python -m app.sources run hydraa_orr --transport file_drop            # preview
docker compose exec api python -m app.sources run hydraa_orr --transport file_drop --apply
docker compose exec api python -m app.sources run irrigation_inventory --transport file_drop --apply
```

**After a reset** (D-089): `app.seed.reset` loads both files from the drop folder by default, in
this order, after the role accounts. A reset does not clear the drop folder.

`source-data/greater_hyderabad_waterbodies.geojson` is not loaded: every feature in it is also in
`tg_waterbodies.geojson`.

