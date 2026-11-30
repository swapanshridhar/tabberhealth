# Where your records come from

TabberHealth reads files you already have the right to download: you
download, TabberHealth reads. Where the server allows it, it can also keep
someone's hospital records and Whoop data up to date by itself, through a
connection they sign in to (below).

## Lab reports (any lab, any country)

PDF from the lab's email, WhatsApp or portal, a scan, or a phone photo.

- **The PDF has a text layer** (most portal PDFs): it is read directly.
- **It is a scan or photo:** local OCR (Tesseract) reads it, or a
  vision-capable model if one is configured.
- **Every value is checked in code**, and anything doubtful waits for you.
- **US and Indian conventions** are both handled: mg/dL and mmol/L,
  platelets in lakhs/cumm, HbA1c in % and mmol/mol, and the common Indian
  names ("S. Ferritin", "TLC").

## Epic MyChart (most large US health systems)

1. In MyChart: **Menu → Sharing Hub → Download My Record** (some systems
   call it "Download summary" or "Health summary").
2. Upload the ZIP. It contains C-CDA documents (an `IHE_XDM` folder).
3. TabberHealth reads the coded results (LOINC) and vitals directly. No AI is
   needed; values arrive auto-checked.

Results you see in the portal aren't always in the summary ZIP. Save those
as PDFs and upload them too. Under US law you can also request a full
electronic health information export.

### Or connect it (SMART on FHIR)

Instead of downloading, someone who keeps a person's record can connect
their health system in **Settings → Connections**:

1. Paste the health system's FHIR address. Epic lists them at
   open.epic.com.
2. Sign in on the health system's own page.

TabberHealth then brings in lab results, readings, reports, allergies,
problems, vaccinations, procedures, visit notes and referrals, offers the
hospital's medicine list to say yes or no to, and checks for new ones every
few hours. Records only come in.

This works with any health system that supports SMART on FHIR, not only
Epic. It is off unless whoever runs the server allows it, and the household
registers the app with Epic itself. Every step, and the exact permissions to
tick: [epic.md](epic.md). Exactly what leaves the server:
[connections.md](connections.md).

## Quest and Labcorp

Download each result as a PDF from MyQuest or Labcorp Patient. Both also feed
Apple Health Records on iPhone (below).

## iPhone: Apple Health

1. Health app → your picture → **Export All Health Data**.
2. Upload the ZIP.

TabberHealth imports:
- **Clinical records** (FHIR) that Apple Health pulled from your hospitals
  and labs;
- **Weight, blood pressure, resting heart rate, HRV and waist** readings;
- **Daily step totals.**

## Android: Health Connect

Android 14 and later can export everything Health Connect holds as a ZIP.
Google's help page gives the way in (Settings, search for Health Connect):

1. **Manage data → Backup and restore → Scheduled export.** Turn it on, pick
   how often, and choose where it goes (a cloud storage app).
2. When a file called "Health Connect.zip" appears there, download it and
   upload it. The ZIP or the database inside it both work.

Source: [Back up and restore your Health Connect data](https://support.google.com/android/answer/15323271).
Menu names can differ between phone makers.

TabberHealth imports:
- **Weight, height, body fat, blood pressure, resting heart rate, heart rate
  variability, blood glucose and oxygen** readings, each at its own time;
- **Steps and sleep as one figure a day**, on your own day where you were.
  When a phone and a watch both counted, the day's figure is the one that
  counted most. Sleep counts only the stages marked asleep.
- When a sensor wrote many readings a day (a glucose sensor, overnight oxygen),
  that day becomes **one daily average**, and the import's note says so.

All-day heart rate samples are counted and left out: they aren't resting
heart rate, and an average of them would look as if it were. Other kinds of
data in the file (exercise, distance and so on) are named in the note.

Android has no built-in hospital-records feature like Apple's, so for lab
results use the portal downloads.

## Whoop

Whoop emails a ZIP of CSV files. In the Whoop app it's under **More → App
Settings → Data Export** on iPhone and **More → Data Export** on Android,
then **Create Export**; the link in the email expires. Whoop's own help
pages weren't readable when this was written, so this path is from
[a third party's notes](https://github.com/Stebandido77/whoop-lab/blob/main/docs/formato-export-whoop.md)
and may change. Upload the ZIP, or `physiological_cycles.csv` on its own.

TabberHealth imports, one figure a day on the day you woke:
- **Whoop recovery, Whoop strain and Whoop sleep performance.** These are
  Whoop's own scores. They're shown as Whoop's, never compared with a normal
  range, and never flagged;
- **Heart rate variability, resting heart rate, breathing rate, skin
  temperature, blood oxygen, steps and energy burned;**
- **Sleep:** hours asleep; deep, REM and light sleep; time awake in bed;
  wake-ups; sleep need; sleep efficiency and consistency;
- **Workouts**, into Exercise: what it was (Whoop's activity names become
  walk, run, cycle, swim, strength, yoga or sport, and anything else "other"),
  the day, the minutes and the distance when the file gives one, with Whoop's
  strain, average and highest heart rate, energy and minutes in each
  heart-rate zone. Each is known
  by its start time, so importing the same export again adds none twice. If
  Exercise is switched off they're kept, and shown once it's on (Settings →
  Sections). Whoop's strain isn't how hard it felt, so effort is left empty.

Whoop publishes no list of its columns, so a column TabberHealth doesn't
recognise, or one in a unit it doesn't know, is named in the import's note
and not read. **Journal answers are private: they're left out, and removed
from the copy of the file TabberHealth keeps.**

## India: ABHA health records

TabberHealth imports **ABHA health record files you've downloaded**, for
example from your ABHA app or a hospital's patient app. It does not connect
to the ABHA network (ABDM) itself: that needs an organisation registered
with the National Health Authority, and TabberHealth is software you run at
home.

These files are FHIR document bundles in the shape
[NRCES](https://www.nrces.in/ndhm/fhir/r4/StructureDefinition-DocumentBundle-examples.html)
describes. Upload the JSON file (or a ZIP of several). TabberHealth reads:
- **Lab results** by their LOINC code or their name;
- **Weight, height, blood pressure, heart rate, oxygen, breathing rate and
  temperature**, coded in LOINC or SNOMED;
- **Vaccinations**, into the profile;
- **The PDF of the report**, when there is one: it's read like any report you
  add, once, however many times the file carries it.

**Medicines** in a prescription are listed in the import's note and not
added on their own, so an old prescription doesn't look like a medicine
being taken. If the name on the record isn't the person you chose,
nothing is filed until you say whose it is.

## Scan CDs and downloads (X-ray, CT, MRI, ultrasound)

Imaging centres hand scans over on a CD or DVD, or as a download. Either way
they are DICOM files: often a `DICOMDIR` file and folders of files with odd
names or no extension at all. TabberHealth finds the scans inside by their
contents, so the names don't matter.

1. On a computer, open the CD. You don't need the viewer program on it.
2. In TabberHealth: **Tests and scans → Import a CD**. Choose the CD's whole folder
   (**Choose a folder**, or drop the folder on the box), or a ZIP of it, or
   the files the imaging centre sent. On a phone, choose a ZIP or the files.
3. Keep the page open while it's sent. Reading then carries on by itself, and
   the Tests and scans page shows what was found: the type of scan, part of the body,
   date, and how many series and images.

- **One import can be up to 5 GB**, which a DVD fits. Larger, import one disc
  or folder at a time. (Whoever runs the server can change this with
  `TABBERHEALTH_SCAN_IMPORT_MAX_BYTES`.) Files are sent in pieces of 16 MB, so
  a reverse proxy's upload limit isn't a problem, and a phone that drops off
  the Wi-Fi carries on where it stopped.
- **Importing the same disc twice adds nothing.** Images already on file are
  recognised.
- **The name in the files is checked** like the name on a report. If it
  doesn't fit, the scan waits on the Tests and scans page for you to say whose it is,
  and nobody can open it until you do.
- **Images join the scan already on the record** when it's clearly the same
  one: the same day and type, and no other part of the body named. Otherwise
  they get a record of their own, for you to check. Upload the radiologist's
  written report too: its words are copied for you to check, as with any
  report.
- **Some files are left out, with a note saying so**: written reports and
  other files saved without images, files that are damaged, and the viewer
  program and other files on the disc.
- Scan files take room: a CT can be hundreds of MB. They're in the nightly
  backup like everything else, so check the backup folder has space. A
  backup with a passphrase is limited to about 1.5 GB; TabberHealth says so
  when your files pass that, and an age key has no limit.
- The images and scan files never go to any AI.

Most discs open: uncompressed images, JPEG (including the lossless kind most
CT and MRI discs use), JPEG-LS, JPEG 2000 and RLE, black-and-white or colour,
single images or clips. An image that can't be opened says so, and the rest
of the scan still opens.

## Whoop

Connect Whoop in **Settings → Connections** to bring in the same as the
export, and height, weight and max heart rate, twice a day. A workout that
arrives both ways is kept once.

This is off unless the server allows it and the household registers an app
with Whoop: see [connections.md](connections.md).

## FHIR files

Any FHIR R4 Bundle or Observation JSON: lab Observations and vital signs.

## Adding the same file twice

Nothing is counted twice. The same file is refused; a later export that
overlaps an earlier one adds only what's new, and a day's steps or score
from a newer export of the same app replaces the older one. A reading that
can't be right (a heart rate of 900, a weight of 0) is left out and
counted. After each import, its page in Records says what came in, how
many of each kind, from when to when, and what was left out.

## CSV

Columns: `date, test, value, unit, range` (headers are flexible). Useful when
moving from a spreadsheet or another app.

## Coming later

- Connecting to India's ABHA network directly (needs a registered organisation)
- Workouts from Health Connect
- Bringing papers in from Paperless-ngx, and workouts from wger, into the
  Paperwork and Exercise sections (Settings → Sections)

## Reports from different countries

TabberHealth doesn't ask which country a report is from, and a person's
reports can come from more than one. Each result is placed by what it says:
its official code if it has one, then its name, then its unit where a name
alone could mean two tests. US and Indian names and units are all known
together (SGOT and AST, `M/uL` and `mill/cumm`, `g/dL` and `gm%`).

The range printed with a result always judges it. The catalog's own typical
ranges are used only when a report prints none, and many tests have none
there on purpose. Dates that could be read either way are read in the order
the page uses, and a record's coded dates aren't ambiguous at all.

## Tests and scans that are photographed

A printed report is read even when it's a photo or a scan of the paper, as long
as it says something a report says: a labelled date, clinic or doctor, the name
of a test, or labelled figures. The date, type of test, clinic and doctor are
filled in for you to check, the printed words are kept, and figures like a foot
pressure study's stay with that test instead of going to Labs.

A film or any dark picture is never read, and pictures never go to an AI. What
wasn't found is listed on the card, and every field can be filled in by hand.

