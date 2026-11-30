// Messages to the family's phones through ntfy and Home Assistant, and check-ins with an uptime monitor, all to a
// stand-in receiver on this computer. Each test says exactly what was sent, and that a report's message says nothing
// about whose it is or what it found.
import { FakeReceiver, type Received } from '../lib/fake-receiver.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { chooseFiles, dialog, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };
const NTFY = '/ntfy/tabberhealth-family';
const HA = '/api/webhook/tabberhealth-made-up-id';
const KUMA = '/api/push/made-up-push-token';

const receiver = new FakeReceiver();
let sam = '';
const app = useApp('notify', async (a) => {
  await receiver.start();
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const acc = await must(api.post('/api/accounts', { data: { email: CARER.email, name: CARER.name, password: CARER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(CARER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});
test.afterAll(async () => {
  await receiver.stop();
});

test.beforeEach(async ({ page }) => {
  receiver.status = 200;
  await app.signIn(page);
});

/** Everything a message carried, headers and all, as one string to search. */
const everything = (rs: Received[]) => JSON.stringify(rs.map((r) => ({ path: r.path, headers: r.headers, body: r.body })));
/** Who Sam is and what his report says: none of it belongs in a message about a report. */
const ABOUT_SAM = /Sam|Placeholder|1979|LDL|HDL|cholesterol|TSH|158|Westbridge/i;

const form = (page: Page) => page.locator('form').filter({ has: page.getByRole('textbox', { name: /^ntfy topic address/ }) });

/** Now, plus a few minutes, as the container's clock reads it: UTC. */
const hhmm = (plusMinutes = 0) => new Date(Date.now() + plusMinutes * 60_000).toISOString().slice(11, 16);

test('set up ntfy and Home Assistant in Settings; an address that isn\'t one is refused', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Notifications');
  await expect(page.getByText('The household’s addresses below get every one: each names the person and the medicines, and the evening check-in reminder names who hasn’t checked in yet.', { exact: false })).toBeVisible();
  await expect(page.getByText('Their own reminders come there without their name.', { exact: false })).toBeVisible();
  const f = form(page);
  // Without http:// it's not an address. The browser or the page says so; either way nothing is saved.
  await f.getByRole('textbox', { name: /^ntfy topic address/ }).fill('ntfy.example.com/family');
  await press(f.getByRole('button', { name: 'Save' }));
  await expect(page.getByText('Notification settings saved')).toHaveCount(0);
  expect((await (await page.request.get(`${app.url}/api/settings`)).json()).general.ntfy_url).toBe('');

  await f.getByRole('textbox', { name: /^ntfy topic address/ }).fill(receiver.url(NTFY));
  await f.getByRole('textbox', { name: /^Home Assistant webhook/ }).fill(receiver.url(HA));
  await press(f.getByRole('button', { name: 'Save' }));
  await toast(page, 'Notification settings saved');
  await page.reload();
  await expect(form(page).getByRole('textbox', { name: /^ntfy topic address/ })).toHaveValue(receiver.url(NTFY));
  await expect(form(page).getByRole('textbox', { name: /^Home Assistant webhook/ })).toHaveValue(receiver.url(HA));
  expect(receiver.received, 'saving sends nothing').toEqual([]);
});

test('a report that\'s been read: "6 values ready to review", and nothing about whose or what', async ({ page }) => {
  receiver.received = [];
  await page.goto(`${app.url}/p/${sam}/upload`);
  await chooseFiles(page, page.locator('main'), 'sam-lab-report.pdf');
  await press(dialog(page, 'Add reports').getByRole('button', { name: 'Add 1 file to Sam' }));
  await expect(dialog(page, 'Reading your reports').getByRole('link', { name: 'Review' })).toBeVisible({ timeout: 45_000 });
  await expect.poll(() => receiver.received.length, { timeout: 30_000 }).toBe(2);

  const [ntfy] = receiver.to(NTFY);
  expect(ntfy.method).toBe('POST');
  expect(ntfy.headers.title).toBe('TabberHealth');
  expect(ntfy.headers.tags).toBe('memo');
  expect(ntfy.body).toBe('6 values ready to review');
  const [ha] = receiver.to(HA);
  expect(ha.method).toBe('POST');
  expect(ha.headers['content-type']).toBe('application/json');
  expect(JSON.parse(ha.body)).toEqual({ title: 'TabberHealth', message: '6 values ready to review', person: null });
  expect(everything(receiver.received), 'a name or a result went out').not.toMatch(ABOUT_SAM);
  test.info().annotations.push({ type: 'sent', description: everything(receiver.received) });
});

/** These wait on the server's clock, not on anything the device does, so one device is enough. */
const serverClockOnly = () => test.skip(test.info().project.name !== 'desktop', 'the server\'s clock, the same on every device');

test('a dose time: the reminder names the person and the medicine, as Settings says it will', async ({ page }) => {
  serverClockOnly();
  test.setTimeout(180_000);
  receiver.received = [];
  const at = hhmm(1); // the next minute; the worker looks every 30 seconds
  await must(page.request.post(`${app.url}/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '10 mg', times: [at], schedule: null, food: 'after', reminders: true } }));
  await expect.poll(() => receiver.to(NTFY).length, { timeout: 150_000, intervals: [2000] }).toBeGreaterThan(0);
  await expect.poll(() => receiver.to(HA).length, { timeout: 10_000 }).toBeGreaterThan(0);
  const ntfy = receiver.to(NTFY)[0];
  expect(ntfy.headers.title).toBe('Medicines');
  expect(ntfy.headers.tags).toBe('pill');
  expect(ntfy.body).toBe('Sam: time for Atorvastatin 10 mg, after food');
  expect(JSON.parse(receiver.to(HA)[0].body)).toEqual({ title: 'Medicines', message: 'Sam: time for Atorvastatin 10 mg, after food', person: 'Sam' });
  expect(everything(receiver.received), 'no results, no surname').not.toMatch(/Placeholder|LDL|158|1979/);
  test.info().annotations.push({ type: 'sent', description: everything(receiver.received) });
  // One message for one dose: the worker's next look sends nothing more.
  const count = receiver.received.length;
  await page.waitForTimeout(35_000);
  expect(receiver.received.length).toBe(count);
});

test('the evening check-in nudge, for someone who checked in yesterday but not today', async ({ page }) => {
  serverClockOnly();
  test.setTimeout(150_000);
  receiver.received = [];
  const yesterday = new Date(Date.now() - 86400_000).toISOString().slice(0, 10);
  await must(page.request.post(`${app.url}/api/people/${sam}/checkins`, { data: { feeling: 4, day: yesterday } }));
  await page.goto(`${app.url}/settings/notifications`);
  await form(page).getByLabel(/^Evening check-in reminder/).fill(hhmm(0));
  await press(form(page).getByRole('button', { name: 'Save' }));
  await toast(page, 'Notification settings saved');
  await expect.poll(() => receiver.to(NTFY).length, { timeout: 90_000, intervals: [2000] }).toBeGreaterThan(0);
  const ntfy = receiver.to(NTFY).find((r) => r.headers.title === 'How was today?')!;
  expect(ntfy.headers.tags).toBe('wave');
  expect(ntfy.body).toBe('A 10-second check-in for Sam in TabberHealth.');
  test.info().annotations.push({ type: 'sent', description: everything(receiver.received) });
  await form(page).getByLabel(/^Evening check-in reminder/).fill('');
  await press(form(page).getByRole('button', { name: 'Save' }));
  await toast(page, 'Notification settings saved');
});

test('"Check in now" tells the monitor it\'s up, and carries nothing about anyone', async ({ page }) => {
  receiver.received = [];
  await page.goto(`${app.url}/settings/notifications`);
  const f = form(page);
  await f.getByRole('textbox', { name: /^Check-in address/ }).fill(receiver.url(KUMA));
  await press(f.getByRole('button', { name: 'Check in now' }));
  await expect(f.getByRole('status')).toHaveText('✓ Checked in. Your monitor should show TabberHealth as up.');
  const [kuma] = receiver.to(KUMA);
  expect(kuma.method).toBe('GET');
  expect(kuma.path).toBe(`${KUMA}?status=up&msg=OK`);
  expect(kuma.body).toBe('');
  expect(everything([kuma])).not.toMatch(ABOUT_SAM);

  // A monitor that's broken is said plainly.
  receiver.status = 500;
  await press(f.getByRole('button', { name: 'Check in now' }));
  await expect(f.getByRole('status')).toHaveText('The monitor didn’t answer. Check the address.');
  receiver.status = 200;
  await f.getByRole('textbox', { name: /^Check-in address/ }).fill('');
  await press(f.getByRole('button', { name: 'Save' }));
  await toast(page, 'Notification settings saved');
});

test('a caregiver has no Notifications in Settings, and can\'t change where messages go', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, CARER);
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page);
  await expect(page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Notifications' })).toHaveCount(0);
  await page.goto(`${app.url}/settings/notifications`);
  await expect(page.getByRole('textbox', { name: /^ntfy topic address/ })).toHaveCount(0);
  const r = await page.request.put(`${app.url}/api/settings/general`, { data: { ntfy_url: 'http://elsewhere.example/steal', ha_webhook: '', heartbeat_url: '', heartbeat_problems: true, checkin_reminder: '' } });
  expect([401, 403, 404]).toContain(r.status());
  expect([401, 403, 404]).toContain((await page.request.get(`${app.url}/api/settings`)).status());
});
