// Every page and the main dialogs, with the demo family, on all three devices and at 320px. See lib/layout.ts for
// what's measured. Each page is its own test, so one bad page doesn't hide the next.
import { readFileSync } from 'node:fs';
import { checkLayout } from '../lib/layout.js';
import { test, useApp, expect, type Locator, type Page } from '../lib/test.js';
import { ADMIN, BACKUP_PASSPHRASE, IMAGE, importScans, must, readReport } from '../lib/app.js';
import { FakeSmart } from '../lib/fake-smart.js';
import { whoopZip } from '../lib/importfiles.js';
import { fixture, isPhone, press } from '../lib/ui.js';

const ids = { sam: '', alex: '', mom: '', jamie: '', labDoc: '', heldDoc: '', scanDoc: '', scanImages: '', importDoc: '', visit: '', paper: '', bill: '', simple: { email: 'simple@example.com', password: 'made-up-simple-password' } };

// A made-up health system the server is allowed to reach, so Settings -> Connections has its whole page to lay out.
let hospital: FakeSmart | undefined;
test.afterAll(async () => {
  await hospital?.stop();
});

const app = useApp('layout', async (a) => {
  ids.sam = (await a.setUp()).personId;
  await a.addDemoFamily(ADMIN.email);
  const api = await a.as();
  const me = await (await must(api.get('/api/me'))).json();
  const id = (n: string) => me.people.find((p: { name: string }) => p.name === n).id;
  ids.alex = id('Alex');
  ids.mom = id('Mom');
  ids.jamie = id('Jamie');
  const queue = await (await must(api.get('/api/review'))).json();
  ids.labDoc = queue.documents.find((d: { person_id: string }) => d.person_id === ids.alex).id;

  const put = async (pid: string, file: string, type = 'application/pdf') => {
    const r = await must(api.post(`/api/people/${pid}/documents`, { multipart: { files: { name: file, mimeType: type, buffer: readFileSync(fixture(file)) } } }));
    const doc = (await r.json()).added[0].id;
    await readReport(api, doc);
    return doc;
  };
  ids.heldDoc = await put(ids.alex, 'sam-lab-report.pdf'); // Sam's name on it: "Whose report is this?"
  ids.scanDoc = await put(ids.sam, 'sam-chest-xray-report.pdf');
  const whoop = await must(api.post(`/api/people/${ids.alex}/documents`, { multipart: { files: { name: 'my_whoop_data.zip', mimeType: 'application/zip', buffer: whoopZip() } } }));
  ids.importDoc = (await whoop.json()).added[0].id;
  await readReport(api, ids.importDoc);

  // Scans for Alex, and a long medicine name, as real ones are.
  await must(api.post(`/api/people/${ids.alex}/imaging`, { data: { modality: 'mri', body_part: 'left knee with a rather long description', studied_on: '2026-03-12', facility: 'Sunrise Imaging Centre, Example Road', ordered_by: 'Dr Morgan Demo', findings: 'There is a horizontal tear of the posterior horn of the medial meniscus.', impression: 'Medial meniscal tear. Small joint effusion.', follow_up: 'Orthopaedic review.' } }));
  await must(api.post(`/api/people/${ids.alex}/imaging`, { data: { modality: 'xray', body_part: 'chest', studied_on: '2026-01-05', facility: null, ordered_by: null, findings: null, impression: 'Normal.', follow_up: null } }));
  await must(api.post(`/api/people/${ids.alex}/medications`, { data: { name: 'Vitamin B12 (methylcobalamin) with folic acid', kind: 'supplement', dose: '1500 mcg sublingual', times: ['08:00', '21:00'], schedule: null, food: 'after', reminders: true, reason: 'A made-up reason that takes more than one line to say' } }));

  // A scan's images from a made-up CD, for the viewer.
  const scans = await a.scanFiles('ALEX');
  const imp = await importScans(api, ids.alex, [scans['cd.zip']]);
  ids.scanImages = imp.studies[0].study_id;
  if (imp.studies[0].held) await must(api.post(`/api/people/${ids.alex}/scans/${ids.scanImages}/place`, { data: { person_id: ids.alex } }));
  // Reminders in every group, with long words, as a scan's follow-up has.
  const soon = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);
  await must(api.post(`/api/people/${ids.alex}/reminders`, { data: { text: 'Book the review with the orthopaedic surgeon that the report on the left knee asks for, and take the films along', due_on: soon(-20) } }));
  await must(api.post(`/api/people/${ids.alex}/imaging`, { data: { modality: 'ct', body_part: 'chest', studied_on: soon(-30), follow_up: 'Repeat CT in 6 months, or earlier if symptoms persist, with the previous films for comparison.' } }));
  const finished = await must(api.post(`/api/people/${ids.alex}/reminders`, { data: { text: 'Retest vitamin D', due_on: soon(-90), analyte: 'vitd' } }));
  await must(api.patch(`/api/people/${ids.alex}/reminders/${(await finished.json()).id}`, { data: { done: true } }));

  // Both optional sections on, with papers and workouts in them, long words included.
  await must(api.put('/api/settings/sections', { data: { paperwork: true, exercise: true } }));
  const card = (name: string) => ({ name, mimeType: 'image/png', buffer: readFileSync(fixture(name)) });
  await must(api.post(`/api/people/${ids.alex}/paperwork`, { multipart: {
    files: card('insurance-card-front.png'), kind: 'insurance', title: 'Example Health Plan family card, with the dental and vision cover added in March',
    dated_on: '2026-01-01', expires_on: soon(20), remind: 'true', notes: 'Call the number on the back before any hospital visit, and keep the claim number.' } }));
  await must(api.post(`/api/people/${ids.alex}/paperwork`, { multipart: { files: card('insurance-card-back.png'), kind: 'bill', title: 'Dentist receipt', dated_on: '2026-09-14' } }));
  for (const [kind, n, minutes, more] of [['walk', 0, 35, { distance: 2.4, distance_unit: 'km', effort: 'easy' }], ['swim', -1, 50, { notes: 'A made-up note that runs on for long enough to wrap onto a second line on a phone.' }], ['strength', -9, 25, {}]] as const) {
    await must(api.post(`/api/people/${ids.alex}/exercise`, { data: { kind, day: soon(n), minutes, ...more } }));
  }

  // A backup on file, so Settings has its table to lay out.
  await must(api.put('/api/settings/backup', { data: { passphrase: BACKUP_PASSPHRASE, recipient: null, keep: 14, hour: 3 } }));
  await must(api.post('/api/backup/run'));
  await expect.poll(() => a.backupFiles().length, { timeout: 60_000 }).toBe(1);

  ids.paper = (await (await must(api.get(`/api/people/${ids.alex}/paperwork?kind=insurance`))).json()).papers[0].id;
  ids.bill = (await (await must(api.get(`/api/people/${ids.alex}/paperwork?kind=bill`))).json()).papers[0].id;
  const visits = await (await must(api.get(`/api/people/${ids.alex}/visits`))).json();
  ids.visit = visits.upcoming[0].id;

  // A second account, in simple mode, looking after Alex.
  const acc = await must(api.post('/api/accounts', { data: { email: ids.simple.email, name: 'Pat', password: ids.simple.password, is_admin: false, simple_mode: true, person_id: null } }));
  await must(api.put(`/api/people/${ids.alex}/access`, { data: { account_id: (await acc.json()).id, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const simple = await a.as(ids.simple);
  await must(simple.patch('/api/me', { data: { understood: true } }));
  await simple.dispose();
  const admin = await a.as();
  await must(admin.put('/api/settings/connections', { data: { smart: { on: true, client_id: 'made-up-client-id', client_secret: null } } }));
  await admin.dispose();
}, async () => {
  hospital = await new FakeSmart().start(IMAGE);
  return {
    publicUrl: true,
    env: { TABBERHEALTH_CONNECT_HOSTS: hospital.hosts, TABBERHEALTH_CONNECT_PRIVATE_HOSTS: hospital.hosts, TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem' },
    mounts: [`${hospital.certDir}:/certs:ro`],
  };
});

const button = (page: Page, name: string | RegExp) => page.getByRole('button', { name, exact: typeof name === 'string' });
const link = (page: Page, name: string | RegExp) => page.getByRole('link', { name, exact: typeof name === 'string' });

interface Screen {
  name: string;
  path: () => string;
  /** What shows the page has its data. */
  ready: (p: Page) => Locator;
  actions?: (p: Page) => [string, Locator][];
}

const P = (sub: string, who: keyof typeof ids = 'alex') => () => `/p/${ids[who] as string}/${sub}`;

const SCREENS: Screen[] = [
  { name: 'today', path: P('today'), ready: (p) => p.getByRole('region', { name: 'Coming up' }), actions: (p) => [['Prepare', link(p, 'Prepare')]] },
  { name: 'summary', path: P('summary'), ready: (p) => p.getByRole('heading', { name: 'Summary', level: 1 }) },
  { name: 'timeline', path: P('timeline'), ready: (p) => p.getByRole('heading', { name: 'Timeline', level: 1 }) },
  { name: 'labs', path: P('labs'), ready: (p) => p.getByRole('link', { name: /LDL/ }).first() },
  { name: 'labs compare', path: () => `/p/${ids.alex}/labs/compare?m=ldl,hdl,triglycerides`, ready: (p) => p.getByRole('heading', { level: 1 }) },
  { name: 'a marker', path: P('labs/ldl'), ready: (p) => p.getByRole('region', { name: /over time/ }), actions: (p) => [['Ask', button(p, /How has|Ask/).first()]] },
  { name: 'ask', path: P('ask'), ready: (p) => p.getByText('Asking about Alex'), actions: (p) => [['the question box', p.locator('.composer textarea')], ['Conversations', button(p, 'Conversations').or(button(p, 'New conversation'))]] },
  { name: 'medicines', path: P('medicines'), ready: (p) => p.getByRole('heading', { name: 'Current', level: 2 }), actions: (p) => [['Add medicine', button(p, 'Add medicine')]] },
  { name: 'body', path: P('body'), ready: (p) => p.getByRole('heading', { name: 'Body', level: 1 }), actions: (p) => [['Add reading', button(p, 'Add reading')]] },
  { name: 'scans', path: P('imaging'), ready: (p) => p.getByRole('button', { name: /^MRI ·/ }), actions: (p) => [['Add test or scan', button(p, 'Add test or scan')], ['Upload', button(p, 'Upload')]] },
  { name: 'paperwork', path: P('paperwork'), ready: (p) => p.getByRole('button', { name: /^Dentist receipt/ }), actions: (p) => [['Add paperwork', button(p, 'Add paperwork')], ['a paper', button(p, /^Example Health Plan/)]] },
  { name: 'a paper, open', path: () => `/p/${ids.alex}/paperwork?paper=${ids.paper}`, ready: (p) => p.getByRole('button', { name: 'Replace with a new card' }), actions: (p) => [['Change', button(p, 'Change')], ['Delete', button(p, 'Delete')]] },
  { name: 'exercise', path: P('exercise'), ready: (p) => p.getByRole('img', { name: /^Minutes of exercise each day/ }), actions: (p) => [['Log exercise', button(p, 'Log exercise')], ['Earlier week', button(p, 'Earlier week')]] },
  { name: 'the scan viewer', path: () => `/p/${ids.alex}/imaging/view/${ids.scanImages}`, ready: (p) => p.getByRole('img', { name: /image 1 of 8/ }), actions: (p) => [['Next image', button(p, 'Next image')], ['Back to Tests and scans', p.getByRole('region', { name: 'Scan viewer' }).getByRole('link', { name: 'Tests and scans' })], ['Reset', button(p, 'Reset')]] },
  { name: 'reminders', path: P('reminders'), ready: (p) => p.getByRole('heading', { name: 'Past due', level: 2 }), actions: (p) => [['Add reminder', button(p, 'Add reminder')], ['the done group', p.getByText(/^Done \(/)]] },
  { name: 'visits', path: P('visits'), ready: (p) => p.getByRole('heading', { name: 'Coming up', level: 2 }), actions: (p) => [['Add visit', button(p, 'Add visit')]] },
  { name: 'a visit', path: () => `/p/${ids.alex}/visits/${ids.visit}`, ready: (p) => p.getByRole('heading', { name: 'Follow-ups' }), actions: (p) => [['Prepare', link(p, /Prepare/)]] },
  { name: 'a prep sheet', path: () => `/p/${ids.alex}/visits/${ids.visit}/prep`, ready: (p) => p.getByRole('article', { name: 'Visit preparation sheet' }) },
  { name: 'records', path: P('records'), ready: (p) => p.getByRole('heading', { name: 'Records', level: 1 }), actions: (p) => [['Upload', button(p, 'Upload')]] },
  { name: 'profile', path: P('profile'), ready: (p) => p.getByRole('heading', { level: 1 }) },
  { name: 'doctors', path: P('doctors'), ready: (p) => p.getByRole('heading', { name: 'Doctors', level: 1 }) },
  { name: 'emergency card', path: P('emergency'), ready: (p) => p.getByRole('heading', { level: 1 }) },
  { name: 'more', path: P('more'), ready: (p) => p.getByRole('heading', { name: 'More', level: 1 }), actions: (p) => [['Settings', p.getByRole('navigation', { name: 'More sections' }).getByRole('link', { name: 'Settings' })]] },
  { name: 'review of a lab report', path: () => `/p/${ids.alex}/review/${ids.labDoc}`, ready: (p) => p.getByRole('region', { name: 'Values found' }), actions: (p) => [['confirming the report', button(p, /Confirm the report|^Confirm these/)], ['the page', p.getByRole('region', { name: 'Report page' })]] },
  { name: 'a report held for "Whose report is this?"', path: () => `/p/${ids.alex}/review/${ids.heldDoc}`, ready: (p) => p.getByText('Whose report is this?'), actions: (p) => [['choosing Alex', button(p, /It’s Alex’s/)], ['the list of others', p.getByLabel('Someone else')]] },
  { name: 'what an import brought in', path: () => `/p/${ids.alex}/review/${ids.importDoc}`, ready: (p) => p.getByRole('region', { name: 'What came in' }), actions: (p) => [['See them on Body', link(p, 'See them on Body')]] },
  { name: 'review of a scan', path: () => `/p/${ids.sam}/review/${ids.scanDoc}`, ready: (p) => p.getByRole('region', { name: 'The scan' }), actions: (p) => [['It matches the report', button(p, 'It matches the report')], ['Correct findings', button(p, 'Correct findings')]] },
  { name: 'upload', path: P('upload'), ready: (p) => p.getByRole('heading', { name: 'Add a report', level: 1 }), actions: (p) => [['Choose files', button(p, /Choose files/)], ['Photograph a report', button(p, /Photograph a report/)]] },
  { name: 'the review queue', path: () => '/review', ready: (p) => p.getByRole('heading', { name: 'To review', level: 1 }), actions: (p) => [['Review', link(p, 'Review').first()]] },
  { name: 'settings: people', path: () => '/settings', ready: (p) => p.getByRole('heading', { name: 'Alex', level: 3 }), actions: (p) => [['Add a person', button(p, 'Add a person')]] },
  { name: 'settings: connections', path: () => '/settings/connections', ready: (p) => p.getByRole('heading', { name: 'For the household' }),
    actions: (p) => [['Connect a health system', button(p, 'Connect a health system').first()]] },
  { name: 'settings: accounts', path: () => '/settings/accounts', ready: (p) => p.getByText(ADMIN.email), actions: (p) => [['Add an account', button(p, 'Add an account')]] },
  { name: 'settings: AI', path: () => '/settings/ai', ready: (p) => p.getByText('● Connected'), actions: (p) => [['Test', button(p, 'Test')]] },
  { name: 'settings: backups', path: () => '/settings/backups', ready: (p) => p.getByRole('heading', { name: 'Saved backups' }), actions: (p) => [['Back up now', button(p, 'Back up now')]] },
  { name: 'settings: notifications', path: () => '/settings/notifications', ready: (p) => p.getByRole('heading', { name: 'Notifications', level: 2 }), actions: (p) => [['Save', button(p, 'Save')]] },
  { name: 'settings: sections', path: () => '/settings/sections', ready: (p) => p.getByRole('switch', { name: /^Paperwork/ }), actions: (p) => [['Exercise', p.getByRole('switch', { name: /^Exercise/ })]] },
  { name: 'settings: you and display', path: () => '/settings/display', ready: (p) => p.getByRole('heading', { name: 'You and display', level: 2 }), actions: (p) => [['Simple mode', p.getByRole('switch', { name: /Simple mode/ })], ['phone setup', p.getByRole('region', { name: 'Add reports from your phone' }).locator('summary').last()]] },
  { name: 'a share with nothing in it', path: () => '/share', ready: (p) => p.getByRole('heading', { name: 'Nothing to add', level: 1 }), actions: (p) => [['Open TabberHealth', link(p, 'Open TabberHealth')]] },
  { name: 'settings: health', path: () => '/settings/health', ready: (p) => p.getByText('Free disk space') },
  { name: 'settings: about', path: () => '/settings/about', ready: (p) => p.getByRole('heading', { name: 'The software' }) },
];

test.describe('pages', () => {
  for (const s of SCREENS) {
    test(s.name, async ({ page }) => {
      await app.signIn(page);
      await page.goto(`${app.url}${s.path()}`);
      await expect(s.ready(page)).toBeVisible();
      await checkLayout(page, s.name, s.actions?.(page) ?? []);
    });
  }

  test('sign in', async ({ page }) => {
    await page.goto(`${app.url}/`);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    await checkLayout(page, 'sign in', [['Sign in', button(page, 'Sign in')]]);
  });
});

interface Sheet {
  name: string;
  path: () => string;
  /** Press what opens it. */
  open: (p: Page) => Locator;
  /** Its title. */
  title: string | RegExp;
  /** What ends it. */
  done: string | RegExp;
  phoneOnly?: boolean;
}

const SHEETS: Sheet[] = [
  { name: 'upload sheet', path: P('records'), open: (p) => button(p, 'Upload'), title: 'Add reports', done: 'Cancel' },
  { name: 'upload sheet for a scan', path: P('imaging'), open: (p) => button(p, 'Upload'), title: 'Add a scan or its report', done: 'Cancel' },
  { name: 'add a medicine', path: P('medicines'), open: (p) => button(p, 'Add medicine'), title: 'Add a medicine', done: 'Add medicine' },
  { name: 'change a dose', path: P('medicines'), open: (p) => button(p, 'Change dose').first(), title: /^Change /, done: 'Cancel' },
  { name: 'stop a medicine', path: P('medicines'), open: (p) => button(p, 'Stop').first(), title: /^Stop /, done: 'Stop medicine' },
  { name: 'delete a medicine', path: P('medicines'), open: (p) => button(p, /^Delete /).first(), title: /^Delete /, done: 'Cancel' },
  { name: 'add a visit', path: P('visits'), open: (p) => button(p, 'Add visit'), title: 'Add a visit', done: 'Add visit' },
  { name: 'edit a visit', path: () => `/p/${ids.alex}/visits/${ids.visit}`, open: (p) => button(p, 'Edit'), title: 'Edit visit', done: 'Save' },
  { name: 'add a reading', path: P('body'), open: (p) => button(p, 'Add reading'), title: /^Add /, done: 'Save' },
  { name: 'add blood pressure', path: P('body'), open: (p) => button(p, 'Blood pressure'), title: /^Add blood pressure/i, done: 'Save' },
  { name: 'import scan images', path: P('imaging'), open: (p) => button(p, 'Import a CD'), title: 'Import scan images', done: 'Cancel' },
  { name: 'add a scan by hand', path: P('imaging'), open: (p) => button(p, 'Add test or scan'), title: 'Add a test or scan', done: 'Add test or scan' },
  { name: 'set a reminder from a scan', path: P('imaging'), open: (p) => button(p, 'Set a reminder'), title: 'Set a reminder', done: 'Set reminder' },
  { name: 'add a reminder', path: P('reminders'), open: (p) => button(p, 'Add reminder'), title: 'Add a reminder', done: 'Add reminder' },
  { name: 'change a reminder', path: P('reminders'), open: (p) => button(p, /^Change “/), title: 'Change this reminder', done: 'Save' },
  { name: 'delete a reminder', path: P('reminders'), open: (p) => button(p, /^Delete “/), title: 'Delete this reminder?', done: 'Delete reminder' },
  { name: 'add a person', path: () => '/settings', open: (p) => button(p, 'Add a person'), title: 'Add a person', done: /^Add /},
  { name: 'connect a health system', path: () => '/settings/connections', open: (p) => button(p, 'Connect a health system'), title: /^Connect .*’s health system$/, done: 'Cancel' },
  { name: 'add an account', path: () => '/settings/accounts', open: (p) => button(p, 'Add an account'), title: 'Add an account', done: 'Add account' },
  { name: 'edit a person', path: () => '/settings', open: (p) => p.locator('section.person-card').filter({ hasText: 'Alex' }).getByRole('button', { name: 'Edit' }), title: 'Edit Alex', done: 'Save' },
  { name: 'delete a person', path: () => '/settings', open: (p) => p.locator('section.person-card').filter({ hasText: 'Mom' }).getByRole('button', { name: 'Delete record' }), title: /^Delete Mom/, done: 'Keep it' },
  { name: 'activity on a record', path: () => '/settings', open: (p) => p.locator('section.person-card').filter({ hasText: 'Alex' }).getByRole('button', { name: 'Activity' }), title: /^Activity on Alex/, done: 'Close' },
  { name: 'set a marker\'s target', path: P('labs/ldl'), open: (p) => button(p, /target/i).first(), title: /target/i, done: /Save|Set/ },
  { name: 'remind to retest', path: P('labs/ldl'), open: (p) => button(p, /retest/i).first(), title: /^Remind me to retest/, done: 'Set reminder' },
  { name: 'add paperwork', path: P('paperwork'), open: (p) => button(p, 'Add paperwork'), title: 'Add paperwork', done: 'Add paper' },
  { name: 'change a paper', path: () => `/p/${ids.alex}/paperwork?paper=${ids.paper}`, open: (p) => button(p, 'Change'), title: 'Change this paper', done: 'Save' },
  { name: 'move a paper to Records', path: () => `/p/${ids.alex}/paperwork?paper=${ids.bill}`, open: (p) => button(p, 'Move to Records to be read'), title: 'Move this to Records?', done: 'Move to Records' },
  { name: 'delete a paper', path: () => `/p/${ids.alex}/paperwork?paper=${ids.paper}`, open: (p) => button(p, 'Delete'), title: 'Delete this paper?', done: 'Keep it' },
  { name: 'log exercise', path: P('exercise'), open: (p) => button(p, 'Log exercise'), title: 'Log exercise', done: 'Log it' },
  { name: 'change a workout', path: P('exercise'), open: (p) => button(p, /^Change swim/), title: 'Change this workout', done: 'Save' },
  { name: 'delete a workout', path: P('exercise'), open: (p) => button(p, /^Delete swim/), title: 'Delete this workout?', done: 'Keep it' },
  { name: 'photographing a report', path: P('upload'), open: (p) => button(p, /Photograph a report/), title: 'Photograph a report', done: /^(Open the camera|Camera app)$/ },
  { name: 'quick add from the tab bar', path: P('today'), open: (p) => button(p, /^Add to Alex/), title: /^Add to Alex/, done: 'Close', phoneOnly: true },
];

test.describe('dialogs', () => {
  for (const s of SHEETS) {
    test(s.name, async ({ page }) => {
      test.skip(!!s.phoneOnly && !isPhone(), 'the tab bar is only on a phone');
      await app.signIn(page);
      await page.goto(`${app.url}${s.path()}`);
      await page.waitForLoadState('networkidle');
      await press(s.open(page).filter({ visible: true }).first());
      const d = page.getByRole('dialog', { name: s.title });
      await expect(d).toBeVisible();
      await checkLayout(page, s.name, [
        ['its main button', d.getByRole('button', { name: s.done, exact: typeof s.done === 'string' })],
        ['its close button', d.getByRole('button', { name: 'Close', exact: true })],
      ]);
    });
  }

  test('the search box', async ({ page }) => {
    await app.signIn(page);
    await page.goto(`${app.url}/p/${ids.alex}/today`);
    await page.waitForLoadState('networkidle');
    await press((isPhone() ? button(page, 'Search or ask') : button(page, /Search or ask…/)).filter({ visible: true }).first());
    await expect(page.getByRole('dialog').filter({ visible: true })).toBeVisible();
    await checkLayout(page, 'the search box');
  });
});

test.describe('simple mode', () => {
  test('a share, in Hindi', async ({ page }) => {
    await app.signIn(page, ids.simple);
    await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'hi' } }));
    await page.goto(`${app.url}/share`);
    await expect(page.getByRole('heading', { name: 'जोड़ने को कुछ नहीं', level: 1 })).toBeVisible();
    await checkLayout(page, 'simple share hi', [['Open TabberHealth', page.getByRole('link', { name: 'TabberHealth खोलें' })]]);
  });

  for (const lang of ['en', 'hi'] as const) {
    for (const sub of ['today', 'medicines', 'visits', 'papers']) {
      test(`${sub} in ${lang === 'hi' ? 'Hindi' : 'English'}`, async ({ page }) => {
        await app.signIn(page, ids.simple);
        await must(page.request.patch(`${app.url}/api/me`, { data: { language: lang } }));
        await page.goto(`${app.url}/p/${ids.alex}/${sub}`);
        await expect(page.locator('html')).toHaveAttribute('lang', lang);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await checkLayout(page, `simple ${sub} ${lang}`, [
          ['Sign out', page.locator('.simple-footer .btn').last()],
          ['a section', page.getByRole('navigation', { name: 'Sections' }).getByRole('link').last()],
        ]);
      });
    }
  }
});
