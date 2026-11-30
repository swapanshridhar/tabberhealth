# Adding reports from a phone

Most reports arrive on a phone: a PDF on WhatsApp, an email attachment, or a
sheet of paper. Getting them into TabberHealth should take a tap or two, with no
form. The name and birth date printed on the report say whose it is, and the
collection date says when. You still check every value before it joins the
charts.

Phones need TabberHealth at an [HTTPS address](install.md#https) to install it
as an app, share to it, or use its camera.

## Android: share to TabberHealth

1. Open TabberHealth in Chrome and choose **Add to Home screen** or **Install
   app** from the browser's menu.
2. In WhatsApp or your email, share the report and choose **TabberHealth**.

It takes PDFs and photos. A TabberHealth installed before this feature gains the
Share entry when Chrome refreshes it, which can take a few days; removing and
adding it again is quicker.

Files go straight in when they arrive in the installed app. If one reaches
TabberHealth in an ordinary browser tab instead, or a page on another website
sent it, it asks first, because a website could send a file there too.

## iPhone: a Shortcut

iPhones don't let web apps appear in the share sheet, so a Shortcut sends the
file. It uses a key made for that phone, never your password.

**What the key can do.** Add PDFs and photos, up to 50 MB each and 30 an hour,
for your account and nothing else. It can't read anything, its answers name
nobody, and they don't say whether a file was already there. What it sends
starts on your own record and goes only where the name on it says, among the
records you may change, and waits for you to check like any report. Changing
your password doesn't affect it. Removing it in Settings stops it at once.

**Make the key.** In TabberHealth, open **Settings → You and display → Add
reports from your phone**, and choose **Make a key for this phone**. Keep that
page open: it shows the address and the key once, with buttons to copy them.

**Make the Shortcut,** in the Shortcuts app, once:

1. Make a new Shortcut named **Add to TabberHealth**.
2. In its details, turn on **Show in Share Sheet**, and let it receive
   **Images** and **PDFs**.
3. Add the action **Get Contents of URL**, and paste the address. Tap **Show
   More**, then set:

   | Setting | Value |
   |---|---|
   | Method | POST |
   | Headers | `Authorization`: `Bearer` and your key, as copied from TabberHealth |
   | Request Body | Form |
   | Form field | type **File**, key `files`, value **Shortcut Input** |

4. Add the action **Show Notification**, and set its text to **Contents of
   URL**. TabberHealth answers in a sentence, so this shows whether it worked.

To use it, share one report at a time from any app and choose **Add to
TabberHealth**.

The Shortcut talks to this address, with one file at a time:

```bash
curl -H "Authorization: Bearer thp_your_key" -F "files=@report.pdf" https://tabberhealth.example.com/api/phone/reports
```

## The camera: paper reports

Tap **＋**, then **Photograph a report**, or use **Add a report** on a phone.
The camera stays open: photograph each page, then choose **Add**. On the phone,
each page is cropped and straightened, and the pages are made into one PDF.

If TabberHealth isn't sure where a page's edges are, it keeps the whole photo,
so a bad crop can't cut off a value. Tap a page to move its corners, turn it,
keep the whole photo or remove it. If the camera can't be opened from the page,
your phone's own camera app opens instead, one page at a time. **Camera app**
does that any time: it takes a full photo, which can read small print better
than the page's view of the camera, on an iPhone especially.

From the upload sheet, where you choose whose record, **Photograph pages** goes
to the person you chose. A picture of an X-ray or an MRI goes through **Scans**,
and is kept as it is.

## Whose record it goes to

There's no question to answer first. A report starts on the record you last had
open, or your own, and then:

- If the name and birth date fit that person, it stays.
- If they clearly don't, and they fit exactly **one** other person whose record
  you may change, it goes to that person, and TabberHealth says so.
- Anything less clear (no name found, two people it could be, someone not in
  the family) stays where it started, and Today asks you to say whose it is.
  Nothing is filed until you do.

Many labs print an age and not a birth date. Then the name decides, with an age
that doesn't fit ruling someone out, and only if exactly one person is left.
The upload sheet, where you choose the person yourself, is never overruled, and
nor is your answer once you've said whose a report is.

A scan's written report goes to **Scans**, filed the same way. A picture of a
film or an ultrasound shared with no words on it goes there too, to no AI, and
waits for you to fill it in.

## Knowing when it's ready

"Reading… 3 pages" shows at the top of every screen, then "34 values ready to
review" with a button that opens them. The Today tab and the app's icon carry a
badge (where the phone supports one). Simple mode has neither: what you share
shows its progress on the page it opens.

| The app is | How you hear |
|---|---|
| On screen | The bar at the top |
| Open, but you've moved to another app | A notification, if you allowed it: a count, and no names. Phones may pause an app they've put in the background, and then this comes late or not at all |
| Closed | ntfy or Home Assistant, if set up in Settings → Notifications: a count, once per batch, with no name and no result. Otherwise the badge and Today wait for you |

TabberHealth doesn't use Web Push for this. It would mean every message passing
through Google's or Apple's servers, and nothing about your family's health
leaves the house without you choosing it.

## Away from home

If you share a report while TabberHealth can't be reached, such as when it's
only on your home network, the file is kept on the phone and goes in the next
time you open TabberHealth at home. The camera does the same. Signing out
deletes anything still waiting.

The emergency card opens away from home too. Each card you can see is kept on
the phone (or computer) once you've opened TabberHealth there, and brought up
to date whenever it opens at home. With no connection, open the card's usual
address, or TabberHealth itself, which offers the cards kept on the phone. It
says when the copy was saved, and that it may be out of date. Only the card is
kept, with the pictures of the insurance cards on it, nothing else of the
record, and a card that has ended since leaves it. Signing out
deletes every copy; so does someone else signing in on the phone, or your
access to that person being taken away. To keep none of a person's card on
this phone, switch off "Keep a copy on this device to open without a
connection" on their card.
