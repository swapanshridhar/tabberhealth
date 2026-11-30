# Product design: features, UX, AI, charts, family

Status: **draft for Alex's review**, 2026-11-03. Companion to
`health-hub-plan.md`, which covers architecture, deployment and phases. This
document covers what the product does and how it should feel. The product is
**TabberHealth** (name chosen 2026-11-03). [person-model.md](person-model.md)
builds on it: one timeline of each person's observations, body stats and
trends, and the ranked roadmap for connectors.

Decided on 2026-11-03:
- simple mode for parents and medicine reminders are in V1
- Hindi comes later
- the brand feel is modern, calm and precise (section 8). This replaced
  "warm notebook" the same day, after Alex saw the first mockup
- the AI explains and suggests what to ask the doctor, but does not diagnose
  (section 9.1)

The bar: someone opens it for the first time and thinks "this is better made
than the health apps I pay for". Every decision below serves that, or serves
trust.

---

## 1. Who it is for, and the jobs they hire it for

| Person | Situation | The job |
|---|---|---|
| **The keeper** (Alex) | Tracks his own health seriously; sets it up | "Show me how I'm really doing over years, and help me get more out of each doctor visit" |
| **The partner** (Jamie) | Uses it, does not administer it | "Keep my reports in one place, tell me what matters, don't make me work" |
| **The caregiver** | Manages a parent's or child's health, maybe from another city or country | "Know what's going on with Mom, keep her medicines straight, prepare for her appointments" |
| **The managed person** (a parent, a child) | May never log in | Their records are kept and correct; they get a printed sheet for the doctor |

### Who it is for, and who it isn't (2026-11-03)

**TabberHealth is for anyone whose health records live in more than one
place.** Over a lifetime that is most people:
- several health systems or labs
- records from another country (US + India)
- a family spread across providers
- anything a portal doesn't hold: supplements, over-the-counter medicines,
  home BP and scale readings, wearables, a symptom journal

**It is weak for someone whose care sits entirely in one system** (say,
everything at one health system on Epic MyChart) and who tracks nothing else.
MyChart already gives them:
- results with trend graphs for each test
- the medicine list, visits and messages
- proxy access for family

Cloud AI (ChatGPT Health) can read those records. For that person TabberHealth
adds only a few things:
- what the portal doesn't hold
- analysis across tests and medicines
- a permanent copy they own, which matters after an insurance change, a move
  or a lapsed portal login
- private AI
- the visit-prep sheet

**What follows for the product:**
- **Lead with the multi-source user** in the README and the launch posts:
  "all your records, from everywhere, in one place you own".
- **Single-system users will not download files by hand.** Manual import is
  their dealbreaker. Automatic Epic sync ("TabberHealth Connect") is therefore
  **first in line after V1** if we want them.
- **Measure it.** If house use and early users show people with records in
  one system wanting in, Connect moves up.

The five moments the product must win:

1. **A new report arrives.** It should take under a minute to get it in,
   checked and understood: "what changed, does anything need attention?"
2. **Before a doctor visit.** A one-page prep sheet, and questions worth
   asking.
3. **"Is this working?"** after a medication or lifestyle change: the before
   and after.
4. **An emergency or a new doctor.** Conditions, allergies, medicines and
   history, instantly.
5. **The curious evening.** Asking questions about the data in plain language.

## 2. Design principles

1. **Trust is the product.** Every number can be traced to the page it came
   from in one tap, along with who confirmed it and when. The AI cites; it
   never asserts.
2. **Answers before data.** Open the app and see "what changed, what needs
   you, what's next", not a wall of dashboards. Depth is one click away.
3. **Calm, not clinical, not gamified.** Health numbers cause anxiety. Use
   neutral colours, with colour kept for meaning. No streaks, badges, scores or
   red walls. "High" is a fact stated plainly, not an alarm.
4. **The system does the work.** Uploading is the main way data gets in;
   extraction, mapping, units and dates are automatic. A person only confirms.
   Every manual entry takes three taps or fewer.
5. **Always clear whose data this is.** In a family app, entering a value into
   the wrong person's record is the worst error. The current person is always
   visible: name, avatar and a subtle accent colour.
6. **Honest AI.** It says what it does not know, shows uncertainty, and hands
   clinical questions to the doctor, with an "add to visit questions" button
   instead of a disclaimer.
7. **Phone first for capture, desktop first for depth.** Snap a report on the
   phone; explore years of trends on a big screen. Both are first-class.
8. **Accessible by default.** WCAG 2.2 AA. Status is never shown by colour
   alone. There is a large-text "simple mode" for older parents. Everything
   works from the keyboard.
9. **Local and fast.** Interactions respond in under 100 ms with optimistic
   updates. Heavy work (extraction, summaries) happens in the background and
   is never waited on.

## 3. Information architecture

**Person switcher** (top left, always visible): avatars of the household
members you have access to, plus "Everyone" for the family views.

| Section | What lives there |
|---|---|
| **Today** | Home: needs review, what changed, coming up, today's medicines (optional) |
| **Timeline** | Everything in date order: reports, visits, medication changes, symptoms, notes. Filterable. The person's health story |
| **Labs** | All biomarkers, grouped by body system, with a detail page for each |
| **Medicines** | Current list, history, supplements |
| **Body** | Weight, blood pressure, heart rate, sleep, activity, food (when modules are on). A reading added by hand keeps when it was taken and, optionally, how, so charts can compare like with like |
| **Visits** | Appointments, prep sheets, notes, follow-ups |
| **Records** | Documents: inbox, library, search |
| **Ask** | AI chat. Also available everywhere as a slide-over panel and from ⌘K |
| **Profile** (in the person menu) | Conditions, allergies, vaccinations, family history, blood group, emergency contacts, emergency card |
| **Settings** (in the account menu) | Household, people and access, AI, modules, backups, appearance |

**Navigation:** a left sidebar on desktop. On phones, a bottom bar with
**Today · Labs · ＋ · Ask · More**; the centre ＋ opens quick add (upload
report, photo, weight, BP, symptom, medicine).

**⌘K command bar:** jump to any marker, document, visit or person; quick-add
anything; or type a question, which goes to Ask.

## 4. Feature set

**V1** = the first public release. **V1.x** = soon after. **Later** = when
there is demand.

### Getting data in

The design behind this list is in "How data gets in" at the end of this
section.

| Feature | Release | Notes |
|---|---|---|
| Upload anywhere: drag-drop on any page, many files, folders, ZIP | V1 | |
| Phone camera capture: multi-page, auto-crop, de-skew | V1 | PWA camera; PDF assembled on the device |
| "Share to TabberHealth" from the phone's share sheet (patient portal PDF, WhatsApp or email attachment) | V1 | **Android:** PWA share target. **iPhone:** a ready-made Shortcut, because iOS web apps cannot be share targets. The most common real path in India |
| **Bring your history:** bulk import of years of reports | V1 | The flow is described below |
| Watched folder (NAS drop folder, scanner output) | V1 | |
| Health record files: FHIR bundles, C-CDA (the US portals' "download my record"), Apple Health export including its clinical records | V1 | Structured data, no OCR needed |
| Paperless-ngx import (by tag) | V1 | Module |
| Prescription photo → medicine list (pending review) | V1 | Same review flow as labs; reminders are in V1, so the medicine list must be easy to fill |
| CSV import (for people leaving other apps) | V1 | With a mapping screen |
| Mail import: watches one folder of a mailbox for report attachments | V1.x | Labs in the US and India email PDFs |
| Natural-language quick entry: "BP 128/82 this morning", "headache since lunch, took paracetamol" → structured, pending | V1.x | Local LLM; always confirmed |
| Voice notes in visits and journal (local Whisper) | V1.x | Module |
| Phone health data (Health Connect, Apple Health) | V1.x | Module, via a companion app |
| Home Assistant: the scales, BP cuffs and thermometers it already reads | V1.x | Module; HA pushes readings |
| wger (food, weight, workouts) | V1.x | Module |
| Wearable clouds (Garmin, Fitbit, Oura, Whoop) | Later | Inbound only, opt-in, labelled "uses ‹vendor›'s cloud" |
| India's ABHA records pull | Later | Needs ABDM certification |

### Understanding

| Feature | Release |
|---|---|
| Labs overview: grouped, latest value, status, sparkline, change | V1 |
| Marker detail page: chart, reference band, medication overlay, sources, plain-language explainer, related markers | V1 |
| "What changed" summary after each confirmed report (generated in the background) | V1 |
| Compare markers (overlay or small multiples) | V1 |
| Explore: free slicing and dicing, saved views | V1 |
| **Compare periods:** pick a date (e.g. when a medicine started); for each marker, the average before and after, the change, and how many tests each side | V1 |
| **Episodes:** collections such as "Thyroid", "2025 knee injury" or "Pregnancy" that group documents, visits, medicines and markers; everything can be filtered by an episode | V1 |
| Pivot table (markers × months/years, with an average, latest, min or max), exportable | V1.x |
| Calculators with explanations: eGFR, ASCVD 10-year risk, FIB-4, HOMA-IR, BMI, waist-to-height | V1 |
| Personal targets ("my doctor wants LDL under 70") alongside the lab's range | V1 |
| "Retest due" reminders, set by the user or from a visit follow-up | V1 |
| Correlation view (scatter of two series) with a plain caution | V1.x |
| Family overview: everyone's upcoming visits, retests and refills; never compares people's values | V1 |

### Acting

| Feature | Release |
|---|---|
| Visit prep sheet: auto-built, editable, printable/PDF | V1 |
| "Questions for my doctor" list per person; anything in the app can add to it | V1 |
| Visit notes and follow-ups → reminders and medicine changes | V1 |
| Emergency card: printable (wallet size + A4) and a phone lock-screen image | V1 |
| Medicine reminders, with an optional intake log | **V1** (decided 2026-11-03). Reminders go to browser or phone notifications, ntfy or Home Assistant; marking a dose taken is one tap and optional. Refill reminders come from pack size and dose |
| Export: PDF health summary, CSV, full JSON | V1 |

### Deliberately not doing

- diagnosis, triage or dosing advice
- diet plans
- social or community features
- streaks, badges or "health scores"
- ads
- telemetry
- cloud sync
- comparing family members' values against each other

### How data gets in

People arrive in three moments, and each gets its own path.

**1. "A new report came today" (most days).**
- **Phone:**
  - Share the PDF from the lab's email, WhatsApp or the patient portal
    straight to TabberHealth, or snap the paper report.
  - The report is filed to the right person automatically: TabberHealth matches
    the name and date of birth printed on it.
  - The phone shows "Reading… 3 pages", then a notification: "34 values ready
    to review".
- **Desktop:** drop the file anywhere on the page.
- **Hands-off:** the watched folder, mail import or Paperless pick it up with
  no clicks.

**2. "Bring my history" (once per person, the first evening).**
- Drop a folder or ZIP of years of reports, or point TabberHealth at a folder on
  the NAS.
- **Duplicates are removed** (same file, or same lab, same date, same
  values).
- **PDFs holding several reports are split.**
- **Each report is matched to a person** by name and date of birth. Unknown
  names go to a "Who is this?" queue.
- **It runs in the background** with progress and an estimate ("about 40
  minutes"); you can close the tab.
- **Review is by report, newest first,** grouped by person.
- **For large backlogs**, an opt-in per import: **"Accept values that pass
  every check"**.
  - Those values are marked *auto-checked* (◐), as opposed to
    *confirmed by a person* (●).
  - Charts show both marks.
  - Anyone can confirm an auto-checked value later.
  - Values that fail any check always wait for a person.

**3. "Keep it flowing" (connections, set up once in Settings).**
- **Hospital portals (US):** no direct connection to the hospital record
  systems (EHRs) is built in.
  - Every self-hosted copy would have to be registered separately with each
    EHR vendor. Fasten tried that and removed its integrations in 2026.
  - Instead, two routes that work:
    - **The phone does the connecting:** Apple Health Records already pulls
      records from hundreds of US health systems, and TabberHealth imports them
      through the companion app or an export.
    - **"Download my record" files** from any portal, in FHIR or C-CDA
      format.
  - Record aggregators (HealthEx, b.well, …) could become opt-in modules
    later, clearly labelled as a third-party cloud.
- **India:** ABHA (ABDM) later. Until then, labs' PDFs arrive by share, mail
  or the folder.
- **Body data:** phone health data, Home Assistant devices and wger, all
  pushed into TabberHealth. Nothing is polled from the internet unless the user
  adds a vendor cloud.

**US sources in practice** (checked 2026-11-03; providers change, so the
docs keep a living table):

| Source | What the patient can get | How it reaches TabberHealth | When |
|---|---|---|---|
| **Epic MyChart** (most large US health systems) | (1) "Download summary": a ZIP of C-CDA XML documents (IHE_XDM folder). Results viewed in the portal may be missing from it. (2) Each test result saved as a PDF. (3) A full electronic-health-information export on request (Epic: TSV files) | Drop the ZIP or the PDFs in; TabberHealth reads C-CDA directly | V1 |
| **Apple Health Records** (iPhone) | Pulls records from health systems that support it; **Quest** (results back to 2010) and **Labcorp** do too. Check the Health app for your provider | Companion app, or Apple Health's "Export all health data" ZIP, which holds the clinical records as FHIR JSON | V1 (export) · V1.x (companion) |
| **Quest (MyQuest), Labcorp** | PDF reports; results in Apple Health | Share or drop the PDF; or the Apple route | V1 |
| **Medicare** (Blue Button 2.0) and insurers (Patient Access APIs) | Claims history: visits, tests and prescriptions billed | File import first; a connector later | Later |
| **Direct connection to Epic and others** (SMART on FHIR) | Live records, refreshed automatically | **"TabberHealth Connect", later and opt-in.** Epic can push one registered patient app to every qualifying customer, but every self-hosted copy needs a working sign-in return address (a small relay on tabberhealth.org), plus production approval and upkeep with each vendor. Fasten gave this up in 2026. Epic first, **first in line after V1** (see "Who it is for") | After V1 |

Android phones have no built-in equivalent of Apple Health Records; Android
users use the portal downloads.

**MCP is not how data gets in.** MCP is the way AI clients use tools.
- TabberHealth **offers** a read-only MCP server, so the user's other AI clients
  (Open WebUI, an agent) can ask about the data.
- Getting data in uses importers that read standard health formats (FHIR,
  C-CDA, CSV, PDF). They are more dependable and easier to test.

**How reports connect to everything else.** TabberHealth makes these links
itself; the user only corrects them.

| Link | How |
|---|---|
| Report → person | Name and date of birth on the report; a mismatch blocks confirming |
| Report → lab, doctor | Header of the report; the ordering doctor where printed |
| Report → date | Collection date, not report date; both kept |
| Report → visit | Suggested when the report follows a visit with the doctor who ordered it (within 14 days) |
| Report → markers | Every extracted value keeps a link to its page and position |
| Prescription → medicines | Extracted into the medicine list (pending) |
| Anything → episode | Suggested from content ("TSH" → Thyroid), or added by hand |

Every document shows its links ("34 values · Visit with Dr Demo · Episode:
Thyroid"), and every value links back. Nothing is orphaned.

## 5. The key screens

### 5.1 Today

From top to bottom:

1. **Greeting and person**: "Good evening, Alex". It says nothing clinical.
2. **Needs you** (shown only when something does):
   - "2 reports to review · 34 values"
   - "Possible duplicate"
   - "This report says *Jamie*, but it was uploaded to Alex"
3. **What changed** since the last report: the 3–5 biggest real moves, each
   with a mini chart and one plain sentence, for example *"LDL cholesterol
   down 18% since March, now inside the lab's range."* One tap opens the
   marker; one tap opens "Ask about this".
4. **Coming up**: next visit ("Dr Demo, Thursday", with a **Prepare** button),
   retests due, refills.
5. **Medicines today** (only if reminders are on).
6. **Quick add** row: report, weight, BP, symptom.

Empty state (first run): three cards. Upload your first report · Add your
medicines · Try demo data.

### 5.2 Review (the signature screen)

This is where trust is earned, so it gets the most design care.

- **Split view.** On the left, the report page, zoomable. On the right, the
  values found: name, value, unit, range, flag and confidence.
- **Hover a row** and the matching box on the page lights up. Click the page
  and the matching row is selected.
- **Rows are sorted by attention:** low confidence, new marker names, unit
  conversions and implausible values come first. Everything else is folded
  under "31 values look right · Confirm all".
- **Each row shows** the text as printed on the report, in small type, under
  the standard marker name: "S. Ferritin" → **Ferritin**. A marker name never
  seen before asks once ("Map *S. Ferritin* to Ferritin?") and remembers the
  answer.
- **The report's details are checked** at the top: collection date, lab,
  person, fasting. The person is matched against the name printed on the
  report; a mismatch blocks confirmation until resolved.
- **Keyboard:** `J`/`K` move, `Enter` confirm, `E` edit, `X` reject, `⇧Enter`
  confirm the report.
- **After confirming:** the "What changed" card for this report animates in.
  Confirming leads straight into understanding.
- **On a phone:** a stacked layout with a page thumbnail. Tap a value to see
  the cropped region of the page.

### 5.3 Labs overview

- **Grouped by body system,** each group collapsible: Heart & lipids · Blood
  sugar · Kidney · Liver · Thyroid · Blood count · Vitamins & minerals ·
  Hormones · Inflammation · Other.
- **Each row:** name (common name + full name), latest value with unit,
  status chip (*In range / High / Low / Borderline*, each with a text label
  and an icon shape), a **sparkline on a true time axis** with the reference
  band, change since the previous result, and the date.
- **Filters:** out of range · changed meaningfully · tested in a date range ·
  by lab · search.
- **Select 2–4 rows** to compare them.
- **A heatmap toggle:** markers × test dates, each cell coloured by status.
  It's the "all my results over 10 years" view, and it shows testing gaps.

### 5.4 Marker detail

- **Header:** the latest value large, in tabular figures; the status in
  words; "measured 9 times since 2019".
- **The main chart** (section 6.1), with range presets: 1Y · 3Y · All, plus
  drag-to-zoom.
- **Medication lane** under the chart on the same time axis: bars for the
  medicines and supplements the user linked to this marker, or that the app
  suggests (statin → lipids, metformin → HbA1c, vitamin D → 25-OH D).
- **Ranges:** the lab's reference range by default; the personal target if
  one is set; a note when different labs used different ranges.
- **About this marker:** a 3–4 sentence plain-language explainer from a
  bundled, offline, curated library (sourced from MedlinePlus-style material,
  reviewed once). It says what it measures, what moves it, and what high and
  low commonly mean. Not generated by the LLM, so it is consistent and
  correct.
- **All results** table, each row linking to its source page.
- **Related markers** (LDL → total, HDL, triglycerides, ApoB).
- Actions: **Ask about this** · Add to visit questions · Set target · Set
  retest reminder.

### 5.5 Medicines

- **Current:** cards showing name, dose, schedule, since when, why, and who
  prescribed. Supplements are in the same list with a tag, because the doctor
  needs both.
- **Add:** autocomplete from a bundled offline dictionary (generic names,
  common brands for the US and India), with free text always allowed.
- **Change:** changing a dose creates history and never overwrites. Stopping
  asks for a reason (side effect, finished course, doctor's decision, other).
- **History:** a swimlane timeline of every medicine, the same component as
  the lane under lab charts.
- **Interactions:** **not in V1.** Checking drug interactions safely needs a
  maintained clinical database, and doing it badly is dangerous. Revisit later
  with an open dataset, clearly sourced.

### 5.6 Visits

- A list of past and upcoming visits.
- **Before the visit, the prep sheet** builds itself from what happened since
  the last visit with this doctor or specialty:
  - lab changes
  - medicine changes
  - symptom journal highlights
  - open questions
  - current medicines and allergies

  It is editable, prints to one page, and is laid out the way doctors read:
  facts first, then questions.
- **During:** quick notes and an optional voice memo, transcribed locally.
- **After:** follow-ups ("repeat lipid panel in 3 months" becomes a
  reminder), new prescriptions (go to Medicines), and documents received.

### 5.7 Ask (AI chat)

- **Available everywhere.**
  - On desktop, a floating Ask bar sits at the bottom of every page (⌘J)
    and already knows the page ("About: LDL cholesterol"). It opens into a
    right-hand rail that stays open while you browse.
  - On phones it is the Ask tab, and a sheet over any page.
  - It knows the context: on a marker page it is about that marker; on a
    visit, about that visit; in Explore, about the current view.
- **Scope chip:** "Asking about **Alex**". It can only use the data of
  people the user has access to; asking about someone else needs that access.
- **Starter questions come from the data,** not generic ones:
  - "What changed since my last check-up?"
  - "How has HbA1c moved since metformin started?"
  - "Prepare questions for Dr Demo"
  - "Summarise Mom's last year for a new cardiologist"
- **Answers are rich:**
  - plain text with **citation chips** (`LDL 142 mg/dL · 12 Mar 2025 · Quest`)
    that open the source page
  - **inline charts and tables**: the model asks for a chart and the app draws
    it from the tool result, so the chart is exact
  - a folded "How I got this" listing the tools it used, for example "Looked
    up LDL 2019–2026; medicines active on 1 Jan 2025"
- **Number check:** after each answer, the app checks every number in it
  against the tool results. Any number that is not found is marked
  *unverified*. This is the defence against small-model mistakes, and a
  feature to talk about.
- **Clinical edges:** when the question is diagnostic or about doses, it
  explains what it can (what the marker means, what changed) and offers
  **Add to visit questions**, not a lecture.
- **Actions on any answer:** save to journal · add to visit · pin to Today ·
  copy · delete.
- **History is kept per person,** stored locally, searchable and deletable.
  It can be turned off.
- **Footer:** model name, plus "Runs on your server".
- **Voice input** through the local Whisper module.

### 5.8 Explore (slicing and dicing)

Explore is for power users. It is a flexible canvas, but people choose from
lists rather than writing queries.

- **Pick series:** any markers, vitals or food totals, for one person, on one
  shared time axis.
- **Pick the time range** with a brush on an overview strip.
- **Overlays:** medicine periods, visits, life events (e.g. "started running",
  "moved to India").
- **Grouping:** raw values, or weekly/monthly averages for dense data.
- **Views:** stacked small multiples (default), overlay (normalised to each
  marker's range), scatter (two series, matched by date).
- **Saved views** (e.g. "Metabolic panel", "Thyroid follow-up") appear in the
  sidebar under Labs.
- **Filters that apply everywhere:** person, time range, body system, status
  (out of range, changed), lab, episode, auto-checked versus confirmed.
- **Compare periods:** drop a pin on the timeline (or pick a medicine start).
  Every chart splits into before and after, and a table lists, for each
  marker, the average before and after, the change and how many tests each
  side. This is the "did it work?" answer in one view.
- **Export** the view as PNG, PDF or CSV.

### 5.9 Records

- **Inbox:** processing, needs review, failed (with a reason and "try vision
  OCR").
- **Library:** filter by person, type, date, provider or lab, and search the
  full text.
- Each document links to everything extracted from it.

### 5.10 Profile and emergency card

- **Structured lists:** conditions, allergies (with reaction and severity),
  vaccinations (with due dates), surgeries, family history, blood group,
  organ donor status, emergency contacts, insurance card photo.
- **A person's photo** is set from their profile and shown in place of their
  initial. It is kept behind sign-in like any other file, for anyone with
  access to the person, and only someone who can edit the record changes it.
- **The emergency card** is generated from those lists. It holds: name, date
  of birth, blood group, allergies, conditions, current medicines and
  emergency contacts, and any insurance or medical cards from Paperwork that
  are ticked and in force today.
- **Insurance and medical cards are a history.** Each has the dates it applied
  (`dated_on` to `expires_on`, the end empty while current). In force, not yet
  started and expired are worked out from those dates when read, never stored.
  Replacing a card adds the new one and gives the old one an end date; nothing
  about the old card is deleted or overwritten.
  - Formats: wallet size, A4, and a phone lock-screen image.
  - It is printed or saved locally only; there is no link that works from
    outside the house.

## 6. Charts and visual data

**Rules for every chart:**
- **Use a true time axis.** Lab tests happen at irregular intervals, and
  spacing them evenly, as most apps do, lies about trends.
- **Status is never shown by colour alone:** shape and a text label always go
  with it.
- **Every point can be hovered or tapped** to see its value, date, lab and
  source.
- **Uncertainty and missing data are visible:** gaps are gaps, not
  interpolated lines.
- **No gauges, donuts, 3D or traffic-light dashboards.**

| Data | Chart | Why |
|---|---|---|
| A marker over time | **Dots joined by a thin line, with a shaded reference band** (and a target line if set). Points in range: hollow dots; out of range: filled dots with a ▲/▼ marker | The workhorse view. The band answers "is this OK?" at a glance |
| Many markers at once | **A table of sparklines** (small multiples) | Shows dozens of trends at a glance without a dashboard |
| One report's results | **Position-in-range bars:** each marker's value placed on its own range bar (low · normal · high) | Answers "how did this test go?" in one look |
| Years of testing | **Heatmap**, markers × dates | Shows status, testing frequency and gaps at once |
| Medicines and supplements | **Swimlane timeline:** a bar per medicine from start to stop, with dose changes as segments | Aligned under lab charts, it shows cause and effect, the product's "aha" view |
| Blood pressure | **Range bars** from diastolic to systolic for each reading, with a target band and a weekly average line | Shows both numbers and their spread honestly |
| Weight | Daily points (faint) + 7-day trend line + goal band | The trend matters, not daily noise |
| Heart rate, HRV | Daily value + 30-day baseline band | "Unusual for you" is more useful than a population range |
| Sleep | **Bars per night** (stacked by stage if the data has it), plus a weekly average | |
| Steps, activity minutes | **Bars per day or week**, with a target line | Counts over periods are where bar charts belong |
| Calories and macros | **Stacked bars per day** (protein, carbs, fat) against the calorie target | |
| Medicine adherence (if logged) | Calendar heatmap | |
| Two series, any kind | Scatter (Explore), with the caution "these move together; that doesn't mean one causes the other" | |

**Interaction model, the same everywhere:**
- hover or tap → details
- drag → zoom
- double-click → reset
- shift-click a legend item → isolate it
- every chart has "Ask about this" and "Export"

**Dense data** (wearables) is aggregated on the server by the database's
rollup views, so the browser draws at most a few thousand points.

## 7. Family, people and access

**Two concepts, kept separate:**
- **People:** whose health is tracked. A person may never log in: a child,
  an elderly parent.
- **Accounts:** who logs in. One account can look after several people.

Access is granted **per person, per account**:

| Role | Can |
|---|---|
| **Self** | Everything for their own record; grants access to others |
| **Caregiver** | View and edit everything for that person (a parent for a child; an adult child for a parent) |
| **Viewer** | Read only (e.g. a spouse who wants to stay informed) |
| **Emergency** | Profile and emergency card only |

- **Sensitive categories** are hidden even from caregivers and viewers unless
  shared explicitly: mental health, sexual and reproductive health, and the
  journal. The record's owner decides.
- **Being household admin is not the same as seeing health data.** The admin
  manages accounts, modules and backups, and sees **no** health data unless
  granted access. The docs say plainly that this separation is in the
  application, not cryptographic: whoever runs the server can read its
  database. Optional encryption per person is a later feature.
- **Coming of age:** a child's record can be handed over to the child's own
  account, after which the parent's access becomes whatever the child grants.
- **Audit log per person:** who viewed or changed what, and when. The person
  (or their caregiver) can see it.
- **Sign-in:**
  - passkeys and passwords locally, or single sign-on (OIDC: Authentik,
    Keycloak, Pocket ID, Google)
  - lock after inactivity
  - a quick PIN unlock option on a shared family device
- **Whose data is on screen is always visible:** avatar, name and accent
  colour in the header. Quick add and upload always say who the entry is for.
- **Simple mode** (per account), **in V1** (decided 2026-11-03):
  - large text, big buttons
  - three sections only: Today, Medicines (with "Taken" buttons), Visits
  - no charts unless asked
  - for parents

## 8. Visual and interaction design

- **Brand feel: modern, calm, precise** (Alex, 2026-11-03, replacing
  "warm notebook").
  - Cool near-white ground (#F7F8FA), white surfaces with hairline borders
    and soft shadows, one confident accent (indigo #4F46E5).
  - Tight modern type; segmented controls; pill chips; a ⌘K command bar.
  - **AI present on every screen:** a floating, translucent Ask bar.
  - Calm comes from space and restraint, not colour.
- **Background:** two-tone on the working screens: a soft grey ground (#F7F8FA)
  with white cards, so cards and charts separate without heavy borders. Plain
  white on the reading screens: Ask, and long text. All-white everywhere
  flattens dashboards; a tinted or beige ground looks dated.
- **Look:**
  - generous white space; 12–18 px radii; dark mode planned from the start
  - status colours are softened (teal for in range, amber for borderline,
    coral for out of range), always with an icon and a word
  - per-person accent colours are chosen to stay distinct for colour-blind
    users
- **Type:**
  - one modern sans, Geist (Inter as fallback), for headings, interface and
    numbers; bundled, with no font CDN
  - **tabular figures** for all numbers so columns line up
  - large figures for headline values
- **Density:** comfortable by default; a compact setting for people with
  years of data.
- **Light and dark** themes, plus print styles designed for prep sheets and
  summaries, not just tolerated.
- **Motion:** subtle and purposeful; for example, a new report's values move
  into the charts once confirmed. Reduced-motion is respected.
- **Microcopy:**
  - plain words: "High", not "H"; "Blood sugar (3-month average)" beside
    "HbA1c"
  - never alarming
  - no exclamation marks about health
- **Empty states** teach: each has one clear action, with a preview of what
  it will look like (from demo data).
- **Errors** say what happened and what to do: "Couldn't read page 2: it's
  blurry. Retake photo · Try vision OCR · Enter by hand".
- **Units:** shown in the user's preferred system (US or SI), converted in
  code, with the original visible on hover.
- **Languages:** English in V1; Hindi later (decided 2026-11-03). Prepared
  for translation from day one, with no hard-coded text, so adding Hindi is
  translation work, not a rewrite.

## 9. The AI system

- **Any model:** works with any OpenAI-compatible endpoint. Setup checks what
  the chosen model can do (tool calling, image input, context length) and
  switches features on or off to match. Nothing breaks on a small model.
- **Three AI jobs, each tuned separately:**
  1. **Extraction:** fixed schema, temperature 0, fields checked in code.
  2. **Summaries:** "what changed" and the prep sheet. Generated in the
     background after a report is confirmed, cached, and regenerated only when
     data changes.
  3. **Chat:** tools and citations, with the number check described in 5.7.
- **The model reads data only through the read-only tools,** which return
  compact results that fit a 16K context. The model never runs SQL.
- **Charts are drawn by the app from tool results,** never by the model.
- **The prompts:**
  - are written for small local models (tested on Gemma 4 26B-A4B, Qwen and
    Llama class)
  - are versioned in the repo
  - are measured by evaluation sets
- **Evaluation in CI**, run per model, with results published in the README:
  - an extraction benchmark on made-up reports
  - a set of chat questions with known answers about the demo person
- **Privacy:**
  - no prompts or answers in logs
  - chat history per person, deletable
  - a cloud model is opt-in only, with a clear warning when it is on
- **Graceful without AI:** with no LLM configured, the app still works fully:
  manual review of OCR text, charts, medicines, visits. AI makes it better;
  it is not required.

### 9.1 Diagnosis: where the AI stops (decided 2026-11-03)

| Level | Example | TabberHealth |
|---|---|---|
| **Explain** | "What does a high ALT mean? What commonly raises it?" | Yes, always |
| **Questions for the doctor** | "Given my ALT trend, weight and medicines, what could explain this, and what would a doctor check?" | **Yes.** What a doctor might look into and which tests or questions could help, framed as questions to take to them. One tap saves them to visit questions. It doesn't say which explanation is likely or weigh evidence for and against each, which reads like a verdict (narrowed 2026-11-05 from "possibilities, each with what would support or rule it out", to stay clearly short of diagnosis; see [intended-use.md](../intended-use.md)) |
| **Diagnose or treat** | "You have fatty liver; take X; stop Y" | **No** |

Not selling the software doesn't change this line, because the reasons were
never only legal:
1. **Accuracy.** A local model of the size a home can run is good at
   explaining and pattern-spotting, and unreliable at diagnosis. Its worst
   failure is **false reassurance** ("that's nothing") that delays a doctor
   visit.
2. **Open source travels.** A published diagnosis feature is used by people
   whose situation we cannot see. "Free" doesn't remove the harm, and
   regulators judge by intended use, not by price.
3. **It is not needed for the value.** Good questions for the doctor give
   the insight; the doctor gives the verdict.

**Critical values are the one place TabberHealth speaks firmly,** and it does so
by fixed rule, not AI judgement.
- **When:** a confirmed value is beyond the lab's own printed critical limit,
  or beyond a small reviewed table (e.g. potassium ≥ 6.0 mmol/L, sodium
  < 125 mmol/L, haemoglobin < 7 g/dL).
- **What it says,** plainly: "Labs treat this value as urgent. Contact your
  doctor today."

## 10. How the code should look (for this UX)

- **Front end:**
  - React + TypeScript (Vite), TanStack Router and Query
  - Radix-based primitives (shadcn/ui pattern) with our own design tokens,
    for accessible components without a generic look
  - **visx** for charts: full control over the signature charts (marker
    chart, swimlane, heatmap, position-in-range); data aggregated on the
    server
  - TanStack Table for tables
- **A PWA:** installable, with camera capture, a share target, and offline
  viewing of the emergency card.
- **Design system first:**
  - tokens (colour, type, spacing, radius, motion) and a Storybook of every
    component, using demo data
  - visual regression tests (Playwright screenshots) on the key screens, in
    light and dark, desktop and phone
- **Performance budgets:**
  - first load < 250 KB of JS (gzipped) for the app shell
  - route changes < 100 ms from cache
  - a marker page < 300 ms on a modest home server
- **Accessibility checks** (axe) in CI. Keyboard paths are tested.
- **Back end:** as in `health-hub-plan.md` (FastAPI, worker and MCP, with Postgres
  embedded in one container). An OpenAPI spec generates the front end's client.

## 11. How we get to "very high quality" before code

1. **This document:** Alex reviews it, Jamie reads the "who and why",
   and we cut or add.
2. **A clickable mockup** of the six screens that decide the product (Today,
   Review, Labs, Marker detail, Ask, Visit prep), on demo data, for phone and
   desktop. We click through it together; it is cheap to change.
    
   - It has nine screens: six on desktop, plus three on the phone (Today,
     sharing a report from the phone, and simple mode for a parent).
   - Everything in it is an invented demo family (Alex, Jamie, Pat); no real
     data.
3. **A hallway test of the mockup** with 3–5 people outside the project. Five
   tasks:
   - add a report
   - find the cholesterol trend
   - prepare for a visit
   - ask a question
   - add Mom and give your sibling view access
4. **The design system** (tokens + components), then building, screen by
   screen, in the order of the phases.
5. **The 10-minute first-value test** before calling V1 done.

## 12. Decisions (from 2026-11-03)

1. **Name:** TabberHealth.
2. **Brand feel:** modern, calm, precise, with AI on every screen (section
   8).
3. **Simple mode for parents:** V1.
4. **Medicine reminders:** V1.
5. **Hindi:** later; translation-ready from day one.
6. **Diagnosis:** explain and suggest questions for the doctor; never diagnose or treat;
   critical values by fixed rule (section 9.1).
7. **Who comes first (2026-11-04):** the maintainer's own family using it for
   real, then other households.
8. **Hosting (2026-11-04):** no hosted TabberHealth for now. Holding other people's
   health records would give up "your records stay in your house" and bring
   breach and health-privacy duties that one person can't carry. When other
   households come into it, test demand with a priced waitlist that holds no
   health data; only sign-ups would reopen this.
9. **Easier installs instead of hosting (2026-11-04):** when other households
   come into it, offer one-click installs through home-server app stores
   (Umbrel, CasaOS, Unraid's Community Applications; a template for Unraid
   already exists in `deploy/unraid/`), and consider a ready-made box. The
   family owns the machine and the data either way.
