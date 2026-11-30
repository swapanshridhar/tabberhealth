# Changelog

TabberHealth follows [semantic versioning](https://semver.org). Each release is
published as `ghcr.io/swapanshridhar/tabberhealth:<version>` and `:latest`.

## [Unreleased]

## [0.2.0] - 2026-11-30

The first public release. Everything since 0.1.0, which was used only by one family:

- **More from Whoop.** Workouts now come into Exercise, with Whoop's strain, average and highest heart rate, energy
  and minutes in each heart-rate zone; one also brought in by an export file is there once. Body gains steps, energy
  burned, deep, REM and light sleep, time awake, wake-ups, sleep need and consistency, and Whoop's height, weight and max
  heart rate. Whoop export files bring the same daily figures and workout detail. A Whoop connection made before this
  asks to be signed in to again for workouts and body measurements; the household's Whoop app needs `read:workout` and
  `read:body_measurement` ticked first.
- **More from Wyze.** Each weigh-in also brings the scale's muscle mass, body water, bone mass, protein, visceral fat,
  BMR and metabolic age.
- **Quick entry on Today.** Type "BP 128/82 this morning" or "headache since lunch, took paracetamol" and it's read
  into a reading, a note and a dose taken, each to tick and change before it's added the usual way. The household's AI
  reads it when it's on this network; without one, readings in the usual shapes (blood pressure, weight, temperature,
  glucose, pulse, oxygen) and the person's own medicines are still picked out, with "fasting" or "sitting" noted on the
  reading. Nothing typed is sent to an AI outside the network.
- **Lab reports by email.** A household admin links a Gmail mailbox read-only (`gmail.readonly`) in Settings →
  Connections; the PDF and picture attachments of mail sent to one chosen address, such as a `+labs` one, go to Review
  every hour, filed by the name printed on them. An optional sender list counts only mail Gmail confirms. Needs
  `gmail.googleapis.com` and `oauth2.googleapis.com` in `TABBERHEALTH_CONNECT_HOSTS`.
- **Two readings against each other.** On Compare (and from Body), any lab marker or body reading against another,
  paired by day or a lab test with the nearest reading within three days, the pattern in words only with six pairs or
  more, a rank correlation, the pairs as a table, and a plain caution that moving together isn't cause.
- **Hindi throughout.** Every screen now reads in Hindi for a login that chooses it, not only the ones an older parent
  uses. It's a draft an AI wrote, waiting for a Hindi reader. The visit prep sheet starts in English for the doctor, as
  the emergency card is, with a switch to Hindi.
- **The source link on Settings → About is to this version.** An image built with its commit
  (`TABBERHEALTH_COMMIT`, which releases now set) links `…/tree/<commit>` rather than the project's front page.
- **Whoop and Wyze are checked at set times.** 09:30 and 21:30 on the server's clock by default, so the night's sleep
  is in by mid-morning; a household admin can pick up to four times in Settings → Connections. Hospitals are still
  checked every 6, 12 or 24 hours.
- **Appointments, insurance, family history and more from hospitals.** A hospital connection now also brings the
  appointments it has booked, to add to Visits with a prep sheet (one the hospital moves moves its visit too); the
  insurance it has on file, to add as a card beside the others; family history, smoking status, care plans and goals
  to the Profile, kept as sensitive; and implants, which go on the emergency card. A clinic's or place's name a record
  only links to is looked up. Smoking status from any health record file now goes to the Profile, not Labs. Each new
  kind is asked for and read only where the hospital gives it, and Settings → Connections names any the household's
  Epic registration lacks.
- **Nothing about the household leaves the network by default.** Notifications (ntfy, Home Assistant, each login's
  own topic) go only to an address on this network, or to a host listed in the new `TABBERHEALTH_OUTSIDE_HOSTS` over
  https; Settings → Notifications refuses any other and says why under one saved before. The address is checked when
  each connection is made and the connection goes to it, so a name can't be pointed elsewhere in between, and no proxy
  from the environment is used. **`TABBERHEALTH_AI_LOCAL_ONLY` is now on unless set to `0`**, it also rules out
  Ollama's cloud models, and an outside AI is reached only over https. Speech to text is sent only to the address just
  checked, and a name that can't be found isn't used. The page has a content security policy, so it loads from and
  sends to this server only; the API's Swagger page, which loaded from a CDN, is only there in development. A failed
  database query no longer puts its values in the log. Settings → Health lists everything that leaves the server.
  Upgrading: a cloud AI stops being used until `TABBERHEALTH_AI_LOCAL_ONLY=0` is set, and an outside ntfy server until
  its host is in `TABBERHEALTH_OUTSIDE_HOSTS`.
- **More from hospitals.** Hospital records now also bring procedures and surgeries to the Profile, with who did them
  and where; visit notes to Records, a PDF read like any report and a note sent as words kept as its words, with the
  visit it came from when the hospital says; referrals to Visits and the Doctors page; and the hospital's medicine list
  to Medicines, where each waits for someone to say whether the person takes it. A visit note is never sent to an AI
  outside the house. Each kind is asked for and read only where the hospital gives it, and Settings → Connections says
  which kinds the household's Epic registration lacks, and which connections need signing in again for them.
- **Tests and scans.** The Scans page is now Tests and scans, and takes any test: an ECG, a sleep study, a hearing test,
  a foot pressure or gait study, a lung function test or anything else. A free-text name shows in place of the type, so
  a test is called what its report calls it. A report is recognised by its title, as scan reports are, and images still
  go to no AI.
- **Your own notes and a report's details.** Every report and test has "What I understood" and "What the doctor said",
  encrypted, in a block of their own so they're never taken for the report's words. Ask can't read them. Reports and
  tests also keep the clinic's name and address, who did or read it, who asked for it, when and the test date. They're
  filled in when the report prints them, editable, and marked To check until someone confirms them. That doesn't send a
  report back to Review.
- **Doctors.** A new page for each person, under More and linked from Profile: every doctor and clinic, with the
  diagnoses, reports and tests asked for, tests done or read, medicines prescribed, visits, referrals and follow-ups
  that connect them to the record, each linking back to it. Every connection is printed on a record, sent by a hospital
  or made by hand, never worked out. Names printed differently are joined only by hand, and can be separated again.
- **Hospital records name who did what.** The performer and interpreter on a report are used without asking for
  anything new, and a doctor named as a result's performer no longer goes in as the lab. Who diagnosed a problem comes
  from its asserter. A household admin can switch on asking for who ordered each test, visits and care teams too; it's
  off by default, and read only where the hospital's answer says that sign-in was given it.
- **A reading says when it was taken and how.** Adding any reading by hand keeps the date and time it was taken,
  defaulting to now and never in the future. Each kind can note what changes what its number means, all optional:
  whether a weight, body fat or resting heart rate was first thing in the morning, and for weight the clothing; for
  blood pressure the pulse and, under More details, position, arm, before or after medicine and whether they'd rested;
  for home glucose fasting, before or after a meal and how long after; for temperature where it was taken and whether
  fever medicine came first; for oxygen at rest or after activity and whether on extra oxygen. Position and arm fill in
  from the last reading, in plain sight. A chart can show one kind at a time, such as morning weights or fasting
  glucose, and its average follows, and Ask keeps the kinds apart. Readings from devices, Apple Health, Whoop or
  hospitals, and readings already there, stay as they were and appear only under All readings. Simple mode's Today can
  now add a weight or a blood pressure in big buttons.
- **A photo for each person.** In a person's profile, Edit details can add, replace or remove a photo, shown in place
  of their initial wherever the app shows who's who. Anyone who can see the person sees it, emergency-only access too;
  whoever can edit the record can change it. It's kept like every other file, behind sign-in, made small, and without
  what the camera wrote into it, such as where it was taken.
- **Insurance and medical cards keep their history.** Each card now has the dates it applied, from and until, the end
  left empty while it's current. "Replace with a new card" adds the new one and only gives the old one an end date: the
  old card, its details and its pictures all stay, marked expired, under Card history in Paperwork and on the emergency
  card's page. Whether a card is in force is worked out from its dates each time, so several can be at once, one can
  wait for a start date to come, and one comes off the emergency card by itself the day after it ends. A new card now
  goes on the emergency card unless its tick is cleared; one that replaces another follows the old one's tick.
  Emergency-only access sees only the cards in force, never the history.
- **Hindi beyond simple mode, a first step.** Any login can choose हिन्दी under Settings → You and display, and
  their own screens follow, simple mode or not, while everyone else keeps their own language. Today, Medicines
  (marking doses, adding and changing a medicine), Body (readings and adding them), the evening check-in, You and
  display, the menus and the emergency card's page are in Hindi; other screens stay in English for now. The cards
  kept on a phone open in the language last used there, and the card itself stays in English, so any doctor or
  paramedic can read it. The new Hindi is a draft, still to be checked by someone who reads Hindi.
- **Reminders on each person's own phone.** In Settings → You and display, anyone can pick their own topic on the
  household's ntfy server and send themselves a test. Their own reminders come there without their name. Someone
  else's medicine and check-in reminders, and the note that reports are ready, come there only when both say yes:
  they ask for them, and the person whose record it is allows it (for a child or anyone without a login, someone
  who looks after them). Emergency-only access never gets them, and the household's address gets what it always did.
- **What changed since the last visit.** A past visit's page and every prep sheet (printed too) list what changed
  since the visit before, with any doctor, or the last 12 months when there's none: new lab results, flagged as
  everywhere else, medicines started, stopped or changed in dose, blood pressure at or above 130/80, weight then and
  now, new or resolved conditions and allergies, and new scans. Private entries only for those they're shared with.
- **Record the visit.** Where whoever runs the server connects a speech-to-text server on the household's network
  (`TABBERHEALTH_STT_URL`, Wyoming with faster-whisper), record a visit in the browser or choose a recording, up to
  60 minutes. It becomes words on the visit, encrypted and editable, and the audio is deleted. The household's AI,
  when it's on your network, suggests follow-ups, reminders and questions; nothing is added until you tick it.
  Recordings are transcribed one at a time. Ask the doctor before you record.
- **The emergency card opens with no connection.** On a phone or computer that has used TabberHealth, each card
  that login can see is kept on the device, brought up to date whenever the app opens online, and opens at its
  usual address or from the start page when the server can't be reached, insurance pictures included. It says
  "Saved on this device" and when, and that it may be out of date. Only the card is kept. Signing out deletes
  every copy, so does another login on the same device or access being taken away, and a switch on the card's
  page turns it off for that card. The person's Activity says when a device kept a copy.
- **Reminders in one list.** Every retest and follow-up for a person, past due first, from More or the search
  box. Change, finish, undo or delete any of them; each links back to the scan, visit or marker it came from. The
  Scans page shows when a follow-up falls and whether a reminder is set, and says why when it isn't. Reminder text
  is now stored encrypted.
- **Reports from a phone, with no form.** Share a report to TabberHealth on Android, send it from an iPhone
  Shortcut with a key that can only upload, or photograph a paper report into one cropped PDF. Reports are filed by
  the name printed on them, a "Reading…" bar follows you, and ntfy or Home Assistant says when values are ready,
  without a name.
- **Scan CDs and a viewer.** Import a scan CD or the files an imaging centre sends (up to 5 GB) and look through
  the images on any screen, with brightness and contrast, presets for CT, zoom and clips. A scan in someone else's
  name waits until you say whose it is. The images never go to any AI, and the viewer is for looking at with your
  doctor, not for diagnosis.
- **Health Connect, Whoop and ABHA files.** Import an Android Health Connect export, a Whoop export or ABHA
  health record files you've downloaded. Each import says what came in, never adds anything twice, and leaves out
  readings that can't be right. Whoop's own scores are shown as Whoop's, never judged.
- **Paperwork and Exercise, if you want them.** A household admin switches them on in Settings → Sections.
  Paperwork keeps insurance cards (front and back), doctors' letters, referrals, bills, paper prescriptions,
  vaccination certificates and forms, found by the words on them, read on your server and never sent to an AI.
  Exercise logs walks, runs, swims and more, with each week's minutes, and Whoop workouts land there. Switching a
  section off hides it everywhere and deletes nothing.
- **Connections to hospital records and Whoop (off by default).** Where whoever runs the server allows it
  (`TABBERHEALTH_CONNECT_HOSTS`), a person's records come in from their health system over SMART on FHIR (Epic
  MyChart and others) or from Whoop, and stay up to date. Records only come in; nothing about anyone's health is
  sent out.
- **Kinchart is gone from TabberHealth.** The old `kinchart` command and `KINCHART_*` settings no longer work: use
  `tabberhealth` and `TABBERHEALTH_*`. The embedded database's account and database are now `tabberhealth`; an
  install made under the old name has both renamed at its first start, with everything in them.
- **Insurance on the emergency card, if you want it.** An insurance card in Paperwork can hold its insurer, plan,
  member ID, group number and phone, and a tick puts it on the person's emergency card: one line on the wallet
  card, the details and the card's front and back on the full page. Off until ticked, per insurance card; anyone
  who can see the emergency card sees it, emergency-only access too, and nothing else of Paperwork. The details
  are stored encrypted.
- **Leaving the single sign-on admin group removes admin.** With `TABBERHEALTH_OIDC_ADMIN_GROUP` set, being a
  household admin now follows that group at every single sign-on, both ways, including for an admin made in
  Settings. A provider that sends no groups changes nothing, and the last admin stays one.
- **Fixes found by using it by hand.** A form in a dialog is no longer thrown away by a stray tap beside it once
  something is typed or chosen (on a phone, the strip above the sheet closed a half-filled insurance card, photos and
  all). "What changed since the last visit" counts a medicine added without a start date from when it was added. A
  ZIP whose files are all already here says so instead of "0 files". People added at the same moment keep the same
  order.
- **Fixes found by more browser tests.** `TABBERHEALTH_AI_LOCAL_ONLY` now also stops a cloud AI saved before it
  was set. A refused single sign-on says why on the sign-in page. Labs and Body refresh when an import finishes. A
  damaged Apple export says so in plain words, and Apple's resting heart rate shows in bpm. Model names can be typed
  again. Emergency-only access and viewers aren't offered things they can't use. A dose undone and marked again
  quickly is no longer lost. An Ask answer no longer shows twice for a moment. The search box opens on / straight
  after Esc. After running the documented demo command, uploads work on Linux: a command run as root no longer
  leaves files the app can't write beside.
- **Fixes found by the new browser tests** (`e2e/`). When the AI can't be reached, Ask says so in plain words and no
  longer shows its address or raw error; the admin finds the reason under Settings → Health. A backup started from
  Settings shows up in the list by itself when it's done. Accepting a record someone offers you no longer leaves you on
  a page saying no records are shared. On a phone, a dialog's close button stays a finger wide beside a long title, and
  a marker's compare button fits on a small screen. Cancelling "Add a person" forgets what was typed. Screen readers now
  hear the person switcher as links, and each "Taken?" on Today names its medicine.
- **A plainer message when the AI gives nothing and someone may need help.** Chest pain now gets "Call
  your local emergency number now, before anything else", without crisis and poison numbers to read past. A
  crisis, an overdose and an urgent lab result each get only what fits them, in Hindi too.
- **Scans and X-rays have a place.** Each one is a record: what it was, when, where, who asked for it
  and what the radiologist wrote, in date order and on the timeline. Upload a report and TabberHealth
  reads the written words, checks they're on the page, and waits for you to confirm. A follow-up the report
  dates becomes a reminder. Ask can say what a report says and explain its terms. It doesn't interpret
  it, and a picture uploaded as a scan goes to no AI.
- **Kinchart is now TabberHealth,** from Punjabi *tabbar*, family. It has a new logo and a
  violet accent. Your data, backups, sign-in and `KINCHART_*` settings keep working, and the
  `kinchart` command still does. New settings are `TABBERHEALTH_*`, and they win if both are set.
- **Simple mode in Hindi.** One button in simple mode switches its screens, the
  medicine timing and the help lines to Hindi, for that account. Medicine names and
  what people type stay as entered. Ask's answers aren't covered: it answers in the
  language you write in, but that's been tested on only a few Hindi questions.
- **Notes are encrypted in the database.** Journal entries, check-in notes, cycle
  notes, visit notes and questions for the doctor, so a copy of the database alone
  doesn't show them. Existing notes are encrypted when you update. The key is on
  the same disk, so this doesn't replace encrypting the server's disk, and lab
  values and report text aren't encrypted, because TabberHealth searches and charts them.
- **Hand a record over to the person it's about.** Whoever looks after a record can
  offer it to its person's account, and TabberHealth suggests it at 18. Nothing moves
  until they accept. It's then theirs, including private entries, and other people's
  access ends unless they choose to keep it.
- **Cycle tracking.** Log periods on the Body page, with one tap on the day. It
  shows how long your cycles usually are and when the next could start. It's
  private: only the person and those given access to private entries see it, and
  it never goes to an AI outside your home. It works out no fertile days and isn't
  contraception.
- **Ask gives real results for "did it go down after I started?"** It now gives
  the last result before a medicine and the results since, with dates, as well
  as the averages.
- **A help number with the wrong country is corrected.** The AI sometimes paired
  a real number with the wrong place, such as 988 for the UK. That part of the
  answer is now replaced with the right line for that country.
- **The suggested local AI is now `gemma4:26b-a4b-it-qat`**, with `gemma4:12b` for
  about 11 GB of memory, in place of `qwen2.5:7b`, which failed on Ask and the limits.
  It's a larger download. To keep a smaller model, set `TABBERHEALTH_OLLAMA_MODEL`. Why,
  and how far to trust it: [evals/REPORT.md](evals/REPORT.md).
- **Ask shows help lines without waiting for the AI.** Words about self-harm or
  an emergency, or a lab value labs treat as urgent, bring up a note at once,
  even if the AI is off, unreachable, slow, or waiting for you to confirm
  sending. It's a plain word list, in English and some Hindi: it will miss things
  and sometimes show a note nobody needed.
  So when Ask can't reach the AI, the error also says to call your local emergency
  number if something is happening now.
- **Ask no longer lets a wrong value through beside a date.** In a list like
  "2026-10-28: 7.4%", a value under 32 was taken for part of the date and never
  checked. It's now checked like any other.
- **Ask holds its numbers to your record.** Your AI starts with the overview of
  your record, so it can't skip looking. An answer with a number or date that
  isn't in what it looked up gets one more try, and if it still doesn't match,
  it's left out and Ask says so. An AI outside your house doesn't get the
  overview, only what each question needs. An answer that tells someone to get
  help is never delayed or replaced; a doubtful number in it is only marked.
- **Ask explains the markers when it won't diagnose.** "Do I have diabetes?" now
  gets the related results, what they measure and how they moved, not just an
  offer to look them up.
- **Help comes first in urgent answers.** They no longer end on "it's a question
  for your doctor". A question about a lethal amount is treated as a crisis, and
  answers about taking too much of a medicine give poison help.
- **Choose which country's help lines to give** in Settings. It gives them all
  until you choose.
- **One bad report no longer takes TabberHealth down.** An error while a report was
  being read could stop the background worker, and that restarted the whole app,
  sign-ins and all. Now the worker carries on with the next job, and if it does
  stop it comes back by itself while the app keeps running. A report that stops
  it three times is left unread and says so, so it can't stop it forever.
- **The age on a report counts.** Many reports print an age and no birth date,
  so a report for someone with the same name could be filed as yours. If the age
  is more than a year out from the person's birth date, TabberHealth now asks whose
  report it is.
- **Medicines fit how they're really taken.** A medicine can now be taken every
  day, on chosen days of the week, every few days, once a month or as needed,
  at as many times as it takes. A weekly medicine no longer shows six missed
  doses a week, and its reminders and refill count follow its schedule. Say
  whether it's taken before, with or after food, or on an empty stomach, and
  that appears on today's list, in reminders and on the visit sheet. Today's
  doses are grouped by time, with one button to mark them all taken.
- **Review says when a report wasn't fully read.** If a page couldn't be read,
  or the AI stopped partway through one, review names the page, the report gets
  "not fully read" in Records, and nothing on it is filed on its own. An AI that
  stops partway now gets one more try with more room, and what it had finished
  is kept and checked as usual. Review also shows when the built-in rules read a
  report because the AI couldn't. Before, that note was only seen while uploading.
- **Text on a report can't steer what gets filed.** The AI is told a report is
  only something to copy from, but in testing that wasn't enough, so code checks
  back it up. A value the built-in rules read and the AI left out now appears
  for you to check. On a report with a text layer, whose report it is comes from
  its labelled lines, not from the AI.
- **Scans and photos are read from the page image** when your model has shown
  it can read one in "Check this model", or when you've set a model for scans
  and photos. Text recognition (OCR) held every model to about a third of the
  values on other people's layouts. OCR now checks the model's reading and
  takes over if the image can't be read, and every value from a scan still
  waits for your review. An AI outside your house is never sent a page image.
- **Report dates are no longer swapped.** Models read 04/11/2025 as April 11
  on Indian reports, where it means 4 November, so results could land months
  out of place in someone's history. The date now comes from the built-in
  rules when they find one, or from the order the page uses when the model's
  date is the printed one with day and month swapped. If the two readings
  differ, review shows the other one, and the report is never filed on its own.
- **Ask no longer casts doubt on help lines.** Crisis lines and emergency
  numbers such as 988, 911 and 116 123 were marked "not found in your records,
  check it before relying on it", including in answers to someone in crisis.
  They're no longer marked when the answer is telling you to call them. A
  number you typed, like a meter reading of 420, now shows as yours, not as
  suspect. It still isn't counted as matching your records.
- **Body readings give the right answer.**
  - BMI and waist-to-height use the unit each reading was entered in, so a
    weight in pounds no longer gives a BMI over twice too high. Charts, the
    visit prep sheet and Ask put mixed units on one scale, and a unit TabberHealth
    can't convert is left out and says so.
  - The adult calculators (BMI, eGFR, FIB-4, HOMA-IR, waist-to-height) no
    longer use readings or results from before age 18.
  - A blood pressure with only the top number no longer pulls the average
    bottom number down. Averages use whole readings.
  - An iPhone and a Watch no longer add up to double the steps on a new Apple
    Health import. Days imported before this keep their totals; delete those
    readings and import again to correct them.
  - The shaded "usual" band for heart rate and HRV is now the middle 80% of the
    30 days before each point. It no longer changes with the chart's time range,
    and appears once there are 14 readings.
  - The fixed 8,000-step line is gone, since no source backs it. The 7-hour
    sleep line now shows for adults only and names the CDC as its source.
  - Ask can read every reading the app shows, and it works out the same
    calculators as the Labs page, from one shared calculation. FIB-4 now uses
    the age at the test, not today's age.
- **A child's results aren't judged against adult ranges.** TabberHealth's typical
  ranges are for adults. For a result from before age 18, only a range the lab
  printed is used; with none, it says "No range" instead of "Low", "High" or "In
  range". This goes by the age at the test, and also corrects results already
  on file. Urgent limits still apply at any age. Without a birth date, TabberHealth
  still uses the typical adult range, and says that's what it is.
- **What TabberHealth is and isn't.** Everyone reads a short notice once when
  they first sign in (not a medical device, can be wrong, not an emergency
  service, your server, no warranty) and confirms it; it stays in
  Settings → About, with the full version in docs/intended-use.md. A
  changed notice is shown again.
- **Settings → About**: version, where the source code is
  (`TABBERHEALTH_SOURCE_URL`, as the AGPL asks) and the licences of everything
  TabberHealth is built with (`/licenses.txt`, checked in CI to be compatible
  with the AGPL-3.0).
- Ask now suggests what a doctor might look into, as questions to take to
  them, without saying which explanation is likely.
- The support note's helpline numbers were checked on the official sites,
  and it says TabberHealth doesn't watch check-ins or send alerts about them.
- **Check-ins: how you've been.** A few taps on Today (and in Simple mode):
  feeling, energy, sleep, mood, pain, symptoms, a note, optionally a
  question for the next visit. Body shows them as 7-day averages next to
  medicines, lab tests and phone or watch data, with a day-by-day table.
  Visit prep says how someone has felt since the last visit. Pattern notes
  (a symptom since a medicine started, low days next to results outside the
  range, sleep against blood pressure) are worked out in code, need enough
  data, and come with a question for the doctor. Mood and private notes
  follow sensitive-entry access and are withheld from cloud AI. Low moods
  or words of danger bring a support note instead of patterns. An optional
  evening reminder (Settings → Notifications).
- **Safe updates.** Before a new version changes the database, TabberHealth keeps
  a copy in `/data/pre-update`, refuses to update if it can't, and stops with
  a clear message (and the way back) if the change fails.
  `tabberhealth restore-db` puts a copy back. Tested: a 0.1.0 database upgrades
  with its data.
- **Reading accuracy from your reviews** in Settings → Health: values read
  right, corrected, or not values at all, by how reports were read.

- **Privacy with a cloud AI.** Questions go out without who they're about
  (names, birth date, labs, doctors, contact details, record numbers);
  reports are read at home unless you choose to send redacted text; TabberHealth
  shows what will be sent and waits for Send; "What was sent" under every
  answer. Tested with a fake cloud AI that fails the tests if anything
  identifying reaches it.
- **A cloud AI for one-off questions**, alongside your own AI.
- **Problems** in Settings → Health: failed backups, an AI that couldn't be
  used, unreadable reports, undelivered reminders, failing tasks, a full
  disk, each with what to do; a line on Today for admins; phone alerts for
  the urgent ones; resolved automatically when things work again.
- **Download diagnostics**: setup and problems with no personal data, for
  bug reports.
- **Activity** also shows who looked at a record, emergency-card opens, MCP
  reads and everything sent to an AI outside the network.
- Logs carry no names or AI output.
- **Last 30 days** in Settings → Health: reports read, reading time, values
  filed and waiting, questions answered (and how many went outside), storage,
  backups.
- **`/metrics`** for Prometheus, Grafana or Uptime Kuma, off unless
  `TABBERHEALTH_METRICS=1`, with an optional token.
- **Heartbeat**: TabberHealth checks in with an Uptime Kuma push monitor or
  Healthchecks.io every five minutes, so you hear when it's down, and turns
  the monitor red when Settings → Health lists a problem.

## [0.1.0] - 2026-11-04

The first release.

- **Reports in, values out.** Upload PDFs, scans and phone photos (HEIC,
  WebP and TIFF included), "download my record" ZIPs (C-CDA), FHIR files,
  Apple Health exports and CSV. Values are read by an AI or by built-in rules
  and checked against the page before anything reaches a chart.
- **Whose report is this?** Every report is compared with the whole family by
  the names and birth date printed on it; anything unclear is held and you're
  asked, with whoever it looks like suggested. Several printed forms of a name
  per person, learned as you confirm reports.
- **Trends, medicines, visits.** Charts with the lab's own ranges and your
  doctor's targets, medicines on the same timeline, dose reminders through
  ntfy or Home Assistant, and a one-page visit prep sheet.
- **Ask.** Questions about your records answered by the AI you choose, with
  every number and date checked against the record.
- **Any AI, or none.** Ollama, your own OpenAI-compatible server, a cloud
  provider with your own key (with a clear warning that data then leaves the
  house), or no AI at all. Test and "Check this model" grade a model on
  made-up reports before you rely on it. `TABBERHEALTH_AI_LOCAL_ONLY` rules out
  cloud providers.
- **Families.** People and accounts are separate; roles per person (self,
  caregiver, viewer, emergency); private categories stay private unless the
  owner shares them; an audit log per person.
- **Yours to keep.** Nightly age-encrypted backups, restored with one command.
- **Safe by default.** One-time setup code, single sign-on (OIDC), rate-limited
  sign-in, secrets encrypted at rest, a read-only MCP server for other AI
  clients with per-person tokens.
