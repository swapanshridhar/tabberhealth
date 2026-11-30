// Hospital records over SMART on FHIR, the whole way: not available until whoever runs the server allows it, then
// turned on, connected for a person through the health system's own sign-in page, results on the Labs page, a record
// in another name held for someone to decide, and disconnected. The health system is made up (lib/fake-smart.ts).
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { checkLayout } from '../lib/layout.js';
import { expect, test } from '../lib/test.js';
import { App, IMAGE } from '../lib/app.js';
import { FakeSmart, lab } from '../lib/fake-smart.js';
import { dialog, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });
test.use({ ignoreHTTPSErrors: true }); // the made-up health system has its own certificate, as a test server does

let app: App;
let fake: FakeSmart;
let sam = '';
const HOSPITAL = 'Made-up Health System';

test.beforeAll(async () => {
  test.setTimeout(240_000);
  fake = await new FakeSmart().start(IMAGE);
  app = await new App(`connect-${test.info().project.name}`).start();
  sam = (await app.setUp()).personId;
});

test.afterAll(async () => {
  await app?.stop();
  await fake?.stop();
});

/** The page or dialog as it is, measured at each width people use, and at 320px each time. */
async function everyWidth(page: import('../lib/test.js').Page, where: string, actions: Parameters<typeof checkLayout>[2] = []) {
  const size = page.viewportSize()!;
  for (const width of [360, 414, 768, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await checkLayout(page, `${where} at ${width}px`, actions);
  }
  await page.setViewportSize(size);
}

const connections = async (page: import('../lib/test.js').Page) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Connections');
  await expect(page.getByRole('heading', { name: 'Connections', level: 2 })).toBeVisible();
};

test('until the server allows it, Settings says it isn’t available, in plain words', async ({ page }) => {
  await app.signIn(page);
  await connections(page);
  await expect(page.getByRole('heading', { name: 'Not available on this server' })).toBeVisible();
  await expect(page.getByText(/isn’t set up to reach services outside your home, so this isn’t available/)).toBeVisible();
  await expect(page.getByRole('button', { name: /Connect/ })).toHaveCount(0);
  await everyWidth(page, 'connections: not available');
});

test('the terms a patient reads before granting access open without signing in', async ({ page }) => {
  await page.goto(`${app.url}/terms.html`);
  await expect(page.getByRole('heading', { name: 'TabberHealth terms', level: 1 })).toBeVisible();
  await expect(page.getByText(/TabberHealth only reads/)).toBeVisible();
  await everyWidth(page, 'terms');
});

test('allowed on the server, turned on, connected: the results arrive on the Labs page', async ({ page }) => {
  test.setTimeout(180_000);
  // Whoever runs the server allows the health system, keeps a list of hospitals, and starts TabberHealth again on the same data.
  const endpoint = (name: string, address: string) => ({ resource: { resourceType: 'Endpoint', status: 'active', name, address } });
  writeFileSync(
    join(fake.certDir, 'hospitals.json'),
    JSON.stringify({ resourceType: 'Bundle', entry: [endpoint(HOSPITAL, fake.base), endpoint('Faraway Hospital', 'https://faraway.example/api/FHIR/R4/')] }),
  );
  const { data, backups } = app;
  await app.stop({ keepData: true });
  app = await new App(`connect2-${test.info().project.name}`, { data, backups }).start(app.ai, {
    publicUrl: true,
    env: {
      TABBERHEALTH_CONNECT_HOSTS: fake.hosts,
      TABBERHEALTH_CONNECT_PRIVATE_HOSTS: fake.hosts,
      TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem',
      TABBERHEALTH_CONNECT_DIRECTORY: '/certs/hospitals.json',
      TABBERHEALTH_WHOOP_URL: fake.base, // a made-up address it's allowed to reach, so Whoop can be turned on
    },
    mounts: [`${fake.certDir}:/certs:ro`],
  });
  await app.signIn(page);
  await connections(page);

  // A household admin turns hospital records on, with the household's app registration.
  await expect(page.getByRole('heading', { name: 'For the household' })).toBeVisible();
  await press(page.getByRole('switch', { name: /^Hospital records/ }));
  await page.getByRole('textbox', { name: 'Hospital records: client ID' }).fill('made-up-client-id');
  await press(page.getByRole('button', { name: 'Save hospital records' }));
  await toast(page, 'Hospital records turned on');

  // Sam's record: look the hospital up by the name people know it by, without knowing what it runs on.
  const card = page.getByRole('group', { name: 'Sam’s medical records' });
  await expect(card.getByText('Nothing connected.')).toBeVisible();
  await everyWidth(page, 'connections: turned on', [['Connect a health system', card.getByRole('button', { name: 'Connect a health system' })]]);
  await press(card.getByRole('button', { name: 'Connect a health system' }));
  const d = dialog(page, 'Connect Sam’s health system');
  const search = d.getByRole('searchbox', { name: 'Find the hospital or clinic' });
  await expect(d.getByRole('button', { name: new RegExp(`^${HOSPITAL}.*Ready to connect`) })).toBeVisible(); // what this server can reach is offered first
  await search.fill('faraway');
  await expect(d.getByText('Faraway Hospital')).toBeVisible();
  await expect(d.getByText(/Not allowed on this server yet. It needs faraway\.example/)).toBeVisible(); // an admin is told what to allow
  await expect(d.getByRole('button', { name: /Faraway/ })).toHaveCount(0);
  await expect(d.getByRole('button', { name: 'Continue to sign in' })).toBeDisabled();
  await search.fill('made-up health');
  await press(d.getByRole('button', { name: new RegExp(`^${HOSPITAL}`) }));
  await expect(d.getByRole('button', { name: 'Continue to sign in' })).toBeEnabled();
  await expect(d.getByLabel(new RegExp(`Client secret for ${HOSPITAL}`))).toBeVisible(); // each hospital has its own, added here once
  await everyWidth(page, 'find a hospital', [['a hospital', d.getByRole('button', { name: new RegExp(`^${HOSPITAL}`) })]]);

  // Not every hospital is on the list: its address can be pasted instead.
  await press(d.getByRole('button', { name: /It isn’t listed/ }));
  await expect(d.getByRole('link', { name: 'open.epic.com' })).toHaveAttribute('href', 'https://open.epic.com/MyApps/Endpoints');
  await d.getByRole('textbox', { name: 'The health system’s FHIR address' }).fill(fake.base);
  await d.getByRole('textbox', { name: /What to call it/ }).fill(HOSPITAL);
  await everyWidth(page, 'connect a health system', [
    ['its main button', d.getByRole('button', { name: 'Continue to sign in' })],
    ['its close button', d.getByRole('button', { name: 'Close', exact: true })],
  ]);
  await press(d.getByRole('button', { name: 'Continue to sign in' }));

  // The health system's own page, which asks only to read.
  await expect(page.getByRole('heading', { name: HOSPITAL })).toBeVisible();
  await expect(page.getByText(/patient\/Observation\.read/)).toBeVisible();
  await expect(page.getByText(/\.write/)).toHaveCount(0);
  await expect(page.getByText(/patient\/MedicationRequest\.read/)).toBeVisible(); // the hospital's medicine list, offered on Medicines: read only
  await press(page.getByRole('link', { name: 'Allow access' }));

  // Back home: connected, and what came in, in words.
  await expect(page).toHaveURL(/\/settings\/connections$/);
  await toast(page, 'Connected. Bringing records in now.');
  const row = card.getByRole('listitem').filter({ hasText: HOSPITAL });
  await expect(row.getByText(/Last check, .*: 2 results, 1 allergy, in Mar 2024\./)).toBeVisible({ timeout: 45_000 });
  await expect(row.getByText('Connected', { exact: true })).toBeVisible();
  await expect(row.getByText(/Connected since /)).toBeVisible();
  await expect(row.getByText(/Checks every 6 hours/)).toBeVisible();
  // The hospital's page asked how long; it doesn't tell TabberHealth, so the card asks, for Today to warn before it ends.
  await row.getByLabel('How long did you allow access?').selectOption({ label: '1 year' });
  const year = new Date();
  year.setFullYear(year.getFullYear() + 1);
  await expect(row.getByText(new RegExp(`^Access until .*${year.getFullYear()}\\.`))).toBeVisible();

  // Connecting another hospital doesn't offer the one already here.
  await press(card.getByRole('button', { name: 'Connect a health system' }));
  const again = dialog(page, 'Connect Sam’s health system');
  await expect(again.getByText('Already connected')).toBeVisible();
  await expect(again.getByRole('button', { name: new RegExp(`^${HOSPITAL}`) })).toHaveCount(0);
  await press(again.getByRole('button', { name: 'Cancel' }));

  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByText('LDL cholesterol').first()).toBeVisible();
  await expect(page.getByText('142').first()).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(page.getByText('Penicillin').first()).toBeVisible();

  // Nothing of Sam's record went to the health system: only the sign-in and requests for the patient's own records.
  const sent = fake.requests.map((r) => `${r.method} ${r.url} ${r.body}`).join('\n');
  expect(sent).not.toMatch(/Sam|Placeholder|1979|\b142\b|Penicillin/);
});

test('a record in another name waits for someone to say whose it is', async ({ page }) => {
  fake.patient.name = [{ given: ['Robin'], family: 'Otherperson' }];
  fake.records['Observation?laboratory'].push(lab('ldl-2', '13457-7', 'LDL Cholesterol', 118, 'mg/dL', '2026-10-01'));
  await app.signIn(page);
  await connections(page);
  const row = page.getByRole('group', { name: 'Sam’s medical records' }).getByRole('listitem').filter({ hasText: HOSPITAL });
  await press(row.getByRole('button', { name: 'Check now' }));
  await expect(row.getByText(/A download from here is in another name or birth date, so it waits for you to say whose it is/)).toBeVisible({ timeout: 45_000 });
  await expect(row.getByText(/1 result, in Oct 2026\./)).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByText('118')).toHaveCount(0); // not filed
  await connections(page);
  await press(row.getByRole('link', { name: 'Open Review' }));
  await expect(page.getByText(`From ${HOSPITAL}`).first()).toBeVisible();
});

test('whatever goes wrong there is a way back: try again, or sign in again', async ({ page }) => {
  test.setTimeout(180_000);
  await app.signIn(page);
  await connections(page);
  const row = page.getByRole('group', { name: 'Sam’s medical records' }).getByRole('listitem').filter({ hasText: HOSPITAL });
  const chip = (text: string) => expect(row.getByText(text, { exact: true })).toBeVisible({ timeout: 45_000 });
  const again = row.getByRole('button', { name: 'Sign in again' });
  const check = row.getByRole('button', { name: 'Check now' });

  // The hospital goes down: Stale, with both ways back.
  fake.failing = true;
  await press(check);
  await chip('Stale');
  await expect(again).toBeVisible();
  await checkLayout(page, 'a stale connection', [['Sign in again', again]]);

  // Today says which one, and takes you to it.
  await page.goto(`${app.url}/p/${sam}/today`);
  const needs = page.getByRole('region', { name: 'Needs you' });
  await expect(needs.getByText(`${HOSPITAL} couldn’t bring in anything new`, { exact: false })).toBeVisible();
  await press(needs.getByRole('link', { name: 'Check it' }));
  await expect(row).toHaveClass(/conn-here/);

  // Starting to sign in again and changing your mind costs nothing: it recovers on its own once the hospital is back.
  await press(again);
  await press(page.getByRole('link', { name: 'Don’t allow' }));
  await expect(page.getByText(/The sign-in was cancelled or refused/)).toBeVisible();
  await chip('Stale');
  fake.failing = false;
  await press(check);
  await chip('Connected');
  await expect(again).toHaveCount(0);

  // Stale again, and this time signing in again goes through, with access that runs out at once and can't be renewed:
  // the check straight after finds it Disconnected, says why, and only signing in again can help.
  fake.failing = true;
  await press(check);
  await chip('Stale');
  fake.failing = false;
  fake.expiresIn = 60;
  await press(again);
  await press(page.getByRole('link', { name: 'Allow access' }));
  await toast(page, 'Connected. Bringing records in now.');
  await chip('Disconnected');
  await expect(row.getByText(/has run out or was taken back/)).toBeVisible();
  await expect(row.getByText(/First connected /)).toBeVisible();
  await expect(check).toHaveCount(0);
  await expect(page.getByText(/Sam needs signing in again, on their card below/)).toBeVisible();
  await checkLayout(page, 'a disconnected connection', [['Sign in again', again]]);

  fake.expiresIn = 3600;
  await press(again);
  await press(page.getByRole('link', { name: 'Allow access' }));
  await toast(page, 'Connected. Bringing records in now.');
  await chip('Connected');
  await expect(row.getByText(/Connected since /)).toBeVisible();
});

test('disconnect: it lets go of the access, and what came in stays', async ({ page }) => {
  await app.signIn(page);
  await connections(page);
  const card = page.getByRole('group', { name: 'Sam’s medical records' });
  const row = card.getByRole('listitem').filter({ hasText: HOSPITAL });
  await expect(page.getByText('Saved, and connected for Sam.')).toBeVisible(); // the household's section says it too
  await press(row.getByRole('button', { name: 'Disconnect' }));
  const d = dialog(page, `Disconnect ${HOSPITAL}?`);
  await expect(d.getByText(/What it already brought in stays in the record/)).toBeVisible();
  await everyWidth(page, 'disconnect', [
    ['its main button', d.getByRole('button', { name: 'Disconnect' })],
    ['its close button', d.getByRole('button', { name: 'Close', exact: true })],
  ]);
  await press(d.getByRole('button', { name: 'Disconnect' }));
  await toast(page, 'Disconnected, and its access was taken back');
  await expect(card.getByText('Nothing connected.')).toBeVisible();
  expect(fake.revoked).toBeGreaterThan(0);
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByText('LDL cholesterol').first()).toBeVisible();
});

test('Whoop: saving turns it on, and the page says it still has to be connected', async ({ page }) => {
  await app.signIn(page);
  await connections(page);
  await press(page.getByRole('switch', { name: /^Whoop/ }));
  await page.getByRole('textbox', { name: 'Whoop: client ID' }).fill('made-up-whoop-id');
  await page.getByLabel(/^Whoop: client secret/).fill('made-up-whoop-secret');
  await press(page.getByRole('button', { name: 'Save Whoop' }));
  await toast(page, 'Whoop turned on');
  await expect(page.getByText(/Saved, but nobody is connected yet\. Next, press Connect Whoop on a person’s card below\./)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save Whoop' })).toHaveCount(0); // no button that looks broken once it's saved

  const row = page.getByRole('group', { name: 'Sam’s devices' }).getByRole('listitem').filter({ hasText: 'Whoop' });
  await expect(row.getByText('Not connected')).toBeVisible();
  await everyWidth(page, 'connections: Whoop on, not connected', [['Connect Whoop', row.getByRole('button', { name: 'Connect Whoop' })]]);

  // Whoop and Wyze are checked at clock times, the morning after the night's sleep and the evening; hospitals every so many hours.
  const times = page.getByRole('group', { name: 'Check Whoop and Wyze every day at' });
  await expect(times.getByLabel('Time 1')).toHaveValue('09:30');
  await expect(times.getByLabel('Time 2')).toHaveValue('21:30');
  await times.getByLabel('Time 2').fill('20:00');
  await times.getByLabel('Time 2').blur();
  await toast(page, 'Checking Whoop and Wyze at 09:30 and 20:00');
  await times.getByLabel('Time 2').fill('21:30');
  await times.getByLabel('Time 2').blur();
  await toast(page, 'Checking Whoop and Wyze at 09:30 and 21:30');
});
