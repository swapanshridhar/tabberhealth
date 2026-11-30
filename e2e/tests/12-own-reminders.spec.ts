// Reminders on each person's own phone: a login picks a topic on the household's ntfy server and asks for someone's
// reminders, the person whose record it is allows it, and a dose time reaches exactly the right topics, in the right
// words. A stand-in ntfy on this computer keeps what arrives.
import { FakeReceiver } from '../lib/fake-receiver.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const CASEY = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };
const JORDAN = { name: 'Jordan', email: 'jordan@example.com', password: 'made-up-viewer-password' };
const HOUSEHOLD = '/ntfy/tabberhealth-family';
// Topics sit beside the household's on the same server, so behind the same /ntfy/ path.
const SAMS = '/ntfy/sam-made-up-topic';
const CASEYS = '/ntfy/casey-made-up-topic';
const JORDANS = '/ntfy/jordan-made-up-topic';

const receiver = new FakeReceiver();
let sam = '';
let casey = '';
const app = useApp('own-reminders', async (a) => {
  await receiver.start();
  sam = (await a.setUp({ ai: false })).personId;
  const api = await a.as();
  await must(api.put('/api/settings/general', { data: { ntfy_url: receiver.url(HOUSEHOLD), ha_webhook: '', heartbeat_url: '', heartbeat_problems: true, checkin_reminder: '' } }));
  for (const [who, role] of [[CASEY, 'caregiver'], [JORDAN, 'viewer']] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: false, person_id: null } }));
    const id = (await acc.json()).id;
    if (who === CASEY) casey = id;
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await api.dispose();
});
test.afterAll(async () => {
  await receiver.stop();
});

const card = (page: Page) => page.getByRole('region', { name: 'Reminders on your phone' });
const hhmm = (plusMinutes = 0) => new Date(Date.now() + plusMinutes * 60_000).toISOString().slice(11, 16);

test('a login sets its own topic, sends itself a test, and asks for someone’s reminders', async ({ anotherSession }) => {
  receiver.received = [];
  const page = await anotherSession();
  await app.signIn(page, CASEY);
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'You and display');
  const c = card(page);
  await expect(c.getByText('Your own come without your name; anyone else’s say whose they are.')).toBeVisible();

  // Only a topic name: an address somewhere else is refused before anything is sent.
  const field = c.getByRole('textbox', { name: /^Your ntfy topic/ });
  await field.fill('https://elsewhere.example/steal');
  await press(c.getByRole('button', { name: 'Save topic' }));
  await expect(c.getByRole('alert')).toHaveText('A topic name is up to 64 letters, digits, dashes (-) and underscores (_), with no spaces.');
  expect(receiver.received).toEqual([]);
  // and by the server, whatever the page does
  const r = await page.request.put(`${app.url}/api/me/reminders/topic`, { data: { topic: 'http://elsewhere.example/steal' } });
  expect(r.status()).toBe(422);

  await field.fill('casey-made-up-topic');
  await press(c.getByRole('button', { name: 'Save topic' }));
  await toast(page, 'Topic saved');
  await press(c.getByRole('button', { name: 'Send a test message' }));
  await expect(c.getByRole('status')).toHaveText(/^✓ Sent\./);
  const [t] = receiver.to(CASEYS);
  expect(t.headers.title).toBe('TabberHealth');
  expect(t.body).toBe('A test from TabberHealth. Your reminders will arrive here.');
  expect(receiver.to(HOUSEHOLD), 'a test goes only to the topic').toEqual([]);

  // Sam's reminders: off until asked for, and then waiting until Sam allows it.
  const sw = c.getByRole('switch', { name: /^Sam/ });
  await expect(sw).not.toBeChecked();
  await press(sw);
  await expect(sw).toBeChecked();
  await expect(c.getByText('Waiting to be allowed: Sam, or whoever looks after Sam’s record, chooses under People and access.')).toBeVisible();
  await page.reload();
  await expect(card(page).getByRole('switch', { name: /^Sam/ })).toBeChecked();
});

test('the person whose record it is allows it, and sets their own topic', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page);
  const row = page.getByRole('listitem').filter({ hasText: CASEY.email });
  const allow = row.getByRole('checkbox', { name: 'Casey’s phone may get my reminders' });
  await expect(allow).not.toBeChecked();
  await press(allow);
  await expect(allow).toBeChecked();
  await expect.poll(async () => (await (await page.request.get(`${app.url}/api/people/${sam}/access`)).json()).access.find((r: { account_id: string }) => r.account_id === casey).reminders_allowed).toBe(true);
  await expect(page.getByText('Emergency-only access never gets them.', { exact: false })).toBeVisible();

  await press(page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'You and display', exact: true }));
  const c = card(page);
  await expect(c.getByRole('switch', { name: /^Sam \(you\)/ }), 'their own: on from the start').toBeChecked();
  await c.getByRole('textbox', { name: /^Your ntfy topic/ }).fill('sam-made-up-topic');
  await press(c.getByRole('button', { name: 'Save topic' }));
  await toast(page, 'Topic saved');
});

test('a dose time reaches the household, Sam without a name, Casey named, and not Jordan, who wasn’t allowed', async ({ page }) => {
  test.setTimeout(180_000);
  // Jordan asks too, but Sam never allowed it.
  const jordan = await app.as(JORDAN);
  await must(jordan.put('/api/me/reminders/topic', { data: { topic: 'jordan-made-up-topic' } }));
  await must(jordan.put(`/api/me/reminders/people/${sam}`, { data: { on: true } }));
  await jordan.dispose();
  // Casey sees it's allowed now.
  await app.signIn(page, CASEY);
  await page.goto(`${app.url}/settings/display`);
  await expect(card(page).getByText('Named, as the household’s are.')).toBeVisible();

  receiver.received = [];
  await app.signIn(page);
  const at = hhmm(1); // the next minute; the worker looks every 30 seconds
  await must(page.request.post(`${app.url}/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '10 mg', times: [at], schedule: null, food: 'after', reminders: true } }));
  await expect.poll(() => receiver.to(CASEYS).length, { timeout: 150_000, intervals: [2000] }).toBeGreaterThan(0);
  await expect.poll(() => receiver.to(SAMS).length, { timeout: 10_000 }).toBeGreaterThan(0);
  expect(receiver.to(HOUSEHOLD).map((r) => r.body)).toEqual(['Sam: time for Atorvastatin 10 mg, after food']);
  expect(receiver.to(SAMS).map((r) => r.body)).toEqual(['Time for your Atorvastatin 10 mg, after food']);
  expect(receiver.to(CASEYS).map((r) => r.body)).toEqual(['Sam: time for Atorvastatin 10 mg, after food']);
  for (const r of receiver.received) expect([r.headers.title, r.headers.tags]).toEqual(['Medicines', 'pill']);
  expect(receiver.to(JORDANS), 'asked, but never allowed').toEqual([]);
  expect(receiver.received.map((r) => r.path).sort()).toEqual([CASEYS, HOUSEHOLD, SAMS].sort());
});
