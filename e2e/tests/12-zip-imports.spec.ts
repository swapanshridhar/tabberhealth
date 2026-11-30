// An Apple Health export and a patient portal's health summary (a C-CDA inside an IHE XDM folder), each a ZIP, from
// the Upload page to the numbers on Body and Labs; and the same file again adds nothing. Made up when the test runs.
import { appleHealthZip, xdmZip, zip } from '../lib/importfiles.js';
import { must } from '../lib/app.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { dialog, go, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const SUMMARY_ON = '2026-09-15';

let sam = '';
let summary: Buffer;
const app = useApp('zips', async (a) => {
  sam = (await a.setUp()).personId;
  summary = xdmZip(await a.ccda(SUMMARY_ON));
  const api = await a.as();
  const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: VIEWER.name, password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(VIEWER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

/** From the Upload page: choose the file, add it, and the sheet that follows. */
async function upload(page: Page, file: { name: string; mimeType: string; buffer: Buffer }) {
  await page.goto(`${app.url}/p/${sam}/upload`);
  await expect(page.getByRole('heading', { name: 'Add a report', level: 1 })).toBeVisible();
  const chooser = page.waitForEvent('filechooser');
  await press(page.getByRole('button', { name: /Choose files/ }));
  await (await chooser).setFiles(file);
  const d = dialog(page, 'Add reports');
  await expect(d.getByRole('list', { name: 'Files to add' }).getByText(file.name)).toBeVisible();
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  return dialog(page, 'Reading your reports');
}

const cards = (page: Page) => page.getByRole('group', { name: 'Choose a reading to chart' });
const recent = (page: Page) => page.getByRole('region', { name: 'Recent readings' });
const appleZip = () => ({ name: 'export.zip', mimeType: 'application/zip', buffer: appleHealthZip() });

test('an Apple Health export: its readings on Body, steps counted once, pounds in kilograms', async ({ page }) => {
  const reading = await upload(page, appleZip());
  await expect(reading.getByText('Apple Health export · 5 readings')).toBeVisible({ timeout: 45_000 });
  await press(reading.getByRole('button', { name: 'Done' }));

  await go(page, 'Body');
  await expect(cards(page).getByRole('button', { name: /^Weight\s*79\.6\s*kg.*2 readings$/ })).toBeVisible();
  await expect(cards(page).getByRole('button', { name: /^Blood pressure\s*131\/84\s*mmHg.*1 reading$/ })).toBeVisible();
  // Apple writes "count/min"; it reads as every other heart rate does.
  await expect(cards(page).getByRole('button', { name: /^Resting heart rate\s*61\s*bpm.*1 reading$/ })).toBeVisible();
  // The phone's 7,500 and the watch's 6,900 are the same walks: the day is the larger, not the sum.
  await expect(cards(page).getByRole('button', { name: /^Steps\s*7,500\s*steps.*1 reading$/ })).toBeVisible();
  await expect(cards(page).getByRole('button', { name: /^Sleep/ }), 'Apple’s sleep isn’t brought in').toHaveCount(0);
  await press(cards(page).getByRole('button', { name: /^Weight/ }));
  await expect(recent(page).getByRole('listitem').filter({ hasText: '79.6 kg' }).getByText(/· Apple Health · export\.zip$/)).toBeVisible();
  await expect(recent(page).getByRole('listitem').filter({ hasText: /^80 kg/ }), '176.4 lb').toBeVisible();

  await go(page, 'Records');
  await expect(page.getByText('Apple Health export · 5 readings')).toBeVisible();
  await expect(page.getByText(/export\.zip · \d+ KB · read from structured data/)).toBeVisible();
});

test('the same export again adds nothing, and a later one adds only what\'s new', async ({ page }) => {
  // The same file: refused before it's read.
  let reading = await upload(page, appleZip());
  await expect(reading.getByText('Already in this record')).toBeVisible();

  // A later export holds all the old readings and one new weight.
  reading = await upload(page, { name: 'export-later.zip', mimeType: 'application/zip', buffer: appleHealthZip(['BodyMass|kg|1|79.1']) });
  await expect(reading.getByText('Apple Health export · 1 reading', { exact: true })).toBeVisible({ timeout: 45_000 });
  await press(reading.getByRole('button', { name: 'Done' }));
  await go(page, 'Body');
  await expect(cards(page).getByRole('button', { name: /^Weight\s*79\.1\s*kg.*3 readings$/ })).toBeVisible();
  await expect(cards(page).getByRole('button', { name: /^Steps\s*7,500\s*steps.*1 reading$/ })).toBeVisible();
  await expect(cards(page).getByRole('button', { name: /^Blood pressure\s*131\/84\s*mmHg.*1 reading$/ })).toBeVisible();
});

test('an export cut off part-way says so in plain words, and adds nothing', async ({ page }) => {
  const whole = appleHealthZip(['BodyMass|kg|0|50']);
  const xml = /<\?xml[\s\S]*<\/HealthData>\n/.exec(whole.toString('latin1'))![0];
  const cut = zip({ 'apple_health_export/export.xml': Buffer.from(xml.slice(0, xml.indexOf('value="50"')), 'latin1') });
  const reading = await upload(page, { name: 'export-cut.zip', mimeType: 'application/zip', buffer: cut });
  const item = reading.getByRole('listitem').filter({ hasText: 'export-cut.zip' });
  await expect(item).toContainText('The Health app’s export in this ZIP is damaged or incomplete, so it couldn’t be read. Export it again and add the new file.', { timeout: 45_000 });
  await expect(item, 'not the parser\'s words').not.toContainText(/line \d|column|tag|export\.xml/);
  await press(reading.getByRole('button', { name: 'Done' }));
  await go(page, 'Body');
  await expect(cards(page).getByRole('button', { name: /^Weight\s*79\.1\s*kg.*3 readings$/ })).toBeVisible();
});

test('a portal\'s health summary ZIP: one record in it, its results on Labs and its readings on Body', async ({ page }) => {
  const reading = await upload(page, { name: 'HealthSummary.zip', mimeType: 'application/zip', buffer: summary });
  await expect(reading.getByText('HealthSummary.zip · 1 file', { exact: true })).toBeVisible({ timeout: 45_000 });
  await press(reading.getByRole('button', { name: 'Done' }));

  // The record inside it, read from its codes rather than by the AI; the folder's other files left alone.
  await go(page, 'Records');
  const record = page.getByRole('listitem').filter({ hasText: 'Health summary (made-up demo record)' });
  await expect(record).toContainText('6 values');
  await expect(record).toContainText(/DOC0001\.XML · \d+ KB · read from structured data · 6 auto-checked/);
  await expect(page.getByText(/METADATA|STYLE\.XSL|INDEX\.HTM|README/)).toHaveCount(0);
  expect(app.ai.requests.filter((r) => JSON.stringify(r.messages).includes('Health summary')), 'nothing went to the AI').toEqual([]);

  await go(page, 'Labs');
  const marker = (name: RegExp) => page.getByRole('link', { name });
  await expect(marker(/^LDL cholesterol.*101\s*mg\/dL/)).toBeVisible();
  await expect(marker(/^HDL cholesterol.*44\s*mg\/dL/)).toBeVisible();
  await expect(marker(/^HbA1c.*5\.8\s*%/)).toBeVisible();
  await expect(marker(/^TSH.*2\s*/)).toBeVisible();
  await press(marker(/^LDL cholesterol/));
  await expect(page.getByRole('heading', { name: 'LDL cholesterol', level: 1 })).toBeVisible();
  const row = page.getByRole('region', { name: /over time/ }).or(page.locator('table.marker-table')).getByRole('row').filter({ hasText: '101' });
  await expect(row.first()).toContainText('Lakeside Family Medicine (made-up)');

  await go(page, 'Body');
  await press(cards(page).getByRole('button', { name: /^Weight/ }));
  await expect(recent(page).getByRole('listitem').filter({ hasText: '78.4 kg' })).toBeVisible();
  await press(cards(page).getByRole('button', { name: /^Blood pressure/ }));
  await expect(recent(page).getByRole('listitem').filter({ hasText: '128/82' })).toBeVisible();
});

test('the same summary again is refused, and nothing is doubled', async ({ page }) => {
  const reading = await upload(page, { name: 'HealthSummary.zip', mimeType: 'application/zip', buffer: summary });
  await expect(reading.getByText('Already in this record')).toBeVisible();
  // Downloaded again, the ZIP is a new file around the same record.
  const fresh = await app.ccda(SUMMARY_ON);
  const again = await upload(page, { name: 'HealthSummary (1).zip', mimeType: 'application/zip', buffer: xdmZip(fresh, 'Downloaded again.') });
  // The record inside is the same file, so nothing new comes in, and it says so (it said "0 files").
  await expect(again.getByText('HealthSummary (1).zip · already in this record', { exact: true })).toBeVisible({ timeout: 45_000 });
  await page.goto(`${app.url}/p/${sam}/labs/ldl`);
  await expect(page.getByText('measured 1 time since September 2026')).toBeVisible();
  const weights = (await (await page.request.get(`${app.url}/api/people/${sam}/vitals?metric=weight`)).json()).vitals;
  expect(weights.filter((r: { value: number }) => r.value === 78.4)).toHaveLength(1);
});

test('a viewer sees what came in, and can\'t add a ZIP', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByRole('link', { name: /^LDL cholesterol.*101\s*mg\/dL/ })).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(cards(page).getByRole('button', { name: /^Steps\s*7,500/ })).toBeVisible();
  const refused = await page.request.post(`${app.url}/api/people/${sam}/documents`, { multipart: { files: { name: 'export.zip', mimeType: 'application/zip', buffer: appleHealthZip() } } });
  expect([403, 404]).toContain(refused.status());
});
