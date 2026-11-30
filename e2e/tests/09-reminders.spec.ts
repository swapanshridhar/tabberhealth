// Every reminder in one place, whenever it falls: from a scan's card to the list and back, changing and cancelling one,
// what Today and the Scans page say about it, and who may touch it.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { dialog, go, isPhone, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const SIMPLE = { name: 'Pat', email: 'pat@example.com', password: 'made-up-simple-password' };

let sam = '';
const app = useApp('reminders', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  for (const [who, role, simple] of [[VIEWER, 'viewer', false], [SIMPLE, 'caregiver', true]] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: simple, person_id: null } }));
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await api.dispose();
});

const reminders = (page: Page) => page.goto(`${app.url}/p/${sam}/reminders`);
const section = (page: Page, name: string) => page.getByRole('region', { name });

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

test('it can be reached from the menu and from the search box', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Reminders');
  await expect(page.getByRole('heading', { name: 'Reminders', level: 1 })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'No reminders yet' })).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/today`);
  await press(page.getByRole('button', { name: /Search or ask/ }).filter({ visible: true }).first());
  await page.getByRole('combobox').filter({ visible: true }).fill('follow-up');
  await press(page.getByRole('option', { name: /Reminders/ }));
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/reminders`));
});

test('a repeat scan months away: on the scan\'s card, on the list, and back to the scan', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: 'Add test or scan' }));
  const d = dialog(page, 'Add a test or scan');
  await d.getByLabel('Type').selectOption({ label: 'MRI' });
  await d.getByRole('textbox', { name: 'Part of the body' }).fill('left knee');
  await d.getByLabel('Date of the test').fill(day(-10));
  await d.getByRole('textbox', { name: 'Impression or conclusion' }).fill('Small joint effusion.');
  await d.getByRole('textbox', { name: 'Follow-up' }).fill('Repeat MRI in 6 months.');
  await press(d.getByRole('button', { name: 'Add test or scan' }));
  await toast(page, /Scan added\. Reminder set for/);

  // Not on Today: it's too far off. But Today says there's something, and how to get to it.
  await go(page, 'Today');
  const coming = section(page, 'Coming up');
  await expect(coming.getByText('Nothing in the next 60 days. 1 reminder after that.')).toBeVisible();
  await expect(coming.getByText('MRI follow-up')).toHaveCount(0);
  await press(coming.getByRole('link', { name: 'All reminders' }));
  await expect(section(page, 'Coming up').getByText('MRI follow-up: Repeat MRI in 6 months.')).toBeVisible();

  // The card, without opening it.
  await go(page, 'Tests and scans');
  await expect(page.getByText(/Follow-up around .*, counted from the scan date\./)).toBeVisible();
  await press(page.getByRole('link', { name: /^Reminder set for/ }));
  await expect(page).toHaveURL(/\/reminders\?r=/);
  // And back: the list says where it came from, and the scan opens unfolded.
  await press(section(page, 'Coming up').getByRole('link', { name: /^MRI · left knee,/ }));
  await expect(page).toHaveURL(/\/imaging\?scan=/);
  await expect(page.getByText('Small joint effusion.').last()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Edit' })).toBeVisible();
});

test('past due first, then by date; add, change, done, undo, delete', async ({ page }) => {
  await reminders(page);
  // Both are needed.
  await press(page.getByRole('button', { name: 'Add reminder' }));
  let d = dialog(page, 'Add a reminder');
  await press(d.getByRole('button', { name: 'Add reminder' }));
  await expect(d.getByText('Say what this is for')).toBeVisible();
  await expect(d.getByText('Choose a date')).toBeVisible();
  await d.getByRole('textbox', { name: 'What to remember' }).fill('Book the eye test');
  await d.getByLabel('When').fill(day(-3));
  await press(d.getByRole('button', { name: 'Add reminder' }));
  await expect(d).toHaveCount(0);

  await press(page.getByRole('button', { name: 'Add reminder' }));
  d = dialog(page, 'Add a reminder');
  await d.getByRole('textbox', { name: 'What to remember' }).fill('Ask about the flu jab');
  await d.getByLabel('When').fill(day(20));
  await press(d.getByRole('button', { name: 'Add reminder' }));
  await expect(d).toHaveCount(0);

  await expect(section(page, 'Past due').getByText('Book the eye test')).toBeVisible();
  await expect(section(page, 'Past due').getByText('3 days ago')).toBeVisible();
  const rows = section(page, 'Coming up').getByRole('listitem');
  await expect(rows.first()).toContainText('Ask about the flu jab'); // sooner than the MRI's
  await expect(rows.last()).toContainText('MRI follow-up');
  const headings = await page.getByRole('heading', { level: 2 }).allTextContents();
  expect(headings.indexOf('Past due')).toBeLessThan(headings.indexOf('Coming up'));

  // Change the words and the date: it moves.
  await press(page.getByRole('button', { name: 'Change “Book the eye test”' }));
  const e = dialog(page, 'Change this reminder');
  await expect(e.getByRole('textbox', { name: 'What to remember' })).toHaveValue('Book the eye test');
  await expect(e.getByLabel('When')).toHaveValue(day(-3));
  await e.getByRole('textbox', { name: 'What to remember' }).fill('Book the eye test for Sam');
  await e.getByLabel('When').fill(day(5));
  await press(e.getByRole('button', { name: 'Save' }));
  await expect(e).toHaveCount(0);
  await expect(section(page, 'Past due')).toHaveCount(0);
  await expect(section(page, 'Coming up').getByRole('listitem').first()).toContainText('Book the eye test for Sam');

  // Done goes into a folded group, and undo brings it back.
  await press(page.getByRole('button', { name: 'Mark “Book the eye test for Sam” done' }));
  await toast(page, 'Marked done');
  await expect(section(page, 'Coming up').getByText('Book the eye test for Sam')).toHaveCount(0);
  const undo = page.getByRole('button', { name: 'Undo “Book the eye test for Sam”' });
  await expect(undo).toBeHidden();
  await press(page.getByText('Done (1)'));
  await press(undo);
  await expect(section(page, 'Coming up').getByText('Book the eye test for Sam')).toBeVisible();

  // Delete asks first.
  await press(page.getByRole('button', { name: 'Delete “Book the eye test for Sam”' }));
  let del = dialog(page, 'Delete this reminder?');
  await press(del.getByRole('button', { name: 'Cancel' }));
  await expect(del).toHaveCount(0);
  await expect(section(page, 'Coming up').getByText('Book the eye test for Sam')).toBeVisible();
  await press(page.getByRole('button', { name: 'Delete “Book the eye test for Sam”' }));
  del = dialog(page, 'Delete this reminder?');
  await press(del.getByRole('button', { name: 'Delete reminder' }));
  await toast(page, 'Reminder deleted');
  await expect(page.getByText('Book the eye test for Sam', { exact: false }).filter({ visible: true })).toHaveCount(0);
  await page.reload();
  await expect(section(page, 'Coming up').getByText('Ask about the flu jab')).toBeVisible();
  await expect(page.getByText('Book the eye test for Sam')).toHaveCount(0);
});

test('finished on Today, it\'s in the done group here', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  const coming = section(page, 'Coming up');
  await press(coming.getByRole('button', { name: 'Mark “Ask about the flu jab” done' }));
  await toast(page, 'Marked done');
  await press(coming.getByRole('link', { name: 'All reminders' }));
  await expect(page.getByText('Done (1)')).toBeVisible();
  await press(page.getByText('Done (1)'));
  await press(page.getByRole('button', { name: 'Undo “Ask about the flu jab”' }));
  await expect(section(page, 'Coming up').getByText('Ask about the flu jab')).toBeVisible();
});

test('a scan with no reminder says why, and one can be set from its card', async ({ page }) => {
  const api = await app.as();
  const post = (body: object) => must(api.post(`/api/people/${sam}/imaging`, { data: { facility: null, ordered_by: null, findings: null, impression: null, ...body } }));
  await post({ modality: 'ct', body_part: 'no date in the words', studied_on: day(-40), follow_up: 'Orthopaedic review.' });
  await post({ modality: 'ct', body_part: 'filed long after', studied_on: '2019-01-01', follow_up: 'Repeat in 6 months.' });
  await post({ modality: 'ct', body_part: 'no date on the scan', studied_on: null, follow_up: 'Repeat in 6 months.' });
  await post({ modality: 'ct', body_part: 'nothing to follow up', studied_on: day(-40), follow_up: null });
  await api.dispose();

  await page.goto(`${app.url}/p/${sam}/imaging`);
  const card = (part: string) => page.locator('.scan-row').filter({ hasText: part });
  await expect(card('no date in the words').getByText('No date in this follow-up, so there’s no reminder.')).toBeVisible();
  await expect(card('filed long after').getByText(/over a year ago, so there’s no reminder\./)).toBeVisible();
  await expect(card('filed long after').getByRole('button', { name: 'Set a reminder' })).toHaveCount(0);
  await expect(card('no date on the scan').getByText('This scan has no date, so its follow-up can’t be counted and there’s no reminder.')).toBeVisible();
  await expect(card('nothing to follow up').getByText(/reminder/i)).toHaveCount(0);

  await press(card('no date in the words').getByRole('button', { name: 'Set a reminder' }));
  const d = dialog(page, 'Set a reminder');
  await expect(d.getByRole('textbox', { name: 'What to remember' })).toHaveValue('CT scan follow-up: Orthopaedic review.');
  await d.getByLabel('When').fill(day(30));
  await press(d.getByRole('button', { name: 'Set reminder' }));
  await expect(d).toHaveCount(0);
  const link = card('no date in the words').getByRole('link', { name: /^Reminder set for/ });
  await expect(link).toBeVisible();
  await expect(card('no date in the words').getByRole('button', { name: 'Set a reminder' })).toHaveCount(0);

  // Cancel it from the list, and the card stops claiming one, while the follow-up's words stay.
  await press(link);
  const row = section(page, 'Coming up').getByRole('listitem').filter({ hasText: 'Orthopaedic review.' });
  await expect(row.getByRole('link', { name: /^CT scan · no date in the words,/ })).toBeVisible();
  await press(row.getByRole('button', { name: /^Delete/ }));
  await press(dialog(page, 'Delete this reminder?').getByRole('button', { name: 'Delete reminder' }));
  await toast(page, 'Reminder deleted');
  await go(page, 'Tests and scans');
  await expect(card('no date in the words').getByText('No date in this follow-up, so there’s no reminder.')).toBeVisible();
  await expect(card('no date in the words').getByRole('link', { name: /^Reminder/ })).toHaveCount(0);
});

test('a visit\'s follow-up: linked both ways, and changing the reminder changes what the visit says', async ({ page }) => {
  const api = await app.as();
  const v = await (await must(api.post(`/api/people/${sam}/visits`, { data: { at: new Date(Date.now() - 7 * 86400_000).toISOString(), provider: 'Dr Morgan Demo', specialty: null, reason: null, notes: null, followups: [] } }))).json();
  await must(api.patch(`/api/people/${sam}/visits/${v.id}`, { data: { at: v.at, provider: v.provider, specialty: null, reason: null, notes: null, followups: [{ text: 'Repeat lipid panel', due_on: day(90) }] } }));
  await must(api.post(`/api/people/${sam}/reminders`, { data: { text: 'Retest LDL', due_on: day(95), analyte: 'ldl' } }));
  await api.dispose();

  await reminders(page);
  const list = section(page, 'Coming up');
  await expect(list.getByRole('link', { name: /^LDL/ })).toHaveAttribute('href', new RegExp(`/labs/ldl$`));
  await press(page.getByRole('button', { name: 'Change “Repeat lipid panel”' }));
  const e = dialog(page, 'Change this reminder');
  await e.getByRole('textbox', { name: 'What to remember' }).fill('Repeat lipid panel, fasting');
  await press(e.getByRole('button', { name: 'Save' }));
  await expect(e).toHaveCount(0);
  await press(list.getByRole('link', { name: /^visit with Dr Morgan Demo,/ }));
  await expect(page).toHaveURL(new RegExp(`/visits/${v.id}`));
  await expect(page.getByRole('region', { name: 'Follow-ups' }).getByRole('textbox', { name: 'Follow-up' })).toHaveValue('Repeat lipid panel, fasting');
  await expect(page.getByRole('region', { name: 'Follow-ups' }).getByText('Reminder set')).toBeVisible();

  // Deleted, the visit stops saying so, and saving it doesn't set it again.
  await reminders(page);
  await press(page.getByRole('button', { name: 'Delete “Repeat lipid panel, fasting”' }));
  await press(dialog(page, 'Delete this reminder?').getByRole('button', { name: 'Delete reminder' }));
  await toast(page, 'Reminder deleted');
  await page.goto(`${app.url}/p/${sam}/visits/${v.id}`);
  const fu = page.getByRole('region', { name: 'Follow-ups' });
  await expect(fu.getByRole('textbox', { name: 'Follow-up' })).toHaveValue('Repeat lipid panel, fasting');
  await expect(fu.getByText('Reminder set')).toHaveCount(0);
});

test('a viewer can read them and can\'t change anything', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await reminders(page);
  await expect(section(page, 'Coming up').getByText('MRI follow-up')).toBeVisible();
  await expect(section(page, 'Coming up').getByRole('link', { name: /^MRI · left knee,/ })).toBeVisible();
  for (const name of ['Add reminder', /^Mark /, /^Change /, /^Delete /, /^Undo /]) {
    await expect(page.getByRole('button', { name })).toHaveCount(0);
  }
  // Nor does the server let them, whatever the page shows.
  const id = (await (await page.request.get(`${app.url}/api/people/${sam}/reminders`)).json()).upcoming[0].id;
  expect((await page.request.delete(`${app.url}/api/people/${sam}/reminders/${id}`)).status()).toBe(404);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await expect(page.getByText('No date in this follow-up, so there’s no reminder.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Set a reminder' })).toHaveCount(0);
});

test('simple mode keeps its three sections and shows what\'s near', async ({ anotherSession }) => {
  const api = await app.as();
  await must(api.post(`/api/people/${sam}/reminders`, { data: { text: 'Bring the old reports', due_on: day(4) } }));
  await api.dispose();
  const page = await anotherSession();
  await app.signIn(page, SIMPLE);
  await page.goto(`${app.url}/p/${sam}/reminders`);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/today`));
  await expect(page.getByRole('navigation', { name: 'Sections' }).getByRole('link')).toHaveCount(3);
  await expect(section(page, 'Coming up').getByText('Bring the old reports')).toBeVisible();
  await expect(section(page, 'Coming up').getByText('MRI follow-up')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'All reminders' })).toHaveCount(0);
});

test('on a phone it\'s under More, with what it\'s for', async ({ page }) => {
  test.skip(!isPhone(), 'the tab bar is only on a phone');
  await page.goto(`${app.url}/p/${sam}/more`);
  await expect(page.getByRole('navigation', { name: 'More sections' }).getByRole('link', { name: /^Reminders/ })).toContainText('Retests and follow-ups');
});
