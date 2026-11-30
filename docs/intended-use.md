# What TabberHealth is and isn't

Everyone who signs in to TabberHealth reads a short version of this once, and it
stays in Settings → About.

## What it's for

TabberHealth keeps a family's health records on the family's own server: lab
reports, medicines, readings, visits, notes and how people have been feeling.
It charts them over time, explains what the markers on a report are, and
helps people prepare questions for their doctor.

It is meant for people looking after their own and their family's records,
to understand and organise them and to talk to their doctor with better
information.

## What it isn't

- **Not a medical device and not a doctor.** TabberHealth does not diagnose,
  triage, or recommend treatment, and it is not intended for those purposes.
  It never tells anyone to start, stop or change a medicine or a dose.
- **Not a reader of scans.** TabberHealth keeps X-rays, MRIs and other scans,
  and copies what the radiologist wrote. It can also show a scan's own images,
  from a CD or the files an imaging centre sends, so a family can look at them
  with their doctor. Nothing in TabberHealth, and no AI, looks at what the
  images show: it doesn't say what a scan means or whether a finding is
  serious, and it has no tools for measuring or marking anything.
- **Not always right.** Reports can be misread by the built-in rules or by
  an AI, and AI answers can be mistaken. Values are shown for review before
  they count, and every number in an answer is checked against the record,
  but anything that matters should be checked against the original report
  and with a doctor.
- **Not an emergency service.** TabberHealth doesn't watch over anyone and
  doesn't send alerts about how someone is. When check-ins or the words of a
  question suggest someone is struggling or in danger, it shows help lines; it
  does not claim to detect a crisis and will miss many. In an emergency, call
  your local emergency number.

## How the features are kept within that

- **Ranges and flags** come from the lab's own report, or from typical
  reference ranges when a report has none, labelled "Lab range" or
  "Typical range". Typical ranges are for adults: for anyone under 18, only a
  range the lab printed is used, and with none the result says "No range". When
  a value is in a range labs treat as urgent, TabberHealth says so plainly and
  tells you to contact your doctor; it doesn't say what to do medically.
- **Ask** explains markers and how they moved, and when asked what could
  explain something, lists things a doctor might look at, framed as
  questions to take to them. It is told never to diagnose or to suggest
  starting, stopping or changing a medicine, and to end answers that touch
  on diagnosis or treatment by saying it is a question for the doctor.
- **Pattern notes** from check-ins are worked out in code, not by the AI.
  Each is an observation ("you logged leg cramps on 6 days since starting
  Atorvastatin; none before"), says patterns can be coincidence, comes with
  a question for the doctor, and only appears with enough data.
- **Visit prep** is labelled "for discussion with your doctor; not a
  diagnosis".
- **Paperwork**, when a household switches it on, is kept to be found again.
  Its words are read on the server only for search; it is never sent to an AI
  and never read for lab values.
- **Exercise**, when a household switches it on, shows what was logged and
  each week's total minutes. It sets no targets and doesn't say whether it is
  enough.
- **The scan viewer** says on screen that it is for looking at with your
  doctor and isn't for making a diagnosis. It shows the images as they are
  stored in the files, with brightness and contrast set by whoever is looking
  (CT presets such as "Bone" or "Lung" are only starting points for that).
  It isn't a medical image viewer of the kind radiologists use: images may be
  shown smaller to be quick on a phone, screens aren't calibrated, and some
  files' display settings are only approximated, so an image can look
  different here than at the hospital. The images and scan files never go to
  any AI, local or cloud; Ask only knows a scan by the words on its record,
  once a person has confirmed them.

## Who is responsible for what

TabberHealth is software a household runs itself. There is no TabberHealth service
and nobody else holds the records: whoever runs the server looks after it,
including updates and backups. If the household connects a cloud AI, what
is sent goes to that company under its own terms (with privacy mode on,
without who it's about; see [install.md](install.md#privacy-with-a-cloud-ai)).

TabberHealth is free software under the [GNU AGPL-3.0](../LICENSE), and comes
with no warranty, as sections 15 and 16 of the licence set out. The source
code for a running copy is linked from Settings → About (set
`TABBERHEALTH_SOURCE_URL` if you run a changed copy).
