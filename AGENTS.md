# GeoGuard project context

Read this before changing the code. The project was formerly called Lake Protect, so package names,
environment variables, Docker resources, local storage keys, and some docs still use `lake-protect`
or `LP_*`. Keep those identifiers stable unless a task explicitly calls for renaming them.

## What this project does

GeoGuard is a Telangana-focused prototype for monitoring lakes and government land. It connects a
weekly satellite screen to a reviewable incident workflow: show observed change, let officials
review it, retain the source records and boundary versions, route it to the relevant area, and
publish a monthly summary. A satellite observation is evidence of physical change, not a legal
finding. The system must not label a place illegal or recommend demolition.

The current app uses real lake locations. The owner removed the fictional demo world and demo maps
(D-065), but kept the demo role accounts for sign-in. Since D-088 and D-089 the State's tank files are
the only lake register: the Irrigation and CAD tank inventory and HYDRAA's ORR tanks, loaded through
the asset engine. Tanks inside the ORR are watched; the rest are listed in the tank register, not
watched, until the admin starts one. HYDRAA's outline is current where it has one, else the
inventory's. The 99 OpenStreetMap lakes and everything recorded on them were discarded on 5 Dec 2026
(D-089); `data/assets.geojson` is now only the browser tests' fixture (`LP_RESET_REGISTER=osm`) and
input to detection experiments. Never load it into the live register. All outlines are `derived`, so real detections stop at `WATCH_LIST`
until an official boundary is loaded. Do not imply that a real case has completed the field or legal
workflow. The scored blind backtest (M3) has not been run; there is no accuracy result to claim.

There are four personas (D-067): the **admin** maintains the application (people and their areas,
locations, sources, satellites, settings) and takes no step on an incident; the **senior official**
sees the State and gives the final approval and closes; the **district officer** sees only their
districts, reviews, sends field officers and recommends; the **field officer** sees only the
incidents assigned to them and submits field reports with photos and GPS. Who may see what is
enforced in `api/app/access.py`; who may take each step in `api/app/workflow/incidents.py`. The
public citizen report page is available without sign-in. English and Telugu are the supported
languages.

## Product and domain rules

- Officials make decisions. Imagery reports physical change only.
- Show boundary status and provenance wherever a boundary informs a case. Boundaries are versioned
  and append-only; never silently replace or downgrade one.
- Compare changes to the asset baseline. Old features are not new alerts.
- Keep detection owner-blind. Do not add claimant or owner personal data to detection results,
  ordinary screens, or evidence packs.
- Keep review and closure actions attributable and auditable. Follow the API state machine and its
  database guards; do not mutate incident state through a side path.
- Distinguish “not observed” or “no usable look” from “no change.”
- Government-source integrations are templates only until a data-sharing agreement exists. Do not
  add scraping or call a government system without an explicit decision.
  Exception by owner decision (D-074): ISRO's Bhoonidhi catalogue, searched and downloaded by the
  satellite worker with the State's account from `.env`; never store or show its credentials.
- Satellite source settings are managed in the app; detection thresholds remain in the versioned
  pipeline rules file.

## Code map

| Area | Location | Notes |
|---|---|---|
| React desk and public portal | `web/src/` | Vite, TypeScript, React Router, MapLibre, i18next. Pages are grouped under `desk/`, `bulletin/`, and `portal/`. |
| Shared map | `web/src/components/MapView.tsx` | One map everywhere (D-076): street map on a globe (`worldStyle.ts`), Sentinel-2 as the Satellite option and offline fallback, boundaries, clickable pins. |
| Overview | `web/src/desk/Dashboard.tsx` and `dashboard.css` | State → district → mandal → village → asset drill-down; data from `/dashboard`. |
| WhatsApp test UI | `web/src/desk/WhatsAppTest.tsx` and `whatsapp-test.css` | Admin-only local conversation simulator; API flag is off by default and simulated records are isolated. |
| Locations | `web/src/desk/Assets.tsx` | Asset list, map, selected asset, boundary versions, and monitoring controls. |
| Monthly bulletin | `web/src/bulletin/Monthly.tsx` and `monthly.css` | Monthly figures, SVG map and legend. SVG colors are drawn in `api/app/bulletin/render.py`. |
| Translations | `web/src/i18n/en.json`, `te.json` | Add/update both locales for user-facing strings. |
| API | `api/app/` | FastAPI routers, services, rules, workflow, notifications, and seed logic. |
| Database | `api/migrations/versions/` | Alembic migrations; PostGIS is used for geometry. Preserve database invariants. |
| Satellite pipeline | `pipeline/lake_protect/` | `lp` CLI, screening, detection, replay, basemap, and evidence-pack verification. detect-v3 (`since.py`, D-090) compares each place with its late-2015 reference. |
| Admin settings | `web/src/desk/Settings.tsx`, `api/app/routers/settings.py`, `api/app/services/settings.py` | D-091: baseline dates and cut-off, risk and field check rule versions (`rule_sets`), satellite pulls now (`screen_requests`). |
| Field visit analysis | `web/src/desk/FieldAnalysis.tsx`, `GET /field-analysis` | D-091: field reports with their checks; never the field officer. |
| Change verification and 3D | `pipeline/lake_protect/verify.py`, `scene3d.py`; `api/app/services/verification.py`; `web/src/desk/Verification.tsx`, `Scene3D.tsx` | D-092: detect-v4 verifies each change against the place's record before it opens an incident; `docs/verification.md`. |
| OpenStreetMap lakes (test fixture) | `data/assets.geojson` | The 99 lakes of the browser tests and detection experiments since D-089; not the live register. Treat as input data. |
| State tank files (D-088) | `source-data/`, `api/app/sources/connectors.py` (`irrigation_inventory`, `hydraa_orr`) | The lake register's source. Input data: load through the asset engine (`docs/asset-engine.md` section 7), never edit by hand. |
| Owner decisions | `DECISIONS.md` | D-055 onward records the current data, roles, notification, dashboard, citizen, real-data and satellite-source choices. |

## Local architecture

Docker Compose runs PostgreSQL/PostGIS, FastAPI, a notifier worker, an nginx-served web app, the
weekly satellite screener and the reviewer (citizen reviews and image series). One command starts
them all: `docker compose up -d --build` (D-080). The screener and reviewer need internet access;
only the browser tests (profile `e2e`) stay out of it. The desk
uses local tiles and can run offline after setup; screening and satellite review need internet.
Configuration is in `.env` (start from `.env.example`); never commit secrets. See `README.md` for
the current PowerShell setup and ports.

The web app calls the API under `/api`. `web/src/api.ts` owns the API base and auth helpers. API
business rules belong in services, not UI-only checks. Changes that alter persisted data or state
need the corresponding migration, audit behavior, and API validation.

## Documentation and conflict handling

Use these sources in this order when statements disagree:

1. The owner's latest request in the active conversation.
2. The latest applicable entry in `DECISIONS.md` (especially D-055 through D-066).
3. Current implementation and focused docs under `docs/`.
4. `README.md` for setup and the present-day product overview.
5. `CONTEXT.md` and older portions of `PROGRESS.md` as historical design context.

`CONTEXT.md` contains earlier scope and persona descriptions that were superseded: for example,
fictional demo data, more than two roles, and some unbuilt design-only features. Do not revive those
choices without a new owner decision. `PROGRESS.md` is a milestone history and may lag later
decisions; confirm current behavior in code and `DECISIONS.md`.

Focused references:

- `docs/weekly-processing.md` — weekly records, incidents and legal documents.
- `docs/locations.md` — kinds of land, admin-added locations and watch status.
- `docs/asset-engine.md` and `docs/asset-load.md` — source templates and boundary ingestion.
- `docs/downstream.md` — area-based notifications and overview behavior.
- `docs/citizen.md` — citizen report, review and status flow.
- `docs/DEMO.md` — presentation walkthrough; check its real-data assumptions before relying on it.
- `reports/m2-tuning/README.md` — detection tuning record; not a scored backtest.

## Recent UI request

On 25 Nov 2026, the overview map drill-down was clarified: a dot should open the specific monitored
location, and district/mandal views need direct navigation back to their parent. The monthly map
needs a clear color-keyed legend. Current implementation work is in `Dashboard.tsx`, `Assets.tsx`,
`Monthly.tsx`, their stylesheets, and both translation files. Preserve those interaction expectations
when extending these screens.

The admin-only WhatsApp intake simulator is on by default (`LP_ENABLE_WHATSAPP_SIMULATOR`, D-070). It
creates records flagged `is_demo=true` and uses the actual WhatsApp conversation handler. Since D-077
its reports and incidents follow the normal area rule. They show, marked "WhatsApp test", in lists,
location pages, navigation counts and the Overview, and their officials are told in the inbox. Keep
them out of outside channels (SMS, WhatsApp, SMTP email), the monthly bulletin, Analysis and Ask
GeoGuard.

Every incident carries a risk score (D-082, D-083, `api/app/rules/risk.yaml`): a rule-based triage aid,
append-only and audited, for officials and the admin only; the incident list is ordered by it. Never add it to a citizen page, message
or endpoint, and never present it as a finding.

Every field report gets a check (D-087, `api/app/rules/field_check.yaml`): a rule-based score of how far it
can be relied on as evidence, append-only and audited, for the district officer, the senior official and
the admin only. Never show it to the field officer, a citizen or Ask GeoGuard, and never present it as a
finding.

The weekly screen runs detect-v3 (D-090): every watched place is compared with its reference image of
November to December 2015 (early 2016 where 2015 had no clear look, from Planetary Computer), and a
change is dated with one look a year. A change already there by the cut-off becomes a closed record; one
seen again over a closed or dismissed incident is recorded on it, not opened again. The "before" image
is the reference, the "after" now; images are smoothed, never sharper than 10 m in detail.

The admin's Settings page (D-091) keeps new versions of the baseline dates and cut-off, the risk score
rules and the field report check rules in `rule_sets` (append-only; the newest is in force, else the
file), and queues satellite pulls the reviewer container runs. Rule loaders take the database session
(`risk.rules(db)`, `field_check.rules(db)`, `config.policy_cutoff_date(db)`); never read them through a
global session. Detection thresholds stay in the pipeline rule file; only the reference dates are set in
the app.

Every change after the cut-off is verified before it opens an incident (detect-v4, D-092, `docs/verification.md`): the
place's dense Sentinel-2 record, the lake's level, the ground around it, radar, the water record since 1984 and land
use. Only `confirmed`, `supported` or `not_run` open one (`verification_raise`); others are withheld, kept and verified
again each week. Verifications are append-only (`change_verifications`) and never change an incident's state. The
incident's 3D tab shows the change on the DEM ground; its raised height is not measured. Never present a verdict as a
finding.

Ask GeoGuard (`/ask`, D-071) is read-only: plan, access-scoped search, answer. It runs on Claude or on
Google Gemini (D-086, `LP_COPILOT_PROVIDER`); both go through `copilot._complete`. Never give it a tool
that writes, and never send it people's details (citizens, owners, claimants) or file contents.

## Change workflow

- Read the relevant decision and focused doc before changing workflow or data behavior.
- Keep user-visible labels in both translation files; prefer plain English and clear Telugu.
- Preserve URL-backed drill-down filters so a level can be refreshed or shared.
- Avoid broad refactors for a focused UI request. Do not rewrite real-data files by hand.
- When reporting work, state what changed and whether it was exercised. Do not claim tests or builds
  passed unless they were run.
