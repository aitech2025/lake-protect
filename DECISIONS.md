# Decisions

Choices that change, or fill a gap in, `CONTEXT.md`. `CONTEXT.md` itself is not edited.

## Owner instructions that override CONTEXT.md

### D-001: Build order changed by the owner (5 Nov 2026)
`CONTEXT.md` section 12 orders M0 to M9 and stops after M3. The owner's instruction is: M0, M1,
then M4 to M9 on demo data with demo image pairs, then M2 and M3, with the stop moved from after
M3 to after M9, and the backtest reported at the end.

**Reading applied:** build M0, M1, M4 to M9, stop and report, then build M2 and M3 and report the
backtest as section 8.6 requires.

**Conflict inside the instruction:** its "when to stop" list still says not to start M4 until the
owner replies "Continue to M4". M4 now comes before M3, so that line cannot apply. The goal line
wins. The section 8.6 report and the "partial result, not a Gate 1 pass" wording still apply at M3.

**Consequence to keep in view:** section 1 puts the backtest first because it shows whether
detection works before anyone sees a pitch. Under this order the demo exists before there is any
detection result, so section 14's "open with its real result" cannot be used yet, and the demo
must not imply that detection has been shown to work.

### D-037: CONTEXT.md section 17 and two refined decisions (owner's request, 7 Nov 2026)
The owner asked for research on Telangana's officials, personas, detection by stage, alert
contents, escalation, due diligence, a drill-down dashboard and citizen reporting, and asked that
the pitch stop presenting the solution as free-data based. Recorded in CONTEXT.md (not silently):
- Section 17 added, with sources.
- "Free data first" is replaced by tiered imagery with an open provider choice (17.9). The cost
  figures in section 16 assume free screening and need revising if commercial screening is chosen.
- Owner-blind detection is refined (17.10): land category, Section 22A, court cases and disputes are
  shown on every alert, and names of owners and claimants only after field confirmation. Rule 4's
  wording is extended to say so.
- The citizen channel moves from "out of scope" to "solution design, not in the current build".

### D-039: Real lakes use HYDRAA's policy cut-off as their baseline (owner, 23 Nov 2026)
The owner chose 19 July 2024 as `baseline_date` for real lakes, replacing D-014's enrolment date
(6 Nov 2026). Only change first seen after it can alert (rule 3), so the first screen looks back
over the period HYDRAA says it acts on. The value is in `data/case_lake_search.yml` (`registry`)
and in every asset feature. The loader updates an existing asset's baseline and writes an
`asset.baseline_changed` audit event. D-014 still applies to any feature without a baseline.

### D-044: Priorities for the jury round (owner, 23 Nov 2026)
The proposal was shortlisted for the TISC 2026 jury, due within a week. The owner's order: real
Sentinel-2 detections flowing into the existing app on real lakes first; radar, the scored
backtest and production hardening after. This is M2 plus M10 (PROGRESS.md), ahead of M3.

### D-055: Government records become the boundary system of record (owner, 24 Nov 2026)
The owner's plan: first load each government lake's core, FTL and buffer from Bhu Bharati, CCLA
and revenue records (cadastral and survey-number maps), use that as the system of record, then
compare satellite images weekly against a baseline date that is not yet final. The proposal is in
`docs/asset-load.md`, with how private land-record apps build survey-number maps and what is copied
from them (the pipeline, not the sourcing: no portal scraping, no bought app data).

It keeps section 6.1 cohorts, append-only boundary versions (D-011) and the section 8.2 sources.
**Proposed, not built:**
- a `core` boundary kind: the lake bed, from survey numbers classed as tank or shikam;
- certification by Irrigation (FTL) and Revenue (survey numbers) as a maker-checker step;
- a positional accuracy per boundary and a `near_edge` flag near zone lines;
- a frozen reference image per asset at the cut-off.

The baseline stays 19 July 2024 (D-039) until HYDRAA and counsel confirm it (section 15).

### D-057: Two roles, a simple incident lifecycle, a weekly record per asset, legal documents (owner, 24 Nov 2026)
The owner asked for four things:
- a processor layer that screens every asset weekly and keeps each week's result, change or not;
- each change named plainly (construction, land fill, levelling, clearing) and opened as an
  incident for officials to review;
- legal documents tagged to every asset;
- only two personas: admin, who runs the application, and viewer.

The owner chose that viewers record reviews, that a simple lifecycle replaces the workflow, and
that every asset gets an image every week. Built as M12 (`docs/weekly-processing.md`):
- **Roles.** `admin` and `viewer`; migration 0006 maps every other account to viewer.
  - The field app, field assignment, two-person closures, escalation timers, the officer record
    and the readiness checklist are removed (code in git history).
  - Section 6.5's state machine is replaced by `app/workflow/incidents.py`: OPEN, UNDER_REVIEW,
    CONFIRMED or DISMISSED, CLOSED. The database keeps its guards: start open, change only
    through the lifecycle, resolution matching state.
- **Legal check.** It runs as before. Its verdict now decides only whether a change closes at once
  (out of scope, legacy, authorised: resolution `auto`). A court matter or an unconfirmed
  boundary keeps the incident open and flagged.
  - Invariants 1, 2, 3 and 5 guarded steps that no longer exist.
  - Rule 2 ("only confirmed boundaries can lead to action") becomes a flag on the incident:
    action is decided outside the application.
- **Weekly record.** `asset_screens` gains the ISO week, the week's image and the changes, each
  linked to its incident. Demo runs are marked `is_demo` so the real summary never shows them.
- **Documents.** `asset_documents` is append-only, holding a file with its hash or a reference.
  The source engine tags what each record came from.
- **Deliberately kept:**
  - the evidence pack, now holding reviews, decisions and documents;
  - the hash-chained audit log;
  - the monthly page, now counting new, reviewed, confirmed and waiting over 14 days;
  - the alert table and URL names (`/alerts`), so links and audit entries stay stable.

### D-058: detect-v2 adds levelling (owner, 24 Nov 2026)
**The rule.** Levelling is `other>bare`: ground that was neither water nor dense vegetation becomes
bare earth. Clearing stays `veg>bare`. It owns stage `land_levelled`, as clearing does.

**Not tuned yet.** The rule was not tuned on the tuning lakes (D-045), so it may raise more false
changes on dry scrub. The novelty, established and seasonal controls apply to it as to every
other change type.

**Freeze before scoring.** The rule file must be frozen with a git tag before the scored backtest
(section 8.6), and M3 must report levelling separately.

### D-056: The asset creation engine is built as templates (owner, 24 Nov 2026)
The owner asked for two things: compare the solution with the code, then build the data source
layer that collects records from Bhu Bharati and other government sources and creates assets. No
agreement exists, so it is built as templates. Built as M11 (`docs/asset-engine.md`).

Choices made:
- **No government system is called.** Files come from a drop folder or fictional samples. The
  API transport is a template. It refuses to run without an agreement reference, and it refuses
  HTML, so it can never become a portal scraper.
- **Only the Lake Protection Committee's notification makes a lake boundary notified.** It must
  cite its reference and date. Irrigation outlines load as `derived`. HYDRAA recovered parcels
  load as `physically_marked`, with their order.
- **Reconciliation never lowers a boundary's status.**
  - A different source giving the same status is a conflict, and the current boundary is kept.
  - The same source may revise its own outline.
- **Matching** tries, in order:
  1. the source's own ID;
  2. an ID it cites;
  3. overlap. An overlap of 0.5 or more is a match; 0.1 to 0.5 is a conflict.
- **Personal columns are removed before the file is stored.** The snapshot keeps both hashes, as
  received and as stored, and the names of the removed columns, never their values.
- **Samples are demo data** in open sea at 81.62 E, 14.62 N. `sample:` link IDs keep them apart.
- **An asset's survey numbers are a union.** Declared ones are never dropped automatically.
- **Not built yet:**
  - maker-checker certification;
  - the `core` boundary kind in the legal check;
  - the `near_edge` flag;
  - the frozen reference image;
  - merging or unlinking assets.

### D-059: Officials are notified by area, and must acknowledge (owner, 25 Nov 2026)
The owner asked for the downstream layer and chose two parts: notify officials by area (the admin
sets each official's districts or mandals), and a drill-down dashboard (D-060). Feeds to department
systems and a weekly report per district were not chosen. Built as M13 (`docs/downstream.md`).

This replaces section 17.5's routing and escalation matrix, which needed the roles D-057 removed:
- **Who is told.**
  - A new incident that stays open goes to the officials whose area holds the asset, and to every
    admin. Each must acknowledge it.
  - Changes the legal check closes at once, and changes seen again on an open incident, notify no
    one: they appear in the weekly digest.
  - A decision tells the area's officials and the incident's reviewers.
  - An asset with no district reaches the admin, whose message says no official covers it.
- **Acknowledgement and follow-up** (section 17.5's "acknowledged within 24 hours, then repeated
  and escalated", with two roles):
  - a reminder after 24 hours;
  - every admin told after 48 hours;
  - a review or an admin's step counts as acknowledging;
  - the request lapses once the incident is decided, but still counts as late.
  - The `notifier` service runs this every minute. It replaces the escalation worker D-057
    removed.
- **Channels** (section 17.5: in-app, SMS, WhatsApp, email):
  - In-app always.
  - Email to a local outbox folder by default, or through the State's relay (`LP_EMAIL_TRANSPORT=smtp`).
  - SMS and WhatsApp are templates, like the M11 connectors: every message is held until a gateway
    agreement and a registered DLT template, or an approved WhatsApp template, exist. A held
    message is never sent later.
  - Demo data never leaves the machine.
- **Weekly digest.** After each stored weekly screen: one per person, per week, per dataset.
- **Seeing is not restricted by area.** Everyone still sees every incident (D-057). Areas decide
  who is told.
- **Privacy.**
  - Messages carry no owner or claimant names (17.10) and no judgement of lawfulness.
  - Contact details are seen only by the admin. The audit log records that they changed, never
    their values.
  - Demo contacts use `.invalid` addresses and numbers no Indian mobile can have.

### D-060: A drill-down overview from State to lake, with OpenStreetMap areas for the real lakes (owner, 25 Nov 2026)
Section 17.7's dashboard, scaled to two roles:
- **Levels.** State, district, mandal, village, lake or parcel, then incident. It is the home page
  for both roles.
- **Figures at every level.** Assets watched, seen clearly this week, changed this week, new
  incidents, awaiting review, under review, waiting over 14 days, confirmed, and notifications
  acknowledged within 24 hours.
  - "Share of deadlines met" became the acknowledgement figure, as there are no deadlines since
    D-057.
  - Citizen reports and per-officer overdue lists are not built.
- **Every number opens the incidents behind it.** The incident list takes the same area and
  rule, and a test checks the counts agree.
- **Skipping levels.** A level no asset in the area records is skipped: real lakes have no
  village. Assets with no district are grouped as "area not recorded".
- **Real lakes' areas.** In production, district, mandal and village come with the government
  record (M11). For the 99 OpenStreetMap lakes, `lp assets-areas` places each lake inside
  OpenStreetMap's district (admin level 5) and mandal (admin level 6) boundaries, by a point on
  its surface. Every lake is marked as placed this way, "not the revenue record", and the overview
  says so. The saved response makes the placement reproducible offline.
- **Demo areas.** The demo world gains two fictional districts, four mandals and eight villages.
  Each demo official also covers real districts, so the real lakes' incidents reach someone.
- **Time in the demo.** Officials' steps in the demo move to 09:00 IST the next day. A seed run
  before 10:00 IST is dated now instead of 10:00, so nothing in it is dated in the future.

### D-061: GeoGuard, kinds of land, and locations the admin adds or stops watching (owner, 25 Nov 2026)
The owner asked for three things: rename the platform **GeoGuard**; cover government land, with
endowment and forest land later; and let the admin add or remove a location to monitor. Built as
M14 (`docs/locations.md`).

- **Name.**
  - The owner chose GeoGuard, the name of their own architecture drafts ("Telangana GeoGuard").
    They were told GeoComply sells a product called GeoGuard (VPN and proxy detection). Check the
    trademark before any public launch.
  - The jury shortlisted the proposal as "Lake Protect", so present it as "GeoGuard (shortlisted as
    Lake Protect)".
  - The owner chose to rename only what people see before the jury: the desk, sign-in, titles,
    emails, SMS templates, the monthly page, evidence packs and the docs.
  - Code names stay until after the jury: the `lake_protect` package, `lp`, the `LP_` settings,
    the Docker project and volumes, and the folder.
  - Demo contacts move to `@geoguard.invalid`.
- **Kinds of land** (`api/app/categories.yaml`):
  - Each kind groups asset types and gives labels in English and Telugu, custodians, the boundary
    source, the changes that matter, and the primary boundary kind (FTL with a buffer, or parcel).
  - Lakes and water bodies, and government land (revenue, agency, recovered), are watched now.
  - Endowment and forest land are **planned**. Their asset types are in the database (migration
    0008), and the desk lists them greyed out with what each still needs. The API refuses them.
  - Switching one on is a configuration change, once its needs are met.
  - Detection and the legal check are the same for every kind. Forest needs its own tuning before
    it goes live, because leaf fall looks like clearing.
- **Adding a location** (admin, real data only, inside Telangana):
  - The outline is drawn on the Sentinel-2 map or uploaded (GeoJSON or KML).
  - **A drawn outline is "derived":** watch only, never field action (CONTEXT.md rule 2). A
    confirmed status needs the reference of its notification, order or survey.
  - Size limits are 2,000 sq m to 50 sq km.
  - An outline that overlaps a watched location by half or more (intersection over union) is
    refused. Add a boundary version to that location instead.
  - The district is required, so routing by area (D-059) works.
  - The baseline defaults to the policy cut-off.
  - The location becomes an asset like any government record, and the next weekly screen includes
    it.
- **Removing is "stop watching", never deleting.**
  - Boundaries are append-only, and a location's weeks, incidents, documents and packs are the
    record.
  - Stopping takes a reason and is reversible.
  - A stopped location leaves the watchlist, and stops counting as watched on the overview, in the
    digest and on the monthly page.
  - Its open incidents stay open.
  - Every start and stop is an append-only `monitoring_changes` row. The database lets
    `assets.monitored` change only through one.

### D-062: Citizen channels, upstream and downstream (owner, 25 Nov 2026)
The owner asked for the citizen interaction channels, both ways. Built as M15 to CONTEXT.md 17.8
(`docs/citizen.md`).

- **Upstream:**
  - a public web portal (`/report`, no sign-in);
  - a WhatsApp conversation;
  - staff entry for 1070 calls, Praja Vani petitions and visits.

  Every report:
  - gets a random reference;
  - is placed on a watched location (inside, buffer, watch ring) or outside them;
  - is merged with an open report within 100 m from the last 60 days;
  - is linked to an incident within 150 m;
  - becomes a `signals` row;
  - is notified to the area's officials and the admin by the D-059 routing, needing acknowledgement
    unless it already sits on an incident.

  A report never makes a finding on its own.
- **Downstream:**
  - **Every step is an event** with a public note in English, Telugu and Urdu. Notes never name an
    officer, owner or claimant, never show evidence, and never judge lawfulness.
  - **Where citizens read them:** on the status page by reference, and by SMS or WhatsApp if they
    asked for updates.
  - **Steps the system takes:** an incident opening on the place, the admin's decision (which
    closes the report), and the weekly screen seeing the place clearly with no change.
  - **Steps officials take:** they record checks; the admin closes with one of four reasons or
    passes the report to a named department.
- **Channels that need the State:**
  - SMS needs the gateway and two DLT templates.
  - WhatsApp needs a Business agreement (HYDRAA's number or MeeSeva on WhatsApp), the app secret
    and an approved template.
  - Until then their messages are held and never sent later, and the WhatsApp webhook refuses
    messages.
  - The portal says SMS updates are not available yet and does not ask for a number.
  - The desk has a WhatsApp simulator for demo data.
- **Privacy (DPDP Act 2023):**
  - Name and phone are optional, kept only for updates and only once verified (one-time password,
    WhatsApp, or staff).
  - They are removed 90 days after closing.
  - Officials see a masked number only.
  - Photos are re-encoded, which drops EXIF.
  - Rate limits use a salted hash of the address.
  - The history and messages are append-only in the database.
  - Repeated false reports flag their source; they are not blocked.
- **Urdu** is on the portal only. The desk stays English and Telugu. The Noto Nastaliq Urdu font is
  bundled, so the offline demo renders it.
- **Not in this build:** WhatsApp photo download (needs the provider's media token), voice notes,
  a public map or district figures, and overview figures for reports.

### D-063: A citizen's report opens an incident with a satellite review; no Urdu (owner, 25 Nov 2026)
The owner asked for two changes:
- remove Urdu;
- route every report from every channel through the regular incident flow: the app finds the
  place, reviews it with satellite imagery, and notifies the officials, who work it with reviews,
  a sharper image, a decision and closing, each with a note.

Built as M16 (`docs/citizen.md`). This replaces D-062's report-only steps (record a check, close
with a reason, link).

- **Urdu removed:**
  - English and Telugu only, on the portal, WhatsApp and every note;
  - existing Urdu rows become English;
  - the Nastaliq font is dropped.

  This departs from CONTEXT.md 17.8 ("English, Telugu and Urdu") at the owner's request.
- **Finding the place:**
  - from the pin;
  - or from words that name exactly one watched location (flagged for officials to check);
  - otherwise the admin puts it on the map.

  District and mandal come from the location or, outside every location, from OpenStreetMap
  boundaries (not the revenue record). Survey numbers at the pin are shown when loaded.
- **The incident:**
  - **Where the report goes:** a report next to an open incident joins it, and a report of a place
    already reported follows that report. Any other report opens a **citizen incident**
    (`alerts.origin = 'citizen'`).
  - **The citizen incident's outline** is the reported spot, a 30 m circle, with the change the
    citizen named.
  - **Outside every location** a "reported place" is made: a 50 m circle, kind "Places reported by
    citizens", not on the weekly watch. Without it the incident would have no place or boundary,
    and every existing view, notification and pack expects both.
  - **The legal check is kept but never closes a citizen incident:** an official always looks.
    This departs from section 6.2 for citizen incidents only.
- **The satellite review:**
  - **Demo:** at once, from the demo world, including a change the weekly screen has not seen yet.
  - **Real:** `lp review-reports` (the `reviewer` service, every 5 minutes, needs internet) screens
    the location now, with the weekly screen's rules.
  - **The result:** the nearest change within 150 m, no change, no clear look, or failed after three
    tries. Its images and scenes become the incident's.
  - **Officials are told** when the incident opens, and again (`satellite_review`) when a real
    result arrives.
- **The regular flow is passed on to the citizen:** under review, sharper images asked for,
  confirmed, dismissed, or dismissed as passed to a department. The admin may mark the report as
  false when dismissing. Officials' notes stay inside.

### D-064: Officials and the admin work a citizen's incident from one panel (owner, 25 Nov 2026)
The owner asked that when an official sees an incident a citizen reported, they can:
- acknowledge it and add notes;
- request a satellite image of the reported place: the latest, or a past date to compare;
- approve, decline or close it, with notes;
- attach the legal records.

For now **both roles do all of it** (owner's answer): officials and the admin alike review, attach
legal data, request images, approve or decline with notes, and add the place to the weekly watch.
The owner chose **both kinds of image**: a fresh Sentinel-2 look at once, and a sharper paid image
that the admin approves before anything is ordered.

Built as M17 (`docs/citizen.md` section 5a). On incidents the satellite found, D-057's split stays:
officials review and the admin decides.

- **Acknowledge:**
  - once per person, with an optional note;
  - clears what that person was sent about the incident;
  - the first acknowledgement moves an open incident to under review, and the citizen is told
    "An official is reviewing it".
- **Notes:** any number, by either role. They are kept for good (append-only) and never shown to
  citizens.
- **Satellite looks:**
  - **Kinds:** the latest clear image, or the newest one on or before a chosen date (from 1 Jan
    2017, when Sentinel-2 images of Telangana start, to today).
  - **Kept apart:** each look is kept next to the first review. It never replaces the incident's
    own images, so the evidence stays what it was when the incident opened.
  - **Comparing:** officials tick two looks to see them side by side.
  - **Demo:** answered at once.
  - **Real:** answered by `lp review-reports` with `as_of` set to the chosen date.
  - **Who hears the result:** only the person who asked.
- **Sharper image:**
  - an official's request waits for the admin, who approves or declines it with a note;
  - the admin's own request is approved as made;
  - nothing is ordered in the prototype, and the citizen is told sharper images were asked for.
- **Legal records:**
  - **Snapshot:** a dated snapshot of what the app holds at the spot, each item with its source:
    - land records under the reported spot;
    - the boundary's status and notification reference;
    - the location's legal documents, court cases, permits and authorised works;
    - the latest legal check.
  - **What is not connected:** the snapshot also lists the sources not yet connected, to be
    checked by hand: the Section 22A list, Bhu Bharati, live CCMS and eCourts status, and police
    FIRs.
  - **Kept:** snapshots are append-only, so an earlier one is never changed.
  - **Documents:** either role can attach a legal document (a file or a reference). It is kept on
    the location too.
- **Approve, decline, close:**
  - **Notes:** required on each step.
  - **Approve** confirms and **decline** dismisses, optionally as passed to a department or marked
    false.
  - **An open incident** has its review started first.
  - **The admin is told** of every decision an official takes.
- **Weekly watch:**
  - a reported place (D-063, not watched) can be put on the weekly watch with a reason and a
    better name, by either role;
  - every screen from then on looks at it;
  - the citizen is told.

This widens D-057 for citizen incidents only: there an official may take the admin's steps.

### D-065: Real data only; the demo world and its maps are removed (owner, 25 Nov 2026)
The owner asked to remove the demo world and every demo map, so that GeoGuard holds only real
data. Asked how people would sign in, since every account was a demo account, the owner chose to
**keep the demo accounts** and remove only the demo world.

Built as M18. This reverses CONTEXT.md section 13's two-world rule and D-044's "demo and real
apart".

- **Removed:**
  - **The demo world:** its seed (`app/seed/demo*.py`, `data/demo/world.yml`) and fictional
    places, incidents, reports and records.
  - **The drawn demo map:** tiles and route.
  - **The demo sensor** that answered citizens' satellite reviews at once.
  - **The portal's demo mode:** `?demo=1`, demo phone numbers and on-screen codes.
  - **The desk:** the WhatsApp simulator, the demo/real switch and the demo badges.
- **Existing databases:** migration 0012 deletes every demo and sample row, then every row that
  pointed at one.
  - **Kept:** the role accounts, and the audit log whole, so its hash chain still verifies.
  - **How:** it switches the append-only guards off for its own transaction only, so it needs
    the database owner's superuser role, as in the Docker image.
- **The role accounts** (`demo.admin`, `demo.viewer1`, `demo.viewer2`) stay. They now come from
  `data/accounts.yml`, with real districts only, and still sign in with one click. They are role
  accounts, not people; real sign-in waits for the State's identity system.
- **Citizen reports** are taken in Telangana only (the State's box). Every satellite review and
  look waits for the screener (`lp review-reports`, needs internet).
- **The fictional sample registers** (source templates, D-015) stay as previews: the app and the
  `app.sources` command refuse to load them.
- **Tests** keep their fictional fixtures in the test database. Fixtures that must be in the State
  use a Telangana test point (`tests/factories.py`). `is_demo` stays in the schema: it is false
  for every real record and marks test fixtures only.
- **Reset:** `app.seed.reset` now loads the real lakes and the role accounts. `lp replay` puts the
  saved real screen back.

### D-066: The admin maintains the satellite image sources (owner, 25 Nov 2026)
The owner asked that the admin maintain satellite configurations: view them, change and update
them, delete one, and add new ones. Asked what a configuration covers, the owner chose **image
sources only**. Detection thresholds stay in the versioned rule file.

Built as M19 (the **Satellites** page; `api/app/services/satellites.py`).

- **A source** has:
  - a purpose: the weekly screen and satellite looks (optical), the radar check for built-up, or
    sharper images on request;
  - a name, a provider, and its resolution and revisit;
  - for screening, the catalogue address (STAC) and collection, and for optical the scene cloud
    limit;
  - for sharper images, the price per sq km and the smallest order;
  - a licence line, notes, and on or off.
- **Seeded** (migration 0013) with the sources the app used until now, at CONTEXT.md 8.1's figures:
  - Sentinel-2 L2A (Earth Search) and Sentinel-1 RTC (Planetary Computer);
  - ISRO/NRSC (price on request);
  - commercial archive ($26/sq km) and tasking ($55/sq km).
- **Rules:**
  - **Optical:** exactly one source screens. Turning one on turns the other off; the one in use
    can be neither turned off nor deleted.
  - **Radar:** at most one source. With none, the screen runs without the radar check and says so.
  - **Sharper images:** any number. Officials choose among those that are on; the price and the
    smallest order make the estimate.
  - **The key never changes:** requests keep a deleted source's key.
  - **The log:** every change, with the values before and after, and every deletion, with its
    reason, is in the audit log, and the page shows the latest changes.
- **The pipeline:**
  - `lp screen` and `lp review-reports` read the sources that are on (`GET /pipeline/satellites`)
    at the start of each run.
  - Only the source settings can change from the app: catalogue, collection, cloud limit, licence
    line, and the radar check on or off. Bands and every detection threshold stay in the rule file.
  - Settings that differ from the rule file go into the run's `rules_sha256`, so two runs on
    different sources never share a hash.
  - If the app does not answer, the run uses the rule file's sources and says so.
- **Why thresholds are not on the page:** the scored backtest (M3) must run on rules fixed and
  tagged before the run (section 8.6). A threshold changed from a screen would break that.

### D-067: Four personas, district scope and a field visit with two-step approval (owner, 28 Nov 2026)
The owner replaced D-057's two roles with four personas:
- **Senior official** (`senior_official`): sees State-level data (locations, maps, incidents,
  records, citizen reports, the monthly page and the audit log).
- **Admin** (`admin`): maintains the application (users and their areas, locations, sources,
  satellites, integrations, system status). Sees everything; takes no step on an incident.
- **District officer** (`district_officer`): like the senior official, but sees only the districts
  (or mandals) set for them on the Officials page.
- **Field officer** (`field_officer`): sees only the incidents assigned to them, visits the place,
  attaches photos, GPS and documents, and submits a field report.

Asked how the review runs, the owner chose:
- **Two steps.** The district officer recommends approve (a real change) or decline (not a real
  change); the senior official gives the final approval and closes.
- **Declining a field report sends it back** to the same field officer, with a note, for another
  visit or more evidence.
- **The admin maintains only**: no review, assignment, decision or closing.
- **A field visit is optional**: an officer may recommend from the satellite evidence alone.

Built as M21 (migration 0019, `app/workflow/incidents.py`, `app/access.py`):
- **Lifecycle.** OPEN, UNDER_REVIEW, FIELD_VISIT, FIELD_REPORTED, RECOMMENDED, CONFIRMED or
  DISMISSED, CLOSED. The database guards stay: start open, change only through the lifecycle, the
  resolution matching the state.

  | Step | Who |
  |---|---|
  | Start the review (OPEN to UNDER_REVIEW) | district officer of the area, senior official |
  | Assign or reassign a field officer (to FIELD_VISIT) | district officer of the area, senior official |
  | Withdraw a field visit (to UNDER_REVIEW) | district officer of the area, senior official |
  | Submit the field report (to FIELD_REPORTED) | the assigned field officer |
  | Return the field report (to FIELD_VISIT) | district officer of the area |
  | Recommend approve or decline (to RECOMMENDED) | district officer of the area |
  | Approve the recommendation (to CONFIRMED or DISMISSED) | senior official |
  | Return the recommendation (to UNDER_REVIEW) | senior official |
  | Close | senior official |
  | Close at once on the legal check | system |

- **Default chosen where no district officer covers the place** (not the owner's words): an asset
  with no district, or in an area no active district officer covers, would otherwise never get a
  recommendation. There the senior official takes the district officer's steps and decides in one
  step; the audit entry says the area had no district officer. The Officials page shows the gap.
- **Seeing.** The API filters every list and refuses every record outside a person's scope:
  incidents, locations and their weeks, boundaries, documents and inspections, citizen reports,
  the overview and the search. Field officers see the incidents ever assigned to them and the
  locations of those incidents. Registry, records, the monthly page, sources and the full audit log
  are State-level (senior official and admin). This replaces D-059's "seeing is not restricted by
  area" for district and field officers.
- **Citizen incidents** follow the same steps (D-064's "both roles do all of it" ends). District
  officers and senior officials acknowledge, add notes, request satellite looks and sharper images,
  attach legal records and documents, and add the place to the weekly watch. The senior official,
  not the admin, approves a sharper paid image. A dismissal passed to a department, or marked
  false, is set in the recommendation and applied on approval.
- **Notifications** (D-059 updated): a new incident goes to the district officers of its area and
  to every senior official; to the admin only when no district officer covers it. An assignment
  and a returned report go to the field officer; a field report to the area's district officers; a
  recommendation to every senior official; a returned recommendation to the recommending officer.
  An unacknowledged incident is escalated to the senior officials after 48 hours, not the admin.
- **Accounts.** Migration 0019 maps each `viewer` with an area to `district_officer`, and any other
  to `senior_official`. The role accounts become demo.admin, demo.senior, demo.district1 and
  demo.district2 (the old viewers, renamed), demo.field1 and demo.field2 (`data/accounts.yml`).

### D-068: The Map page and the Overview open on a world map fitted to Hyderabad (owner, 28 Nov 2026)
The owner found the map page "looking like an image, not a map" and asked for a map like Google
Earth on the Map page and the Overview: Hyderabad first, zooming out to Telangana, India and the
globe, always opening fitted to Hyderabad inside its box.
- **Base map.** OpenFreeMap's OpenStreetMap street style (no key, no account) on MapLibre's globe.
  - **Labels:** Latin script only; the map renderer cannot join Telugu letters.
  - **Borders:** country borders from India's point of view (Natural Earth 1:10m,
    `ne_10m_admin_0_countries_ind`, public domain). The tiles' own national and disputed lines are
    hidden.
  - **Telangana:** the State's outline (OpenStreetMap relation 3250963, simplified to about 100 m)
    is drawn on top.
  - **Files:** these outlines are `web/public/context/*.geojson`. They are map context, not legal
    boundaries.
- **Satellite.** A Map/Satellite switch lays the Sentinel-2 tiles of the ORR area (D-047) over the
  street map. Each browser remembers the choice.
- **Fit.** Each map opens fitted to its locations, or the ORR box when there are none.
  - **Panels:** the fit keeps the locations clear of the heading, legend and note drawn over the map.
  - **Resizing:** the map fits again when its box changes size, until the viewer moves it.
  - **Fit button:** puts the map back on the locations at any time.
- **Internet.** For these two maps this reverses D-047's "the real-lake maps need no internet".
  - **What leaves:** the street map comes from tiles.openfreemap.org, which sees the part of the
    map being viewed. No user or case data is sent.
  - **Offline:** with no internet, or with `LP_BASEMAP_STYLE=offline` at build time, the maps fall
    back to local files: country shapes, borders, Telangana and the Sentinel-2 tiles.
    `LP_BASEMAP_STYLE` can also name another style URL.
  - **Other maps:** the incident, location and report maps are unchanged.
  - **Offline check:** M9 allows only the base-map host and checks that the Overview map still
    draws without it.

### D-069: Every real lake has a village, and one area picker serves every list (owner, 28 Nov 2026)
The owner asked that every lake carry its village, mandal and district, and that the district and
mandal dropdowns work everywhere in the app.
- **Village.** OpenStreetMap has no revenue-village boundaries around Hyderabad. `lp assets-areas`
  therefore names each lake's village after the nearest OpenStreetMap place inside its mandal:
  1. a village, town or suburb within 5 km;
  2. otherwise a hamlet, locality or neighbourhood within 3 km;
  3. otherwise any village, town or suburb within 8 km, in any mandal.

  All 99 lakes have one: 70 are named after suburbs and 29 after villages, the farthest 4.4 km away.
  - **Source:** each lake's `village_source` gives the OpenStreetMap node and its distance, and says
    "not the revenue village". The loader copies it into the audit entry.
  - **Saved response:** `data/sources/overpass_places_orr.json`.
  - **Replaced later:** government records replace these villages when they are loaded.
- **Overview.** A mandal now lists its villages and a village its lakes. D-060's skipped village
  level no longer applies to the real lakes. A village view has "Back to mandal".
- **Area picker.** Locations and Incidents share one District → Mandal → Village picker
  (`web/src/components/AreaFilter.tsx`).
  - **Lists:** each list holds only the areas inside the one picked above it. Picking a lower level
    first fills in the levels above.
  - **Address:** the area is kept in the address, so a narrowed list can be refreshed and shared,
    and the Overview's links open with the area shown in the picker.
  - **Incidents:** the API applies the area.
  - **Add location:** suggests districts, mandals and villages from the locations already recorded.
  - **Officials:** area assignment stays district and mandal, as notifications are routed by those
    (D-059).

### D-070: Page structure, records with documents, the monthly page by area, and the simulator (owner, 28 Nov 2026)
The owner asked for these changes to the desk.
- **Incidents.** All / Lakes / Government land are the page's top tabs, kept in the address
  (`?land=`). The state filter and the other filters sit below them.
- **Locations.** Four top sections: All, Lakes and water bodies, Lands, Citizen reported
  (`?group=`).
  - **Lands:** holds government land, endowment land and forest land (`?kind=`). A planned kind
    shows its custodians and what it still needs instead of an empty list.
  - **Citizen reported:** shows the reports, or the places made from them.
- **Registry.** District, mandal and village filters on registered assets and reported places. The
  filtering is done on the server: a registered asset takes its area from the location it is
  bridged to (migration 0017).
- **Records.** Each register (permits, court cases, authorised works) has a View tab (the default)
  and, for the admin, an Upload tab. Location documents keep their own tab.
  - **Adding one record:** with its document (PDF, PNG or JPEG, the D-057 checks). The footprint is
    the chosen location's outline, or WKT. CSV import stays.
  - **Deleting:** admin only, with a reason of at least 5 characters. The record is marked removed
    (who, when, why) and stays in the database. From then on legal checks and the legal records
    attached to citizen incidents no longer use it; decisions already made stay as they were.
  - **Database guard (migration 0020):** refuses a real DELETE, an undone removal, and a replaced
    document.
  - **Audit:** additions, imports, removals and downloads (`records.added`, `records.imported`,
    `records.removed`, `export.record_document`).
- **Monthly page.** District officers now have it too, for their own areas (this changes D-067's
  "State-level"). The figures, the map, the waiting list and the PDF follow the reader's scope with
  the same rules as every list (app.access). The PDF names the scope. The list of stored PDFs stays
  State-level.
  - **On screen:** the world map of the Overview (D-068).
  - **Print this page:** prints the screen, map included.
  - **Download PDF:** the stored official copy, with its own drawn map.
- **Officials.** People are a list showing which of Email, SMS and WhatsApp are on (with a warning
  when one is on but has no address or number). Clicking a person opens their details to edit.
  - **Delivery log:** closed until opened, then filtered by person, channel and status.
  - **Columns:** the reader chooses which columns to show; each browser remembers the choice.
- **Citizen operations** becomes **Citizen channel health**, with a plain explanation. It answers
  three questions: can citizens reach us (web form, staff entry, WhatsApp), are they hearing back
  (SMS and WhatsApp updates, retries), and are their places being looked at (the satellite looks
  waiting).
- **WhatsApp simulator.** On by default (`LP_ENABLE_WHATSAPP_SIMULATOR`, now `true` in `.env` and
  the compose default), in Administration.
  - **What it creates:** a citizen-reported incident through the real conversation handler. The
    admin sees it in Incidents and Citizen reports, marked "WhatsApp test".
  - **What stays the same:** it is still `is_demo`, so no official is notified, nobody but the
    admin sees it, and the Overview and monthly totals leave it out. This narrows the earlier
    "out of live lists" rule to "out of everyone else's lists".

### D-071: Ask GeoGuard, a read-only copilot (owner, 28 Nov 2026)
The owner asked for a chatbot that answers questions in plain language about assets and documents
using an AI model. Built as `/ask` (all personas) with the Claude API (`claude-opus-5-5`):
- **Three fixed steps, not an open-ended agent.**
  1. Claude turns the question into a structured search (area, name, kinds of record, incident
     states, change types, time window). It sees the area names the official may use, never a
     record.
  2. The API runs that search with the official's own access rules: a district officer's areas
     only, and records are State-level.
  3. Claude answers from those results alone, linking each record it names.
- **What reaches Anthropic.** The question, earlier turns, area names, and the matching records'
  metadata: names, areas, boundary status, incident states, document titles and references. Never
  a citizen's name or number, an owner or claimant, or file contents.
- **Rules in the prompt.** No legal finding, no naming of who is responsible, no recommended action
  against anyone, and estimated boundaries are said to be estimates (CONTEXT.md section 6.8).
- **Audit.** Every question is logged with the search it became and the number of records it
  returned (`copilot.asked`, `copilot.failed`).
- **Set-up.** Off until `LP_ANTHROPIC_API_KEY` is set; the page says so. It needs internet, as the
  screener does.
- **Refusals.** Server-side refusal fallback (`fallbacks: "default"`) is on.

### D-072: One sign-in account per persona (owner, 28 Nov 2026)
The owner asked that the sign-in page show only the admin, the senior official, the district officer
and the field officer, one account each, each with its own permissions (D-067).
- **The accounts.** `demo.admin`, `demo.senior`, `demo.district` and `demo.field`.
  - **Areas:** the district and field officers cover Hyderabad, Medchal–Malkajgiri, Ranga Reddy and
    Sangareddy, the four districts that hold the watched lakes. Every lake therefore has an officer
    of each kind, and incidents route as before. The admin can narrow their areas on the Officials
    page.
  - **Replaced:** `demo.district1`, `demo.district2`, `demo.field1` and `demo.field2` (D-067).
- **`data/accounts.yml` is the whole list.** `python -m app.seed.accounts`, also run by the reset:
  - creates any missing account;
  - gives a listed account its file role and switches it back on;
  - switches off every other role account.
- **Nothing is deleted.** A switched-off account keeps its history: the audit log and incidents
  refer to it. It can no longer sign in, use an old token, or be notified.
  - **Open field visits:** an account with one stays on until the visit is reassigned.
  - **Audit:** each step is logged (`user.created`, `user.role_changed`, `user.retired`).
- **Live database.** The live database still held nine accounts from earlier persona sets: seven
  senior officials, including `demo.analyst`, `demo.reviewer`, `demo.nodal`, `demo.legal` and
  `demo.auditor`, and no district or field officer. The load put it right.

### D-073: Directions to every location and incident (owner, 29 Nov 2026)
The owner asked that every asset and alert carry its location, so field officers, officers and the
admin can navigate to it with Google Maps on a phone or the web.
- **The point.** A location's point is a point on its current outline (`ST_PointOnSurface`), now in
  every location's record (`lat`, `lon`). An incident's point is a point on the change, as before.
  A citizen report's point is the citizen's pin.
- **Where it shows.** Each location's page, each incident's page and each citizen report show the
  coordinates, a copy button and **Directions**. The incident page also shows village, mandal and
  district.
- **Directions.** Google's universal Maps link
  (`https://www.google.com/maps/dir/?api=1&destination=lat,lon`). On a phone it opens the Google
  Maps app, on a computer the Maps website. Only the coordinates go to Google, and only when the
  person taps it.

### D-074: Image series on request, with ISRO's Bhoonidhi (owner, 29 Nov 2026)
The owner asked that a reviewer of a citizen's incident can ask for the latest and 3 months of past
satellite images of the place, which the platform fetches and shows: an ad hoc run on top of the
weekly screen. The owner also asked to include Bhoonidhi (ISRO/NRSC) and holds an account. This is
the explicit decision AGENTS.md requires before GeoGuard calls a government system.
- **Who asks.** The officers working the incident (its district officer and the senior officials)
  and the field officer on its visit. They choose 1 to 12 months (3 by default) and say why; any
  incident can have a series, one at a time. The admin takes no step (D-067).
- **Who answers.** The satellite worker (`lp review-reports`, the `reviewer` service). It now checks
  every minute and needs internet.
  - **Sentinel-2:** one true-colour picture for each look where at least 60% of the place is clear,
    newest first.
    - **Same stretch for every date:** reflectance 0 to 0.3, gamma 0.6, so dates compare like for like.
    - **At least 1 km across:** a small reported place keeps its surroundings.
    - **Cloudy looks are counted, not shown:** "no picture" is never read as "no change".
  - **Bhoonidhi:** when the State's account is set up and the ISRO source (`isro_nrsc`) is on, it
    lists the catalogue entries over the place in the same months.
    - **Collections:** set in that source's collection field; LISS-IV MX70 of Resourcesat-2 and 2A
      by default.
    - **LISS-IV picture:** only when the officer ticks "also fetch", it downloads the newest online
      LISS-IV product and makes a false-colour picture (near-infrared, red, green; LISS-IV has no
      blue band) at 5 m.
    - **Limits:** the client keeps its tokens, logs out, and waits on Bhoonidhi's limits (20
      sign-ins an hour, 3 searches a second, 2 downloads a minute).
- **No finding.** It detects nothing and tells no citizen. Officials compare the pictures, add a
  note, and may add the place to the weekly watch (`POST /alerts/{id}/watch`, D-064).
- **Where it shows.**
  - **Incident page:** each series, newest first.
  - **Location's Imagery timeline tab:** every series asked for on that location's incidents.
  - **Incident timeline:** the request and the answer as steps.
  - **Inbox:** the official who asked gets "Satellite images ready" (or "could not be fetched") when
    the worker finishes.
- **Records.** `image_series` (migration 0021).
  - **Fixed once finished:** a finished series does not change, and no row is deleted.
  - **Audit:** the request, the answer and each picture viewed are logged.
  - **Failures:** a failed run is retried; it gives up after 3 attempts.
- **The account.** `LP_BHOONIDHI_USER` and `LP_BHOONIDHI_PASSWORD` in `.env`, read by the API and
  the reviewer. It is never stored in the database or shown.
  - **Satellites page:** shows whether the account is set up, and has an audited "Test the
    connection" that signs in, lists the collections and logs out.
- **Checked live (30 Nov 2026), with the State's account.**
  - **Download:** one LISS-IV MX70 L2 product is a 622 MB zip that took 84 s. It holds
    BAND2/3/4.tif (UTM 44N, 5 m output from 5.8 m, 10-bit) and a `.meta` file whose
    `CloudPercent` is "-NA-".
  - **Picture reader:** works on the real product. Next to Sentinel-2 at the same lakes the same
    week, LISS-IV is visibly sharper (buildings, tracks, shorelines) and lines up with the
    outlines.
  - **Footprint fix.** A catalogue entry's footprint is the product rectangle, but the picture is a
    strip slanted inside it. Scenes are now chosen by that strip (`picture_footprint`, checked
    against the real corners), so a 600 MB download is not spent on a scene that misses the place.
  - **How often:** over 12 months each of the 99 lakes was in a LISS-IV picture on a median of
    6 days (2 to 11), before clouds. Sentinel-2 passes every 5 days.
  - **Decision:** LISS-IV stays a close-up for a reviewed incident, not the weekly screen.
  - **Cloud check before download (owner, 30 Nov 2026).** Each product's free public preview
    (about 160 m a pixel) is looked at over the place first. A pixel at least 70/255 in every band
    counts as cloud, and so do its neighbours. Clear ground on these previews stays under about 45.
    - **Order:** the newest of the 8 newest products that is at least 90% clear goes first, then
      those at least 60% clear. Cloudy ones are never downloaded.
    - **Shown:** the share is the picture's "clear" figure and a "Clear on preview" column in the
      ISRO scenes table.
    - **Checked:** on 15 Hyderabad previews from April to November 2026. 14 Nov is 100% clear and
      22 Jul 0% (overcast); the speckled 2 Nov pass is 28–41% clear over the lakes.
    - **The token is never sent to the preview site.**
  - **Simulated natural colour (owner, 30 Nov 2026).** LISS-IV has no blue band.
    - **Method:** red, green and blue are each a linear mix of its green, red and near-infrared
      bands. The mix is fitted to the nearest clear Sentinel-2 look within 30 days, on the same
      ground at 10 m, by a trimmed least-squares fit: the worst-fitting fifth of the pixels is set
      aside, which keeps a change or a cloud from steering it. The Sentinel-2 pictures' fixed
      stretch is then applied.
    - **What comes from where:** only the colours come from Sentinel-2; every shape is LISS-IV's
      own.
    - **Labels:** the picture says "Natural colour, simulated", with the Sentinel-2 date.
    - **Fallback:** with no clear reference, or a fit below R² 0.6, it falls back to false colour.
    - **Checked:** the 14 Nov product fits R² 0.89–0.91 at Patancheru Cheruvu and 0.73–0.77 at
      Gangaram Cheruvu.
  - **Other collections:**
    - The open catalogue has no Cartosat pictures; only the 30 m CartoDEM elevation product.
    - NISAR S-band radar (about 6 m, every 5 to 6 days since July 2026) sees through cloud, and
      EOS-04 FRS-1 (about 3 m) has only 7 dates. Both are left for a later decision.

### D-075: Analysis and reports (owner, 29 Nov 2026)
The owner asked for a separate section for data analysis and reporting, with graphs and charts,
monthly and weekly filters, and reports.
- **Where.** A new **Analysis** group in the menu holds **Analysis and reports** (`/analytics`) and
  the monthly page. It is for the admin, senior officials and district officers (their own areas).
- **Filters.** In the address, so a view can be refreshed or shared:
  - the period (last 13 or 26 weeks, last 6 or 12 months, or chosen dates);
  - weekly or monthly counting;
  - district, mandal and village;
  - lakes or other land.
- **Figures.** Counted with the Overview's and monthly page's rules (`app/services/analytics.py`).
  - **New incidents:** by origin. Incidents closed automatically are not counted.
  - **Decisions:** confirmed and dismissed by the date decided, from the audit log, and the median
    days to a decision.
  - **Citizen reports:** by channel.
  - **Clear looks:** the share of weekly looks that were clear.
  - **Breakdowns:** by district, by what changed, and by state, with the locations that had the
    most incidents.
  - **Never counted:** simulator test records.
- **Charts.** One axis each, the validated default categorical colours (blue, orange, aqua, yellow),
  stepped separately for dark mode. Each chart has a legend, value labels, a hover readout and a
  table view.
- **Reports.** Every export is audited (`export.analytics`).
  - **PDF:** totals, two charts, the breakdowns and the full period table.
  - **CSV:** the period table and the breakdowns; it opens in Excel with Telugu names.

### D-076: One map everywhere; citizen reports cleared (owner, 30 Nov 2026)
- **Map.** Every map in the app is now the Overview's map (D-068): a street map on a globe, with
  the Map/Satellite switch and the fit button. This covers Locations, Incidents, a location's page,
  an incident's page, the registry, adding a location, reports and the public report page. The
  Sentinel-2 tiles are the Satellite option, and the map falls back to them when there is no
  internet. There is no longer a separate tile-only map.
- **Citizen reports cleared.** At the owner's request, every citizen report on the live stack was
  removed so the owner can file new ones later. The citizen report and WhatsApp features stay.
  - **What went:** reports 1 and 2; their incidents LP-2026-0078 and TEST-2026-0102; their
    candidates and records checks; their satellite reviews and notices; and the two "Reported
    place" locations (131, 135) with their boundaries. Every WhatsApp conversation and message
    went too.
  - **Done once, by script, in one transaction.** The delete guards were off only inside it.
  - **Audited.** The audit log keeps the history and records `citizen.reports_removed`; its
    chain still verifies.
  - **Backup:** a database copy from before the removal is in `backups/`, which git ignores.
  - **Print:** the page.

### D-077: Test incidents seen by area; reported places open; citizen figure; navigation counts (owner, 30 Nov 2026)
The owner asked for four changes to the desk.
- **"Open the location" works.** It is on a citizen report and on an incident page. It now opens a
  place a citizen reported as well as a watched location. Before, a reported place gave "not found".
  - **The location page:** marks the place "Place reported by a citizen", with its 50 m circle, its
    incidents and its reports. It offers no "manage" link, because the place is not on the weekly
    watch. The Locations list still holds only watched locations.
- **WhatsApp test incidents are seen by area.** This replaces D-070's "admin only".
  - **Who sees them:** the WhatsApp simulator's reports and incidents follow the normal area rule
    (D-067). So a senior official and the district officer whose area holds the place see them,
    still marked "WhatsApp test". A field officer sees them once assigned.
  - **Counts:** they count in the lists, the navigation numbers and the Overview.
  - **Notifications:** their officials are told in the inbox, marked as a test. This applies to new
    events only; nothing is sent again for the earlier test incident TEST-2026-0103.
  - **What stays the same:** the outside channels never send a test note (no SMS, WhatsApp or SMTP
    email). The monthly bulletin, Analysis and Ask GeoGuard leave tests out.
- **Overview.** In the Casework card, the "awaiting the senior official's approval" tile becomes
  "reported by citizens, to decide".
  - **What it counts:** incidents a citizen's report opened that are not yet decided.
  - **Where it leads:** to those incidents (`/alerts?origin=citizen&state=…`).
  - **What stays:** the stage bar and the table by area still show "awaiting approval".
- **Navigation numbers.** Inbox, Incidents (Field visits for a field officer) and Citizen reports
  each show a number, from `GET /nav/counts`.
  - **Inbox:** notifications waiting for acknowledgement.
  - **Incidents:** open incidents (undecided, or confirmed and being acted on).
  - **Citizen reports:** reports not yet closed.
  - **Access:** each is counted with its page's access rule. A zero shows quietly.

### D-078: Faster satellite images in two views; an incident timeline; map names on hover (owner, 30 Nov 2026)
- **Satellite images: latest and past months (D-074).** These now come in two views, both asked for
  every time (the ISRO tick box is gone):
  - **Standard view:** every clear Sentinel-2 look, 10 m.
  - **Close-up:** the newest clear ISRO LISS-IV picture from Bhoonidhi, 5.8 m.
- **Faster.**
  - **Parallel reads:** the worker reads the looks in parallel (12 cloud layers, 6 pictures at a
    time). On a cold cache, a 3-month request with 19 looks took 44 s for the standard view, against
    110 s before.
  - **Standard view first:** the worker sends the standard view the moment it is ready (status
    `standard`). It then adds the close-up (`done` with `append`), which can wait on a large
    download.
  - **Shorter waits:** the worker checks for requests every 15 s instead of 60 s, and the page
    every 5 s instead of 15 s.
  - **Test incidents:** a WhatsApp test incident's request is answered too (D-077). Before, the
    worker skipped it, so it never finished.
- **Timeline.** The incident page shows its events as a thread, oldest first, with date, time and
  who acted.
  - **What it shows:** the citizen's report and each update sent to the citizen; who was notified
    and who acknowledged; the review, the field visit and field report, the recommendation and
    decision; satellite looks and images; and notes, with their text.
  - **How much:** the last 8 events show, and the earlier ones are behind a button.
  - **History:** the full history keeps every recorded step. It is now a dropdown, closed by
    default.
- **Map.** Every dot carries its location's name. On the Map page the name appears only while the
  pointer is on the dot (or it has keyboard focus), and goes when the pointer leaves.

### D-079: Timeline and images as tabs; a close-up even when the months asked are cloudy (owner, 30 Nov 2026)
- **Tabs.** On an incident's page, the Timeline (D-078) and the satellite images are two tabs. The
  Timeline is the default. The chosen tab is kept in the address (`?tab=images`), so it survives a
  refresh or a shared link.
- **Why there was no close-up:** an incident at Gandipet had one LISS-IV scene in the 3 months asked
  (2 Nov 2026), and its preview showed cloud over the place. That was checked by eye on the preview:
  real cloud. The 14 Nov scene's picture ends just west of the place. LISS-IV passes over a place only
  a few times a year.
- **What changed:**
  - **The year before:** the close-up search now covers the months asked and the year before, in
    pieces of 366 days at most (Bhoonidhi refuses a longer range). When no scene in the months asked
    is clear, the newest clear one before them is downloaded and shown, marked "Newest clear, before
    the months asked". For that place this is 4 Jun 2026, 100% clear on its preview.
  - **Matched colours:** its colours are matched to a clear Sentinel-2 look within 30 days of its
    date, which is searched for when none of the pictures shown is that close.
  - **Quick look:** each scene in the months asked that is too cloudy to download now has a quick
    look in the Close-up row. This is its preview around the place (about 160 m a pixel, about 13 km
    across), brightened, with the place outlined. The official can see the cloud instead of only
    reading "cloudy".
  - **Scenes table:** it lists the scenes of the months asked and of the year before, with a column
    saying which.

### D-080: One command starts every service (owner, 1 Dec 2026)
- **The command:** `docker compose up -d --build` starts db, api, notifier, web, the weekly screener
  and the reviewer. The `screen` profile is gone. Only the browser tests keep a profile (`e2e`),
  because they write test records.
- **Restarts:** every service has `restart: unless-stopped`, so the app comes back by itself after a
  crash or a Docker Desktop restart.
- **The screener keeps its week:** after a restart it asks the app when the last screen finished
  (`GET /pipeline/last-run`) and waits until 168 hours have passed. So a restart does not run an
  extra screen. For a screen now: `docker compose run --rm screener lp screen`.
- **Without internet:** the screener and reviewer log the failure and try again later; the desk
  keeps working.

### D-081: The field officer has the Overview (owner, 1 Dec 2026)
- **The menu:** the Overview is in every persona's menu. For a field officer it comes after "My field
  visits", which stays their home page.
- **What it covers:** the API already scopes `/dashboard` to a field officer's assigned places
  (D-067), so the figures and the map hold only those places.
- **Links:** two links change for a field officer.
  - The "locations watched" tile opens the Map, since they have no Locations page.
  - The link to Analysis is hidden, since Analysis is for the other three roles.

### D-082: Satellite looks and images within a minute; a risk score on every citizen incident (owner, 1 Dec 2026)
- **Why it was slow:**
  - **The catalogue:** the Sentinel-2 catalogue was read 10 results a page. A place's four years of
    passes took 46 requests one after another, about 47 s, on every look.
  - **One queue:** looks and image series waited behind each other in one queue.
  - **Test incidents:** a WhatsApp test incident's automatic check was skipped, so it never finished.
- **What changed:**
  - **Pages of 100:** the catalogue is read 100 results a page.
  - **Cached past:** the settled past (up to the end of the month before last) is kept on disk. A
    repeat look only asks for the recent months.
  - **Two queues:** the worker runs looks and image series side by side, and checks every 5 s.
  - **Parallel reads:** a look reads 16 files at once. 32 is throttled by the image host: one test
    took 57 minutes. An image series reads 8 cloud layers and 3 pictures at once, so the two together
    stay under that.
  - **Test incidents too:** test incidents' checks and looks are answered (D-077).
- **Measured on the live stack:**
  - **Look now (latest):** 9 s from click to result, against 5 to 8 minutes before.
  - **Image series:** the standard view in 10 s, and both views in 28 s on a place seen before.
  - **A first look at a new place:** about 70 s (105 s at 8 reads). Its four years of images must be
    read once.
  - **A close-up never downloaded before:** still minutes, because each ISRO product is about 600 MB.
- **Risk score.** Every citizen's incident gets a risk score (`rules/risk.yaml`, `risk-v1`). It is a
  triage aid: how strongly the evidence points to a physical change on watched public land that needs
  review.
  - **When:** as soon as the incident opens, before any review, from what is known then; again when
    the automatic satellite check is back; again when another citizen reports the place.
  - **What it counts:**
    - the satellite answer within 150 m of the pin, and the change's size and date against the cut-off;
    - the zone, or a place no watched location holds;
    - what was reported;
    - other citizens' reports and photos;
    - a permit or authorised work recorded at the place;
    - a reporter whose earlier reports here were false.
  - **How it reads:** 0 to 100, with a band (high 60+, medium 35+, low). Confidence comes from a clear
    satellite answer, a confirmed boundary, photos and corroboration. Every point is listed.
  - **Kept:** each score is append-only (`risk_assessments`, migration 0022) and audited
    (`incident.risk_scored`).
  - **Who sees it:** officials and the admin only. It shows at the top of an incident's Next step
    panel, in its header, timeline and history, and in the incident and citizen report lists. No
    citizen page, message or endpoint carries it.
  - **What it is not:** it is not a finding, and officials decide.
  - **Existing incidents:** the two citizen incidents already open (TEST-2026-0103 and 0104) were
    scored once on 1 Dec 2026.

### D-083: A risk score on every incident (owner, 1 Dec 2026)
- **What:** the risk score of D-082 now covers every incident, on one 0-100 scale, so one list can be
  ordered by it. The rules are `risk-v2` in `rules/risk.yaml`.
- **Satellite incidents:** an incident the weekly screen found is scored from what the screen saw:
  - the change on two looks (+25) and radar agreeing (+10);
  - the detector's confidence (up to +10);
  - what changed: building or land fill +10, small structure or levelling +8, clearing +2 (often
    seasonal);
  - each later screen that still sees it (+2, at most +6), and too few seasonal looks (-5);
  - its size and date against the cut-off, the zone, citizen reports of the place, and a permit or
    authorised work.
- **When it is scored:** when the screen makes the incident, again each time a later screen sees it
  still there, and when a citizen reports the place.
- **An unconfirmed boundary counts for less, for every incident:** where the zone is measured against an
  OpenStreetMap outline or an estimate, 60% of the zone's points are taken back (inside the FTL -15,
  buffer -12, watch ring -6). A change in the watch ring still counts for more than one outside.
- **Confidence** also counts radar agreeing and a detection confidence of at least 0.75.
- **The incident list:** ordered by state, then the highest risk first. The number on the right of
  each row is the risk score with its band (it was the priority score), and a Risk filter
  (High/Medium/Low) sits with the other filters. The priority score (section 6.4) is still stored on
  each incident, but is no longer shown in the list.
- **Every incident scored once:** all 83 incidents were scored once under `risk-v2` on 1 Dec 2026
  (stage `rescored`, `risk.rescore_all`): 35 high, 46 medium, 2 low. A later rule version is rolled
  out the same way. Migration 0023 adds the stages `detected`, `seen_again` and `rescored`.

### D-084: What changed, highlighted, on incidents the screen found (owner, 1 Dec 2026)
- **What:** an incident the weekly screen found opens with a "What changed" panel, at the top of its page.
- **What the panel shows:**
  - **Land cover before and after:** for example Water to Bare ground, with what that means in plain words.
  - **How much:** the area, and whether the change is growing.
  - **Where:** the zone, marked when the boundary is an estimate.
  - **When:** between the last clear look and the first changed look, and how far apart they are.
  - **Whether it stayed:** the looks in a row it was seen on, the latest one, and the later weekly
    screens that saw it again.
  - **What saw it:** Sentinel-2 optical, radar agreeing, or built-up seen without the radar check, and
    the detector's confidence.
  - **The images:** before and after, with the change outlined in yellow. A swipe slider (the default)
    or side by side, and "Zoom in on the change" (on by default). The images are centred on the change
    (`chips.window_for`), so a 2.6x zoom brings it up close, with the 10 m pixels shown as they are.
- **Where the before and after come from:** the screen's own transition rules
  (`detect_rules.yaml` `transitions`).
  - **Land fill:** water to bare ground, or to built-up when flagged `water_to_built`.
  - **Clearing:** vegetation to bare ground.
  - **Levelling:** scrub or grass to bare ground.
  - **Building:** vegetation or bare ground to built-up.
- **In the list:** each incident's row shows the before and after land cover beside what changed.
- **Citizen incidents:** they keep their satellite review panel and have no "What changed" block.
- **What it is not:** every figure is the screen's own. It describes physical change only; officials
  decide what it means.

### D-085: The Map by incident; citizen report incidents cleared again (owner, 1 Dec 2026)
- **Map colours:** the Map page colours each location by whether it has an open incident (undecided,
  or confirmed and being acted on).
  - **Red, and drawn larger:** at least one open incident.
  - **Green:** none.
  - **The legend:** names both colours with their counts.
  - **Names:** still appear only on hover (D-078).
  - **The count:** the locations list (`GET /assets`) gives `open_incidents` for each place, counted
    with the person's own access to incidents (D-067). A district officer's map counts only their
    area.
- **Citizen report incidents removed:** at the owner's request, as on 30 Nov (D-076), every citizen
  report on the live stack was removed so the owner can file new ones later.
  - **What went:** the two WhatsApp test reports (GGR-P797-RJVD and GGR-BKHK-E9BX), their incidents
    TEST-2026-0103 and 0104, and their two reported places (136, 137). With them went everything they
    made:
    - candidates, records checks and boundaries;
    - satellite reviews and looks, image series, risk scores and notes;
    - the field visit assignment and the sharper-image request;
    - notices and deliveries, and the WhatsApp conversations.
  - **How:** one transaction, with the delete guards off only inside it. It is recorded in the audit
    log as `citizen.reports_removed`, and the chain still verifies (4,227 rows).
  - **Backup:** `backups/before-citizen-purge-2026-12-01.dump`.
  - **What stays:** the citizen report page, the WhatsApp intake and its simulator, so new reports open
    new citizen incidents.

### D-086: Ask GeoGuard can run on Google Gemini (owner, 1 Dec 2026)
- **Why:** the owner asked for Gemini because Google gives a free API key. The Anthropic key in use
  was refused for want of credit.
- **Configuration:**
  - **Gemini:** `LP_GEMINI_API_KEY` and `LP_GEMINI_MODEL` (default `gemini-3.8-flash`, a stable model
    with a free tier on 1 Dec 2026).
  - **Choosing:** `LP_COPILOT_PROVIDER` picks `gemini` or `anthropic` when both keys are set; empty
    means Claude when its key is set, else Gemini.
  - **Status:** `/copilot/status` gives the provider and model, and the audit log records the model of
    each answer.
- **How it is called:** Google's Interactions API (`POST /v1beta/interactions`), which Google now
  recommends over `generateContent`, over plain HTTP with httpx (no new dependency).
  - **The plan:** the same JSON schema, as `response_format`.
  - **Not stored:** `store` is off, so Google keeps no copy of the interaction.
- **The same three steps and rules:** plan, access-scoped search, then answer. It is read-only, has
  the same instructions, and sends no people's details or file contents.
- **Errors are said plainly:** a used-up free quota, a refused key, an unknown model, or a cut-off
  answer. Google's errors may come wrapped in a list.
- **Privacy:** Google's pricing page says free-tier content is "used to improve our products" and
  paid-tier content is not. What goes is the question and the matching records' metadata (names,
  areas, incident codes and states, document titles). For real government records, use a paid Gemini
  tier or Claude. The Ask GeoGuard page names the provider in use.
- **Checked:** against a fake Google endpoint in the tests, and against Google's real endpoint with an
  invalid key (the refusal reads as "key was refused"). A real answer needs the owner's key.
- **When Gemini is busy (4 Dec 2026):** Ask GeoGuard had not yet answered on the owner's key. All 22
  questions in the audit log had failed: Google answered `503 UNAVAILABLE` ("high demand") for
  `gemini-3.8-flash` and `gemini-3.7-flash`, or did not answer at all.
  - **Fallback models:** `LP_GEMINI_FALLBACK_MODELS` (default `gemini-3.5-flash,gemini-2.5-flash`).
    When a model is busy, out of free quota, not available to the key or slow to answer, the next one
    is asked, once each. A refused key, a question Google cannot read and no internet are not tried on
    another model. The model that answered is asked first for the rest of the question.
  - **Time limits:** 45 seconds per model and 100 seconds per question (the desk's proxy waits 120). No
    model is asked once less than 5 seconds are left.
  - **What is said:** an error names the models asked, and "busy" is told apart from "needs internet".
    The answer and the audit log record the model that answered.
  - **Checked:** in the tests against a fake Google endpoint (busy, slow, refused, out of time). On
    4 Dec 2026 against Google with the owner's key, on synthetic records: `gemini-3.8-flash` was busy
    and `gemini-3.5-flash` answered (plan 3.9 s, answer 22.1 s).

### D-087: The incident's outline on every picture, what each clear look shows, and a check of each field report (owner, Dec 2026)
- **The outline on every picture:** an image series (D-074) is centred on the incident's outline, the
  change the weekly screen found or the spot a citizen reported, and draws it in yellow on every
  picture, standard view and close-up. The location's boundary and buffer are the other lines. A
  picture shows four times the change, at least 1 km and at most 4 km of ground, on the location's
  own pixel grid, so every date lines up.
- **What each clear look shows (the temporal analysis):** after the standard view, the satellite
  worker measures every Sentinel-2 look in which at least half of the outline is clear. It starts
  60 days before the change's last clear look, reaches back two years at most and keeps the newest 90
  looks.
  - **Inside the outline:** the share of each land cover (water, vegetation, built-up, bare, other),
    with the weekly screen's own classes, and greenness (NDVI) and wetness (MNDWI).
  - **Around it:** the same on the ground 20 to 120 m out, when enough of it is clear, so a change of
    the place alone can be told from a change of the whole area, such as the season.
  - **The summary:** when the cover inside changed and whether it held. A change back to the first
    cover is no change. A look with the outline under cloud is left out, never read as no change.
  - **Sent and kept:** a second step from the worker (`status: analysis`), checked by the API: at most
    150 looks and 400 kB, each look with its date and cover, none in the future. Anything else is
    refused (422) and the series stays pending. Stored on the series (`image_series.analysis`) and
    audited (`incident.image_series_analysis`). A failed analysis is kept with its error; the pictures
    stand.
  - **On the desk:** words first, then the land cover of each look as a stacked column, then greenness
    and wetness inside and around (one chart each, never two scales), with a hover readout, arrow-key
    steps and every figure in a table. Land cover only; officials decide what it means.
- **A check of each field report (`field-check-v1`, `api/app/rules/field_check.yaml`):** when a field
  report is submitted, a rule-based score from 0 to 100 of how far it can be relied on as evidence.
  - **Place:** the visit's GPS position against the incident's outline, and the phone's own accuracy
    figure, now sent with the report (`asset_inspections.gps_accuracy_m`).
  - **Photos:** how many; their own time and position, read before the photo's metadata is removed,
    of which only the gap to the visit (hours, metres) is kept; and a photo identical to one already
    held on another visit or a citizen's report.
  - **Timing and detail:** a visit time before the field officer was sent, a report more than 7 days
    after the visit, and how much was written.
  - **The satellite:** whether the report sits with what the weekly screen, the citizen report's
    satellite check or an image series' analysis saw (a change held on two or more looks; no change
    over three or more). A confirmed visit where the satellite saw nothing is not held against it.
  - **Limits:** an earlier report on the incident that found otherwise counts against it; a visit
    that could not reach the place scores 20 at most.
  - **Bands:** 70 and over, well supported; 45 to 69, partly; under 45, weakly. Every point is listed,
    and each point that needs a look is named.
- **Who sees it:** the district officer, the senior official and the admin, on the incident and its
  timeline. Never the field officer (the API leaves it out of their view of the incident and its
  timeline), never a citizen page, message or endpoint, and never Ask GeoGuard. Like the risk score
  (D-082), it is a triage aid, never a finding.
- **Kept:** append-only in `field_report_assessments`, with its rule version and inputs. A database
  trigger refuses an update or delete, and a check whose report is not on the incident. Audited as
  `incident.field_report_checked`. The table also allows a `rescored` stage for a later re-check;
  nothing writes it yet.
- **Migration:** `0024_temporal_analysis_and_field_check`.
- **Checked:** pipeline tests (outline, centring, rings, cover, cloud rule, summary, failure) and API
  tests (scores, photo metadata, reuse, visibility, append-only, the series steps and refusals). The
  two desk panels were rendered with synthetic figures in English and Telugu, light and dark. Not yet
  run on a real incident's image series.

### D-088: The State's tank files are the lake register (owner, 4 Dec 2026)
- **Why:** the owner placed the Telangana and Hyderabad water-body files in `source-data/` and asked
  for them to be the source of truth, loaded into the app.
- **The owner's answers:**
  - **Scope:** every tank is listed; only those in the ORR area are watched each week. The rest wait
    in a tank register, where the admin can start watching any of them.
  - **HYDRAA's file:** a tank's whole recorded extent (all its parts together) becomes its outline,
    the wider line. HYDRAA's status words stay only in the stored file.
- **The files:**
  - `tg_waterbodies.geojson`: the Irrigation and CAD tank inventory, 37,773 polygons, keyed by
    `OBJECTID`. Connector `irrigation_inventory`.
  - `hydra_orr_tanks.kml`: HYDRAA's ORR tanks, 1,192 parts of 920 tanks, keyed by `ID`. Connector
    `hydraa_orr`.
  - `greater_hyderabad_waterbodies.geojson` is not loaded: every feature in it is also in
    `tg_waterbodies.geojson`.
  - Neither file carries a date. The manifest's `source_date` is the day they arrived, 4 Dec 2026,
    and its reference says so.
- **Status:** both load as `derived` (cohort D). Neither is a notification, so a real detection on
  them still stops at `WATCH_LIST` until an official boundary is loaded (D-048).
- **Which outline is current** (`sources.yaml` `outline_precedence`): at the same status, HYDRAA's
  outline, then the inventory's, then the OpenStreetMap outlines of D-065. The winner becomes a new
  boundary version, and the earlier outline stays as a past version, with its source. A record that
  loses is linked to the place and changes nothing else. Two sources not in the list still go to the
  boundary desk. `app.seed.real_assets` no longer puts an OpenStreetMap outline back over a preferred
  source's.
- **Matching:** besides an overlap of 0.5 (IoU), an outline lying 80% inside one place's outline, or
  holding 80% of it, is the same place (`match_contained_share`), unless it touches another place.
  An outline across two places, or partly over one, goes to the boundary desk as a conflict. A second
  record in the same file on a place another record just outlined is also a conflict.
- **Watched or listed:** a new tank inside the ORR watch area (`watch_within`,
  `[78.22, 17.20, 78.72, 17.62]`) is watched from the start; one outside is created not watched.
  - **Listed:** a location appears in lists, maps, counts, the Overview, the monthly page and the
    citizen word match only when it is watched, was ever watched, or has a change on record
    (`locations.listed_sql`). A tank that was never watched waits in the **tank register**
    (Locations, Lakes, Tank register; `GET /assets/register`), searched on the server, area-scoped.
  - **Starting:** the admin opens a tank and uses **Start watching**, with a reason: a
    `monitoring_changes` row, as for Watch again. The asset page now has the watch panel too.
  - **Adding a location over a register tank** names the tank and opens it instead.
- **Placing:** district and mandal from the same OpenStreetMap boundaries as the real lakes (D-060)
  where the app has them (five districts and the mandals around the ORR), so an official's area
  matches. Elsewhere the file's own names, with the inventory's 2016 district names changed to
  today's. Mulugu and Narayanpet (formed 2019) cannot be told apart in the inventory: their tanks
  keep Jayashankar Bhupalpally and Mahabubnagar until district boundaries for them are loaded.
- **Kept out:** HYDRAA's 2014 and 2023 assessment fields and each part's class are not read: not on
  screens, not in detection. The inventory's `UID` column is removed by the privacy filter, which now
  also reads KML. A KML file with a DOCTYPE or entities is refused.
- **Repaired:** an outline that crosses itself is repaired and reported as a warning (32 in the
  inventory, 1 in HYDRAA's file). A tank with no outline is refused (3 in the inventory).
- **The audit log during a load:** a run's audit entries are now held and written together at its
  end, in order, under the chain's lock (`chain.defer`, `chain.write_deferred`). A load of tens of
  thousands of tanks takes about 20 minutes; appending as it went would have held the
  lock, and every desk action that writes the audit log, for all of it. Checked on a copy: an audit
  write during the load took 0.07 s.
- **The database's lock table:** each new boundary locks its asset until the transaction ends
  (`lp_boundary_insert_check`), so one run of about 38,000 new tanks needs about 38,000 locks. The
  default table (64 per connection, about 6,400) ran out after 13,500 tanks on the rehearsal.
  `docker-compose.yml` now starts PostgreSQL with `max_locks_per_transaction=1024` (about 100,000).
- **An index for boundary history** (migration `0025`): the view `boundary_versions` finds each
  version's successor by `supersedes_id`, which had no index. With 114,000 boundary rows the
  Locations list took 281 s, the monthly page 115 s and the satellite worker's watch list 103 s on the
  rehearsal; with the index, 1.4 s, 0.6 s and 1.7 s. The tank register answers in 0.1 to 0.8 s and
  the Overview in under 1 s.
- **Loaded on 5 Dec 2026** (rehearsed first on a copy of the database, with the same result; a
  `pg_dump` of the database was taken before, `C:\lp-cache\backups\lakeprotect-pre-d088-2026-12-05.dump`).
  The audit chain verified afterwards (119,291 entries). Import runs 3 and 4 hold every record's
  outcome; the conflicts are listed there for the boundary desk:
  - `hydraa_orr`: 831 tanks created, all inside the watch area; 88 of the 99 OpenStreetMap lakes
    took HYDRAA's outline (75 by overlap, 13 lying inside or holding it); 1 conflict (tank 372 lies
    partly over `osm-way-1161982980`).
  - `irrigation_inventory`: 37,088 tanks created (624 inside the watch area, watched; 36,464 in the tank register); 270 linked to a HYDRAA tank whose outline stays current (216 by overlap, 54 lying inside it); 4 OpenStreetMap lakes took the inventory's outline; 408 conflicts for the boundary desk (359 lying partly over another tank, 49 a second row on a tank the file had just outlined), not loaded; 3 refused (no outline); 32 outlines repaired. 18.5 minutes.
  - **Watched now:** 1,554 lakes (Medchal–Malkajgiri 623, Ranga Reddy 545, Sangareddy 267, Hyderabad 99, Yadadri Bhuvanagiri 20). Current outline: HYDRAA's for 919, the inventory's for 628, OpenStreetMap's for 7. 38,018 real locations in all, in 31 districts; 19 register tanks have no district in the file and outside the mapped districts, so only the admin and the senior official see them.
- **Later (D-089):** the OpenStreetMap lakes and everything recorded on them were discarded and the
  database rebuilt from these two files alone; the figures above describe the first load.
- **Not done:**
  - The Sources page sends a run as one request, which a load of this size outlasts; load these files
    from the command line (`docs/asset-engine.md` section 7), in a one-off container
    (`docker compose run`), so rebuilding the api container does not cut a load short.
  - A database reset reloads only the OpenStreetMap lakes; run the two loads again after one. The
    browser tests reset to those 99.
  - The weekly screen now has 1,554 lakes instead of 99, so it takes longer. Until it runs, the 1,455
    new lakes count as "without a clear look", never as "no change".
  - At State level the Overview map draws all 1,554 lakes as dots, which overlap; grouping them by
    district at that level is a later change.

### D-089: The OpenStreetMap lakes and everything recorded on them are discarded; the State's tank files are the only register (owner, 5 Dec 2026)
- **Why:** the owner asked to discard the 99 OpenStreetMap locations, their satellite data, the
  incidents raised and the 3 citizen reports, so that the State's tank files (D-088) are the source
  of truth and the next weekly screen runs on their lakes. This replaces D-065's register.
- **How:** the records are append-only by design (boundaries, documents, source links, the audit
  log), so they cannot be deleted one by one. The database was rebuilt with the reset tool
  (`app.seed.reset`), and the two State files loaded again from the drop folder. Nothing was deleted
  through a side path.
- **What went:** the 99 OpenStreetMap lakes (88 of them had taken HYDRAA's outline as a second
  version; those lakes are now HYDRAA's tanks from the start, with only HYDRAA's outline), 16 weekly
  screens and their 1,584 weekly records and images, 457 changes found, 83 incidents with their
  assignments, field reports, risk scores and evidence pack, 5 image series, 3 citizen reports (with
  the WhatsApp test chats), 95 notifications, 2 monthly bulletins, and the audit log (119,437
  entries). Their files went too: chips, weekly images, image series, satellite reviews, field
  photos, documents, packs, bulletins, the email outbox.
- **Kept, as backups** in `C:\lp-cache\backups\` (outside OneDrive): `lakeprotect-pre-d089-2026-12-05.dump`
  (the whole database before the rebuild, audit log included), `files-pre-d089-2026-12-05.tgz` (the
  generated files) and `reports-screen/2026-12-04/` (the last weekly screen of the 99, moved out of
  the repo so it cannot be replayed onto the new register).
- **Carried over, through the app as the admin** (audited as such): the admin's own changes since
  the accounts and satellite sources were seeded. Sentinel-2 and Sentinel-1 at 5 m resolution (25
  Nov); the two commercial sources switched off (26 Nov); the district officer's areas, Medchal–
  Malkajgiri and Ranga Reddy (30 Nov). The accounts are otherwise exactly as `data/accounts.yml`
  (D-072), and the seven role accounts it had switched off are not recreated. The admin had changed
  no names or contact details through the app; the senior official is now named "Demo Senior
  Official", as in that file, and the admin and the senior official carry its placeholder `.invalid`
  contact details, which they lacked before. Account numbers changed, so everyone signs in again.
- **The register now:** 38,014 tanks, each with one outline version: 920 from HYDRAA's ORR file,
  all watched, and 37,094 from the Irrigation inventory, of which 630 inside the ORR are watched and
  36,464 wait in the tank register. 1,550 watched in all: Medchal–Malkajgiri 623, Ranga Reddy 541,
  Sangareddy 267, Hyderabad 99, Yadadri Bhuvanagiri 20. 19 tanks have no district. HYDRAA's run had
  no conflict, now that there was no OpenStreetMap lake to meet. The inventory's run kept HYDRAA's
  outline for 271 tanks found in both files, left 405 conflicts on the Sources page for a person to
  settle (as in D-088), refused 3 rows and repaired 32 outlines. Both runs took 16.5 minutes.
- **The next screen:** with no earlier screen on record, the scheduled screener started the first
  weekly screen of these lakes when it was switched back on, at 09:58 IST on 5 Dec 2026. It searches
  the Sentinel-2 catalogue from 31 Jan 2022 over the 1,550 lakes, about 16 times the work of a screen
  of the 99. Until a lake has a clear look it shows as "without a clear look", never as "no change".
  Later screens follow weekly.
- **The reset tool from now on** (`LP_RESET_REGISTER`): by default it rebuilds with the State's tank
  files from the drop folder (about 20 minutes), then refreshes the database's planner statistics
  (without them the watch list took 13.6 s instead of 3.2 s). `osm` gives the 99 OpenStreetMap lakes, the fixed
  world of the browser tests (`scripts/e2e.sh` sets it); `data/assets.geojson` stays as their
  fixture and as input to the detection experiments (`lp detect`), never the live register. A reset
  now also clears every kind of generated file, not only the older ones.
- **A fault found on the way:** going down past migration `0019` failed when an incident
  notification had a reminder pointing to it. The downgrade now removes the reminders with it. Found
  and fixed on a copy of the database before the live rebuild.
- **Checked:** the teardown, and the reset with the browser tests' lakes (99 lakes, generated files
  cleared, base map kept), rehearsed on a copy of the database. After the rebuild: no incidents,
  changes, screens, citizen reports, notifications or bulletins; no lake from OpenStreetMap; the
  audit chain verifies; 560 API tests pass; the desk's screens answer in 0.6 to 2.9 s; read-only
  browser checks of the Overview, Locations, the tank register (English and Telugu), a tank page,
  Incidents, Citizen reports and Satellites show no console errors. The browser test suite was not
  run: it resets the database it runs on.

### D-090: Every place is compared with late 2015; clearer images; spectral indices fixed (owner, 5 Dec 2026)
- **Why:** the owner found the detection unreliable and the satellite images unclear, and asked for
  three things: clearer images with the change highlighted, spectral indices that work, and a 2015
  baseline: an image of each place in 2015 as the source image, with the latest run compared to it.
  Asked how to use it, the owner chose: every change since 2015 is found and dated by year, and a
  change already there by the cut-off (19 Jul 2024, D-039) becomes a closed "before the cut-off" record;
  the lake, its buffer and the watch ring all raise incidents; the 94 incidents of the first screen
  of the tank register are discarded and every lake screened again.
- **What was wrong with the indices** (found on the 94 incidents): (1) a ratio of two tiny numbers.
  Over deep water Sentinel-2's reflectance is near zero, and since processing baseline 04.00 an offset
  of -0.1 makes it negative, so MNDWI, NDVI and BSI took any value, often outside -1 to 1; Edula
  Cheruvu's open water read as bare soil. (2) Dark water whose SWIR is above its green has a negative
  MNDWI and was called land. (3) A class that sits on a threshold flips from look to look: Yerra
  Kunta's "change" was a few hundredths of MNDWI either side of 0. (4) The before and after images
  were two neighbouring looks, a few days apart, so the change was hard to see.
- **The indices now** (`indices.py`, rule file `classes`): reflectance is floored at 0.005 before any
  ratio and every index is clipped to -1 to 1; a pixel dark in both NIR and SWIR (below 0.06) is water
  whatever its MNDWI; bare soil and built-up must be bright in SWIR (0.10 or more), so a dark wet pixel
  is neither. A class change must also move its index by a margin (`magnitude`): MNDWI down 0.25 for
  soil fill, NDVI down 0.20 for clearing, BSI up 0.05 for levelling, and for building NDVI down 0.20 from
  vegetation, or BSI down 0.04 or NDBI up 0.05 from bare ground.
- **detect-v3** (`since.py`; `rule_version: detect-v3`, `method: since_reference`): each lake's
  reference is the clear looks of 1 Nov to 31 Dec 2015, up to three, combined per pixel (median). Earth
  Search holds no Sentinel-2 before 2017, so 2015 and 2016 come from Microsoft's Planetary Computer, the
  same Sentinel-2 Level-2A, with the offset applied by processing baseline; no account is needed (as
  D-049). In late 2015 the satellite recorded only part of the area: the clearest scene covers 954 of
  the 1,550 watched lakes. A lake with no clear look in those months takes its earliest clear looks of
  1 Jan to 31 Mar 2016, the same dry season, and its changes carry the flag `reference_2016`. Then one
  look a year in November to December (2016 to 2025) and the last 60 days dates the change; every
  2015 to 2025 look is moved by whole pixels onto the current looks when that improves their match.
  A pixel is a change when the reference and now differ by an alerting transition, the reference class
  held in most reference looks, the new class holds in at least two current looks five days apart,
  the index moved by the margin, the old state held before the change and the new class was rare,
  and the change is not a one-pixel sliver (a 2 x 2 opening). Its year is the first yearly look of
  the unbroken run of the new class. Changes before and after the cut-off are kept apart, so one
  candidate is either a record or an incident. Every change carries `vs_reference`. The tuning margins
  are starting values from the physics of the classes and the 94 incidents, not tuned on field truth;
  the scored backtest (M3) has not been run on detect-v3 and there is no accuracy result to claim.
  2015 was a drought year in Telangana, so many tanks held less water than in later Novembers;
  water loss alone still never raises an alert.
- **Images:** the "before" image is now the place's reference look (labelled "Reference" with its
  date), the "after" the newest clear look of now. Pixels are enlarged smoothly (Lanczos) and lightly
  sharpened instead of D-027's hard-edged squares; the change is outlined on both and shaded in
  translucent yellow on the newer one; the caption says "smoothed". The images keep Sentinel-2's 10 m
  detail: smoothing does not add any. The incident page and the evidence pack show both images'
  own dates (new `candidates.before_chip_at` and `after_chip_at`, migration 0026), and "Compared with
  the reference image of …".
- **Seen again:** comparing with 2015 every week sees an old change every week. A change seen over a
  closed or dismissed incident is now recorded on that incident ("seen again") instead of opening a
  new one, when it adds less than the minimum area (1,000 sq m) to what the earlier incidents covered
  and it began on or before the earlier one ended. A record the legal check closed before the cut-off
  takes only a change the legal check would close too. Growth, or a change that began later, still
  opens a new incident linked to the earlier one. The audit log has `recheck.seen_on_closed`.
- **The rebuild:** backups `lakeprotect-pre-d090-2026-12-05.dump` and `files-pre-d090-2026-12-05.tgz`
  in `C:\lp-cache\backups\`, and the 5 Dec screen report moved to `reports-screen/2026-12-05/`. The
  database was rebuilt with the reset tool as in D-089 (the same 38,014 tanks, 1,550 watched; 17
  minutes), the admin's satellite and area settings carried over through the app, and the screener
  started the detect-v3 screen of all 1,550 lakes at once.
- **Checked:** dry runs on five lakes (Edula Cheruvu's water is water; Yerra Kunta's threshold flips
  are gone; a change found at Mahulva against its early 2016 reference) and the images looked at.
  Pipeline tests: dark water with negative reflectance, indices in range, registration, the timeline,
  a fill after and before the cut-off, no change, a hair-line flip, a change in one look only.

### D-091: The admin's settings page and the field visit analysis page (owner, 5 Dec 2026)
- **Why:** the owner asked for admin controls to change the baseline data and the risk scoring
  rules, to run a satellite pull at any time and to run the field visit analysis, and for a page of
  field visit analysis.
- **Settings** (`/settings`, admin only, under Administration): four parts, each change kept as a new
  version with the admin's reason, append-only (`rule_sets`, migration 0026) and audited.
  - *Baseline:* the reference dates (one season, at most 120 days, from Sentinel-2's first images),
    the fallback dates, and the cut-off. The satellite worker reads the dates from the app at every
    run (`GET /pipeline/settings`) over its rule file, so the run's `rules_sha256` covers them. A new
    cut-off moves the places that follow the present one; a location added with its own baseline keeps
    it, and incidents already made keep their legal check. The detection thresholds stay in the
    versioned pipeline rule file (AGENTS.md).
  - *Risk score rules* and *field report check rules:* the YAML of `risk.yaml` and `field_check.yaml`,
    edited in the page. A version is kept only if it reads, keeps every setting of the file with the
    same kind of value, has a version name not used before, and scores sample cases from 0 to 100.
    The newest is in force at once; with none, the file is. A new risk version scores every incident
    again (stage `rescored`), since the incident list is ordered by it. Each score keeps its version.
  - *Satellite pull now:* one district, chosen places (by their IDs) or every watched place, queued
    (`screen_requests`, migration 0026; only its status moves, forward) and run by the satellite
    worker within about five minutes. Its run is marked with the request, so it neither moves the
    weekly schedule nor sends the week's digest. One pull at a time; a waiting one can be cancelled.
- **Field visit analysis** (`/field-analysis`, under Analysis): every field report the person may
  see, with its latest check (D-087): the score, the band, what needs a look and how the check was
  made, with counts by band, the most frequent reasons, and filters kept in the URL. For the district
  officer (their districts), the senior official and the admin; the field officer is refused, as the
  check is never shown to them. The admin can check every report again under the rules in force
  (stage `rescored`); a check made again reuses the hours and metres derived from the photos at
  submission, because the photos' own times and positions are never kept. The machine-learning model
  registry on the System page is unchanged: it ranks screen changes and is not the field check.
- **Checked:** API tests of who may use each control, the checks on a new rule version, rescoring,
  the baseline's limits and the moved cut-off, a pull taken, run and finished apart from the weekly
  schedule, cancelling, the status guard, and who sees the field visit analysis.

### D-092: Every change is verified against the place's whole record before it opens an incident; the change in 3D (owner, 9 Dec 2026)
- **Why:** the owner asked for more accurate detection, incidents that are right, and a 3D view of
  each change. detect-v3 (D-090) dates a change with one look a year, and one look cannot tell a
  lake drawn down for the season, a harvested field or a wet year from fill, clearing or building.
- **detect-v4** keeps v3's detection and adds a verification stage (`pipeline/lake_protect/verify.py`,
  rules `verification:` in `detect_rules.yaml`, version `verify-v1`). For each change after the
  cut-off it reads a dense Sentinel-2 record of the place (the clearest look of each half month over
  four years or more, every look of the last 90 days; Planetary Computer and Earth Search) and
  weighs six lines of evidence:
  - *Its own record:* a robust seasonal fit (mean and two harmonics, Tukey biweight) of the index that
    measures the change; a break is at least 4 looks over at least 20 days that are both 3 spreads
    and the rule file's margin from what the season expects, still out at the latest look, and not
    gone back since.
  - *The lake's level* (fill only): the share of the lake under water outside the change. When the
    lake was as low or lower before and this spot was under water, fill is supported; when it was
    as full and the spot was already dry, it is the level. A dry lake, or one at its record low,
    cannot tell fill from its bed: held.
  - *The ground around it* (20 to 120 m, the same kind of ground in the reference): whether the spot
    changed much more than its surroundings over the same season.
  - *Radar* (Sentinel-1 RTC): VV up for fill and building, VH down for clearing and levelling, with
    the same controls for the ground around it and last year's season.
  - *Water since 1984* (JRC Global Surface Water) and *land use 2017–2023* (Impact Observatory):
    whether the spot was lake, and whether it is a field that is harvested.
- **Verdicts:** `confirmed` (a lasting break, a line that tells it from the season or level, and an
  independent source: radar, the water record or land use), `supported` (the first two only),
  `unconfirmed` (not told apart yet, or the lines disagree), `explained` (the season, the level or a
  harvest explains it, and radar does not disagree) and `not_run` (the test failed). Each change type
  names the lines that tell it apart: fill the water level or the ground around it; clearing and
  levelling the ground around it or land use; building radar or the ground around it. Radar and the
  water record alone never confirm fill, since a lake drawn down looks the same to both.
- **The gate:** the API opens an incident only for `confirmed`, `supported` or `not_run`
  (`verification_raise` in `api/app/rules/config.yaml`), so a failed test never hides a change. Any
  other change is **withheld**: kept with its evidence, audited on its place (`change.withheld`),
  shown in the location's weekly record as held back, and verified again by every later screen. A
  change before the cut-off still closes as a record (D-090) whatever its verdict. A change seen
  again on an incident adds its verification to that incident (`seen_again`). Every verification is
  kept append-only (`change_verifications`, migration 0027, guarded by trigger) with its rule version.
- **Closer dating:** when the dense record brackets the change inside the yearly bracket, its dates
  are used (flag `dated_by_record`), which can move a change before or after the cut-off.
- **Incidents opened before:** the reviewer service verifies open screen-found incidents that have no
  verification (`GET /pipeline/verify-queue`, `POST /pipeline/verifications/{id}`, stage `recheck`,
  also `lp verify-incidents`). It never changes an incident's state: officials decide.
- **On the incident:** the verdict, the place's record as a chart (each look, the seasonal curve, the
  usual range, the break) and each line with its figures, for whoever may see the incident. It
  describes physical change only and is never a finding.
- **3D** (`pipeline/lake_protect/scene3d.py`, tab `?tab=3d`): the ground from the Copernicus DEM
  GLO-30 (2011–2015, 30 m), the reference image (the baseline dates in force, D-091) and the newest image draped on it, the outlines, and
  each changed 10 m pixel raised and coloured by the month the record shows it changed, with a
  slider that replays the change. The raised height is not measured, and the page says so. The scene
  is kept with the verification and works offline; terrain tiles are made in the browser from it.
- **Not claimed:** no accuracy figure. The scored blind backtest (M3) has still not been run; the
  verification was tried on the 6 Dec 2026 screen's changes only to find faults in the method.
- **Tried (9 Dec 2026):** of the 78 changes after the cut-off on 56 places in the 6 Dec screen, 15 would
  open an incident (10 confirmed, 5 supported), 14 are explained (the season or land use) and 49 are held
  (the lake dry or at its record low, not told apart, or the lines disagreeing). Two faults found and
  fixed: a change was called explained by the season even when radar measured it (now `conflict`,
  held); and a building's radar came from the screen's check without the ground around it
  (now its own test with that control). Of the 11 buildings, 10 show a local radar rise of 3 to 6.5 dB
  with no optical change: held, as a lake bed drying raises radar as a building does. The 238 open
  incidents were then verified in place (`recheck`, states unchanged): 108 were done (9 confirmed,
  10 supported, 23 explained, 66 not confirmed yet) before the run was stopped for low memory on the
  host; the reviewer service verifies the rest when it runs the new code.
- **Checked:** pipeline tests on synthetic records (the fit, a lasting fill, a seasonal field, a
  change that went back, fill against a low or dry lake, area-wide change, land use, the water
  record, every verdict, closer dating, the look plan and the 3D months); API tests of the gate, a
  withheld change, the cut-off, seen again, refused evidence, append-only, the worker endpoints and
  who may see the 3D scene; the web type check.

## Errors and gaps found in CONTEXT.md

### E-001: `boundaries` is append-only but has `valid_to` (section 7, invariant 12)
An append-only row cannot have `valid_to` filled in when a later version supersedes it.
**Applied:** `valid_to` is set only at insert, for a boundary known to expire. The end of a
superseded version is derived by the `boundary_versions` view (`superseded_by_id`,
`effective_valid_to`), and `supersedes_id` is checked by a trigger. No row is ever updated.

### E-002: The priority score has no cohort factor for D, E or F (section 6.4)
Section 6.4 gives A = 1.0, B = 0.9, C = 0.5 only. **Applied (config, `rules-v0`):** D = 0.0 and
F = 0.0, because watch-only alerts never reach review unless the asset moves cohort, at which point
the score uses the new cohort. E = 0.9, the same as B, because E is also ACTION mode on a surveyed
boundary. These are placeholders to agree with HYDRAA, not derived values.

### E-003: "Officer" in section 6.5 is not a role in section 2
`WITH_OFFICER` to `ACTION_RECORDED` and `CLOSED_NO_ACTION` name "Officer", which is not one of the
eight roles. **Applied:** `legal_officer` and `senior_officer` act as the officer. For
`CLOSED_NO_ACTION` the officer signs first and a `nodal_officer` co-signs.

### E-004: A live court matter found after the candidate stage has no route to `HOLD_LEGAL`
Section 6.1 says a live court matter moves an alert to `HOLD_LEGAL` "whatever the cohort", but
section 6.5 only has `CANDIDATE` to `HOLD_LEGAL`. **Applied:** a system step from any open state
to `HOLD_LEGAL`, run straight after a court register import. Assignment also re-checks the
register, so invariant 1 holds even if a case is added some other way.

### E-005: The `zone` enum has no value for the inside of a parcel
Cohort A parcels have a parcel boundary, not an FTL. **Applied:** the inside of a parcel is
reported as `inside_ftl`. The alert screen labels it by boundary kind.

## Gaps filled (no change to CONTEXT.md)

### D-010: Additions to the section 7 schema
- `users.username`, `users.is_demo`: login key, and only demo accounts can log in.
- `assets.asset_key`: stable external key (for example `osm-way-28131043`).
- `observations.is_demo`: synthetic demo images are never presented as Sentinel scenes.
- `boundaries.derived_from_id`, `created_at`: links a derived buffer or ring to its source row.
- `candidates.area_growth`: input to the priority score's growth factor.
- `legal_checks.boundary_id`, `boundary_version`, `flags`: section 6.2 says every result stores
  the boundary version used.
- `closure_requests`: holds the first signature of a two-person closure (section 6.5).
- `field_checks.client_uuid`: makes offline sync idempotent (section 9.5).

### D-011: A boundary version is a set
Version numbers count per asset. One version holds the defined boundary (FTL or parcel), a buffer
derived from it at the configured width (FTL only), and a watch ring 100 m beyond. All three are
stored rows with their own hash, so a later change to the configured widths cannot silently move
an existing zone. `sha256` is the SHA-256 of the stored geometry (PostGIS EWKB).

### D-012: Real assets come from OpenStreetMap, status `derived`
One Overpass query over the approximate ORR box. The response is saved in
`data/sources/overpass_water_orr.json` (with retrieval time and query) so the asset file can be
rebuilt offline. No government portal was queried.

**Result on 6 Nov 2026:** 163 named water bodies. 11 polygons match 6 of the 21 section 13 names:
- Durgam Cheruvu, Sunnam Cheruvu and Miyapur Cheruvu ("Miyapur water body") match one polygon each.
- Nalla Cheruvu (2), Pedda Cheruvu (4) and Mallampet Cheruvu (2) match several, and are left
  ambiguous rather than guessed.
- 15 names have no OSM polygon. Their geometry is not invented; they need hand-traced boundaries.

A name match does not confirm that a polygon is the lake in a press report. That is checked against
the source in M3. The recovered parcels in section 13 (Ailapur, Ameenpur, Puppalaguda, Quthbullapur)
have no public geometry and are not loaded.

### D-014: `baseline_date` of a real asset is its enrolment date
`baseline_date` is required. For a real asset it is the date its boundary was retrieved, so only
change after enrolment can alert (rule 3). The backtest sets its own per-case baseline and does not
read this value.

### D-015: Demo and test places are in open sea
Every fictional asset, test fixture and demo alert sits around 81.5 E, 14.5 N, in the Bay of Bengal
about 150 km offshore and inside UTM zone 44N. No invented alert can then coincide with a real lake,
parcel or person (section 13), and areas in EPSG:32644 still work. The demo base map is drawn from
the demo data, so the sea is never shown.

### D-016: How a candidate's zone is located
A candidate is in the most restrictive zone whose interior it overlaps: FTL or parcel, then buffer,
then watch ring. Touching a zone's edge does not count. The rule is applied against the boundary
version in force on the check date, and that version is stored.

### D-017: Release from legal hold
`HOLD_LEGAL` to `TRIAGE` needs the court register to show no live matter, plus a reason and a case
status reference. A watch-only asset is released to `WATCH_LIST`, because section 6.5 has no other
route that keeps it out of the field.

### D-018: Two-person closures
The first signature is stored in `closure_requests`. The second must come from a different user with
the co-signing role: analyst then reviewer (`CLOSED_NOT_REAL`), field officer then nodal officer
(`CLOSED_FALSE_ALARM`), officer then nodal officer (`CLOSED_NO_ACTION`). A database check forbids the
same person resolving their own request. Any other step on the alert supersedes an open request.

### D-019: What counts as a court register hit
A court case with a live status (`pending`, `interim_order`, `stay` or `undertaking`, configurable)
whose footprint intersects the candidate, or which names the asset with no footprint, or which shares
a survey number with the asset.

### D-020: Re-check from space
A new candidate that overlaps an alert closed by people (`CLOSED_NOT_REAL`, `CLOSED_FALSE_ALARM`,
`CLOSED_NO_ACTION`), and covers at least 90% of its area, reopens it to `TRIAGE`. Alerts closed by
the system (legacy, out of scope, authorised) never reopen. A new change on an alert that is still
open is recorded on that alert, not duplicated.

### D-021: Leaving the watch list
"A new boundary version with a confirmed status" is read as: a boundary version newer than the one
the legal check used, whose status's cohort is not watch-only. So a new preliminary notification
moves a cohort D lake to C (VERIFY), which allows a field check but no officer step.

### D-022: Owner claims
Accepted in `FIELD_CONFIRMED` and every later state. Claimant names are personal data, so only the
legal and nodal officers see them. A `private_title` claim inside the FTL or buffer changes the class
to `RESTRICTED_PRIVATE` by appending a legal check row.

### D-023: Pipeline ingest
"Pipeline" is not a role, so `POST /candidates` takes a shared secret (`LP_PIPELINE_TOKEN` in `.env`)
instead of a login. Ingest also refuses a candidate whose observations were acquired after its ingest
time, which backs up invariant 10.

### D-024: Missed timers and notification
A miss is recorded once per timer, by the scheduled job or, if the alert moves first, by the
transition itself. `escalation_level` only goes up. "Notify" means an audit event plus the overdue
flag in the queue for the named role. The prototype sends no email or SMS.

### D-025: Imagery request estimate
The stub records an area (candidate envelope plus 250 m) and a cost at the upper end of the section
8.1 reseller figures: $26 per sq km archive and $55 tasking. ISRO's cost is left blank. Nothing is
ordered.

### D-026: More append-only tables
`legal_checks`, `field_checks` and `officer_records` are append-only, and `alerts` cannot be
deleted. Corrections are new rows.

### D-027: Demo images are synthetic and look no sharper than Sentinel
Demo "before" and "after" chips are drawn from the fictional world file at 10 m per pixel and
enlarged with hard pixel edges, so the demo never suggests a resolution that free data cannot give.
(Since D-090 real images are enlarged smoothly, captioned "smoothed"; the demo world is gone, D-065.)
Each chip carries "Demo data, synthetic image, not satellite data", and its observation row says the
same instead of a Copernicus licence notice. Field photos are labelled drawings.

### D-028: Telugu strings are drafts
`web/src/i18n/te.json` was drafted without a native speaker. It carries a `_review` note and must be
reviewed before any real use (section 9.2). The wording test checks Telugu stems for the banned words.

### D-029: Browser tests run in a Chromium-only container
The all-browser Playwright image is about 2 GB and this machine has about 16 GB free. The e2e image
installs Chromium only. Chromium treats `http://web` as a secure origin inside Docker, so the service
worker and geolocation behave as they do on localhost.

### D-030: Demo reset rebuilds the schema
Append-only tables cannot be emptied, by design. `python -m app.seed.reset` (guarded by
`LP_ALLOW_RESET=true`) migrates down to revision 0001, which keeps PostGIS, migrates up, reloads the
real assets and reseeds the demo relative to today's date.

### D-031: Two demo-only switches in the field app
On one laptop, airplane mode does not cut `localhost`, and the demo sites are fictional points in
the sea, so a real GPS fix is always far away. For demo users only, the field app shows:
- "Demo: no signal", which pauses sending so captures queue on the device;
- "Demo: position", which offers "at the site" or "200 m away" as simulated fixes.
A simulated fix is written into the field record's notes as "[Demo: simulated position]". Real
offline behaviour (service worker, IndexedDB queue, sync on reconnect) does not depend on these
switches and is tested with the browser's own offline mode.

### D-032: The field app needs HTTPS on a real phone
Service workers and GPS work only on a secure origin. `localhost` counts as one, so the demo works on
the laptop itself, and the browser tests reach the app as `http://localhost` from inside the web
container's network. Using a real phone over the network would need an HTTPS certificate. None is
set up in the prototype.

### D-033: Evidence pack details
- `counsel_reviewed` comes from server configuration (`LP_COUNSEL_REVIEWED_TEMPLATE`, default false).
  No screen or API call can set it. Until counsel signs off, every pack carries "Draft for counsel
  review" on the cover and on the certificate.
- The certificate is structure only: Part A lists the files and their SHA-256 hashes, and Part B has
  the expert's fields. The statements are "[Wording to be supplied by counsel]". No legal wording
  was invented. **Open legal question, for counsel (section 15):** the certificate wording, who may
  sign Part B, and how field checks avoid being a "survey".
- Field photos are hashed again when a pack is built. A photo that no longer matches its arrival
  hash stops the pack.
- Claimant names are left out of the pack (personal data). The pack lists the claim types only.
- `lp verify-pack` lives in the pipeline package and uses the standard library only. It was written
  apart from the pack builder, so the check does not share the builder's assumptions. Given the
  manifest hash recorded in the database, it also catches a manifest rewritten to match an edited file.
- The PDF cannot contain its own hash. `manifest.json` lists the PDF's hash, and the database and
  audit log hold the manifest's hash.

### D-034: How the monthly figures are counted
Section 9.4 names the figures but not their rules. Applied:
- **Watched:** assets with a boundary in force by the end of the month.
- **New alerts:** alerts created in the month, not counting ones the legal check closed straight
  away (outside the boundary, before the baseline, or authorised).
- **Seen on site:** alerts that moved from field assignment to `FIELD_CONFIRMED` in the month.
- **Officer actions recorded:** alerts that reached `ACTION_RECORDED` in the month.
- **Overdue:** alerts in a timed state past their due date at the end of the month, or now for the
  current month.

Every figure is worked out by replaying the audit log up to the cut-off, so last month's page shows
last month's position. Real lakes and demo assets are never mixed on one page.

### D-035: "Overdue by officer" when nobody owns the alert
Only field assignment names an owner. For the other timed states the page names who must act: review
is the "Analyst desk", a field-confirmed case awaiting its file is the "Nodal officer (case file)",
and a case with the officer is the "Officer".

### D-036: The worker does escalation only, for now
The worker container runs the escalation job every 5 minutes. The weekly re-check from space needs
the detection pipeline (M2 and M3), so it is not scheduled yet. The reopen logic it would feed
already exists and is tested at ingest (D-020).

### D-038: The real asset file is a lake registry, not only the case lakes
`lp assets-osm` now writes every named lake or tank in the ORR box from the saved Overpass
response with an area from 2 ha to 500 ha (rivers, drains, moats, pools and service reservoirs
left out), plus every polygon that matches a section 13 case name whatever its size. Two outlines
of one lake (intersection over union 0.8 or more) are one asset: the case-matched one, else the
older OSM id. Result: 99 assets, 11 of them case-matched as before. Osman Sagar (about 1,800 ha, a
drinking-water reservoir) is outside the limit. All are `derived`, cohort D, mode WATCH.

### D-040: How the drought control is read (section 8.4 rule 4)
"Require the lake's water anomaly to be at least 10 points worse than the median of its 5 nearest
lakes", applied to every soil-fill candidate, would remove nearly all real fills: one fill of a
quarter acre on a 30 ha lake moves its water share by well under a point. **Applied:** the control
acts in a dry year. If the median anomaly of the 5 nearest lakes, at the candidate's first-changed
date against the same window in the two previous years, is 10 points or more below normal, a
soil-fill candidate stands only if its own lake is at least 10 points worse than that median.
Otherwise the control removes nothing. With fewer than 3 neighbours measured, or when one lake is
run alone, the candidate carries `drought_control_not_run`. Thresholds are in
`pipeline/lake_protect/detect_rules.yaml`.

### D-041: Pipeline libraries
Section 11 lists `odc-stac`, `rioxarray`, `scikit-image` and `geopandas`. The pipeline needs only
windowed reads, a few array operations and connected components, so it uses `pystac-client`,
`rasterio`, `numpy`, `scipy`, `shapely` and `pyproj`. The install is smaller and fits a slim
container. Nothing in the method depends on the choice.

### D-042: A novelty control, and a scored lake seen once before tuning
**What happened.** The first run of `lp detect` on 23 Nov 2026 was a smoke test on Durgam Cheruvu.
It found 4 "building" candidates, all where bare ground reads as built in the wet months and as
bare in the dry ones (BSI near its 0.1 threshold). Durgam Cheruvu is a section 13 case lake, so it
will be among the scored backtest cases. **The M3 report must disclose this:** one scored lake was
run and looked at once, before the rules were frozen, and the change below followed from it.
Tuning then moved to five lakes outside the case list (D-045).

**Applied:** a further control, novelty. At each pixel, the new class must have been seen in no
more than 20% of the clear looks in the year before the change. It is general (any surface that
flips with the seasons), not fitted to one lake, and it sits beside the section 8.4 seasonal
control, which compares only a window of 45 days around one date. The section 8.4 rule that
"built" needs radar (VV at least 3 dB above baseline) is not met by Sentinel-2 alone, so every
candidate whose new class is built carries `built_without_radar` and a lower confidence until
radar is added (M3).

### D-043: Screening runs, coverage and the real/demo split
Migration 0004 adds `screen_runs` and `asset_screens`, both append-only. `lp screen` reads the watch
list from `GET /pipeline/watchlist`, sends candidates to `POST /candidates` and then the coverage
of every asset to `POST /pipeline/runs`, all with the pipeline token (D-023). Coverage is one of
`not_observed`, `no_usable_look`, `failed`, `no_candidate`, `candidate_found`: the screen never
says that a lake has no change where it had no clear look. A run is refused if any look is dated
after its `as_of` (invariant 10 at the API). `GET /screening/runs` shows the latest runs to the
desk, and `GET /assets` carries each asset's latest coverage. `lp replay` resends a saved screen
after a demo reset, with no internet.

The desk has one switch, "Hyderabad lakes (real data)" or "Demo world (fictional)", for the queue,
assets and monthly page, so real and demo records are never on one screen. It is remembered per
browser only and starts on the demo world, so the section 14 script is unchanged. `GET /alerts`
and `GET /assets` take `dataset=real|demo`.

### D-045: Tuning lakes
Five lakes outside the section 13 case list, of different sizes and settings: Saroor Nagar Lake
(`osm-way-27934981`), Kapra lake (`osm-way-265159686`), Gangaram Cheruvu (`osm-way-158331211`),
Peeran Cheruvu (`osm-way-28847688`) and Gopi Cheruvu (`osm-way-263825342`). Thresholds may change
only on evidence from these five.

### D-046: The Sentinel-2 archive on Earth Search starts late for Hyderabad
Collection `sentinel-2-c1-l2a` holds only 6 Hyderabad scenes per tile for 2022, all in December.
A change first seen in the second half of 2024 therefore has one previous year for the seasonal
control, not two. A candidate with no look at all in either previous year's window carries
`seasonal_history_partial` and a lower confidence. The older `sentinel-2-l2a` collection could fill
2022, but its processing baselines differ and it is not harmonised here.

### D-047: The offline base map for real lakes is Sentinel-2, at zoom 14 at most
`lp basemap` takes the clearest recent scenes that cover the whole ORR box, removes clouds with the
scene classification layer, takes a per-pixel median, and cuts JPEG tiles from zoom 9 to 14 on the
Web Mercator grid (zoom 14 is about 9 m per pixel at Hyderabad, close to the data's 10 m). Closer
views enlarge zoom 14, so the map never suggests detail the data lacks. Tiles go to the API with
`POST /pipeline/basemap` and are served at `/tiles/s2/{z}/{x}/{y}.jpg` with the Copernicus notice.
The real-lake maps need no internet, as the demo maps do (M9).

### D-048: Real alerts stop at the watch list, by design
Every real asset has an OpenStreetMap outline (`derived`, cohort D, mode WATCH), so every real
candidate that passes the legal check goes to `WATCH_LIST` and never to field assignment (rule 2,
invariant 2). This is the honest limit of public data: a real alert can move on only when an
official boundary is loaded as a new version (D-021). The full path to an officer stays on the
fictional demo world until HYDRAA shares boundaries.

### D-049: Radar from Planetary Computer, with no account
Section 8.1 lists Copernicus Data Space (free account and S3 keys) or Planetary Computer
`sentinel-1-rtc` ("account needed"). On 23 Nov 2026 Planetary Computer issued read tokens for
`sentinel-1-rtc` with no account, and its search returned a Hyderabad scene from 14 Nov 2026.
M3 will try it first, so the Copernicus keys PROGRESS.md asked for are no longer a blocker.

### D-050: An "established" control
Tuning showed most survivors were vegetation turning bare. **Applied:** the old state must have
held in at least 60% of the clear looks in the year before the change, so grass that greens in the
monsoon and dries after it, or a lake edge wet for a few months, does not count as a change of
land use. 85% was tried on the tuning lakes and reverted: the clearings turned out to be real
earthworks (reports/m2-tuning/README.md).

### D-051: One change per place
Restoration works showed up as many small patches side by side. **Applied:** each 8-connected
patch must reach 1,000 sq m on its own (rule 2 unchanged); patches within 30 m of each other are
then one candidate, with one dated bracket. This keeps the queue to one alert per place.

### D-052: detect-v1
`detect_rules.yaml` is `detect-v1`: section 8.4's starting values plus D-042 (novelty), D-050,
D-051 and the radar check (D-049), from the tuning lakes only. Every candidate and screening run
stores the rule version, and every run also stores the SHA-256 of the rule file, so a run can be
matched to the exact thresholds. It is not yet frozen: freezing is a git tag before the scored
backtest (section 8.6).

### D-053: The live screen covers the case lakes; its output never tunes the rules
The weekly screen must watch every real lake, including those named in section 13, so their
current output is visible on the desk. **Applied:** rules change only on tuning-lake evidence
(D-045). The scored backtest steps through each case's own past dates with the rules frozen in a
git tag, and its report will say that the live screen of 22 Nov 2026 also covered the case lakes.
The repository is private; screen reports name real lakes as "candidate change", never as
encroachments, and the large payload files stay out of git.

### D-054: Areas are compared to the nearest square metre at ingest
The first real screen sent a 10-pixel change, exactly 1,000 sq m on the pipeline's UTM grid, which
measured 999.99999998 sq m after the lon/lat round trip and was refused. `POST /candidates` now
rounds the area before comparing it with the minimum. The test reproduces the real case.

## Defaults changed
