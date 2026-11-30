# The person model: body stats, trends and connectors

Status: **draft for review**, 2026-11-04. Companion to
[product-design.md](product-design.md), and bounded by
[intended-use.md](../intended-use.md). Code facts were checked against `main`
at commit `764e854`. Outside facts carry a mark for how well they were checked;
see [Sources](#sources).

This note answers three questions:

1. Can TabberHealth hold a holistic picture of each person, fed from many
   directions?
2. How should regular body stats and their trends work?
3. Will people stop using it if they must download and import files every
   time?

## The short answers

1. **Yes, as a record and not as a simulation.** Keep one timeline of
   observations per person. Each one says what was seen, when, where it came
   from, how it was checked and how sure TabberHealth is. Derive a current state
   per signal, and links between signals, from that timeline. Ask and the visit
   prep sheet both read it. It describes; it never predicts or diagnoses.
2. **Fix what is already there, then add three things.** Readings have unit and
   age problems that give wrong answers today. After those: BMI as a trend,
   growth percentiles for children, and blood pressure against guideline bands.
3. **Yes, many will stop.** The product design already calls manual import a
   dealbreaker for people whose care sits in one system. Connectors are needed,
   but the cheap ones come first, and the first connector that removes the
   download for US hospital records is the phone companion through Apple Health
   Records.

**One finding shapes all three.** A lab value is well traced: it has a source
page, a review state, a confidence and a confirmer. A body reading has only a
short source label. It skips review, has no link to its document and no shared
unit. Every connector below would pour data into that weaker table, so
[readings need the same care as labs first](#vital-is-the-weak-link).

---

## Part 1: a local record of the person

### What it is, and why it isn't a simulation

A simulation of the body would estimate things nobody measured, and it would
have to predict to be useful. A model of the size a home can run can't be
checked against that job, its worst failure is false reassurance (product
design §9.1), and it would cross the line in `intended-use.md`.

A record of observations gives most of the value without those costs.
"Holistic" then means that labs, readings, medicines, symptoms, visits and
history sit on one time axis, and each fact can be traced. "Truth" is the right
ambition but the wrong word for the screen: TabberHealth knows what was recorded, by
whom, and how far it was checked. When two sources differ, it shows both.

### The observation

An observation is the common shape every fact takes when it is read.

| Field | Meaning | Example |
|---|---|---|
| **What** | The signal and its value, in the source's unit and a standard unit | `ldl`, 142 mg/dL · `weight`, 176 lb = 79.8 kg |
| **When** | A point or an interval, with its precision | 12 Mar 2025 (day) · 07:30 (time) · started 1 Jan 2025, still taking |
| **Where from** | The kind of source, its label, and a link back | "Quest PDF, page 2, line 14" · "Home Assistant, bathroom scale" |
| **How checked** | One state, and who set it | pending · entered by a person · from a device · auto-checked ◐ · confirmed ● · rejected |
| **How sure** | See below | "Read clearly, from a lab report" |
| **Who may see it** | Sensitive or not | A private journal note |

**"How sure" is three questions, not one number:**
- **Was it read correctly?** `LabResult.confidence` already answers this. It
  says nothing about the body.
- **How good is the measurement?** A clinic scale, a home cuff, a watch and a
  remembered number are different kinds of evidence. This follows from the
  source kind.
- **Is it this person's?** `Document.person_check` answers this for reports.

Screens show a plain label and the reasons behind it. TabberHealth should not invent
a single percentage for values that were never scored.

**This is a read model, not a new table.** The typed tables stay, because the
review flow, the checks and the tests all depend on them. One function turns
rows into observations, as `insights.trusted_results` already does for labs. A
stored table is worth adding only if this proves slow. The rollups that dense
data will need (product design §6) are not built yet.

### How it maps onto the tables that exist

All of these are in `backend/tabberhealth/models.py`.

| Table | Becomes | When | Where from | How checked | Gap |
|---|---|---|---|---|---|
| **`LabResult`** | Point; analyte and `value_std` | `collected_on` (day) | `document_id`, `page`, `line`, `lab_name` | `status`, `confirmed_by`, `confirmed_at`, `issues`, `corrected`, `confidence` | The model to copy. Lacks a rule for disagreeing values |
| **`Vital`** | Point; `metric`, `value`, `value2` | `at` | `source` label only | Nothing | [The weak link](#vital-is-the-weak-link) |
| **`Medication`** | Interval; `replaces_id` chains dose changes | `started_on`, `stopped_on` | `prescriber` is the only hint | Nothing | No source, no document link, no sensitive flag |
| **`DoseLog`** | Point; taken or skipped | `day`, `slot`, `at` | The person, by implication | Self-report | Optional, so no entry never means a missed dose |
| **`CheckIn`** | Point; scores and symptoms | `at`, `day` | `account_id` | Self-report | None. Mood and private notes are already gated |
| **`JournalEntry`** | Note; text, tags, severity | `at` | Not recorded | Self-report | No record of who wrote it |
| **`ProfileItem`** | State or interval; condition, allergy and so on | `date_from`, `date_to`, often empty | Not recorded | Nothing | No source. Undated items are state, not events |
| **`Visit`** | Event; provider, reason, notes, follow-ups | `at` | Not recorded | Entered | No link to the reports or prescriptions it produced |
| **`Episode`** | A lens over the timeline, not an observation | None | Not applicable | Not applicable | Stores unchecked ID lists, and nothing reads it: the web hook `useEpisodes` has no caller |

`Document` isn't an observation either. It is where provenance points, and it
can appear on the timeline as an event.

### `Vital` is the weak link

- **Imports skip review.** `_add_vitals` in `ingest/pipeline.py` writes readings
  straight away, whatever `person_check` says. Readings in a report that looks
  like someone else's are filed before anyone answers "whose is this?"
- **Provenance stops at a label.** With no `document_id`, moving a document to
  the right person moves its lab values but not its readings (`api/records.py`),
  and deleting the document leaves its readings behind.
- **No shared unit.** Each row keeps what it arrived with. See
  [Part 2](#fix-these-first).
- **Weak duplicate detection.** Imports skip any reading that has the same
  metric and timestamp, whatever the value or source. C-CDA readings are dated
  at midnight, so two different values on one day keep only the first.
- **No plausibility checks.** The API accepts any number and any unit. The only
  checks are in the Body form.

**What `Vital` needs:**
- `status`
- `document_id`
- `value_std` and `unit_std`
- `external_id`, so that a connector can resend safely
- `context`, such as fasting or after a meal for glucose, and home or clinic for
  blood pressure
- who entered it

`Medication`, `ProfileItem` and `Visit` need at least a source and a
`document_id` before imports can fill them.

### What is derived from it

**Current state per signal.** One function, in the backend, so that charts, Ask
and the prep sheet can't disagree:

| Part | Dense signals (weight, heart rate, steps) | Sparse signals (labs) |
|---|---|---|
| **Latest** | Value, date, source | Value, date, lab |
| **Freshness** | "Last measured 3 days ago" | "Last measured 14 months ago" |
| **Trend** | Rolling average; change over 30, 90 and 365 days | First and last value, how many tests, over how long |
| **Own usual range** | Middle 80% of a fixed recent window | The span of past results; a band only with enough results |
| **Other ranges** | Guideline bands, with their source | Lab range, typical range or personal target, labelled as today |

**Rules for the usual range:**
- **"Usual for you" never means "fine".** Someone whose blood pressure has always
  been high has a high usual range. It is always shown beside the lab or
  guideline range, never in place of it.
- **It doesn't raise alerts.** It is something to read on a chart.
  `intended-use.md` says TabberHealth doesn't watch over anyone, and this keeps it
  that way.
- **The window is fixed and stated.** Today's band for heart rate and HRV is
  ±1 SD, and the SD is taken over whatever range the chart shows, so it changes
  when the range changes even though the hint says 30 days.
- **It uses percentiles, not SD,** so one odd reading doesn't widen it.
- **It needs enough data.** Starting points to tune on real use: 14 readings for
  dense signals, 5 results across at least a year for labs. Below that, it shows
  the plain span of past values.
- **Not for growing children.** Their weight and height use growth charts.

**"Steady" needs a better meaning.** `what_changed` calls anything under 1%
steady and anything over it a move, although ordinary lab and day-to-day
variation is much larger for many markers. A per-marker noise figure in
`analytes/catalog.yaml` would fix this. Published biological-variation data is
the place to look (◯).

**Links between signals.** Today there are three check-in patterns in
`wellbeing.py` (`symptom_after_medicine`, `low_days`, `sleep_and_bp`),
`compare_periods` for labs only, and the medicine lane on marker charts driven
by `related_analytes`. Proposed: one before-and-after view for any signal, read
the same way everywhere.

> Since Atorvastatin started on 12 Mar 2025: LDL 142 → 98 mg/dL. 3 tests before,
> 2 after. Also changed in this period: Vitamin D started. Happening together
> doesn't mean one caused the other.

**Rules for links:**
- **Say the order, never the cause.** "Since", not "because of".
- **Show what else changed in the same period.** This is the most honest thing
  the view can do, and it helps the doctor too.
- **Always show the counts.** `compare_periods` accepts one value each side. With
  so few, it should say that's too few to call a trend.
- **Don't go looking for patterns.** Compare only pairs a person chose or that
  `related_analytes` declares. Twenty medicines against sixty markers will
  produce chance matches, and some would read as findings.
- **Every link says it may be coincidence.** Today that caveat is one line under
  the list in `HowYouveBeen.tsx`, although `wellbeing.py` and `intended-use.md`
  say each note carries it. A prep sheet or an Ask answer can lift a note away
  from that line, so the words should travel with the note.

### Who reads it

| Reader | Today | With the model |
|---|---|---|
| **Timeline page** | `timeline()` in `api/health.py` merges documents, medicines, visits, journal and dated profile items. No labs, readings or check-ins | Everything, filterable; dense readings summarised |
| **Ask** | 12 tools in `ai/tools.py`; none returns a merged timeline. `vitals_summary` offers 7 of the 11 metrics, and `_calcs` returns only eGFR and FIB-4 although the tool description promises more | Adds `timeline` and `signal_state`, compact enough for the 16K context (§9). The number check covers them as it does any tool result |
| **Visit prep** | `visit_prep()` queries its tables by hand; of readings, only weight and blood pressure | Built from the same query, so a value on the sheet can show its source |
| **MCP** | 7 of the 12 tools, read-only | Each new tool is an explicit decision to expose or not |

Three things have to live inside the one query:
- **Sensitivity.** Rules are applied separately in each reader today. The
  emergency role is already refused by `require_person` and in MCP.
- **Trust.** Pending and rejected values don't count, as `TRUSTED` does for labs
  now.
- **The privacy shield.** Source labels carry lab and doctor names, so they pass
  through `ai/privacy.py` when the AI is outside the house.

**A merged view raises the stakes on sensitive data.** Product design §7 says
mental, sexual and reproductive health stay hidden from caregivers and viewers
unless shared. But only journal entries, profile items and check-ins can be
marked sensitive today. An antidepressant, or a report on the timeline, is
visible to any viewer. This is already true, and a single view of everything
makes it easier to see. It should be settled before the timeline grows.

### What is missing

1. **A common timeline query.** Described above.
2. **Conflict rules.** Below.
3. **Personal baselines for every signal.** Only the chart band exists, and only
   for heart rate and HRV.
4. **Cross-signal views.** The Explore page in product design §5.8 isn't built,
   and `compare_periods` covers labs only.

### When two sources disagree

There is no rule today. Two different lab values for one marker on one date are
both kept with no issue raised, and `trusted_results` sorts by date alone, so
which one counts as "latest" is undefined.

**Principles:**
- Nothing is deleted or averaged silently, and no source overwrites another.
- Code decides what shows first, by a rule stated on screen. The AI never
  decides.
- A person's choice wins and is remembered.
- A difference is stated plainly and is never an alarm.

| Signal | Counts as the same measurement when | If they differ | What shows first |
|---|---|---|---|
| **Any signal, same source and same `external_id`** | Always | It is a resend; ignore it | The original |
| **Weight** (scale vs doctor) | Same day | Both kept. Not an error: clothes, time of day and a different scale all explain it | The trend line uses **one** source, by default the one with the most recent readings. Others are separate dots, because joining them draws a step that never happened. After 3 or more pairs, it can say "the clinic reads about 1.2 kg above your scale" |
| **Blood pressure** | Never merged | Both kept, always | Home and clinic are separate series with separate averages. The gap is real information for the doctor, so TabberHealth doesn't resolve it |
| **Height** | Same month | Both kept | Adults: latest measured value. Children: by date |
| **Lab value** | Same marker, same date, within 1e-6 (the existing duplicate check) | A new `conflict` issue. Both wait for a person, since a same-day repeat test can be real | The confirmed value; if both, both are shown |
| **Heart rate, HRV, steps, sleep** | Same day | One device per signal; no averaging | The source the person chose, or the one with most days |
| **Medicines** | Same drug | "Listed in a record, not on your list" goes to review. An import never stops or changes a medicine | The person's own list |
| **Allergies, conditions** | Same name | Imports only add, as pending. Nothing is removed by an import | The person's own list |

The windows are starting values. They need tuning on real data.

### Where it stops

| It does | It does not |
|---|---|
| Show what was recorded, and where it came from | Fill gaps or estimate what nobody measured ("gaps are gaps", §6) |
| Show trends in past values | Forecast ("at this rate you'll reach…") |
| Show values beside a labelled, sourced range | Add a condition because a value looks like one. An HbA1c never writes "diabetes" into the profile |
| Say that one thing happened after another | Say that one thing caused another |
| Compute named, published calculators on request | Give a health score, body age or a wellness number (§4) |
| Say firmly, by fixed rule, when a value is in a range labs treat as urgent (§9.1) | Decide what is wrong, what to take, or whether to worry |
| Show check-in support lines as it does today | Watch over anyone, or send alerts about how they are |

Ask stays at the levels in §9.1: it explains, and offers questions for the
doctor. A richer model doesn't move that line, and it makes keeping to it more
important, because a confident-looking picture is easier to over-trust.

---

## Part 2: body stats and trends

### What exists

**11 metrics**, the same list in `VitalIn` (`api/health.py`), `Metric`
(`web/src/api/types.ts`) and `METRICS` (`web/src/pages/Body.tsx`). The comment on
`Vital.metric` in `models.py` is out of date and lists 8.

| Metric | Chart | Filled by, besides typing it in |
|---|---|---|
| Weight | Points + 7-day average | Apple export, C-CDA, FHIR |
| Blood pressure | Range bars + 7-day averages; a band under 130/80 | Apple export, C-CDA, FHIR panels |
| Resting heart rate | 30-day average + usual band | Apple export; C-CDA and FHIR heart rate |
| HRV | 30-day average + usual band | Apple export |
| Sleep | Bars; a line at 7 h | Nothing |
| Steps | Bars; a line at 8,000 | Apple export (daily totals) |
| Waist | 30-day average | Apple export, C-CDA, FHIR |
| Height | 365-day average | C-CDA, FHIR. **Not** the Apple export |
| Home glucose | 7-day average | Nothing |
| Temperature | 3-day average | Nothing |
| Oxygen (SpO₂) | 7-day average | Nothing |

**Calculators** (`calc.py`, served by `calculators()` in `api/health.py`): eGFR
(CKD-EPI 2021), FIB-4, HOMA-IR, BMI and waist-to-height. Each gives the latest
value only. ASCVD is listed in product design §4 but isn't built.

### Fix these first

**Status, 2026-11-04:** all eight rows below are fixed on the branch
`claude/readings-fixes`, commit `7e9e336`, not yet merged. The table describes
`764e854`, as checked. The fix took the middle road on targets: the 8,000-step
line is removed, and the 7-hour sleep line stays for adults, naming the
[CDC](https://www.cdc.gov/sleep/about/index.html) (●).

**Found while fixing, and also fixed:** when a report printed no range, a child's
lab value was judged against the catalog's typical adult range, so a 9-year-old's
normal creatinine read "Low". On the same branch, commit `96b138e`, results from
before age 18 use only a range the lab printed, and otherwise say "No range".
Urgent limits still apply at any age.

**Still open:** those urgent limits come from adult tables and may over-warn for a
newborn, and someone with no birth date is still judged as an adult. Sourced
children's reference ranges would turn many "No range" results into real answers,
but need a table that varies by age and sex, so they wait for a clinician-reviewed
source.

These give wrong answers now, so they come before any new feature. All are
small.

| Problem | Where | Effect |
|---|---|---|
| **BMI ignores units** | `calculators()` passes the raw `value`, while the Body form offers kg or lb, and C-CDA and FHIR keep the unit they arrive in | 180 lb at 175 cm reads as BMI 58.8 and not 26.7, and is labelled "well above the usual range" |
| **Charts mix units** | `TrendChart` plots raw values on one axis; the prep sheet compares raw weights | A kg and lb history draws false jumps |
| **Adult bands apply to children** | `bmi_band`, eGFR and FIB-4 have no age check | A healthy child can read "below the usual range". Hide these under 18 until there's a version made for children |
| **Missing diastolic counts as 0** | `visit_prep()` (`value2 or 0`) and the average in `Body.tsx` | The average diastolic reads low, on a sheet meant for a doctor |
| **Steps can be counted twice** | `parse_apple_export_xml` adds every `StepCount` record and ignores `sourceName` | Anyone with an iPhone and a Watch likely gets inflated totals, if their export holds both devices' records (◯) |
| **The usual band moves** | `TrendChart`, as above | Changing the date range changes "usual" |
| **Targets have no source** | Steps 8,000 and sleep 7 h are fixed in `Body.tsx`, for all ages | Cite them or let a person set them. Drop them for children |
| **Ask's promises** | `_calcs` lacks BMI and HOMA-IR; `vitals_summary` lacks 4 metrics | Ask says it can't find values the app shows |

### What is worth adding

**1. BMI and waist-to-height as trends.**
- **How:** compute at read time from each weight or waist reading, using the
  height in effect on that date, with both inputs cited. Never store it, so it
  can't go stale.
- **Honest design:** an adult's BMI line has the same shape as their weight line.
  So it belongs on the weight chart as a second scale, not as a twelfth metric.
  Waist to height earns its place because BMI "does not tell muscle from fat"
  (`calc.py`).
- **Bands:** WHO adult cut-offs, overweight at 25 and obesity at 30 (●). For
  South Asian adults the commonly used lines are lower: WHO's 2004 consultation
  discussed action points of 23 and 27.5 (◐ for 27.5, ◯ for 23), and an Indian
  consensus uses 23 and 25 (◯). TabberHealth serves US and Indian families, so the
  band set is **a per-person setting, chosen by a person, never inferred**, and
  the chart names the one in use.
- **Wording:** keep today's "usual range" words, not "obese". The 2025 Lancet
  Commission's view that BMI alone doesn't define clinical obesity supports this
  (◐).

**2. Children's growth percentiles.**
- **Which charts:** CDC recommends the WHO charts under 24 months and the CDC
  charts from 2 years (●). Both publish LMS tables and the formula (●):
  `X = M(1 + LSZ)^(1/L)`, which gives a z-score and so a percentile, in code and
  with no AI.
- **Coverage:** weight, length and head circumference for age under 2; weight,
  height and BMI for age from 2 to 20 (●). CDC's extended BMI-for-age covers very
  high BMIs (◐). Bundle the tables; no network at run time.
- **New data:** a `head_circumference` metric. Uses the existing
  `Person.birth_date` and `Person.sex`; without them, it says so and shows no
  percentile.
- **Display:** a child's own points over the percentile curves, with "around the
  40th percentile". It doesn't call a child underweight or overweight, or flag
  crossing a line, because those are a paediatrician's reading.
- **Known edges:**
  - The two chart sets don't join smoothly at 24 months (◐), so mark the switch.
  - Premature babies are usually read at a corrected age (◯). Until gestational
    age can be recorded, say so on the chart.
  - India's IAP charts may suit Indian children better from age 5 (◯). Check them
    before choosing a default.
  - Neither CDC page states licence terms. Check them for both the CDC and the
    WHO tables before bundling.

**3. Blood pressure against guideline bands.** The chart has one band today,
under 130/80, and marks single readings as high.

| 2025 AHA/ACC adult band (◐) | Systolic | | Diastolic |
|---|---|---|---|
| Normal | under 120 | and | under 80 |
| Elevated | 120–129 | and | under 80 |
| Stage 1 | 130–139 | or | 80–89 |
| Stage 2 | 140 or more | or | 90 or more |

- **Label the average, not the reading.** The guideline classifies on an average
  of two or more readings on two or more occasions (◐). A single reading gets no
  band name. With enough readings: "Your 14-day home average, 134/84 from 22
  readings, is in the range the 2025 AHA/ACC guideline calls stage 1. A doctor
  decides what that means for you."
- **Home and clinic differ.** The guideline's table is thought to pair clinic
  140/90 with home 135/85 (◯), so bands must know the setting. This is why
  `context` matters.
- **A doctor's target comes first.** `Target` holds analytes only today; extend
  it to metrics. `Body.tsx` never passes `goal` to its chart, so this also needs
  wiring.
- **Above 180/120,** add a fixed-rule line to the §9.1 table, with its wording
  reviewed against the guideline (◐ for the threshold, ◯ for what it advises).
- **When no bands show:**
  - Under 13: AAP uses percentile tables that depend on height (◐). Not in the
    first version. From 13 to 17, AAP's fixed lines match the adult numbers
    (◐ elevated, ◯ stages).
  - Pregnancy has its own thresholds (◯), and TabberHealth doesn't know who's
    pregnant, so a person needs a way to turn bands off.
  - Cuffless wearables: the guideline doesn't recommend them for clinical
    assessment (◐), so show their readings without bands.
- **Other bodies draw other lines.** The European guideline uses different
  categories (◯), and India's need checking. Name the source on the chart, and
  offer a setting if Indian users need it.
- **The number check** in `ai/numcheck.py` holds a list of known thresholds. It
  has 130, 140, 120, 80, 90, 25 and 18.5, but not 135, 85, 180, 23 or 27.5. Add
  them, or Ask quoting them is marked unverified.

**4. Smaller things.**
- Add height, sleep, SpO₂, temperature and glucose to the Apple importer. Height
  matters most, for BMI.
- Add `context` for home glucose. A number without fasting or after-a-meal can't
  be read against anything, so it gets no band until then.
- Add per-metric plausibility checks on the server, with the same outcome as
  labs: a doubtful value waits for a person.
- Have the prep sheet show the other metrics that are present, not only weight
  and blood pressure.

**Not worth adding:** body-fat percentage from bathroom scales (noisy; keep it
raw if it arrives at all), any combined score, calorie or weight goals, and bands
for metrics with no sourced table.

---

## Part 3: connectors

### Will people stop using it?

Yes, if import stays manual. "How data gets in" in product design §4 already sees
this. Three moments need different answers, and most of the work is in the third:

| Moment | Today | What removes the work |
|---|---|---|
| A report arrives | Download, then upload | Share sheet, mail, folder |
| A daily reading | Type it, or re-export from the phone | Home Assistant, phone companion |
| A hospital record changes | Portal download | Apple Health Records through the companion, or SMART on FHIR |

**Who ends up with what, after this roadmap:**

| Person | Reports | Readings | Hospital records |
|---|---|---|---|
| iPhone, US | Share | Companion | **Automatic**, for systems Apple Health supports |
| Android, US, one health system | Share | Companion | **Still a download,** until SMART on FHIR. This is the real remaining gap |
| India, any phone | Share from WhatsApp, or mail | Companion | ABHA later; PDFs meanwhile |
| Household with a NAS and a scanner | Folder, Paperless | Home Assistant | As above |

### What every connector needs first

- **A way to write without a browser session.** Upload uses the session cookie,
  and the only bearer tokens are read-only MCP ones and `metrics_token`. Add
  write-only tokens: scoped to a connector, shown once, stored hashed as MCP
  tokens are, revocable, and audited.
- **Two doors.** Files go through `add_document` and the existing pipeline, so
  they get every check. Readings get a new route with an idempotency key, and
  land in `Vital` with a state.
- **A place for readings nobody can place.** See Home Assistant below. It needs
  `Vital.status`.
- **A source vocabulary, shown on every value.** Today: `manual`, `apple`,
  `record`, `folder`, `zip`, and they appear only under Recent readings. Add
  `share`, `paperless`, `mail`, `home_assistant`, `health_connect`,
  `apple_health`, `apple_records`, `epic`, `abha`.
- **Settings → Connections.** Every connector is off until someone turns it on.
  Each shows what it brings, when it last ran and how much it brought, with pause
  and remove.

**The same promise applies to all of them:** the sender talks directly to the
household's own server, on the home network or the household's VPN. No TabberHealth
service sits between them, there's no analytics, and no names or values go in
logs. Exceptions are named in the connector's own entry below.

### The ranking

Reach means how many households it helps and how often. Sizes are rough: **S** is
days, **M** is a couple of weeks, **L** is a month or more.

| Rank | Connector | Reach | Build | Upkeep | Today |
|---|---|---|---|---|---|
| 1 | Share sheet and Shortcut | Everyone with a phone; each report | S | Low | Being built on its own branch |
| 2 | Watched folder and Paperless | Self-hosters with a NAS or scanner | S | Low | Folder works; Paperless not started |
| 3 | Home Assistant | HA households with local devices; daily | S | Low | Outbound reminders only |
| 4 | Mail folder | Anyone whose lab attaches PDFs | M | Medium | Not started |
| 5 | Phone companion, iPhone | iPhone users; daily, and hospital records | L | High | Export ZIP works by hand |
| 6 | Phone companion, Android | Android users; daily | M, after iPhone | High | Not started |
| 7 | SMART on FHIR, Epic first | Single-system US users | L | Very high | Not started |
| 8 | ABHA | India | L | High | Not started |

**1. Share sheet and Shortcut.**
- **Gets:** any PDF or photo from email, WhatsApp or a portal app.
- **Costs:** on Android, `share_target` in the manifest, which is missing today.
  It works only once the PWA is installed (●), and Chrome supports it (◐). iPhone
  can't be a web share target (◐), so it needs a Shortcut, and a Shortcut needs
  the write token. Also needs one upload address for the household, not per
  person, since matching by name and date of birth then does the filing.
- **Privacy:** phone to home server, directly. Files take the normal review path.
- **Note:** a phone off the home network and VPN can't deliver. It should say so,
  and not fail silently.

**2. Watched folder and Paperless.**
- **Gets:** scanner output, NAS drops, and what is already filed in Paperless-ngx.
- **Costs:** the folder exists (`TABBERHEALTH_WATCH_DIR`, polled every 30 seconds),
  but requires a subfolder per person. Add a shared folder that matches by name
  and date of birth, and a "Who is this?" for what doesn't match. For Paperless,
  prefer its Webhook workflow action on a tag (◐), which pushes to TabberHealth; poll
  its local API only for older versions.
- **Privacy:** local files or a local service. Label the source.

**3. Home Assistant readings.**
- **Gets:** weight and blood pressure with no taps. Depends on the device:
  Xiaomi's BLE integration is local push but setup may touch its cloud, and the
  page doesn't list scale models (●). Withings runs through its cloud, needs Home
  Assistant reachable from outside for webhooks, and requires a Withings+
  subscription for accounts created after 11 Oct 2026 (●). Local BP cuffs are the
  least certain; test real devices before promising any.
- **Costs:** little in TabberHealth: the readings route, and a documented
  `rest_command` example, which supports POST with a templated JSON payload and
  custom headers (●). TabberHealth's outbound `ha_webhook` shows the two already sit
  side by side.
- **The real problem is whose reading it is.** A family shares one scale. Product
  design §2 calls filing a value to the wrong person the worst error. So a device
  token is tied to a person only if the person has their own device. On a shared
  scale, the reading goes to "Who is this?", with a suggestion when it's close to
  one person's recent weight, and doesn't count until placed. Silent guessing
  isn't acceptable.
- **Privacy:** home network only. A cloud-backed device is labelled "uses
  ‹vendor›'s cloud", as §4 says for wearables. HA keeps its own history of these
  values, and that's worth saying in the setup text.

**4. Mail folder.**
- **Gets:** report attachments arriving in one chosen folder. Value varies: Indian
  labs and some US ones attach PDFs, while many US portals send only "log in to
  see your result" (◯), which gives nothing to read.
- **Costs:** IMAP and its failure modes, provider sign-in changes, and locked
  PDFs, which `ingest/` has no handling for. Start with app passwords, because
  OAuth would need a registered app, which is the problem Epic has (below).
- **Privacy: this is the one exception to "pushed in".** Product design §4 lists
  mail import, but TabberHealth has to reach out to a mail server to do it, which is
  usually on the internet. It's defensible, because the report is already in that
  mailbox and no new party sees it, but it should be stated rather than glossed
  over. Read-only, one folder, attachments only, password stored via `sealed.py`.
- **Attachments are untrusted.** They come from outside: offer a sender
  allow-list, and never allow `auto_accept` on this route. Name and date-of-birth
  matching still applies.

**5 and 6. Phone companion.**
- **Gets:** the most of anything here.
  - Both platforms: weight, blood pressure, heart rate, sleep, steps, SpO₂,
    temperature and glucose, from whatever feeds the phone.
  - iPhone also: **Apple Health Records** as FHIR, including Quest and Labcorp
    (§4). This is the only automatic route to US hospital records with no
    per-hospital registration.
- **What the server needs first:** the parsers read only labs and vitals.
  `parse_fhir` skips everything but `Patient` and `Observation`, and `parse_ccda`
  reads no medicines, allergies or conditions. So portal ZIPs uploaded today lose
  them too. Parse these, pending, under the conflict rules above.
- **Costs:**
  - Native apps on two platforms, a developer account for each, and yearly OS
    changes.
  - **iPhone:** clinical records need an extra HealthKit capability and a usage
    description (◐), and App Review's health rules apply. Background delivery is
    best-effort (◐), and clinical records may not have it at all (◯), so expect an
    occasional sync, and one when the app opens. Whether clinical access works
    outside the App Store is unconfirmed (◯), and that decides how it can ship.
  - **Android:** Health Connect allows background reads with an extra permission,
    and history beyond 30 days needs another (●). Play publishing needs a
    declaration form and privacy policy (●). Whether a sideloaded build gets these
    permissions is unconfirmed (◯).
- **Privacy:** pair with a QR code from Settings, giving a server address and a
  scoped token. The app talks only to that server and has no backend of its own.
  Readings queue on the phone until it can reach home, and dense data is
  summarised on the phone.
- **Test demand cheaply first.** Health Auto Export, a paid third-party iPhone app,
  can POST Health data to a custom URL (◐). Pointed at the readings route, it would
  show whether automatic flow changes use, before any app is built. Check what it
  sends elsewhere before suggesting it to anyone.
- **iPhone first,** because only it brings hospital records. Android alone would
  add readings but not fix the larger problem.

**7. SMART on FHIR, Epic first. Later.**
- **Gets:** live records for the person who uses only one health system and has an
  Android phone, who has no other automatic route.
- **Costs:** the heaviest upkeep here. Fasten Onprem dropped direct EHR retrieval
  on 7 Feb 2026, calling it "no longer sustainable", and its repository was
  archived on 18 Jul 2026 (●). Registration itself looks simple and free (◐), but
  production use depends on each customer enabling the app (◐).
- **Privacy, and a conflict.** The design in §4 uses a small relay on tabberhealth.org
  as the sign-in return address. Yet `intended-use.md` says "There is no TabberHealth
  service". Even a relay that carries only sign-in codes would be a service someone
  must run forever, with no medical data in it but on the path to it.
- **A better shape to test first:** let the phone companion do the sign-in, with
  its own return address, and push to the home server. The phone holds the tokens
  and no relay is needed. SMART supports native apps in general; whether Epic's
  process allows this for a self-hosted product needs checking at fhir.epic.com,
  which couldn't be read for this note.

**8. ABHA. Later.**
- **Gets:** consented Indian records as they become available.
- **Costs:** ABDM's sandbox and certification, on separate tracks for
  health-information users and PHR apps, with a security audit (◐). All of that
  assumes one registered operator and fits a self-hosted install poorly. It's the
  same problem as Epic, without an Apple-style bypass.
- **Meanwhile:** lab PDFs by WhatsApp and share cover most of the need in India,
  and anything saved from an ABHA app can be shared in as a file.
- **Privacy:** consent-based by design, but it would need a registered TabberHealth
  party, which is the same conflict as the relay.

Wearable clouds and wger stay as they are in §4: inbound, opt-in and labelled.

### Roadmap

1. **Make readings correct.** Everything in [Fix these first](#fix-these-first).
2. **Make readings traceable, and open the door.** `Vital` gains state,
   `document_id`, standard units, `external_id` and `context`. Add write tokens,
   the readings route and Settings → Connections. Move imported readings behind the
   person check.
3. **Share sheet and Shortcut,** using the token. Folder matching and Paperless
   alongside.
4. **Home Assistant,** with "Who is this?" for shared scales. This is the first
   real test of the conflict rules, on real household devices.
5. **The observation query and signal state.** Timeline, Ask and the prep sheet move
   onto them, with conflict rules, the fixed usual range, and sensitive flags
   settled. BMI trend and blood pressure bands ship here, since they read from it.
6. **Mail folder,** then **growth percentiles**.
7. **Medicines, allergies and conditions from record files.** Useful right away for
   portal ZIPs, and the companion depends on it. Try the Health Auto Export test
   here.
8. **iPhone companion, then Android.** Then decide on Epic from what people actually
   ask for, as §1 says to measure, and leave ABHA until certification can fit a
   self-hosted product.

## Decisions needed

1. **Does Epic move back?** §1 and the US sources table say "first in line after
   V1". This note puts the iPhone companion first, and Epic behind it, because of
   Fasten's experience and the relay. If accepted, §1 and §4 should change. The cost
   is that Android users with one health system wait longest. *Recommendation: yes.*
2. **Is the relay acceptable at all?** *Recommendation: no, unless the phone sign-in
   proves impossible, and revisit then.*
3. **Is mail acceptable as a labelled exception to "everything is pushed in"?**
   *Recommendation: yes, opt-in, one folder.*
4. **Does ASCVD stay in the calculators?** §4 lists it for V1. It's a published
   equation, but it's also a prediction, the one thing this note says TabberHealth
   doesn't make, and the 2025 guideline moved to PREVENT (◐). *Recommendation: take
   it off the list for now.*
5. **How firm are band labels?** "Stage 1" next to a number reads close to a
   diagnosis, even when it is quoted. *Recommendation: name the band with its source,
   on averages only, and have the wording read by a clinician before release.*
6. **Default BMI bands for Indian users.** *Recommendation: WHO by default, chosen
   per person, with the choice offered during setup.*

## Sources

Checked 2026-11-04. Outside sources change, so check again at build time.

- **●** Read at the source for this note.
- **◐** Seen only through search results or summaries; the primary page refused
  automated reading.
- **◯** Not confirmed: from memory or one weak source. **Any number marked ◐ or ◯
  must be read at its primary source before it ships in a table.** This applies to
  all the blood pressure numbers.

These marks are only about sources. The ◐ and ● for auto-checked and confirmed
values in the observation table above are TabberHealth's existing review marks.

| Mark | Claim | Source |
|---|---|---|
| ● | WHO charts under 24 months, CDC from 2 years | [CDC MMWR 2010;59(RR-9)](https://www.cdc.gov/mmwr/preview/mmwrhtml/rr5909a1.htm) |
| ● | LMS tables and formula | [CDC data files](https://www.cdc.gov/growthcharts/cdc-data-files.htm), [WHO data files at CDC](https://www.cdc.gov/growthcharts/who-data-files.htm) |
| ◐ | Extended BMI-for-age, 2022 | [CDC growth chart data tables](https://www.cdc.gov/growthcharts/data_tables.htm) |
| ◐ | Discontinuity at 2 years | [gradual-who-cdc](https://github.com/carriedaymont/gradual-who-cdc), a third-party project |
| ● | Adult BMI 25 and 30 | [WHO obesity fact sheet](https://www.who.int/news-room/fact-sheets/detail/obesity-and-overweight) |
| ◐ ◯ | Asian BMI action points | WHO expert consultation, Lancet 2004;363:157–63, [doi:10.1016/S0140-6736(03)15268-3](https://doi.org/10.1016/S0140-6736(03)15268-3) |
| ◯ | Indian 23 and 25 | Misra et al., J Assoc Physicians India 2009, from memory |
| ◐ | BMI alone doesn't define clinical obesity | Rubino et al., Lancet Commission, Lancet Diabetes Endocrinol 2025 |
| ◐ | Adult BP bands kept from 2017; averaging; cuffless; PREVENT | [2025 AHA/ACC guideline](https://www.ahajournals.org/doi/10.1161/CIR.0000000000001356), through [a summary](https://www.2minutemedicine.com/guidelines/high-blood-pressure/) and [a review](https://pmc.ncbi.nlm.nih.gov/articles/PMC12995957/) |
| ◐ ◯ | Above 180/120; home and clinic pairs | The same guideline. Home pairs from memory of the 2017 table |
| ◐ ◯ | Children's BP | Flynn et al., [Pediatrics 2017;140(3):e20171904](https://pubmed.ncbi.nlm.nih.gov/28827377/) |
| ◯ | European categories | ESC 2024 hypertension guideline, from memory |
| ◯ | Indian growth charts | Indian Academy of Pediatrics 2015 charts, from memory |
| ● | Fasten dropped EHR retrieval | [fasten-onprem #629](https://github.com/fastenhealth/fasten-onprem/issues/629) |
| ● | Health Connect permissions, Play declaration | [Read data](https://developer.android.com/health-and-fitness/guides/health-connect/develop/read-data), [Publish](https://developer.android.com/health-and-fitness/health-connect/publish) |
| ◐ | HealthKit clinical records, background delivery | [Apple clinical records sample](https://developer.apple.com/documentation/healthkit/accessing-a-user-s-clinical-records), [Apple forums](https://developer.apple.com/forums/thread/823699) |
| ● | `rest_command`, Xiaomi BLE, Withings | [rest_command](https://www.home-assistant.io/integrations/rest_command/), [xiaomi_ble](https://www.home-assistant.io/integrations/xiaomi_ble/), [withings](https://www.home-assistant.io/integrations/withings/) |
| ● ◐ | `share_target` needs an installed PWA; browser support | [MDN](https://developer.mozilla.org/en-US/docs/Web/Manifest/share_target); iOS and Chrome from [a research note](https://tangled.org/zzstoatzz.io/plyr.fm/blob/main/docs/research/2025-12-19-web-share-target-ios-pwa.md) |
| ◐ | Paperless Webhook action | [Paperless discussion](https://github.com/paperless-ngx/paperless-ngx/discussions/6204) |
| ◐ | Health Auto Export | [Its wiki](https://github.com/Lybron/health-auto-export/wiki) |
| ◐ | Epic registration | [A third-party guide](https://nango.dev/docs/api-integrations/epic/how-to-register-your-own-epic-app.md); Epic's own pages couldn't be read |
| ● ◐ | ABDM tracks and audit | [HIP/HIU guidelines](https://abdm.gov.in:8081/uploads/HIP_HIU_Guidelines_f85df336ec.pdf); the rest through vendor guides |
| ◯ | Steps double-counted across devices; biological-variation data; premature babies; pregnancy thresholds; US portal emails | General knowledge. The step code path is confirmed in `structured.py`; the overlap in real exports should be checked on a made-up export |
