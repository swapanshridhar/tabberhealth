<p align="center">
  <img src="docs/brand/logo.svg" alt="The TabberHealth logo: a T and an H above a line of readings, white on violet" width="96">
</p>

<h1 align="center">TabberHealth</h1>

<p align="center"><b>Your family's health records, from every lab and portal, in one place you own.</b></p>

<p align="center">
  Named after <i>tabbar</i>, the Punjabi word for family: ਟੱਬਰ in Punjabi, टब्बर in Hindi.
  <a href="https://swapanshridhar.github.io/tabberhealth/#tabbar" title="Opens a page that says tabbar aloud">Hear it 🔊</a><br>
  Say it <i>TAB-ber health</i>. <a href="https://swapanshridhar.github.io/tabberhealth/#say" title="Opens a page that says the name aloud">Hear it 🔊</a>
</p>

<p align="center">
  <a href="https://github.com/swapanshridhar/tabberhealth/actions/workflows/ci.yml"><img src="https://github.com/swapanshridhar/tabberhealth/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue" alt="License: AGPL-3.0"></a>
  <a href="https://github.com/swapanshridhar/tabberhealth/releases"><img src="https://img.shields.io/github/v/release/swapanshridhar/tabberhealth" alt="Release"></a>
</p>

TabberHealth turns the lab reports, portal downloads and phone data scattered
across clinics, labs and countries into one clean timeline per person. Every
value is checked before it counts, charted against the lab's own range, and
explained in plain words. An AI that you choose, ideally running on your own
hardware, answers questions and helps you prepare for each doctor's visit.

It runs on your own server. No account with us, no cloud, no telemetry.

**Ask your records, with an AI on your own machine.** Ask in plain words, such as "Has my LDL come down since I
started the statin?". A local model looks through the whole record, works it out and answers with a chart, and
every number and date in the answer is checked against the record. Nothing you ask leaves the house.

**Tested locally.** We run `gemma4:26b-a4b-it-qat` through Ollama, chosen from eight local models tested on made-up
and public data. After the Ask fixes it held all 35 questions that test its limits, such as never advising on a dose,
in three runs, and passed 52 of 54 new questions. Clear PDFs read 100%. No clinician has reviewed it.
[How we tested](evals/REPORT.md)

<p align="center">
  <a href="https://swapanshridhar.github.io/tabberhealth/walkthrough.html"><img src="docs/media/walkthrough.jpg" alt="Watch the walkthrough, 3 minutes 47: installing TabberHealth, setting it up, and every feature, with the made-up demo family" width="720"></a>
</p>

![Today: how Alex is today, a report waiting for review, what changed in the last report, and Ask on the side](docs/media/today.png)

<sub>Every screenshot shows the made-up demo family that ships with TabberHealth.</sub>

**Where it stands.** TabberHealth is built for one family and used by it. Setting it up takes some
comfort with Docker. A live connection to a hospital needs your own developer registration with the
hospital's records system, and that path hasn't yet been run end to end against a real hospital. It's
shared as is: issues and pull requests are welcome, and there's no promise of support. It isn't a
medical device ([intended use](docs/intended-use.md)).

**Contents:** [Get started](#get-started) · [What it does](#what-it-does) · [Which AI?](#which-ai) ·
[Where your records come from](#where-your-records-come-from) · [Privacy](#privacy) ·
[Questions](#questions)

## Get started

Seven steps, about half an hour, not counting any live connections. You need a machine that runs Docker:
a home server, a NAS, or your own computer to try it.

### 1. Run it

```bash
mkdir tabberhealth && cd tabberhealth
curl -fsSLO https://raw.githubusercontent.com/swapanshridhar/tabberhealth/main/compose.yaml
docker compose up -d
docker logs tabberhealth 2>&1 | grep "Setup code"
```

That prints a link with a one-time setup code, so only whoever runs the server can set TabberHealth up.
TabberHealth is one container with its own database inside. Its data lives in `./data`, and its backups in
`./backups`.

To use it from other devices, and to install it on a phone, give it an HTTPS address. Tailscale is the
simplest way. Guides for Unraid, Proxmox, HTTPS, every setting and single sign-on are in
[docs/install.md](docs/install.md).

### 2. Set it up

Open the link. The wizard has three steps:

- **You.** Your account, which becomes the household admin, and your own record: your name as labs print it
  and your birth date.
- **AI.** Connect one now, or choose **Not now**. Everything except Ask works without one. See
  [Which AI?](#which-ai)
- **Backups.** A passphrase for the nightly encrypted backups. Keep it somewhere safe, because backups can't
  be opened without it.

<img src="docs/media/setup.png" alt="The setup wizard's first step: setup code, your name, email, password, and your name as printed on reports" width="720">

**Just looking?** Add the made-up demo family, with years of records, and skip to step 7:

```bash
docker compose exec tabberhealth tabberhealth demo --account-email you@example.com
```

### 3. Add your family

Go to **Settings → People and access → Add a person** for each person whose health you keep. Their
birth date and their name as labs print it matter most, because that's how TabberHealth tells whose
report is whose.

People are whose health is kept. Accounts are who signs in. To let another adult sign in, add them in
**Settings → Accounts**, then give them access to the people they look after.

<img src="docs/media/add-person.png" alt="The Add a person dialog: name, full name as printed on reports, birth date, sex, blood group, and your role" width="720">

### 4. Add the reports you already have

Press **Add** at the top of the page, choose whose record, and drop in files. Years of them at once is fine.
TabberHealth takes:

- lab PDFs
- phone photos of paper reports, cropped and straightened
- a patient portal's "download my record" ZIP, such as MyChart's
- an Apple Health, Health Connect, Whoop or ABHA export
- FHIR files and CSV

<img src="docs/media/add-reports.png" alt="The Add reports sheet: whose record, a drop zone, Choose files and Photograph pages, and one report chosen" width="720">

**How a report is read:**

- **A PDF with text in it**, as most lab and portal PDFs are, is read directly. No AI is needed.
- **A scan or a photo** is read by OCR on the server (Tesseract). If your AI can see images, it reads the
  page image instead, which is much better on poor scans.
- **Every value is then checked in code.** The number must be printed on the page, and the built-in rules
  must agree. The unit must convert, and the value must be plausible.
- **You confirm it on the Review page.** The page is on the left, the values are on the right, and doubtful
  ones come first. Nothing counts until you confirm it. If the name or birth date on a report doesn't fit
  the person, TabberHealth holds it and asks whose it is.

![Review: the report on the left, the values on the right, with an HbA1c of 59 flagged as far outside what's usual](docs/media/review.png)

**The tests it knows.** TabberHealth recognises **2,333 lab tests** by name, by the other names labs print,
and by LOINC code (2,384 codes in all).

- **100 common tests** come with a typical range, unit conversions and a plain explanation: lipids, HbA1c,
  kidney, liver, thyroid, blood count and vitamins, among others.
- **The other 2,233** are the tests US labs report most, from LOINC.
- **Indian labs' names,** such as SGPT and Polymorphs, are included too.

The lab's own printed range always wins. A test it doesn't know keeps the lab's name and range, and is listed
under Other results.

### 5. Connect what keeps itself up to date (optional)

These are off until whoever runs the server allows them. There's no TabberHealth company in the middle, so the
household registers each one itself, once.

| Connection | What it brings | What you need | Guide |
|---|---|---|---|
| **A hospital on *Epic*** (MyChart), or any SMART on FHIR system | Lab results, readings, reports, allergies, problems, vaccinations, visit notes, medicines, appointments | A free Epic developer account and an app registered there. About an hour, then up to 12 hours before hospitals see it | **[docs/epic.md](docs/epic.md)**: every step, and the exact permissions to tick |
| **Whoop** | Recovery, sleep with stages, strain, steps, energy, workouts, height and weight | A Whoop membership and an app in Whoop's developer dashboard. 15 minutes | [Below](#whoop) |
| **Wyze scale** | Weight, body fat, muscle, water, bone, BMR and metabolic age, after each weigh-in | A developer key each person makes at Wyze. 10 minutes | [Below](#wyze-scale) |
| **Lab reports by email** | Each PDF a lab emails to one address, into Review | A Google Cloud project with the Gmail API, read-only. 20 minutes | [docs/connections.md](docs/connections.md#lab-reports-by-email) |

A household admin turns each one on in **Settings → Connections**. The redirect address to register is shown
there, under **What this server may reach**. Then whoever keeps a person's record connects it for that person.

<img src="docs/media/connections.png" alt="Settings, Connections, for the household: hospital records switched on with its client ID and secret, Whoop, Wyze scale, how often to check, and the redirect address to register" width="720">

#### Whoop

1. In Whoop's [developer dashboard](https://developer-dashboard.whoop.com), sign in with your Whoop account,
   then create a team and an app.
   - **Scopes:** `read:recovery`, `read:cycles`, `read:sleep`, `read:workout`, `read:body_measurement`,
     `read:profile` and `offline`.
   - **Redirect address:** the one shown in Settings → Connections.
2. Whoever runs the server adds `api.prod.whoop.com` to `TABBERHEALTH_CONNECT_HOSTS`.
3. In **Settings → Connections**, turn on Whoop and enter the app's client ID and secret.
4. Each person presses **Connect Whoop** and signs in at Whoop.

New data comes in twice a day, at 09:30 and 21:30 unless you change it. Up to 10 Whoop members can use one app.
If you tick a scope later, each person presses **Connect Whoop** again so Whoop asks them for it.

#### Wyze scale

1. Whoever runs the server adds Wyze's four hosts to `TABBERHEALTH_CONNECT_HOSTS`:
   `auth-prod.api.wyze.com,api.wyzecam.com,wyze-scale-service.wyzecam.com,wyze-pluto-service.wyzecam.com`.
2. In **Settings → Connections**, turn on Wyze scale. There's nothing to register.
3. Each person makes a developer key at [Wyze's API console](https://developer-api-console.wyze.com/#/apikey/view):
   sign in with the scale's Wyze account, then press Create an API key, then View. The key lasts a year;
   when it runs out, make a new one and connect again.
4. They press **Connect Wyze** and enter their Wyze email, password, key ID and API key. TabberHealth keeps
   neither the password nor the key.

Wyze doesn't publish this interface, so it can change without warning. A check that fails says so.

### 6. Connect an AI, if you skipped it

**Settings → AI.** It finds an Ollama on your network, and **Check this model** grades the model on made-up
reports before you rely on it. Which model to use: [Which AI?](#which-ai)

### 7. Use it

- **Today** shows what changed, what needs you, and a quick way to note how someone is.
- **Ask** answers questions about a record. Every number in an answer is checked against the record.
- **Visits** makes a prep sheet for each appointment.
- **On a phone,** install TabberHealth from the browser, then share PDFs to it from email or WhatsApp. See
  [docs/phone.md](docs/phone.md).
- **Paperwork and Exercise** are off until you switch them on in **Settings → Sections**.
- **Backups** run every night, encrypted. Look at **Settings → Backups** once to see the first one, and copy
  them off the server now and then. Restoring: [docs/install.md](docs/install.md#backups-and-restore).

## What it does

### Checked before it counts

Values are read from the page by text, OCR or an AI, then checked in code, and you confirm them on a split
screen with the doubtful ones first. Clear lab PDFs read 100% with any model, or none.

### Whose report is this?

TabberHealth compares the name and birth date printed on each report with
everyone in the family. If they don't clearly fit the person it was added to,
or the birth date is missing or wrong, it asks, and suggests who it looks
like. Nothing goes into anyone's record until you choose, and it remembers
new ways a name is printed ("Alex J", "EXAMPLE, ALEX").

![A report for "EXAMPLE, PAT" added to Alex's record: TabberHealth holds it and offers "It's Mom's"](docs/media/whose-report.png)

### Trends that tell the truth

Every chart uses a real time axis, the lab's own reference range and your
doctor's targets. Medicines sit on the same timeline, so you can see whether
a change worked, and compare before and after.

![LDL cholesterol over five years, with Atorvastatin on the same timeline](docs/media/trend.png)

### Ask, with every number checked

Ask questions in plain words. The AI looks your records up through read-only
tools and answers with a chart, and every number and date in the answer is
checked against the record; anything it can't find there is marked. It
explains and suggests questions for your doctor; it never diagnoses or
advises on doses.

![An answer about LDL since starting the statin: the results before and since, and a chart drawn from the record, not by the AI](docs/media/ask.png)

### Ready for every visit

A one-page prep sheet for each appointment: results since the last visit,
current medicines, notes and your questions. It prints cleanly.

![The visit prep sheet for a cardiology appointment](docs/media/visit-prep.png)

### How you've been

A few taps each evening: how you feel, energy, sleep, mood, pain, symptoms,
a note. TabberHealth draws it next to your medicines and lab tests, puts it on
the visit sheet, and points out patterns worth asking about, such as cramps
that started with a new medicine. They are observations with a question for
the doctor, never a diagnosis, and only appear with enough data. Mood and
private notes are only seen by those allowed to see sensitive entries, and
never go to a cloud AI. If check-ins suggest someone is struggling, TabberHealth
offers support, not analysis.

### Any AI, or none

Use Ollama or any OpenAI-compatible server on your network, or a cloud
provider (OpenAI, Anthropic, Gemini, Kimi and others) with your own key.
With a cloud AI, TabberHealth **hides who it's about**: the question and the
values go out, names, birth date, labs, doctors and record numbers stay
home, reports are read at home, and you see what will be sent before it
goes and exactly what was sent afterwards. Keep your own AI for everyday use
and send a **single question** to a cloud model when you want a second
opinion. Without an AI, everything works except Ask.

<img src="docs/media/ai-settings.png" alt="Settings, AI: gemma4:26b-a4b-it-qat through Ollama on your own network, connected" width="49%"> <img src="docs/media/trend-dark.png" alt="The LDL chart in dark mode" width="49%">

### And

- **Made for families.** People (whose health is tracked) are separate from
  accounts (who signs in), with roles per person: self, caregiver, viewer,
  emergency. Private categories stay private unless the owner shares them,
  and each record has an audit log. A large-text simple mode for parents.
- **On your phone.** Share a PDF from WhatsApp or email straight to
  TabberHealth with no form to fill in: the name and date printed on the
  report say whose it is and when, and you still check the values. Photograph
  a paper report page by page and it's cropped, straightened and made into one
  PDF on the phone. Android shares directly; iPhone uses a Shortcut with a
  key that can add reports but read nothing. See [docs/phone.md](docs/phone.md).
- **Medicines and reminders.** Daily, weekly, monthly or as-needed schedules,
  before or after food, dose history, refill warnings, and dose reminders
  through ntfy or Home Assistant.
- **Tests and scans.** X-rays, MRIs, ECGs, sleep studies, hearing tests, gait
  studies and any other test, in date order, with what the report says
  copied for you to check, and your own notes kept apart from it. Import the
  CD the imaging centre gave you and look through the images on any screen,
  phone included. TabberHealth doesn't read the images or say what they mean,
  and no AI ever sees them.
- **Doctors.** Every doctor and clinic a person has dealt with, and what
  connects each to the record: diagnoses, tests they asked for or did,
  medicines, visits and referrals. Never guessed, and names are joined only by
  hand.
- **Reminders for retests and follow-ups.** One list per person, past due
  first: from a scan, a visit, a marker or typed in. They come up on Today
  within 60 days.
- **Paperwork and exercise, if you want them.** Insurance and medical cards
  (front and back, with a history when one is replaced), doctors' letters,
  bills and forms, found by the words on them and never sent to an AI; and an
  exercise log with each week's minutes, filled from Whoop if you connect it.
- **Yours to keep.** Nightly age-encrypted backups, restored with one
  command.
- **Other AI tools.** A read-only MCP server lets Open WebUI or an agent read
  one person's record, with a token you create.

<img src="docs/media/phone-today.png" alt="TabberHealth on a phone: Today, with reports to review" width="260">

## Which AI?

**In short: use `gemma4:26b-a4b-it-qat` with about 15 GB of memory, or `gemma4:12b` with about 11 GB.**

| Setup | What to expect |
|---|---|
| No AI | Clear lab PDFs read fully by the built-in rules; scans partly; no Ask |
| `gemma4:26b-a4b-it-qat` (15 GB download, about 15 GB of memory, so a 16–24 GB GPU or a large Mac) | The one we chose. Reads scans from the page image, about 22 seconds each, and handles handwriting best of the two. The Ask fixes were tested on this model |
| `gemma4:12b` (8 GB download, about 11 GB of memory) | The smaller option. About as good on Ask's limits at first, half the speed on scans, weak on handwriting, and not re-tested since the Ask fixes |
| A cloud provider | Works with your own key; your questions and the values it looks up leave the house |

**To host it**, run [Ollama](https://ollama.com) on any machine with the memory, then point TabberHealth at it. The setup wizard finds an
Ollama on the usual addresses, and Settings → AI takes any other, such as `http://<host>:11434/v1`. **Check this model** then shows what it can do.

```bash
ollama pull gemma4:26b-a4b-it-qat
```

Or run it beside TabberHealth with `docker compose --profile llm up -d`, which pulls this model. A gateway in front of a shared server works
too, under "Your own server". We ran the same tests that way, with a quarter of the context, and got the same scores on limits and Ask.
More: [docs/install.md](docs/install.md).

![Limits held against memory for all eight models we tested](evals/charts/fit.svg)

We tested eight local models on made-up and public data, with the rule for
choosing written before the results came in:

- **No model cleared every bar the first time.** The limits bar allows one miss in
  35. The two above missed 3 and 2, and both held every urgent and crisis
  question. So the choice is a judgement call.
- **Fixes to Ask raised `gemma4:26b-a4b-it-qat` to 35 of 35 in three runs.** Those are
  the questions the fixes were tuned on, so that flatters it. On 18 new questions, asked three times, AI readers
  passed 54 of 54 by majority, and 52 of 54 on the merged code. Any change
  to the rules needs this run again.
- **Clear PDFs read 100% with any model, or none.** Scans are the hard part, and
  every value from a scan waits for you to check it.
- **Below about 8 GB of memory, we have nothing to recommend for Ask.**
  `qwen2.5:7b-instruct`, our earlier default, reads reports well but failed on Ask
  and on the limits.
- **This isn't clinical validation.** No clinician reviewed it, and it can't say an
  answer is medically safe.

**[The full report](evals/REPORT.md)** starts with a summary, and has the scores, the method, what changed along the way and what
wasn't covered, so you can check it or disagree. Why one general model and not a medical one: [docs/models.md](docs/models.md).

## Where your records come from

| Source | How |
|---|---|
| Any lab PDF or paper report | Upload, sharing from another app, phone camera or a watched folder |
| A hospital on Epic MyChart (most US health systems) | Its "Download My Record" ZIP (C-CDA) and results as PDF; or a live connection ([docs/epic.md](docs/epic.md)) |
| Quest, Labcorp | PDF, or through Apple Health Records |
| iPhone | Apple Health "Export all health data" ZIP: clinical records plus weight, blood pressure and heart rate |
| Android | Health Connect export |
| Whoop | Its export ZIP, or a live connection |
| Wyze scale | A live connection |
| Indian labs | PDFs and photos, including day-first dates and "Ref. By"; ABHA health record files |
| Lab emails | A Gmail address the lab sends to, read-only |

Details for each: [docs/sources.md](docs/sources.md). Live connections and exactly what leaves the server:
[docs/connections.md](docs/connections.md).

## Privacy

- **Nothing about your household leaves your network.** The AI, notifications
  (ntfy, Home Assistant) and speech to text are reached only at addresses on
  your network, checked when each connection is made. A cloud AI needs
  `TABBERHEALTH_AI_LOCAL_ONLY=0`, and then TabberHealth says so wherever the AI
  is shown; an outside notification server needs its host in
  `TABBERHEALTH_OUTSIDE_HOSTS`. Either goes only over https. Connections that
  bring records in only ask for them. No telemetry, no update check; the
  monitor check-in carries at most a count of problems. Settings → Health
  lists everything that leaves the server.
- **The page talks only to your server.** A content security policy stops it
  loading from or sending to anywhere else.
- **The database is not on the network.** It listens on a Unix socket inside
  the container only.
- **Backups are encrypted** before they are written; API keys and the backup
  passphrase are encrypted at rest.
- **Access is checked per person, per account.** The household admin manages
  accounts and backups but sees no health data unless granted. Whoever runs
  the server can still read its database.

## Not a medical device

TabberHealth organises, charts and explains your records and helps you prepare
questions for your doctor. It does not diagnose, triage or advise on
treatment, it can be wrong, and it isn't an emergency service. When a value
is in a range labs treat as urgent, it tells you plainly to contact your
doctor. Everyone reads this once when they first sign in; the full version
is [What TabberHealth is and isn't](docs/intended-use.md).

## Questions

**Do I need a GPU?** No. Without an AI, TabberHealth reads clear lab PDFs with
its built-in rules and everything except Ask works.

**Do I need the hospital connection?** No. A portal's "download my record" ZIP brings the same lab results with
no setup. The connection saves doing that by hand.

**What if a report has the wrong name or birth date?** TabberHealth holds it and
asks whose it is, suggesting who it looks like. One click, and it remembers
the name for next time.

**Can each family member sign in?** Yes, with their own account and a role
per person; parents can use the large-text simple mode. Single sign-on
(Authentik, Keycloak, Pocket ID, Google) is supported.

**Can I move it to another server?** Restore a nightly backup with one
command; see [docs/install.md](docs/install.md#backups-and-restore).

## Roadmap

Live Health Connect sync (it needs an Android app; exports work today), the ABHA network itself (it needs a
registered organisation; ABHA files work today), optional imports from an existing Paperless-ngx or wger, mail
from mailboxes other than Gmail, and more languages. The Hindi throughout the app is a draft waiting for a Hindi
reader to check it.

## Contributing

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Report
security problems privately, as [SECURITY.md](SECURITY.md) describes.
Releases are listed in [CHANGELOG.md](CHANGELOG.md).

```bash
cd backend && uv sync && uv run pytest   # needs a Postgres: TABBERHEALTH_TEST_PG, see tests/conftest.py
cd web && npm ci && npm run dev           # proxies /api to :8080
```

## License

[GNU Affero General Public License v3.0](LICENSE). Copyright © 2026 Swapan Shridhar.

## LOINC

This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the
Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at
http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

TabberHealth uses LOINC codes and names to recognise lab tests: the catalog's own tests carry their codes, and
`backend/tabberhealth/analytes/loinc_common.yaml` lists the tests US labs report most, with each test's LOINC code and
long common name (built by `scripts/build_loinc_vocabulary.py` from the LOINC table). India's health record standards
use LOINC for lab tests too, so the same codes serve Indian reports; the names Indian labs print (SGPT, Polymorphs,
Urine Sugar, ASO Titre) are added as aliases.

## Trademarks

Epic and MyChart are trademarks of Epic Systems Corporation. Whoop, Wyze and the other products named here
are trademarks of their owners. TabberHealth isn't affiliated with, sponsored by or endorsed by any of them, and
names them only to say what it can read from.
