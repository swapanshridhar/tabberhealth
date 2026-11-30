# Connecting a hospital on Epic

Most large US hospitals keep their records in *Epic*, and patients see them in **MyChart**. TabberHealth can sign in
to a hospital the way a patient app does and bring that person's records in every few hours. This page is the whole
path, start to finish, with the exact permissions to tick.

**You don't need this to get started.** A MyChart "download my record" ZIP, uploaded like any report, brings the
same lab results with no setup at all ([sources.md](sources.md#epic-mychart-most-large-us-health-systems)). A live
connection saves doing that by hand.

**How far this has been tested.** The connection is built and tested against stand-in servers and the public SMART
test server, which holds only made-up patients. It hasn't yet been run end to end against a real hospital on Epic.
Expect rough edges, and try it on Epic's sandbox first (step 4).

## Who does what

| Who | What | How long |
|---|---|---|
| Whoever runs the server | Gives TabberHealth a fixed HTTPS address, and allows the hospital's addresses | 10 minutes |
| A household admin | Registers the app with Epic, once for the household, and enters its client ID | An hour, then up to 12 hours before hospitals see it |
| Whoever keeps a person's record | Connects that person, signing in on the hospital's MyChart page | 2 minutes per hospital |

There's no shared TabberHealth registration, because there's no TabberHealth company to hold one. Your household
registers its own app, as the developer, and one registration covers every hospital on Epic.

## 1. Give TabberHealth a fixed HTTPS address

Set `TABBERHEALTH_PUBLIC_URL` to the address people open TabberHealth at, for example
`https://health.example.com`. After signing in at the hospital, the browser comes back to that address plus
`/api/connect/callback`, and that's the redirect address you register with Epic.

It only has to work from the browser doing the signing in. An address on your home network or on Tailscale is
enough: the hospital never connects to TabberHealth. See [HTTPS](install.md#https).

## 2. Allow the hospital's addresses

TabberHealth reaches only the outside hosts you list.

1. Find the hospital in [Epic's list of FHIR addresses](https://open.epic.com/MyApps/Endpoints). Its address usually
   ends in `/api/FHIR/R4`. The list uses the hospital's own name, which may differ from its MyChart's name.
2. Open `<that address>/.well-known/smart-configuration` in a browser. Note the host of the FHIR address and of the
   `authorization_endpoint` and `token_endpoint` it shows. For an Epic site these are usually one host.
3. Add them to `TABBERHEALTH_CONNECT_HOSTS`, comma-separated, and restart TabberHealth. For the sandbox in step 4,
   add `fhir.epic.com`.

If a host is missing, TabberHealth names it when someone tries to connect. To let people find a hospital by name
instead of pasting its address, see [connections.md](connections.md#for-whoever-runs-the-server).

## 3. Register the app with Epic

1. Create a free account at [fhir.epic.com](https://fhir.epic.com). You accept Epic's developer terms yourself, as
   the developer of your household's app. Read them.
2. Go to **Build Apps → Create**.
3. **Application audience:** Patients.
4. **Incoming APIs:** tick every API in [the list below](#the-apis-to-tick). Check the list against this page
   before step 5, because Epic allows almost no changes afterwards.
5. **Redirect URI:** copy it from **Settings → Connections** in TabberHealth.
6. **Client type.** Choose one:
   - **Confidential, with Requires Persistent Access ticked.** TabberHealth can keep checking for months without
     anyone signing in again. Recommended.
   - **Public**, with no secret. Simpler, but Epic gives no way to renew access, so it ends about an hour after
     each sign-in. The first check works, and later ones ask for **Sign in again**.
7. Leave the FHIR version as R4. Save. Epic shows a **non-production client ID**, for its sandbox, and a
   **production client ID**, for real hospitals.

## 4. Try it on Epic's sandbox

In TabberHealth, enter the non-production client ID (step 6 below) and connect someone using the sandbox address,
`https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4`. Sign in as one of
[Epic's test patients](https://fhir.epic.com/Documentation?docId=testpatients). Their made-up results should come
in. If a kind of record is missing, Settings → Connections says which permission it needs.

## 5. Go live

1. In fhir.epic.com, mark the app **Ready for Production**.
2. Hospitals receive the client ID within about 12 hours. A patient-facing, read-only app is usually downloaded by
   hospitals automatically, but a hospital can choose not to.
3. **For a confidential app**, make a client secret for each hospital you'll connect, under **Build Apps → Review
   & Manage Downloads**, then that hospital. Each hospital has its own secret.

## 6. Turn it on in TabberHealth

A household admin opens **Settings → Connections**:

1. Turns on **Hospital records**.
2. Enters the **production client ID**. For a confidential app, TabberHealth asks for each hospital's secret the
   first time someone connects that hospital, and keeps it encrypted.

## 7. Connect a person

Whoever keeps a person's record opens **Settings → Connections**, finds that person, and presses **Connect a
health system**.

1. Find the hospital by name, or paste its FHIR address from step 2.
2. Sign in on the hospital's own MyChart page, as that person or as their proxy.
3. MyChart asks how long the access should last. Choose the longest it offers, to avoid signing in again.

The first check starts straight away. TabberHealth compares the name and birth date the hospital gives with the
person's. If they don't clearly fit, everything waits in Review until someone says whose it is. After that it
checks every 6, 12 or 24 hours, as the admin chooses. One person can connect as many hospitals as they use.

## The APIs to tick

Tick each one in its **R4** version. These are Epic's names as listed on
[open.epic](https://open.epic.com/Interface/FHIR) in November 2026. Epic offers many more variants of most of these,
so tick only the ones named here. TabberHealth only reads: tick nothing that says Create or Update.

### Needed

Without these, a connection brings nothing useful.

| Tick | What it brings |
|---|---|
| Patient.Read (Demographics) (R4) | The name and birth date, to check it's the right person |
| Patient.Search (Demographics) (R4) | The same |
| Observation.Read (Labs) (R4) | Lab results |
| Observation.Search (Labs) (R4) | The same |
| Observation.Read (Vital Signs) (R4) | Weight, height, heart rate, blood pressure, waist |
| Observation.Search (Vital Signs) (R4) | The same |
| Observation.Read (Social History) (R4) | Smoking status, the only part of social history kept |
| Observation.Search (Social History) (R4) | The same |
| DiagnosticReport.Read (Results) (R4) | Reports, including scan reports |
| DiagnosticReport.Search (Results) (R4) | The same |
| Binary.Read (Labs) (R4) | A lab report's PDF |
| Binary.Read (Radiology Results) (R4) | A scan report's PDF |
| Binary.Read (Clinical Notes) (R4) | A visit note's file |
| AllergyIntolerance.Read (Patient Chart) (R4) | Allergies |
| AllergyIntolerance.Search (Patient Chart) (R4) | The same |
| Condition.Read (Problems) (R4) | The problem list, kept as sensitive |
| Condition.Search (Problems) (R4) | The same |
| Immunization.Read (Patient Chart) (R4) | Vaccinations |
| Immunization.Search (Patient Chart) (R4) | The same |

### Recommended

Each adds one thing. A connection works without any of them, and says which ones it lacks.

| Tick | What it brings |
|---|---|
| Procedure.Read and .Search, the **Surgeries** variant (R4) | Surgical history, kept as sensitive |
| DocumentReference.Read (Clinical Notes) (R4) and .Search | Visit notes. Never sent to an AI outside the house |
| ServiceRequest.Read (Orders) (R4) and .Search; also the **Referral** variant if listed | Referrals: who referred whom, and when |
| MedicationRequest.Read (Signed Medication Order) (R4) and .Search | The hospital's medicine list, offered for you to accept or not |
| Appointment.Read (Appointments) (R4) and .Search | Upcoming appointments, offered as visits with a prep sheet |
| Coverage.Read (Patient Insurance Information) (R4) and .Search | The insurance the hospital has on file, offered as a card |
| FamilyMemberHistory.Read (R4) and .Search | Family history, without relatives' names |
| CarePlan.Read (Longitudinal) (R4) and .Search | The care plan |
| Goal.Read (Patient) (R4) and .Search | Goals |
| Device.Read (Implants) (R4) and .Search | Implants, which go on the emergency card |
| Organization.Read (Organizational Directory) (R4) | A clinic's name, where a record only links to it |
| Location.Read (Organizational Directory) (R4) | A place's name, the same way |

Two names here weren't confirmed in Epic's list when this was written: Procedure's surgeries variant and
ServiceRequest's referral variant. Look for the closest match. TabberHealth also asks for MedicationStatement, but
Epic lists no R4 version of it, so there's nothing to tick.

### Only with "Also ask who cared for them"

A household admin can turn this on under Hospital records in Settings → Connections. It's off by default.

| Tick | What it brings |
|---|---|
| Practitioner.Read (Organizational Directory) (R4) | A doctor's name, where a record only links to them |
| Encounter.Read (Patient Chart) (R4) and .Search | Who a visit was with, where, and which visit a note is from |
| CareTeam.Read (Longitudinal CareTeam) (R4) and .Search | The care team |

### Adding one later

Epic allows almost no changes once an app is Ready for Production. If it won't let you add an API, register a new
app with the full list and enter its client ID instead. A connection without a permission keeps working without
it, and Settings → Connections says what it lacks. Once the registration has it, each person presses **Sign in
again**.

## When something goes wrong

| What you see | What to do |
|---|---|
| "Not available on this server" | `TABBERHEALTH_CONNECT_HOSTS` is empty. Do step 2 |
| A host named as not allowed | Add that host to `TABBERHEALTH_CONNECT_HOSTS` and restart |
| Epic says the redirect address doesn't match | Copy it again from Settings → Connections, exactly, including `https://` |
| Epic says the app isn't found, or isn't authorised | The hospital hasn't received it yet. Wait 12 hours after step 5, or the hospital has turned it off |
| Connected, then **Sign in again** after an hour | It's a public app. Register a confidential one with persistent access |
| Waiting for you | The name or birth date at the hospital doesn't fit the person. Say whose it is in Review |
| A kind of record listed as missing | Add that API to the registration, then **Sign in again** |

Epic's own documentation: [registering an app](https://fhir.epic.com/Documentation?docId=epiconfhirrequestprocess),
[patient-facing apps](https://fhir.epic.com/Documentation?docId=patientfacingfhirapps) and
[OAuth](https://fhir.epic.com/Documentation?docId=oauth2).

What leaves the server, and every other detail of connections: [connections.md](connections.md).

---

Epic and MyChart are trademarks of Epic Systems Corporation. TabberHealth isn't affiliated with, sponsored by or
endorsed by Epic.
