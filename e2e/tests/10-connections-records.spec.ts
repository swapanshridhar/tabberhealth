// More from a hospital: procedures, visit notes, referrals and the hospital's medicine list. First with a household
// registration that doesn't have them, so the rest still comes in and Settings says what to add at fhir.epic.com; then,
// signed in again once it does, each lands where it belongs: a procedure on the Profile, a note on Records and with the
// visit it came from, a referral on Visits and Doctors, and medicines waiting on Medicines to be said yes or no to, one
// by one. The health system is made up (lib/fake-smart.ts).
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { IMAGE, must } from '../lib/app.js';
import { FakeSmart, moreRecords } from '../lib/fake-smart.js';
import { dialog, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });
test.use({ ignoreHTTPSErrors: true }); // the made-up health system has its own certificate, as a test server does

const HOSPITAL = 'Made-up Health System';
const ALL = [
  'Observation', 'AllergyIntolerance', 'Procedure', 'DocumentReference', 'ServiceRequest', 'MedicationRequest', 'Encounter',
  'Appointment', 'Coverage', 'FamilyMemberHistory', 'CarePlan', 'Goal', 'Device',
].map((k) => `patient/${k}.read`);
let fake: FakeSmart | undefined;
let sam = '';
let visit = '';
test.afterAll(async () => {
  await fake?.stop();
});

const app = useApp(
  'connect-records',
  async (a) => {
    sam = (await a.setUp()).personId;
    const api = await a.as();
    // The household asks for who cared for them too, so a note can be put with the visit it came from.
    await must(api.put('/api/settings/connections', { data: { smart: { on: true, client_id: 'made-up-client-id', wider: true } } }));
    visit = (await (await must(api.post(`/api/people/${sam}/visits`, { data: { at: '2026-04-04T17:00:00Z', provider: 'Dr Visit' } }))).json()).id;
    await api.dispose();
  },
  async () => {
    fake = await new FakeSmart().start(IMAGE);
    const more = moreRecords();
    Object.assign(fake.records, more.records);
    Object.assign(fake.binaries, more.binaries);
    Object.assign(fake.byId, more.byId);
    fake.scope = 'launch/patient patient/Observation.read patient/AllergyIntolerance.read'; // a registration made before
    return {
      publicUrl: true,
      env: {
        TABBERHEALTH_CONNECT_HOSTS: fake.hosts,
        TABBERHEALTH_CONNECT_PRIVATE_HOSTS: fake.hosts,
        TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem',
      },
      mounts: [`${fake.certDir}:/certs:ro`],
    };
  },
);

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

async function connections(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Connections');
  await expect(page.getByRole('heading', { name: 'Connections', level: 2 })).toBeVisible();
}

const row = (page: Page) => page.getByRole('group', { name: 'Sam’s medical records' }).getByRole('listitem').filter({ hasText: HOSPITAL });

test('a registration without the newer kinds: the rest comes in, and Settings says what to add', async ({ page }) => {
  test.setTimeout(120_000);
  await connections(page);
  await press(page.getByRole('group', { name: 'Sam’s medical records' }).getByRole('button', { name: 'Connect a health system' }));
  const d = dialog(page, 'Connect Sam’s health system');
  await d.getByRole('textbox', { name: 'The health system’s FHIR address' }).fill(fake!.base);
  await d.getByRole('textbox', { name: /What to call it/ }).fill(HOSPITAL);
  await press(d.getByRole('button', { name: 'Continue to sign in' }));

  // Asked for, read only: the newer kinds and the hospital's medicine list among them.
  await expect(page.getByRole('heading', { name: HOSPITAL })).toBeVisible();
  for (const k of ['Procedure', 'DocumentReference', 'ServiceRequest', 'MedicationRequest']) await expect(page.getByText(new RegExp(`patient/${k}\\.read`))).toBeVisible();
  await expect(page.getByText(/\.write/)).toHaveCount(0);
  await press(page.getByRole('link', { name: 'Allow access' }));
  await toast(page, 'Connected. Bringing records in now.');

  // The check doesn't fail for what wasn't given: the results and the allergy came in.
  await expect(row(page).getByText(/Last check, .*: 2 results, 1 allergy, in Mar 2024\./)).toBeVisible({ timeout: 45_000 });
  await expect(row(page).getByText('Connected', { exact: true })).toBeVisible();
  await expect(row(page).getByText(/didn’t give procedures and surgeries, visit notes, referrals, the hospital’s medicine list, appointments, .* and implants/)).toBeVisible();
  await expect(row(page).getByRole('button', { name: 'Sign in again' })).toBeVisible();
  // The admin is told what to add to the household's registration.
  const kinds = page.getByRole('status', { name: 'What hospitals aren’t giving' });
  await expect(kinds.getByText(/At fhir\.epic\.com, add these to it: Procedure \(read\), DocumentReference \(read\), ServiceRequest \(read\), MedicationRequest \(read\), Appointment \(read\), .* and Device \(read\)/)).toBeVisible();
  await checkLayout(page, 'a hospital that didn’t give everything', [['Sign in again', row(page).getByRole('button', { name: 'Sign in again' })]]);
  // Nothing of those kinds was asked for.
  expect(fake!.requests.filter((r) => /\/(Procedure|DocumentReference|ServiceRequest|MedicationRequest|Appointment|Coverage|Device)\b/.test(r.url))).toEqual([]);
});

test('added to the registration and signed in again: each kind lands where it belongs', async ({ page }) => {
  test.setTimeout(120_000);
  fake!.scope = ['launch/patient', ...ALL].join(' ');
  await connections(page);
  await press(row(page).getByRole('button', { name: 'Sign in again' }));
  await press(page.getByRole('link', { name: 'Allow access' }));
  await toast(page, 'Connected. Bringing records in now.');
  await expect(row(page).getByText(/Last check, .*: 1 procedure, 1 visit note, 1 referral, 2 medicines to check, 1 appointment, 1 insurance plan to check, 1 family history item, 1 implant\./)).toBeVisible({ timeout: 45_000 });
  await expect(row(page).getByText(/didn’t give/)).toHaveCount(0);
  await expect(page.getByRole('status', { name: 'What hospitals aren’t giving' })).toHaveCount(0);

  // The surgical history, on the Profile, with who did it and where.
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(page.getByText('Appendectomy')).toBeVisible();
  await expect(page.getByText(new RegExp(`From ${HOSPITAL}, at Made-up Surgery Center · by Dr Made-up Surgeon`))).toBeVisible();

  // The visit note, in Records, read as the words it came as, and with the visit that day.
  await page.goto(`${app.url}/p/${sam}/records`);
  await expect(page.getByText('Visit note').first()).toBeVisible();
  await press(page.getByRole('link', { name: new RegExp(`Progress note, from ${HOSPITAL}`) }).first());
  await expect(page.getByText(/Seen for a made-up cough\./)).toBeVisible();
  await checkLayout(page, 'a visit note’s words');
  await page.goto(`${app.url}/p/${sam}/visits/${visit}`);
  const notes = page.getByRole('group', { name: 'The hospital’s notes' });
  await expect(notes.getByRole('link', { name: `Progress note, from ${HOSPITAL}` })).toBeVisible();
  await expect(notes.getByText('by Dr Visit')).toBeVisible();

  // The referral, on Visits and the Doctors page.
  await page.goto(`${app.url}/p/${sam}/visits`);
  const refs = page.getByRole('region', { name: 'Referrals' });
  await expect(refs.getByText(/Referred to Dr Made-up Cardiologist by Dr Made-up Primary on /)).toBeVisible();
  await checkLayout(page, 'referrals on Visits');
  await page.goto(`${app.url}/p/${sam}/doctors`);
  await expect(page.getByText('Dr Made-up Cardiologist').first()).toBeVisible();
  await expect(page.getByText(/Referred to them/).first()).toBeVisible();
});

test('the hospital’s appointment goes into Visits, its insurance becomes a card, and an implant is on the emergency card', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/visits`);
  const booked = page.getByRole('region', { name: 'Booked at the hospital' });
  await expect(booked.getByText(/Dr Made-up Primary/)).toBeVisible();
  await expect(booked.getByText(/Made-up Clinic · Cholesterol check · from Made-up Health System/)).toBeVisible();
  await checkLayout(page, 'appointments booked at the hospital', [['Add to visits', booked.getByRole('button', { name: 'Add to visits' })]]);
  await press(booked.getByRole('button', { name: 'Add to visits' }));
  await toast(page, 'Added to visits');
  await expect(page.getByRole('region', { name: 'Booked at the hospital' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Coming up' }).getByText('Dr Made-up Primary')).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(page.getByText('On file at the hospital')).toBeVisible();
  await expect(page.getByText(/Member ID MADEUP123456/)).toBeVisible();
  await press(page.getByRole('button', { name: 'Add as a card' }));
  await toast(page, 'Added as a card');
  await expect(page.getByText('On file at the hospital')).toHaveCount(0);
  await expect(page.getByRole('article', { name: 'Made-up Health Plan Made-up PPO' })).toBeVisible();
  await expect(page.getByText('From the hospital’s record. Check them against the card, and change any here.')).toBeVisible();
  await expect(page.getByText('Heart attack at 58')).toBeVisible();
  await expect(page.getByText('Coronary stent')).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByText('Coronary stent').first()).toBeVisible();
});

test('the hospital’s medicines wait on Medicines, and each is said yes or no to', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/medicines`);
  const list = page.getByRole('region', { name: 'On the hospital’s list' });
  await expect(list.getByText('Atorvastatin 20 mg tablet')).toBeVisible();
  await expect(list.getByText(/20 mg · Take 1 tablet at bedtime · by Dr Made-up Primary/)).toBeVisible();
  await checkLayout(page, 'the hospital’s medicine list', [['Add to Medicines', list.getByRole('button', { name: 'Add Atorvastatin 20 mg tablet to Medicines' })]]);
  await expect(page.getByRole('article', { name: 'Atorvastatin 20 mg tablet' })).toHaveCount(0); // nothing filed on its own

  await press(list.getByRole('button', { name: 'Add Atorvastatin 20 mg tablet to Medicines' }));
  await toast(page, 'Atorvastatin 20 mg tablet added');
  await expect(page.getByRole('article', { name: 'Atorvastatin 20 mg tablet' })).toBeVisible();
  await press(list.getByRole('button', { name: 'Made-up vitamin: not taking it' }));
  await toast(page, 'Left out: Made-up vitamin');
  await expect(page.getByRole('region', { name: 'On the hospital’s list' })).toHaveCount(0);
  await expect(page.getByRole('article', { name: 'Made-up vitamin' })).toHaveCount(0);

  // Checked again: none of it comes back.
  await connections(page);
  await press(row(page).getByRole('button', { name: 'Check now' }));
  await expect(row(page).getByText(/Last check, .*: Nothing new\./)).toBeVisible({ timeout: 45_000 });
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page.getByRole('heading', { name: 'Current' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'On the hospital’s list' })).toHaveCount(0);

  // Nothing of Sam's record went to the health system: only the sign-in and requests for the patient's own records.
  const sent = fake!.requests.map((r) => `${r.method} ${r.url} ${r.body}`).join('\n');
  expect(sent).not.toMatch(/Sam|Placeholder|1979|Atorvastatin|Appendectomy|cough/);
});
