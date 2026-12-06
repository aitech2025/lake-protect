# GeoGuard: presentation brief for Government authorities

**What this is:** the structure and content to present GeoGuard to senior Government officials, with a
demo script and answers to the hard questions. Every number below was read from the working prototype
on 1 Dec 2026.

**The one sentence to remember:**
> GeoGuard watches our lakes from space every week, checks every change against the official records,
> scores how urgent it is, and hands the right officer a dated, evidenced case. Officials decide;
> the system never labels anything as a violation.

---

## Part A. The presentation pattern (about 25 minutes + questions)

Senior officials want to hear the problem, see it work, trust how it works, and know what is asked
of them. Use this order:

| # | Section | Time | Goal | Show |
|---|---|---|---|---|
| 1 | The problem | 2 min | Agree on why this matters | One fact, one picture |
| 2 | What GeoGuard does | 2 min | The idea in one picture | The pipeline (Part B.2) |
| 3 | **Live demo** | 8 min | Prove it works on real lakes | The app (Part C) |
| 4 | Data loaded today | 2 min | Be honest about what is real | The data table (B.3) |
| 5 | How satellites are used | 2 min | Show it is free, frequent, and checked | Sources table (B.4) |
| 6 | How a change is detected | 3 min | Rules, not a black box | Classes, controls (B.5) |
| 7 | Legal check and risk score | 2 min | Why one case comes before another | Worked example (B.7) |
| 8 | Trust and control | 1 min | Audit, roles, privacy | B.9 |
| 9 | What we need from Government | 2 min | The ask | B.11 |
| 10 | Roadmap | 1 min | The next steps | B.12 |
| | Questions | 10 min | | Part D |

**Rules for the room**
- **Lead with the demo, not the technology.** Officials believe what they see on their own lakes.
- **Use "change" and "encroachment risk", never "violation" or "demolition".** Imagery shows physical
  change; officials decide what it means.
- **Say what is not done yet before anyone asks** (B.3 and D.1). It builds trust.
- **End on a specific ask** (B.11), not a general request for support.

---

## Part B. The content

### B.1 The problem

- **The problem:** lakes and government land around Hyderabad are lost a little at a time: soil
  dumped at the edge, land cleared and levelled, sheds and walls, buildings in the Full Tank Level
  (FTL) or buffer.
- **Why it isn't caught today:**
  - **Late:** most of it is found when a complaint arrives or a building is finished. By then it is a
    legal case, not a field visit.
  - **Records apart:** they sit in different offices (FTL notifications, revenue records, permits,
    court cases), so no one sees a change and the records together.
  - **No single picture:** each lake's state is not known week by week.

### B.2 What GeoGuard does: one pipeline

```mermaid
flowchart LR
  A[Registry<br/>99 lakes] --> B[Satellite looks<br/>every 5 days]
  B --> C[Read each 10 m pixel<br/>water, plants, bare, built]
  C --> D[Five checks<br/>remove false alarms]
  D --> E[Legal check<br/>boundary, cut-off, permits,<br/>works, court cases]
  E --> F[Risk score<br/>0 to 100]
  F --> G[Officials decide<br/>review, field visit, approval]
```

In plain words:
1. **Registry:** every lake has one ID, its boundary (FTL), buffer and a 100 m watch ring.
2. **Satellite looks:** every week the system reads the newest free satellite images of each lake.
3. **Read the ground:** each 10 m square is classed as water, vegetation, bare ground or built-up.
4. **Check for change:** a change counts only if it is large enough, lasts, and is not seasonal.
5. **Legal check:** before anyone is disturbed, the change is checked against the boundary, the
   policy cut-off date, permits, authorised works and court cases.
6. **Risk score:** each incident gets a 0-100 score with every point explained, so officers start
   with what matters most.
7. **Officials decide:** the district officer reviews and sends a field officer; the senior official
   approves. Every step is recorded.

Citizens can also report by web or WhatsApp. Their report opens an incident, gets a satellite check
within about a minute, and is scored the same way.

### B.3 Data loaded today (be open about this)

| Data | Loaded today | Status | Needed from Government |
|---|---|---|---|
| **Lakes** | 99 lakes inside the ORR area: about 4,537 acres in total, 5 to 480 acres each | Real lakes; outlines from OpenStreetMap | The official lake list and IDs (HMDA, Irrigation, HYDRAA) |
| **Areas** | 4 districts (Ranga Reddy 52 lakes, Medchal-Malkajgiri 31, Sangareddy 8, Hyderabad 8), 27 mandals, 70 villages | From OpenStreetMap boundaries | Official revenue boundaries |
| **Boundaries** | 297 versions: FTL, buffer and 100 m watch ring for each lake | **Estimates, not confirmed** | **Notified FTL boundaries**: the single most important input |
| **Buffer rule** | 30 m for lakes of 10 ha or more, 9 m for smaller ones | Starting values | Counsel / HYDRAA to confirm |
| **Policy cut-off** | 19 Jul 2024 (changes before it are recorded, not raised) | HYDRAA said "July 2024"; exact date to confirm | The confirmed date |
| **Government land** | None yet; endowment and forest land planned | Templates ready | Revenue parcel maps (Bhu Bharati) |
| **Permits, authorised works, court cases** | None loaded | Templates ready for HMDA, Irrigation, Bhu Bharati, HYDRAA | Registers, under a data-sharing agreement |
| **Satellite imagery** | Real Sentinel-2 and Sentinel-1 images back to Jan 2022; weekly screens since 20 Sep 2026 | **Real, running** | Nothing: free, open data |
| **ISRO close-ups** | Bhoonidhi LISS-IV, 5.8 m, on request | Connected with the State's account | Continued NRSC access |
| **Incidents** | 81 real detections | Real changes. All stay on the **watch list** because the boundaries are estimates. No real case has completed field or legal action. | Official boundaries turn them into actionable cases |
| **Users** | 4 demo accounts, one per role | Demo | The officers and their jurisdictions |
| **Citizen reports** | 0 (cleared for a fresh demo) | Feature live | WhatsApp Business account, SMS sender ID (DLT) |

**The line to say:**
> The satellites, the detection and the workflow are real and running every week. What we need from
> Government is the official boundaries and registers. Until then, every change stays on a watch list,
> because we will not send an officer on an estimated boundary.

### B.4 How the satellite data is used

| Source | What it is | Detail | Use | Cost |
|---|---|---|---|---|
| **Sentinel-2** (ESA Copernicus) | Optical | 10 m, a pass every 5 days | Weekly screen of every lake | Free |
| **Sentinel-1** (ESA Copernicus) | Radar: sees through cloud | About 6 days | Confirms new buildings | Free |
| **ISRO Resourcesat LISS-IV** (NRSC Bhoonidhi) | Optical close-up | 5.8 m | On request, for one place | Free to Government |
| **Cartosat** | Very sharp | Under 1 m | Planned | Through NRSC |
| **Commercial** (30 to 50 cm) | Very sharp | Archive or new capture | Only when a senior official approves | Priced per sq km |

How the images are used:
1. **Only the lake is read.** The system reads just each lake's window from the image files (cloud
   optimised files), never whole scenes. That makes it fast and cheap.
2. **Cloud is removed first.** Scenes more than 70% cloudy are skipped. Within a scene, a look is used
   only if at least 75% of the lake area is clear.
3. **History for comparison:** the clearest look every 10 days during monitoring, and one a month for
   the two years before, to know what each place looks like in each season.
4. **Weekly:** the screen runs every 7 days on its own. The last run (26 Nov 2026) saw all 99 lakes
   clearly, using 7,708 clear looks.
5. **"No clear look" is never read as "no change".** Cloud is reported as cloud.
6. **On request, an officer gets:**
   - **Satellite look now:** the latest clear image in about 10 seconds.
   - **Satellite images:** the latest and past months as a strip of images in about 10 seconds, plus
     an ISRO close-up where one is clear.

### B.5 How a change is detected: rules, not machine learning

**Key message:** detection is rule-based and explainable. Every threshold is written in one
versioned rule file (`detect-v2`), stored with every result, so any officer, auditor or court can
see exactly why something was flagged. There is no black box.

**Step 1: read each 10 m square.** Standard remote-sensing indices decide what the ground is:

| Class | Rule (from the satellite's colour bands) |
|---|---|
| Water | Water index (MNDWI) above 0 |
| Vegetation | Vegetation index (NDVI) above 0.4 |
| Bare ground | Bare-soil index (BSI) above 0.1 and NDVI below 0.2 |
| Built-up | Built-up index (NDBI) above 0 and NDVI below 0.25 |
| Other | Scrub, grass, mixed cover |

**Step 2: what counts as a change.**

| Before | After | Called |
|---|---|---|
| Water | Bare ground or built-up | **Land fill** |
| Vegetation | Bare ground | **Clearing** |
| Scrub or grass | Bare ground | **Levelling** |
| Vegetation or bare ground | Built-up | **Building** |
| Water | Plants or land | Water loss: **never raises an alert** (seasons and drought do this) |

**Step 3: five checks that remove false alarms.** A change is kept only if:
1. **It lasts:** seen on at least 2 looks, 5 or more days apart, with no reversal, and the old state
   was steady before.
2. **It is big enough:** at least 1,000 sq m (10 squares). Patches within 30 m are one change.
3. **It is not seasonal:** the same months in the two previous years did not show the same thing.
4. **It is new:** the new state was rare at that spot in the year before.
5. **It is not drought:** land fill is dropped when lakes across the area are shrinking together.

On five test lakes, these checks cut 12,631 changed squares down to 1,576, about 12%.

**Step 4: radar for buildings.** A building is confirmed only if the radar signal rises by at least
3 dB. Optical images alone confuse bare ground with concrete.

**Step 5: a confidence for each change.** It starts at 0.40, adds 0.10 per changed look (up to four)
and 0.10 for a change larger than 2,500 sq m, and takes 0.10 off for each missing season or a
building without radar. It is capped at 0.95.

**Proof it sees real ground change:** on five tuning lakes, it found earthworks at exactly the two
lakes where HYDRAA restoration works were reported in 2026 (Kapra Lake and Gangaram Cheruvu), and
nothing at the three lakes with no works. That shows why the authorised-works register matters: a
restoration looks like a land change from space, and the legal check closes it once the works record
is loaded.

**Why not machine learning now?** ML needs thousands of officer-verified examples, and none exist
yet. Rules can be explained, audited and defended. GeoGuard collects every officer's decision, so a
trained model can be added later and tested against the rules.

**Where AI is used today:** "Ask GeoGuard", a question-and-answer assistant built on Claude
(Anthropic). It only reads (it cannot change anything), it sees only the asking officer's area, and
it never receives personal details.

### B.6 The legal check: before anyone is disturbed

Run on every change, in this order:

| If | Then |
|---|---|
| Outside the lake, buffer and watch ring | Closed: out of scope |
| First changed on or before the cut-off date | Recorded as existing, never raised |
| Matches authorised works | Closed, with the work reference |
| Matches a permit in the watch ring | Closed, with the permit |
| A permit inside the FTL or buffer | Raised, flagged "permit conflict" (never closed automatically) |
| A live court case | Held for legal review |
| Boundary not confirmed | **Watch list** (where all 81 incidents are today) |
| Otherwise | Raised for review |

### B.7 The risk score: which case first

Every incident gets a score from 0 to 100: **High** is 60 or more, **Medium** 35 to 59, **Low** below
35. Every point is listed. It is a guide to what to look at first; it is not a finding. Officials and
the admin see it; citizens never do.

**What adds and takes away points**

| Evidence | Points |
|---|---|
| Seen by the weekly screen on two looks | +25 |
| Radar agrees | +10 |
| Detection confidence (0 to 1) | up to +10 |
| What changed: building or land fill / small structure or levelling / clearing | +10 / +8 / +2 |
| Seen again by later weekly screens | +2 each, up to +6 |
| Size: over 5,000 / 2,000 / 1,000 sq m | +10 / +6 / +3 |
| First seen after the cut-off / before it | +5 / -10 |
| Inside the FTL / buffer / watch ring | +25 / +20 / +10 |
| The boundary is only an estimate | takes back 60% of the zone's points |
| Each citizen report of the place | +5, up to +10 |
| Photos with a report | +5 |
| A permit or authorised work recorded there | -15 |
| Too few seasonal images to rule out a seasonal change | -5 |

For a citizen's report, the satellite check replaces the first rows. A change found within 150 m of
the pin scores +40; still checking or cloudy scores +15; clear looks with no change score +5. What
was reported adds +3 to +10.

**When it is scored:**
- as soon as an incident opens;
- again when the satellite check comes back;
- again each week the change is seen again;
- again when a citizen reports the place.

Every score is kept and cannot be edited.

**Worked example (show this): Kapra Lake, LP-2026-0043, land fill, 69 (High)**

| Evidence | Points |
|---|---|
| Seen by the weekly screen on two looks | +25 |
| Detector's confidence 90% | +9 |
| What changed: land fill | +10 |
| Seen again by 2 later weekly screens | +4 |
| About 2,700 sq m | +6 |
| First seen 10 Aug 2026, after the cut-off | +5 |
| Inside the FTL | +25 |
| The boundary is only an estimate | -15 |
| **Total** | **69: High** |

The talking point: this is Kapra Lake, where HYDRAA's own restoration was under way in 2026. Once
the works register is loaded, the legal check closes this automatically. That is the system working
as designed.

**Today:** 35 incidents are High and 46 Medium. The incident list is ordered by state, then by
highest risk.

### B.8 The workflow and who does what

| Role | Sees | Does |
|---|---|---|
| **Senior official** | The whole State | Approves or returns recommendations; closes incidents |
| **District officer** | Their districts or mandals | Reviews, sends field officers, recommends |
| **Field officer** | Only their assigned visits | Visits; reports with GPS-tagged photos and notes |
| **Admin** | The whole system | Maintains users, areas, locations and sources; takes no step on incidents |

```mermaid
flowchart LR
  O[Open] --> R[Under review] --> F[Field visit] --> FR[Field report in] --> RC[Recommended] --> C[Confirmed or dismissed] --> X[Closed]
```

- **Each incident page** shows:
  - **"What changed":** e.g. Water to Bare ground, size, zone, dates, and a before/after image slider
    with the change outlined.
  - **Risk score:** with every point.
  - **Timeline:** every step with time and person.
  - **Satellite images:** latest and past months.
- **Deadlines:** a reminder if a notice is not acknowledged in 24 hours; the senior officials are
  told at 48 hours.
- **Evidence pack:** satellite images, dates, records checked and decisions, sealed with a SHA-256
  fingerprint so any later change is detectable.
- **Overview:** State to district to mandal to village, with a map (red = lake with an open incident,
  green = none), weekly figures, and a monthly bulletin to print.
- **Analysis:** weekly and monthly charts; PDF and CSV reports.

### B.9 Citizens

- **How they report:** by web form or WhatsApp, with a map pin, photo or shared location. Their name
  is optional.
- **What happens next:**
  - **Reference:** they get one (e.g. GGR-XXXX-XXXX) and can track the status in English or Telugu.
  - **Satellite check:** done automatically in about a minute.
  - **Risk score:** given to the incident at once.
  - **Officials:** those responsible for the area are told.
- **What citizens are told:** each step (received, under review, sharper images requested, closed).
  They never see the risk score, officers' names or evidence.
- **Privacy:** contact details are purged after closure, photos lose their location data, and the
  system is owner-blind (no owner or claimant names in detection).

### B.10 Trust, security and hosting

- **Audit:** every action is recorded in a hash-chained log that cannot be edited.
- **No silent changes:** boundaries are versioned and never overwritten; records are append-only.
- **Access:** each person sees only their area, enforced on the server.
- **Hosting:**
  - **Open and owned by the State:** open source and open data at the core, no licence fees.
  - **One server:** runs on a single server in the State Data Centre.
  - **Starts with one command.**
  - **Works offline** once set up; satellite updates need internet.
- **Languages:** English and Telugu throughout.

**Technology, for technical officers:**
- **Backend:** Python, FastAPI, PostgreSQL with PostGIS.
- **Apps:** React, MapLibre.
- **Satellite:** Sentinel-2 and Sentinel-1 through public STAC catalogues; ISRO Bhoonidhi.
- **AI:** Claude for Ask GeoGuard (read-only).
- **Deployment:** Docker.

### B.11 What we need from Government (the ask)

1. **Official lake boundaries:** notified FTL and buffer maps (HMDA, Irrigation, HYDRAA). This turns
   watch-list changes into actionable cases.
2. **A data-sharing agreement** for:
   - **Bhu Bharati:** parcels and survey numbers;
   - **Permits:** building and layout approvals;
   - **HYDRAA:** the authorised works register (restoration and desilting);
   - **Court cases:** the list of live court matters.
3. **The confirmed cut-off date** and buffer widths (counsel).
4. **Officers and jurisdictions** for a pilot district.
5. **WhatsApp Business account and SMS sender ID (DLT)** for citizen updates.
6. **Hosting** at the State Data Centre, and continued NRSC (Bhoonidhi) access.

### B.12 Roadmap

| Phase | What | Outcome |
|---|---|---|
| **1. Pilot** | One district's lakes with official boundaries and registers; real officers | First actionable cases; officer feedback |
| **2. Proof** | Blind test of past dates; field checks of a sample | Measured accuracy and lead time, published |
| **3. Scale** | All districts; government, endowment and forest land; Cartosat | State-wide watch |
| **4. Learn** | Train a model on officer-verified outcomes, tested against the rules | Fewer false alarms, higher confidence |

Durations to agree with the department.

---

## Part C. Live demo script (8 minutes)

Use `http://localhost:8180`. Sign in from the login page with a demo account.

| Step | Sign in as | Do | Say |
|---|---|---|---|
| 1 | `demo.senior` | Open **Overview** | "Every lake around the ORR, this week. 99 seen clearly." |
| 2 | | Open **Map** | "Red: a lake with an open incident. Green: none. Hover for the name." |
| 3 | | Open **Incidents** | "Ordered by risk. The number on the right is the score." Use the Risk filter for **High**. |
| 4 | | Open **Kapra lake, LP-2026-0043** | "**What changed:** water to bare ground, 2,700 sq m, inside the FTL, between 1 Jun and 10 Aug 2026." Slide the before/after. |
| 5 | | Point to the **Risk score** | "69, High. Every point explained. Note the -15: the boundary is only an estimate." |
| 6 | | Click **Satellite images**, ask for 3 months | "Ten seconds: the latest and past images, plus an ISRO close-up where one is clear." |
| 7 | `demo.district` | Same incident: **Assign a field officer** | "The district officer only sees their area." |
| 8 | | Open `/report` in a new tab and file a report | "A citizen reports by web or WhatsApp. A satellite check and risk score follow in about a minute." |
| 9 | | Open the new incident's **Timeline** | "Every step, with time and person." |
| 10 | `demo.senior` | **Analysis**, download the PDF | "Ready for a review meeting." |

**Before the meeting:**
- **Services:** start everything with `docker compose up -d --build` and check all six are up.
- **Internet:** check it, since the satellite steps need it.
- **Warm-up:** open each page once.
- **Backup:** keep screenshots in case the network fails.

---

## Part D. Hard questions and honest answers

**D.1 How accurate is it?**
"We have not yet measured accuracy, and we will not claim a number until we have. On five test lakes
it found real earthworks exactly where restoration was reported, and stayed silent elsewhere. The
next step is a blind test on past dates, and field checks during the pilot."

**D.2 Can it see small sheds or walls?**
"Not from free satellites: anything under about 1,000 sq m is below what 10 m images can show
reliably. Those come from the ISRO close-up (5.8 m), a field visit or a citizen report. We never claim
a small structure from a 10 m image."

**D.3 What about clouds and the monsoon?**
"Radar sees through cloud and confirms buildings. When there is no clear look, the system says so;
it never reports 'no change' because of cloud."

**D.4 Won't lake restoration or farming look like encroachment?**
"Yes, from space it does. That is why the legal check runs against the authorised works register,
and why seasonal changes are filtered against the two previous years. Kapra Lake in our demo is that
case."

**D.5 Is this AI deciding against citizens?**
"No. Detection is fixed, written rules that anyone can read. The only AI is a read-only assistant
that answers officers' questions. Officials make every decision, and every step is recorded."

**D.6 What does it cost?**
"The satellite data and software are free and open. It runs on one server in the State Data Centre.
Commercial images are bought only for a specific place, with a senior official's approval."

**D.7 What about privacy and ownership disputes?**
"The detection is owner-blind: no owner or claimant names. Citizens' contact details are removed after
closure. Who owns the land is for the revenue records and the courts, not the satellite."

**D.8 Why should we trust the boundaries?**
"Today's are estimates, and the system marks them so: every incident stays on the watch list. With
notified FTL maps, the same changes become actionable cases. Boundaries are versioned, never
overwritten."

**D.9 Can it work across Telangana?**
"Yes. The same weekly screen covers any watched location. The pilot is one district, so the officers
and records are right before scaling."

**D.10 What if the internet or the server is down?**
"The desk works offline. Satellite updates resume on their own, and the weekly screen keeps its
schedule after a restart."

---

## Part E. Key numbers on one card

| | |
|---|---|
| Lakes watched | **99** (about 4,537 acres), 4 districts, 27 mandals, 70 villages |
| Weekly screen | every 7 days, all 99 seen clearly on 26 Nov 2026, 7,708 clear looks |
| Imagery history | Sentinel-2 since Jan 2022, 10 m, every 5 days; radar; ISRO 5.8 m on request |
| Incidents | **81**: 61 clearing, 16 land fill, 4 building; 53 inside the FTL, 11 buffer, 17 watch ring |
| Risk | **35 High, 46 Medium** |
| Satellite look on request | about **10 seconds** |
| Smallest change reported | **1,000 sq m** |
| Confirmations | 2 looks, 5+ days apart; radar +3 dB for buildings |
| Cost of data | **Free** (Copernicus, ISRO for Government) |
| Accuracy | **Not yet measured**: blind test is the next step |
