// A record over the years: restarts, backups and restores, handing a child's record over, large text, Hindi, themes.
import { mkdirSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { ADMIN, App, BACKUP_PASSPHRASE, must } from '../lib/app.js';
import { fillSignIn, goSettings, isPhone, openAccountMenu, press, dialog, toast, go } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const CHILD = { name: 'Kit', email: 'kit@example.com', password: 'made-up-child-password' };
let kit = '';

const app = useApp('life', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Levothyroxine', kind: 'rx', dose: '50 mcg', times: ['08:00'], schedule: null, food: 'empty', reminders: true } }));
  await must(api.post(`/api/people/${sam}/visits`, { data: { at: new Date(Date.now() + 7 * 86400_000).toISOString(), provider: 'Dr Morgan Demo', specialty: null, reason: null, notes: null, followups: [] } }));
  const r = await must(api.post('/api/people', { data: { name: 'Kit', full_name: 'Kit Placeholder', birth_date: '2006-01-15', sex: null, my_role: 'caregiver', other_names: [] } }));
  kit = (await r.json()).id;
  await must(api.post(`/api/people/${kit}/medications`, { data: { name: 'Cetirizine', kind: 'otc', dose: '5 mg', times: [], schedule: null, food: null, reminders: false } }));
  await must(api.post('/api/accounts', { data: { email: CHILD.email, name: CHILD.name, password: CHILD.password, is_admin: false, simple_mode: false, person_id: null } }));
  await api.dispose();
});

test('restart the container and everything\'s still there', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page.getByRole('heading', { name: /Levothyroxine/ })).toBeVisible();

  // Off the page first: one left open keeps asking while the server stops, and how often it's caught is down to timing.
  await page.goto('about:blank');
  await app.restart();

  await app.signIn(page);
  await page.goto(`${app.url}/`);
  await expect(page).toHaveURL(/\/today/);
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page.getByRole('heading', { name: /Levothyroxine/ })).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/visits`);
  await expect(page.getByRole('region', { name: 'Coming up' }).getByRole('link', { name: /Dr Morgan Demo/ })).toBeVisible();
});

test('run a backup from Settings, restore it into a fresh container, and the data is back', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/`);
  await goSettings(page, 'Backups');
  await expect(page.getByRole('button', { name: 'Back up now' }), 'off until there is a passphrase').toBeDisabled();
  await page.getByRole('textbox', { name: /^Passphrase/ }).fill(BACKUP_PASSPHRASE);
  await page.getByRole('textbox', { name: 'Type it again' }).fill(BACKUP_PASSPHRASE);
  await press(page.getByRole('button', { name: 'Save', exact: true }));
  await toast(page, 'Backup settings saved');
  await press(page.getByRole('button', { name: 'Back up now' }));
  await expect(page.getByRole('status').filter({ hasText: /✓/ })).toBeVisible({ timeout: 60_000 });
  const row = page.getByRole('table').getByText(/^tabberhealth-.*\.tar\.age$/);
  await expect(row).toBeVisible();
  const file = (await row.textContent())!;
  expect(app.backupFiles()).toContain(file);

  // The way docs/install.md says to, on an empty data folder.
  const root = mkdtempSync(join(process.env.E2E_TMP ?? tmpdir(), 'th-e2e-'));
  const data = join(root, 'data');
  mkdirSync(data);
  const out = await App.restoreInto(data, app.backups, file, BACKUP_PASSPHRASE);
  expect(out).toContain('Restored.');

  const again = new App(`restored-${test.info().project.name}`, { data, backups: app.backups });
  await again.start(app.ai);
  try {
    const p = await anotherSession();
    await p.goto(`${again.url}/`);
    await fillSignIn(p, ADMIN);
    await expect(p).toHaveURL(/\/today/);
    await p.goto(`${again.url}/p/${sam}/medicines`);
    await expect(p.getByRole('heading', { name: /Levothyroxine/ })).toBeVisible();
    await p.goto(`${again.url}/p/${kit}/medicines`);
    await expect(p.getByRole('heading', { name: /Cetirizine/ })).toBeVisible();
    await expect(p.getByRole('listitem').getByRole('link', { name: /Sam/ }).first()).toBeAttached();
    await p.close();
  } finally {
    await again.stop({ keepData: true });
    await again.wipeData();
  }
});

test('hand over a child\'s record; they accept, and it becomes theirs', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/settings`);
  const c = page.locator('section.person-card').filter({ has: page.getByRole('heading', { name: 'Kit', level: 3 }) });
  await expect(c.getByText('Hand this record over to Kit')).toBeVisible();
  await expect(c.getByText('Kit is 18 or older, so this may be a good time.', { exact: false })).toBeVisible();
  await c.getByLabel('Their account').selectOption({ label: `${CHILD.name} · ${CHILD.email}` });
  await press(c.getByRole('button', { name: 'Offer it to them' }));
  await toast(page, 'Offer sent.');
  await expect(c.getByText('Waiting for Kit to accept.', { exact: false })).toBeVisible();

  const kidPage = await anotherSession();
  await kidPage.goto(`${app.url}/`);
  await fillSignIn(kidPage, CHILD);
  await press(kidPage.getByRole('button', { name: 'I understand' }));
  await expect(kidPage.getByText('Sam is offering you Kit’s health record', { exact: false })).toBeVisible();
  await press(kidPage.getByRole('button', { name: 'Look at the offer' }));
  const d = dialog(kidPage, /Take over Kit’s record/);
  await expect(d.getByText('Sam can still see it')).toBeVisible();
  await press(d.getByRole('button', { name: 'It’s mine' }));
  await expect(d).toHaveCount(0);
  await expect(kidPage).toHaveURL(new RegExp(`/p/${kit}/`));
  await kidPage.goto(`${app.url}/p/${kit}/medicines`);
  await expect(kidPage.getByRole('heading', { name: /Cetirizine/ })).toBeVisible();

  // Sam left unticked: gone from Sam's record list.
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Kit', level: 3 })).toHaveCount(0);
  await page.goto(`${app.url}/p/${kit}/medicines`);
  await expect(page).not.toHaveURL(new RegExp(`/p/${kit}/`));
});

test('delete a person: typed name needed, and the record is gone', async ({ page }) => {
  const api = await app.as();
  const r = await must(api.post('/api/people', { data: { name: 'Robin', full_name: 'Robin Placeholder', birth_date: '1950-07-07', sex: null, my_role: 'caregiver', other_names: [] } }));
  const robin = (await r.json()).id;
  await must(api.post(`/api/people/${robin}/medications`, { data: { name: 'Aspirin', kind: 'otc', times: [], schedule: null, food: null, reminders: false } }));
  await api.dispose();

  await app.signIn(page);
  await page.goto(`${app.url}/settings`);
  const c = page.locator('section.person-card').filter({ has: page.getByRole('heading', { name: 'Robin', level: 3 }) });
  await press(c.getByRole('button', { name: 'Delete record' }));
  const d = dialog(page, "Delete Robin's record");
  await expect(d.getByRole('button', { name: 'Delete for good' })).toBeDisabled();
  await d.getByRole('textbox', { name: /Type “Robin” to confirm/ }).fill('Rob');
  await expect(d.getByRole('button', { name: 'Delete for good' })).toBeDisabled();
  await d.getByRole('textbox', { name: /Type “Robin” to confirm/ }).fill('Robin');
  await press(d.getByRole('button', { name: 'Delete for good' }));
  await toast(page, "Robin's record was deleted");
  await expect(page.getByRole('heading', { name: 'Robin', level: 3 })).toHaveCount(0);
  await page.goto(`${app.url}/p/${robin}/medicines`);
  await expect(page).not.toHaveURL(new RegExp(robin));
  const gone = await page.request.get(`${app.url}/api/people/${robin}/medications`);
  expect(gone.status()).toBe(404);
});

/** Nothing sticking out sideways, in the large text of simple mode and in Hindi's longer words. */
async function noSidewaysScroll(page: Page) {
  const over = await page.evaluate(() => {
    const w = document.documentElement.clientWidth;
    return { scroll: document.documentElement.scrollWidth - w, body: document.body.scrollWidth - w };
  });
  expect(over.scroll, 'the page doesn\'t scroll sideways').toBeLessThanOrEqual(1);
}

test('large-text simple mode, and the language switch to Hindi', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/settings/display`);
  await press(page.getByRole('switch', { name: /Simple mode/ }));
  await expect(page).toHaveURL(/\/p\/[^/]+\/today|\/settings/);
  // Switched over before leaving the page: going straight away can cut off the change on its way to the server.
  await expect(page.locator('html')).toHaveAttribute('data-simple', 'true');
  await page.goto(`${app.url}/`);
  await expect(page.locator('html')).toHaveAttribute('data-simple', 'true');
  const sections = page.getByRole('navigation', { name: 'Sections' });
  await expect(sections.getByRole('link')).toHaveText(['Today', 'Medicines', 'Visits']);
  // Large text: the body is bigger than in the ordinary screens.
  const size = await page.locator('.simple-main').evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  expect(size).toBeGreaterThanOrEqual(18);

  // A dose, a big button.
  await press(sections.getByRole('link', { name: 'Medicines' }));
  await expect(page.getByText('Levothyroxine').first()).toBeVisible();
  await noSidewaysScroll(page);

  await press(page.getByRole('button', { name: 'हिन्दी' }));
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
  await expect(sections.getByRole('link').first()).toHaveText('आज');
  await expect(page.getByRole('button', { name: 'English' })).toBeVisible();
  for (const name of ['दवाइयाँ', 'आज']) {
    const link = sections.getByRole('link').filter({ hasText: name });
    if (await link.count()) {
      await press(link);
      await noSidewaysScroll(page);
    }
  }
  await press(sections.getByRole('link').nth(2));
  await noSidewaysScroll(page);
  await expect(page.locator('body')).not.toContainText(/\{name\}|\{n\}|\{date\}|undefined/);

  // And back, and out.
  await press(page.getByRole('button', { name: 'English' }));
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await press(page.getByRole('button', { name: 'Leave simple mode' }));
  await expect(page.locator('html')).not.toHaveAttribute('data-simple', 'true');
});

test('dark and light theme, each holds after a reload', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/settings/display`);
  const group = page.getByRole('group', { name: 'Appearance' }).filter({ visible: true }).last();
  const bg = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const lum = (rgb: string) => {
    const [r, g, b] = rgb.match(/[\d.]+/g)!.map(Number);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  await press(group.getByRole('button', { name: 'Dark' }));
  await expect.poll(async () => lum(await bg())).toBeLessThan(80);
  await page.reload();
  await expect.poll(async () => lum(await bg()), 'dark stays after a reload').toBeLessThan(80);

  await press(page.getByRole('group', { name: 'Appearance' }).filter({ visible: true }).last().getByRole('button', { name: 'Light' }));
  await expect.poll(async () => lum(await bg())).toBeGreaterThan(200);
  await page.reload();
  await expect.poll(async () => lum(await bg()), 'light stays after a reload').toBeGreaterThan(200);

  // The other way in: the account menu, on Today's page.
  await page.goto(`${app.url}/p/${sam}/today`);
  await openAccountMenu(page);
  await page.getByRole('menu').getByRole('combobox', { name: 'Appearance' }).selectOption('dark');
  await expect.poll(async () => lum(await bg())).toBeLessThan(80);
  await page.getByRole('menu').getByRole('combobox', { name: 'Appearance' }).selectOption('light');
  void go; void isPhone;
});
