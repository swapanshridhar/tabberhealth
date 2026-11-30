# Connections: hospital records, Whoop and Wyze scales, kept up to date

A connection brings one person's own records into TabberHealth from outside
and keeps checking for new ones: from a health system's patient portal (Epic
MyChart and any other that speaks SMART on FHIR), from Whoop, or from a Wyze
scale.

**Records only come in.** Nothing about anyone's health is sent out.

**Off until three people say yes.** Connections are built and tested, and
switched off by default:

1. **Whoever runs the server** lists the outside addresses it may reach.
   With none listed, Settings → Connections says "Not available on this
   server", and every part of TabberHealth that could connect refuses.
2. **A household admin** turns each kind of connection on, with the app
   registration the household made with Epic or Whoop.
3. **Someone who may edit a person's record** connects it for that person,
   by signing in at the health system or Whoop.

## What leaves the server

Only two kinds of request, and only to the addresses the operator listed:

- **The sign-in.** OAuth 2.0 with PKCE. Your browser goes to the health
  system's or Whoop's own sign-in page. TabberHealth then swaps the one-time
  code for access, and renews that access when it runs out.
- **Requests for that person's own records**, by the id the source gave
  them, such as "lab results for patient 123". Nothing from the record is
  sent.

The code enforces this. A request can carry only search parameters (which
patient, which kind of record, changed since when) and OAuth's own fields,
so there is no way for a name, a birth date or a value to be sent.

Other guards:

- Connections use https only.
- A redirect to another host isn't followed.
- An address that turns out to be on your own network is refused.
- Every answer has a size limit and a time limit.
- Access tokens are stored encrypted and never written to the log.

What can be seen from outside is that this server talks to that health
system or to Whoop, and when. Their side records what they always record:
the sign-in, and which records were read.

## What each connection brings in

### Hospital records (SMART on FHIR)

The person pastes the health system's FHIR address. That's the address
apps use, usually ending in `/api/FHIR/R4`. Epic lists every health
system's address at <https://open.epic.com/MyApps/Endpoints>. TabberHealth
ships no copy of that list, because Epic's terms allow sharing it only by
linking to it. Whoever runs a server can keep their own copy, and then people
find the hospital by name instead (see below).

One person can connect as many health systems as they use. Each is its own
connection, shown on its own line. One app registration covers every
hospital on Epic.

Each connection says how it's doing:

| Shown as | Means |
|---|---|
| Connected | Checks are working. |
| Stale | Still connected, but the last check failed, or none has worked for two rounds. |
| Disconnected | The access ran out or was taken back. Sign in again to pick it up. |
| Waiting for you | The name at the source doesn't fit the person. |

TabberHealth finds where to sign in from the address's
`.well-known/smart-configuration`. It asks to read only what it shows:

- Patient
- Observation
- DiagnosticReport
- AllergyIntolerance
- Condition
- Immunization
- Binary (a report's PDF, or a visit note's file)
- Procedure (surgical history)
- DocumentReference (visit notes)
- ServiceRequest (referrals)
- MedicationRequest, and MedicationStatement (the hospital's medicine list)
- Appointment (appointments booked from today on)
- Coverage (the insurance the hospital has on file)
- FamilyMemberHistory (family history)
- CarePlan (the longitudinal care plan, SNOMED 38717003)
- Goal
- Device (implants)
- Organization and Location (only for a clinic's or a place's name that a
  record links to without giving it)

Smoking status comes as an Observation (category `social-history`), so it
needs nothing more. Only tobacco smoking status and history of tobacco use
are kept; nothing else in social history is.

It also asks for `offline_access` when the server offers it. It asks for
nothing it would write.

**Asked for, read only where given.** Procedure and everything after it are newer. TabberHealth
asks for them on every sign-in, but reads each only where the hospital's
answer (`scope` in its token response) says this sign-in was given it. A
hospital that doesn't say what it gave is asked for each one, and any it
refuses is skipped. A kind that isn't given never fails a check: the rest
still comes in. MedicationStatement is a second medicine list few hospitals
keep, so not having it is never reported as a gap; Organization and
Location only fill in names, so they aren't either.

Settings → Connections says what each hospital connection doesn't bring:

- **A kind not given.** The household's Epic registration doesn't have it.
  A household admin's section lists them by their FHIR names. Add each one's
  read API (R4) to the registration at <https://fhir.epic.com>, then each
  person presses **Sign in again** on their card.
- **Connected before these were asked for.** Its sign-in never asked for
  them. Pressing **Sign in again** on its card is enough, once the
  registration has them.

Not yet tested against Epic's sandbox: what Epic does when a sign-in asks
for a scope the registration doesn't list. Epic is believed to grant what the
registration has, whatever is asked for, and to leave the rest out of its
answer rather than refuse the sign-in. If instead it refuses the sign-in,
nobody could connect until the registration has every kind. Try it on the
sandbox with a registration that lacks one before relying on this.

**Who cared for them, off by default.** A household admin can turn on "Also
ask who cared for them" under Hospital records in Settings. New sign-ins then
also ask to read these, read-only:

- Practitioner (a doctor's name when a record gives only a link)
- Encounter (who a visit was with, and where, and which visit a note is from)
- CareTeam

With the switch on, ServiceRequest, already asked for as referrals, is also
read for who ordered a test, and when.

TabberHealth saves what the hospital's answer says each sign-in was given, and
reads only those. Connections made before the switch was on have to sign in
again. A kind the hospital refuses is skipped and doesn't count as a failed
check. Only who and when is kept, for the Doctors page. A hospital's visit
doesn't become one of the person's own visits.

Not yet tested against Epic: whether these need adding to the household's
Epic app registration or only a new sign-in, and what Epic does when an app
asks for something its registration doesn't list. Try it on Epic's sandbox
before turning it on.

Here is what comes in:

- **Lab results**, matched by their LOINC code first, then by name, or by
  name and unit where a word alone could mean two tests ("Lymphocytes" as a
  percentage or a count). A result TabberHealth has no chart for keeps the
  hospital's own name and range, and is listed under Other results on Labs.
  They go straight onto the record unless something is in real doubt: it's
  in another name, a value is implausible, or the hospital marked a result
  abnormal in words only. A hospital's "critical" on a test TabberHealth
  doesn't know counts as urgent.
- **Weight, height, heart rate, blood pressure and waist readings.**
  Readings TabberHealth has no place for (BMI, pain scores) are left out.
- **Reports.** When a report's values arrive coded, they come in as above.
  When they don't, the report's PDF goes through the reading queue like an
  upload.
- **Scan reports.** A radiology report goes to Tests and scans, as an
  uploaded scan report does, never among lab results. It may come as a PDF
  or as words, and a person checks what it says before it counts.
- **Who did or read a report**, from the report's own `performer` and
  `resultsInterpreter`, shown on the Doctors page. This needs no more
  permission than the report itself. A doctor named as a performer is never
  stored as the lab.
- **Allergies, problem-list entries and vaccinations** go into the profile.
  Problems are kept as sensitive, because a hospital's list can hold what
  someone wouldn't share with everyone who sees the record.
- **Procedures and surgeries** (Procedure, category 387713003, Epic's
  surgical history) go into the profile, with the date, who did it, and the
  hospital and where. Each is kept once, by name and date. They're kept as
  sensitive, like problems. One not done yet comes in once it is.
- **Visit notes** (DocumentReference, category `clinical-note`), each in
  Records as a Visit note. A PDF goes through the reading queue like an
  upload. A note sent as HTML, RTF or plain text is kept as its words and
  read on its Review page. A preliminary note comes in once it's signed;
  one entered in error or superseded doesn't. With "Also ask who cared for
  them" on and Encounter given, a note is put with the person's own visit
  that day, when they have just one, and shows on that visit's page. **A
  visit note is never sent to an AI outside the house**: its PDF is read
  here whatever the household chose for reports, Ask leaves notes out of
  what it searches when its AI is outside, and MCP never searches them.
- **Referrals** (ServiceRequest whose category is SNOMED 3457005, or that
  says it's a referral): who referred the person to whom, and when. Shown on
  Visits ("Referred to … by … on …") and on the Doctors page. Other orders
  aren't kept.
- **The hospital's medicine list** (active MedicationRequests, and
  MedicationStatements where given). Nothing is filed on its own: an old
  prescription shouldn't look current. Each waits on Medicines, under "On the
  hospital's list", for someone to press Add to Medicines or Not taking it.
  Added, it comes in as the hospital has it, with no times to take it until
  someone sets them. Either way it isn't asked about again, and one on both
  of the hospital's lists is asked about once. Referrals and medicines come
  in only when the account is clearly the person's.
- **Appointments** (Appointment, `service-category=appointment`, from today
  on), asked for afresh at every check, since one can move or be cancelled.
  Each waits on Visits, under "Booked at the hospital", for someone to press
  Add to visits, which makes it a visit with its prep sheet, or Not now. One
  the hospital moves moves its visit too, unless someone changed the visit's
  time here. A cancelled one stops being offered, and one already in Visits
  at that time isn't shown.
- **Insurance on file** (active Coverage): the insurer, plan, member and
  group numbers, relationship and dates. It waits on the Profile, under
  "On file at the hospital" beside the insurance cards, for Add as a card or
  Not now. While it waits its numbers are sealed, as a card's are. Added, it
  is a card with no pictures and its details marked to check against the
  real card.
- **Family history** (FamilyMemberHistory): one profile entry per relative,
  who they are to the person and what they had, at what age. A relative's
  own name is never kept.
- **Smoking status, care plans, goals and implants**, on the Profile.
  Family history, smoking, care plans and goals are kept as sensitive, like
  problems. Implants still in aren't, because they go on the emergency card:
  a stent or a pacemaker matters to whoever treats them.
- **Not preliminary results.** A result that can still change comes in
  once it's final.

**Whose record is this?** Each download carries the patient's name and
birth date. These are compared with the person the way an upload's are. If
they don't clearly match, the download waits in Review for someone to say
whose it is. Its allergies and the rest wait with it, and so do a visit note
from it, its referrals, medicines, appointments and insurance.

### Whoop

Whoop's developer API (v2) provides five kinds of record. The daily ones
become the same readings a Whoop export file gives, dated to the day the
person woke up, in their own time:

| From Whoop | Comes in as |
|---|---|
| Recovery | Recovery score, resting heart rate, heart rate variability, blood oxygen, skin temperature |
| Cycles | Strain, steps, energy burned (kcal) |
| Sleep | Hours asleep; deep, REM and light sleep; awake in bed; wake-ups; sleep need; sleep efficiency, performance and consistency; breathing rate |
| Workouts | Exercise: the activity, day, length and distance, with Whoop's strain, average and highest heart rate, energy and minutes in heart-rate zones 1 to 5 |
| Body measurement | Height, weight and the max heart rate Whoop works out, on the day each changes |

- A workout is named as the export file names it, by its start on the
  person's own clock, so one brought in by both is there once. Whoop scores
  a workout after it ends; the next check fills in what it measured, and
  leaves alone what someone here changed (the kind, the length, notes).
- Naps aren't brought in: a nap isn't the night's sleep.
- Workouts and body measurements were asked for from November 2026. A
  connection signed in to before then can't read them: the rest still
  comes in, and the connection says to sign in again.
- Whoop gives a name and no birth date. If the name doesn't fit the
  person, nothing comes in until someone says the account is theirs.

## Checking for new records

- **When it checks.** Right after connecting, and whenever someone presses
  **Check now**. After that, a hospital every 6, 12 or 24 hours, and Whoop
  and Wyze at set times each day, 09:30 and 21:30 unless changed (up to four
  times, on the server's clock, the `TZ` it runs with). A household admin
  chooses both in Settings → Connections.
- **Only what's new.** Each check asks for records changed since the last
  one, where the source allows that. Every record is remembered by its id
  at the source, so nothing comes in twice, even after disconnecting and
  connecting again.
- **What came in** is shown on the connection in words, for example "12
  results, 1 reading, 1 allergy, from Mar 2024 to today".
- **If a check fails**, the connection says why in plain words, and
  Settings → Health lists the problem without naming anyone.
- **When access runs out** and can't be renewed, the connection asks for
  **Sign in again**. Some health systems only allow about an hour after
  each sign-in (see Epic, below).
- **Disconnect** stops the checks and forgets the access in TabberHealth.
  Where the source can be told, TabberHealth also tells it to take the
  access back: a SMART server with a revocation address, and Whoop. Epic
  has no such address for apps, so take the access back in MyChart
  too. What came in stays in the record.

## For whoever runs the server

Connections stay off until you set these. Nothing else changes: with them
unset, TabberHealth makes no outside connection for this.

| Setting | |
|---|---|
| `TABBERHEALTH_CONNECT_HOSTS` | The outside hosts connections may reach, comma-separated, each exactly as in its address (`host` for port 443, else `host:port`). |
| `TABBERHEALTH_PUBLIC_URL` | This server's own address, as people open it, so a sign-in elsewhere can come back. The redirect address to register is this plus `/api/connect/callback`. |
| `TABBERHEALTH_CONNECT_PRIVATE_HOSTS` | Hosts from the list that are allowed to be on your own network. Only for a test server; leave empty. |
| `TABBERHEALTH_CONNECT_DIRECTORY` | Your own copy of a list of hospitals, so people can find theirs by name. Without it, they paste the address. |
| `TABBERHEALTH_CONNECT_CA_FILE` | A certificate authority to trust as well, such as a test server's own. |
| `TABBERHEALTH_WHOOP_URL` | Whoop's API, `https://api.prod.whoop.com` by default. Change it only for a stand-in when testing. |
| `TABBERHEALTH_GUARD_DIR` | A folder shared with the host, for a firewall that allows connections out by address. When a connection can't get through at all, TabberHealth writes `refresh` there and waits up to 20 seconds for the host to write `refreshed`, then tries once more. The request carries only the time: the host decides which names to look up again, so the app can't widen what's allowed. Empty: never asked. |
| `TABBERHEALTH_WYZE_URL` | Empty for Wyze's own hosts. Set only to point all of them at one stand-in when testing. |

**Which hosts to allow:**

- **Wyze scale:** `auth-prod.api.wyze.com,api.wyzecam.com,wyze-scale-service.wyzecam.com,wyze-pluto-service.wyzecam.com`.
  Settings says which are missing.
- **Whoop:** `api.prod.whoop.com`. The sign-in, tokens and data are all
  there. The sign-in page itself is opened by the person's browser, not
  the server.
- **A health system:** the host of its FHIR address, plus the hosts of the
  sign-in and token addresses in its smart-configuration. To see those, open
  `<FHIR address>/.well-known/smart-configuration` in a browser.
  - For an Epic site they are usually all one host.
  - For Epic's sandbox, `fhir.epic.com`.
  - If you leave a host out, TabberHealth names it when someone tries to
    connect.

A firewall in front of the server needs to allow outgoing https (443) to
the same hosts.

**To let people find a hospital by name,** save Epic's list somewhere the
server can read it, and name that file in `TABBERHEALTH_CONNECT_DIRECTORY`:

```bash
curl -fsS -H 'Accept: application/json' -o hospitals.json https://open.epic.com/Endpoints/R4
```

It's a public list of names and addresses, with nothing about anyone in it.
Download it yourself and don't publish the copy: that's what Epic's terms
allow. The list only says which hospitals exist. Each one still has to be in
`TABBERHEALTH_CONNECT_HOSTS`, and Settings says which aren't. Fetch it again
now and then, because hospitals' addresses change.

## For the household: registering the app

The household registers TabberHealth as its own app with Epic or Whoop, as
the developer, and a household admin enters the client ID (and secret) in
Settings → Connections. There is no shared TabberHealth registration: there
is no TabberHealth service to hold one.

### Epic

The whole path, start to finish, with the exact names of the APIs to tick in
Epic's registration form: [epic.md](epic.md). In short:

1. **Register.** Create a free account at <https://fhir.epic.com> and go to
   **Build Apps → Create**.
   - Choose **Patients** as the app's audience.
   - Select the read APIs listed above, in their R4 versions.
   - Enter the redirect address from Settings → Connections, under **What
     this server may reach**.
   - Epic issues a non-production client ID, for its sandbox, and a
     production client ID, for real health systems.
2. **Choose public or confidential.**
   - Without a client secret (a *public* app), Epic gives no refresh token,
     so access lasts about an hour after each sign-in. The first check works,
     and later checks ask for **Sign in again**.
   - To keep checking without that, register a *confidential* app and tick
     **Requires Persistent Access**. Enter its client secret in Settings.
     Epic issues a separate secret for each health system. TabberHealth asks
     for it the first time an admin connects that hospital, and keeps each
     one encrypted. A secret entered in Settings is used for any hospital
     without its own.
   - In MyChart the patient chooses how long the access lasts, from options
     the health system sets.
3. **Test first.** Use the non-production client ID against Epic's sandbox,
   `https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4`, with its test
   patients (<https://fhir.epic.com/Documentation?docId=testpatients>).
4. **Go live.** Mark the app **Ready for Production**.
   - After that Epic allows almost no changes; adding redirect addresses is
     one exception.
   - Health systems get the client ID on a rolling 12-hour cycle. A
     patient-facing, read-only app can be downloaded automatically, but not
     at every site.
   - A confidential app needs its secret set up for each health system
     before it works there.

Epic's documentation, read in November 2026:

- registering: <https://fhir.epic.com/Documentation?docId=epiconfhirrequestprocess>
- patient-facing apps and automatic distribution: <https://fhir.epic.com/Documentation?docId=patientfacingfhirapps>
- OAuth, PKCE, scopes, `aud`, refresh tokens: <https://fhir.epic.com/Documentation?docId=oauth2> and <https://fhir.epic.com/Documentation?docId=oauth2tutorial>
- endpoint list: <https://open.epic.com/MyApps/Endpoints>

### Whoop

1. **Create the app.** You need a Whoop membership: your Whoop account is
   the developer sign-in. In Whoop's developer dashboard
   (<https://developer-dashboard.whoop.com>), create a team, then an app.
   - Scopes: `read:recovery`, `read:cycles`, `read:sleep`, `read:workout`,
     `read:body_measurement`, `read:profile` and `offline`. An app made
     before November 2026 needs `read:workout` and `read:body_measurement`
     ticked before its members sign in again.
   - Redirect address: the one from Settings → Connections.
2. **Enter the credentials.** Put the client ID and client secret in
   Settings → Connections. Whoop needs the secret.
3. **Know the limits.**
   - A new app can be connected by up to 10 Whoop members, which is enough
     for a household.
   - Whoop allows 100 requests a minute.

Whoop's documentation: <https://developer.whoop.com/docs/developing/oauth>,
<https://developer.whoop.com/api>,
<https://developer.whoop.com/docs/developing/app-approval>.

## What's been tested, and what hasn't

- **Tested against stand-ins.** Both connections are tested against
  made-up servers in TabberHealth's own tests and browser tests.
- **One real SMART server.** The hospital-records code was also run once
  against the public SMART sandbox at `launch.smarthealthit.org`, which
  holds only synthetic patients. That covered signing in with PKCE, a
  refresh token, paging, and reading the results.
- **Not yet tested** against Epic itself, a real health system or Whoop
  itself.

## Wyze scales

Wyze has no sign-in for other apps, so this works differently from Whoop.
Each person makes a developer key at
[developer-api-console.wyze.com](https://developer-api-console.wyze.com/#/apikey/view)
(sign in with the scale's Wyze account, press Create an API key, then View;
one key per account, valid for a year) and types their Wyze email,
password, key ID and API key into Settings → Connections → Connect Wyze.
A code from an authenticator app or a text message finishes the sign-in if
the account uses two-step sign-in.

- **What is sent:** to sign in, the email and the password as Wyze's own
  hash (MD5 three times, never the password itself), with the key in the
  request's headers. After that, only the access Wyze gave back, the
  person's Wyze user id and the days to read.
- **What is kept:** the access and the token that renews it, sealed. Not
  the password and not the key. During a two-step sign-in they wait sealed
  for at most ten minutes, for the code.
- **What comes in:** from each of the account holder's own weigh-ins,
  weight (kg) and body fat (%), and what the scale estimates beside them:
  muscle mass and bone mass (kg), body water and protein (%), its visceral
  fat rating, BMR (kcal a day) and metabolic age. Family members weighed on
  the same scale are left out.
  - Wyze doesn't say which unit muscle and bone are in. They're taken as
    kg, the unit weight is kept in, and a reading that can't be kg (more
    muscle than the whole weight) is left out rather than guessed.
  - BMI isn't kept: it's only weight and height. Impedance, the raw
    measurement the estimates come from, isn't either.
- **When it stops:** if Wyze stops renewing the access (or the key passes
  its year), the connection says "Sign in again", and Today says so too.
- **It can break.** These are the requests Wyze's own app makes, as the
  open-source wyze-sdk documents them; Wyze doesn't publish them and can
  change them. A check that fails says so on the connection and on Today.

## Lab reports by email

Labs that email reports can send them to one address, or someone can forward
them there. TabberHealth reads that address's mail from a Gmail mailbox and
puts each PDF or picture attached in Review, as if it had been uploaded.

- **Read-only.** A household admin links the mailbox once, signing in at
  Google as the mailbox and allowing `gmail.readonly`. With that scope Google
  itself refuses any sending, deleting or changing. Unlink in Settings, or
  in the Google account's Security → Third-party access.
- **Only one address.** Only mail delivered to the address chosen in
  Settings is searched for (`deliveredto:` that address, with attachments, in
  the last 30 days). A tagged address such as `you+labs@example.com` keeps
  the rest of the mailbox out of it: nothing else in it is read.
- **Only reports.** PDFs and pictures (JPEG, PNG, HEIC, TIFF, WebP). A
  picture under 30 KB is taken for a logo and left alone. Each message is
  read once; the same file twice is kept once.
- **Only from senders you list, if you list any.** Addresses or `@domains`.
  Then mail counts only when Gmail's own check (DMARC, or DKIM signed by the
  sender's domain) confirms the sender. With no list, mail from anyone is
  read, and every report still waits in Review for someone to look.
- **Whose report.** Each starts with the person chosen in Settings (the
  first person added, unless changed) and moves to whoever its printed name
  fits, as a report shared from a phone does. One that fits nobody, or more
  than one person, waits for someone to say whose it is.
- **When.** Right after linking, then every hour, and on **Check now**.
- **What is sent:** the sign-in, the search above, and requests for those
  messages and their attachments. Nothing from the record.
- **What is kept:** the access that renews itself, sealed, and the ids of
  the messages already read. Not the mail itself: only the reports go in.

For whoever runs the server, add `gmail.googleapis.com` and
`oauth2.googleapis.com` to `TABBERHEALTH_CONNECT_HOSTS`. The browser, not
the server, goes to `accounts.google.com`.

For the household, once, in Google Cloud: a project with the Gmail API
turned on, the `gmail.readonly` scope added on the consent screen, and a
**Web application** OAuth client whose authorised redirect address is the
one Settings shows (`<your address>/api/mail/callback`). Set the app to **In
production**: in Testing, Google ends the link after seven days. Google
says it hasn't verified the app, which is expected for a household's own.
