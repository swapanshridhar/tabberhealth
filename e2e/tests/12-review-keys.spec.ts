// Reviewing a report from the keyboard on a computer: J and K move, E edits, Enter confirms, X leaves a value out,
// ⇧Enter confirms the report. On a phone the keys aren't offered, and a viewer's keys change nothing.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { isPhone, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };

let sam = '';
let doc = '';
const app = useApp('keys', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await a.labReport('2026-08-04', { ldl: 96, hdl: 52, triglycerides: 120, tsh: 2.1, hemoglobin: 14.2, glucose_fasting: 92 }) } }));
  doc = (await up.json()).added[0].id;
  await readReport(api, doc);
  const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: VIEWER.name, password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(VIEWER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});

const values = (page: Page) => page.getByRole('region', { name: 'Values found' });
const current = (page: Page) => values(page).locator('.vrow[aria-current="true"]');
/** The selected value's test name, without the everyday name beside it. */
const nameOf = async (page: Page) => (await current(page).locator('.vrow-name').evaluate((e) => e.firstChild?.textContent ?? ''))!.trim();
const keys = (page: Page) => page.getByLabel('Keyboard shortcuts');

/** What the server holds for each value, by name. */
async function statuses(page: Page): Promise<Record<string, { status: string; value: number }>> {
  const d = await (await page.request.get(`${app.url}/api/documents/${doc}`)).json();
  return Object.fromEntries(d.results.map((r: { name: string; status: string; value: number }) => [r.name, { status: r.status, value: r.value }]));
}

async function openReview(page: Page) {
  await page.goto(`${app.url}/p/${sam}/review/${doc}`);
  await expect(values(page)).toBeVisible();
  await expect(current(page)).toHaveCount(1);
}

test('the keys are listed on a computer, and not on a phone', async ({ page }) => {
  await app.signIn(page);
  await openReview(page);
  if (isPhone()) {
    await expect(keys(page)).toHaveCount(0);
    return;
  }
  await expect(keys(page)).toHaveText(/J\s*K\s*move\s*Enter\s*confirm\s*E\s*edit\s*X\s*reject\s*⇧\s*Enter\s*confirm the report/);
});

test('J and K move; E edits and Enter saves; Esc lets go; Enter confirms; X leaves one out', async ({ page }) => {
  test.skip(isPhone(), 'a phone has no keyboard');
  await app.signIn(page);
  await openReview(page);
  const first = await nameOf(page);
  await page.keyboard.press('j');
  await expect.poll(() => nameOf(page)).not.toBe(first);
  await page.keyboard.press('k');
  await expect.poll(() => nameOf(page)).toBe(first);

  // E: the value is ready to type over; Enter saves it.
  const was = (await statuses(page))[first].value;
  await page.keyboard.press('e');
  const box = current(page).getByRole('textbox', { name: 'Value' });
  await expect(box).toBeFocused();
  await box.press('ControlOrMeta+a');
  await page.keyboard.type(String(was + 1));
  await page.keyboard.press('Enter');
  await toast(page, 'Saved. Check it, then confirm.');
  await expect.poll(async () => (await statuses(page))[first].value).toBe(was + 1);
  await expect(current(page).getByRole('textbox', { name: 'Value' })).toHaveCount(0);

  // E then Esc: nothing changes.
  await page.keyboard.press('e');
  await expect(current(page).getByRole('textbox', { name: 'Value' })).toBeFocused();
  await page.keyboard.type('9');
  await page.keyboard.press('Escape');
  await expect(current(page).getByRole('textbox', { name: 'Value' })).toHaveCount(0);
  expect((await statuses(page))[first].value).toBe(was + 1);

  // Enter confirms the one selected, and moves on.
  await page.keyboard.press('Enter');
  await expect.poll(async () => (await statuses(page))[first].status).toBe('confirmed');
  await expect.poll(() => nameOf(page)).not.toBe(first);

  // Letters typed in the Ask bar are words, not keys.
  const here = await nameOf(page);
  const ask = page.getByRole('textbox', { name: /^Ask about/ }).filter({ visible: true }).first();
  await ask.click();
  await page.keyboard.type('jkx');
  await expect(ask).toHaveValue('jkx');
  expect(await nameOf(page)).toBe(here);
  expect((await statuses(page))[here].status).toBe('pending');
  await ask.fill('');
  await values(page).getByText(here).first().click(); // back to the list

  // X leaves the selected one out, with an Undo.
  await page.keyboard.press('x');
  await toast(page, `${here} left out`);
  await expect.poll(async () => (await statuses(page))[here].status).toBe('rejected');
});

test('⇧Enter confirms the rest of the report', async ({ page }) => {
  test.skip(isPhone(), 'a phone has no keyboard');
  await app.signIn(page);
  await openReview(page);
  await page.keyboard.press('Shift+Enter');
  await expect(page.getByText('Report confirmed')).toBeVisible();
  const all = Object.values(await statuses(page)).map((r) => r.status);
  expect(all.filter((s) => s === 'pending' || s === 'auto')).toEqual([]);
  expect(all.filter((s) => s === 'rejected')).toHaveLength(1);
});

test('a viewer is shown no keys, and pressing them changes nothing', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  // A fresh report, still waiting, so there would be something for the keys to do.
  const api = await app.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await app.labReport('2026-09-04', { ldl: 101, hdl: 50 }) } }));
  const other = (await up.json()).added[0].id;
  await readReport(api, other);
  await api.dispose();
  await page.goto(`${app.url}/p/${sam}/review/${other}`);
  await expect(values(page)).toBeVisible();
  await expect(keys(page)).toHaveCount(0);
  await expect(values(page).getByRole('button', { name: /^(Looks right|Confirm|Edit|Not a value)$/ })).toHaveCount(0);
  if (!isPhone()) {
    for (const k of ['Enter', 'x', 'e', 'Shift+Enter']) await page.keyboard.press(k);
    await expect(values(page).getByRole('textbox', { name: 'Value' })).toHaveCount(0);
  }
  const d = await (await page.request.get(`${app.url}/api/documents/${other}`)).json();
  expect(d.results.every((r: { status: string }) => r.status === 'pending' || r.status === 'auto')).toBe(true);
  expect([403, 404]).toContain((await page.request.post(`${app.url}/api/documents/${other}/confirm`)).status());
});
