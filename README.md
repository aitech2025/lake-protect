# GeoGuard

Formerly Lake Protect, the name the TISC 2026 jury shortlisted. The code, the `lp` command, the `LP_`
settings and the Docker project keep the old name for now (DECISIONS.md D-061).

Prototype of a monitoring loop for Telangana's lakes and government land, with endowment and forest
land planned. `CONTEXT.md` is the
source of truth. `PROGRESS.md` shows what is built and what comes next. `DECISIONS.md` records every
choice that departs from, or fills a gap in, `CONTEXT.md`.

**Real data only** (DECISIONS.md D-065, D-088, D-089): the State's tank files are the only lake
register. Every tank in the Irrigation and CAD inventory and HYDRAA's ORR tanks is listed; those
inside the ORR are watched, screened from Sentinel-2 (and Sentinel-1 radar for built-up) by
`lp screen`, and the rest wait in the tank register for the admin to start watching. HYDRAA's outline
is current where it has one, else the inventory's. The 99 OpenStreetMap lakes, and everything
recorded on them, were discarded on 5 Dec 2026 (D-089); they remain only as the browser tests'
fixture. Plus the locations the admin adds and the places citizens report. Real incidents stop at the watch list, because no
official boundary is loaded yet (DECISIONS.md D-048). The fictional demo world and its drawn map
were removed at the owner's request; only the role accounts were kept.

The scored blind backtest (M3) has not been run, so no accuracy figure exists yet.

## Run

```powershell
Copy-Item .env.example .env      # then set LP_DB_PASSWORD, LP_JWT_SECRET and LP_PIPELINE_TOKEN
docker compose up -d --build     # every service: db, api, notifier, web, screener, reviewer (D-080)
docker compose exec -e LP_ALLOW_RESET=true api python -m app.seed.reset   # the role accounts + the State's tank files (about 20 min)
```

The reset loads the tank files from the drop folder (`docs/asset-engine.md` section 7); without them it
says how to load them. It deletes every record and generated file, so back up first. The scheduled
screener then runs the first weekly screen, since none is on record.

| Service | Address |
|---|---|
| Desk | http://localhost:8180 |
| Citizen portal | http://localhost:8180/report |
| API | http://localhost:8100/health (also under `/api` on the app's address) |
| Database | localhost:5544, bound to this machine only |
| Notifier | Reminders, escalations to the senior officials and the email outbox, every minute (`docker compose logs notifier`) |
| Screener | The weekly screen from space, every 168 hours; needs internet (`docker compose logs screener`) |
| Reviewer | Satellite reviews of citizen reports and the image series officials ask for, checked every 15 seconds; needs internet (`docker compose logs reviewer`) |

Four personas (DECISIONS.md D-067): the **admin** maintains the application and takes no step on an
incident; the **senior official** sees the State, approves recommendations and closes incidents; the
**district officer** sees their districts, sends field officers and recommends a decision; the
**field officer** sees the incidents assigned to them and reports from the place. The persona
accounts are one per persona (D-072): `demo.admin`, `demo.senior`, `demo.district` and `demo.field`, the
last two covering Hyderabad, Medchal–Malkajgiri, Ranga Reddy and Sangareddy. `data/accounts.yml` is the
whole list: `docker compose exec api python -m app.seed.accounts` switches off any other role account
(it is kept, with its history). They sign in with one click. How the weekly record, incidents and
legal documents work: [docs/weekly-processing.md](docs/weekly-processing.md).

The desk opens on the **Overview**, which drills down from State to district, mandal, village and
lake. Each official is notified about incidents in their own area:
- in the **Inbox**, where they acknowledge;
- by email;
- by SMS and WhatsApp, as templates held until a gateway exists.

The `notifier` service sends reminders after 24 hours and tells the admin after 48. The admin
manages areas and channels on the **Officials** page. Design: [docs/downstream.md](docs/downstream.md).

**Locations.** The admin adds a location on the **Locations** page, by drawing it on the satellite
map or uploading a GeoJSON or KML file. The next weekly screen includes it. Removing a location means
**Stop watching**, with a reason: nothing is deleted, and it can be watched again. The kinds of land
watched now and planned are listed in `api/app/categories.yaml`. Design:
[docs/locations.md](docs/locations.md).

**Satellites.** The admin keeps the satellite image sources on the **Satellites** page (D-066):
- **The weekly screen's optical source** (Sentinel-2 today) and the radar check (Sentinel-1);
- **sharper paid images,** with the price per sq km used for estimates.

The admin adds, changes, turns on or off and deletes them, and every change is logged. `lp screen`
and `lp review-reports` read the sources that are on at the start of each run. Detection
thresholds stay in `pipeline/lake_protect/detect_rules.yaml`.

**How changes are found (detect-v3, D-090).** Every watched place is compared with its reference
image of November to December 2015 (early 2016 where 2015 had no clear look), and each change is dated
with one look a year. A change already there by the cut-off (19 July 2024) is kept as a closed record.
The incident shows the reference image beside the newest look, the change outlined and shaded.

**Settings (admin, D-091).** The **Settings** page changes the reference dates and the cut-off, keeps
new versions of the risk score and field report check rules, and runs a satellite pull now for one
district, chosen places or every watched place. Every change needs a reason and is audited. The
**Field visit analysis** page lists field reports with their checks for the district officer, the
senior official and the admin.

**Citizens.**
- **How they report:**
  - on the public portal at `/report`, with no sign-in, in English or Telugu;
  - on WhatsApp, once the State's channel exists;
  - through staff, who enter 1070 calls and Praja Vani petitions on **Citizen reports**.
- **What happens to a report:**
  - the app finds the place;
  - it opens an incident, or joins one already open nearby;
  - it reviews the place with satellite imagery;
  - it tells the area's officials.

  The satellite review is done by the `reviewer` service, which starts with the app and needs
  internet.
- **What officials do** (both roles, D-064): acknowledge, add notes, compare satellite looks by
  date, attach the legal records, ask for a sharper image (the admin approves), approve or decline
  and close, each with a note, and put a reported place on the weekly watch.
- **How citizens hear back:** each report gets a reference. Its status page `/report/track/<ref>`
  shows every step in their language, and SMS or WhatsApp updates start once a gateway is set up.
- **Design:** [docs/citizen.md](docs/citizen.md).

The presentation script is in [docs/DEMO.md](docs/DEMO.md). After the first build the desk needs no
internet: tiles, image pairs, fonts and the app are all local. Satellite reviews and looks need it.
The Map page and the Overview show an online street map on a globe when there is internet, and fall
back to local outlines and the Sentinel-2 tiles when there is not (D-068). To keep them fully local,
build the web image with `$env:LP_BASEMAP_STYLE="offline"; docker compose build web`.

**Ask GeoGuard** (`/ask`, D-071, D-086) answers questions about locations, incidents, documents and
records with Claude (Anthropic) or Gemini (Google). It is off until a key is set in `.env`:
- **Claude:** `LP_ANTHROPIC_API_KEY=<key>` (model `LP_COPILOT_MODEL`, default `claude-opus-5-5`).
- **Gemini:** `LP_GEMINI_API_KEY=<key>` from Google AI Studio (model `LP_GEMINI_MODEL`, default
  `gemini-3.8-flash`). When that model is busy at Google or out of free quota, the next model in
  `LP_GEMINI_FALLBACK_MODELS` is asked (default `gemini-3.5-flash,gemini-2.5-flash`), each once.
- **Both keys:** `LP_COPILOT_PROVIDER=gemini` or `anthropic` picks one; otherwise Claude is used.

Then `docker compose up -d api`. It needs internet, and it sends the question and the matching records'
details (never people's details or file contents) to the provider. **On Gemini's free tier, Google may
use what is sent to improve its products**; use a paid Gemini tier or Claude for real government records. The admin's
**WhatsApp test** page is on by default (`LP_ENABLE_WHATSAPP_SIMULATOR`, D-070).

**Image series** (D-074): on any incident, the officers working it can ask for the latest and past
months of satellite images of the place. The reviewer service, which starts with the app, fetches
them (needs internet). Every picture is centred on the incident's outline, drawn in yellow, and after
the standard view the worker measures what each clear look shows inside the outline and around it
(D-087): land cover, greenness and wetness, as charts and a table. To add ISRO's Bhoonidhi scenes, put
the State's account in `.env` (`LP_BHOONIDHI_USER`, `LP_BHOONIDHI_PASSWORD`), restart the API and the
reviewer, and use **Test the connection** on the Satellites page. **Analysis and reports** (D-075) has
weekly and monthly charts with filters, and downloads a PDF or CSV report. Every location, incident
and citizen report has **Directions** to it in Google Maps (D-073).

Every field report gets a **check** (D-087, `api/app/rules/field_check.yaml`): how far it can be
relied on as evidence, from its GPS position and accuracy, its photos' own time and place, its timing,
its detail and what the satellite saw. Officials and the admin see it; the field officer does not.

## Real data: the screen from space

The pipeline runs on the host, in the venv outside OneDrive. It needs internet; the desk does not.

```powershell
$env:LP_CACHE_DIR = "C:\lp-cache"                       # imagery cache, never inside OneDrive
$env:LP_PIPELINE_TOKEN = "<same value as in .env>"
C:\lp-cache\venv\Scripts\lp screen                       # weekly screen: watch list in, candidates and coverage out
C:\lp-cache\venv\Scripts\lp basemap --upload             # offline Sentinel-2 base map for the real-lake maps
C:\lp-cache\venv\Scripts\lp replay reports\screen\<date>  # browser-test stack only: resend a saved screen of the 99 test lakes
C:\lp-cache\venv\Scripts\lp detect --asset <asset_key>   # one or more lakes from data/assets.geojson, report only
C:\lp-cache\venv\Scripts\lp assets-areas                 # district, mandal and village of each real lake (OpenStreetMap)
```

Government sources (asset creation engine, `docs/asset-engine.md`). No data-sharing agreement exists yet, so they read files:

```powershell
docker compose exec api python -m app.sources list                                    # data contracts
docker compose exec api python -m app.sources run hmda_lpc --transport sample --items  # dry run
docker compose exec api python -m app.sources samples                                  # preview the four fictional samples (never loaded)
```

The State's tank files (D-088) load from the drop folder, HYDRAA's first. A full load takes about
20 minutes, so run it from the command line, not the Sources page; the desk keeps working meanwhile.
After a reset, load them again. Steps: `docs/asset-engine.md` section 7.

```powershell
docker compose exec api python -m app.sources run hydraa_orr --transport file_drop --apply
docker compose exec api python -m app.sources run irrigation_inventory --transport file_drop --apply
```

Install once: `py -m venv C:\lp-cache\venv`, then `C:\lp-cache\venv\Scripts\pip install -e "pipeline[geo,osm,dev]" planetary-computer`.
Rules are in `pipeline/lake_protect/detect_rules.yaml`; the tuning record is `reports/m2-tuning/README.md`.

## Test

```powershell
docker compose exec api pytest                 # API: invariants, incidents, weeks, documents, notifications, overview
C:\lp-cache\venv\Scripts\python -m pytest pipeline/tests -p no:cacheprovider
sh scripts/e2e.sh                              # browser tests after a reset and a replay (Chromium in Docker)
```

The browser tests write test records (reports, decisions): run them on a separate stack, such as
`docker compose -p lakeprotect-preview`, and reset it afterwards.

To prove the desk runs with no internet, start the stack on an internal network and run the walkthrough:

```powershell
$env:COMPOSE_PATH_SEPARATOR=":"; $env:COMPOSE_FILE="docker-compose.yml:docker-compose.offline.yml"
docker compose down; docker compose up -d --wait db api notifier web
sh scripts/e2e.sh m9-desk
Remove-Item Env:COMPOSE_FILE; docker compose -f docker-compose.yml -f docker-compose.offline.yml down; docker compose up -d
```

## Tools

- `lp verify-pack <zip> --manifest-sha256 <hash>`: recompute every hash in an evidence pack.
- `lp assets-osm`: rebuild `data/assets.geojson` from the saved OpenStreetMap response.
- `lp detect`, `lp screen`, `lp replay`, `lp basemap`: the detection pipeline (above).

Keep `node_modules`, virtual environments and the imagery cache outside this OneDrive folder. The
containers use named volumes, and the pipeline venv is at `C:\lp-cache\venv`.
