// The search box (⌘K, /, or the magnifier on a phone): finding a person, a page and a lab value, and asking a question
// from it. Then what it offers someone who may only look.
import { readFileSync } from 'node:fs';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { fixture, isPhone, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };

let sam = '';
let riley = '';
const app = useApp('search', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  // Sam's report of 9 March 2026: LDL 158, HDL 44, TSH 2.1 and the rest.
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await must(api.post(`/api/documents/${id}/confirm`));
  riley = (await (await must(api.post('/api/people', { data: { name: 'Riley', full_name: 'Riley Placeholder', birth_date: '2012-02-03', sex: 'female', other_names: [], my_role: 'caregiver' } }))).json()).id;
  const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: VIEWER.name, password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
  await must(api.put('/api/settings/sections', { data: { paperwork: true, exercise: true } }));
  await api.dispose();
  const them = await a.as(VIEWER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});

test.beforeEach(async ({ page }) => {
  app.ai.reset();
  await app.signIn(page);
});

/** Open it the way this device does: the magnifier on a phone, the button in the sidebar on a computer. */
async function openSearch(page: Page) {
  await press(page.getByRole('button', { name: /^Search or ask/ }).filter({ visible: true }).first());
  const box = page.getByRole('combobox').filter({ visible: true });
  await expect(box).toBeFocused();
  return box;
}

const option = (page: Page, name: string | RegExp) => page.getByRole('option', { name });
const results = (page: Page) => page.getByRole('listbox', { name: 'Results' });

test('a lab value: typed, shown with its number, and opened', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  const box = await openSearch(page);
  await box.fill('bad cholesterol'); // what it's often called
  const ldl = option(page, /^LDL cholesterol/);
  await expect(ldl).toContainText('158 mg/dL · ◆ Borderline');
  await press(ldl);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/labs/ldl$`));
  await expect(page.getByRole('heading', { name: 'LDL cholesterol', level: 1 })).toBeVisible();
  await expect(page.getByRole('combobox').filter({ visible: true }), 'it closes').toHaveCount(0);
});

test('a page, found by what\'s on it rather than its name', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/labs`);
  const box = await openSearch(page);
  await box.fill('allergies');
  await expect(results(page).getByRole('group', { name: 'Go to' }).getByRole('option')).toHaveText([/Profile/]);
  await press(option(page, /Profile/));
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();

  await openSearch(page);
  await page.getByRole('combobox').filter({ visible: true }).fill('wallet');
  await press(option(page, /Emergency card/));
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/emergency$`));
});

test('another person, by name or by the full name on their reports', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/medicines`);
  let box = await openSearch(page);
  await box.fill('riley');
  const people = results(page).getByRole('group', { name: 'People' });
  await expect(people.getByRole('option')).toHaveText([/Riley\s*Switch/]);
  await press(option(page, /^Riley/));
  await expect(page).toHaveURL(new RegExp(`/p/${riley}/today$`));
  await expect(page.getByText("Riley's record ·")).toBeVisible();

  box = await openSearch(page);
  await box.fill('placeholder');
  await expect(results(page).getByRole('group', { name: 'People' }).getByRole('option')).toHaveText([/Sam\s*Switch/, /Riley\s*Showing now/]);
});

test('a question asked from it is answered about the person in view', async ({ page }) => {
  app.ai.onAsk = () => ({ content: 'Your thyroid result was 2.1 mIU/L. A question for your doctor if anything changes.' });
  await page.goto(`${app.url}/p/${sam}/labs`);
  const box = await openSearch(page);
  await box.fill('How is my thyroid?');
  const ask = results(page).getByRole('option').first();
  await expect(ask).toHaveText(/^Ask: “How is my thyroid\?”\s*about Sam$/);
  await press(ask);
  const answer = page.getByRole('article', { name: 'Answer' });
  await expect(answer.getByText('Your thyroid result was 2.1', { exact: false })).toBeVisible({ timeout: 30_000 });
  expect(JSON.stringify(app.ai.requests.at(-1)!.messages)).toContain('How is my thyroid?');
});

test('on a computer: the keyboard opens it, moves through it, and Esc closes it', async ({ page }) => {
  test.skip(isPhone(), 'a phone has no keyboard shortcut');
  // The browser says a dialog closed a moment after it did. On a busy computer that moment is longer: make it 200 ms,
  // so Esc then / straight away meets the late "closed" every time.
  await page.addInitScript(() => {
    window.addEventListener('close', (e) => {
      if ((e as Event & { late?: boolean }).late) return;
      e.stopImmediatePropagation();
      setTimeout(() => e.target!.dispatchEvent(Object.assign(new Event('close'), { late: true })), 200);
    }, true);
  });
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('button', { name: /Search or ask/ }).first()).toBeVisible(); // the page is listening for keys
  await page.locator('body').press('ControlOrMeta+k');
  const box = page.getByRole('combobox');
  await expect(box).toBeFocused();
  await box.press('Escape');
  await expect(box).toBeHidden();
  const focusInBox = () => page.evaluate(() => !!document.activeElement?.closest('dialog.cmdk'));
  await expect.poll(focusInBox, { message: 'the closed box keeps no focus, or the next / is typed into it', timeout: 2000 }).toBe(false);
  await page.locator('body').press('/');
  await expect(box).toBeFocused();
  await page.waitForTimeout(400);
  await expect(box, 'the late "closed" from Esc mustn\'t shut it again').toBeFocused();
  await box.fill('hdl');
  await expect(option(page, /^HDL cholesterol/)).toBeVisible();
  // The question comes first; down once is the marker.
  await expect(results(page).getByRole('option').first()).toHaveAttribute('aria-selected', 'true');
  await box.press('ArrowDown');
  await expect(option(page, /^HDL cholesterol/)).toHaveAttribute('aria-selected', 'true');
  await box.press('Enter');
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/labs/hdl$`));
});

test('a viewer finds and reads, and isn\'t offered ways to add', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/p/${sam}/today`);
  const box = await openSearch(page);
  await expect(results(page).getByRole('group', { name: 'Go to' })).toBeVisible();
  await expect(results(page).getByRole('group', { name: 'Add' })).toHaveCount(0);
  // The sections a household switches on are there to read, and still nothing to add to them.
  await box.fill('insurance');
  await expect(results(page).getByRole('group', { name: 'Go to' }).getByRole('option')).toHaveText([/Paperwork/]);
  await box.fill('workout');
  await expect(results(page).getByRole('group', { name: 'Go to' }).getByRole('option')).toHaveText([/Exercise/]);
  await expect(option(page, /Add paperwork|Log exercise/)).toHaveCount(0);
  await box.fill('ldl');
  await expect(option(page, /^LDL cholesterol/)).toContainText('158 mg/dL');
  await box.fill('riley');
  await expect(results(page).getByRole('group', { name: 'People' }), 'not shared with them').toHaveCount(0);
});
