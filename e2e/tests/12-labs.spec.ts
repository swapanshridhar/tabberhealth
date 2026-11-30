// A year of cholesterol results with a statin started in the middle: a personal target drawn on the chart, a
// reminder to retest that lands on the Reminders list, and the averages before and after, with the real numbers.
import { expect, test, useApp, type Locator, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };

// Before the statin: LDL 160 and 150, HDL 40 and 42. After: LDL 110 and 98, HDL 46 and 48.
const REPORTS: [string, Record<string, number>][] = [
  ['2025-01-10', { ldl: 160, hdl: 40, triglycerides: 180 }],
  ['2025-04-10', { ldl: 150, hdl: 42, triglycerides: 170 }],
  ['2025-08-10', { ldl: 110, hdl: 46, triglycerides: 130 }],
  ['2025-11-10', { ldl: 98, hdl: 48, triglycerides: 120 }],
];
const STATIN_START = '2025-05-01';

let sam = '';
const app = useApp('labs', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  for (const [on, values] of REPORTS) {
    const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await a.labReport(on, values) } }));
    const id = (await up.json()).added[0].id;
    await readReport(api, id);
    await must(api.post(`/api/documents/${id}/confirm`));
  }
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '20 mg', times: ['21:00'], schedule: null, food: null, reminders: false, started_on: STATIN_START } }));
  for (const [who, role] of [[VIEWER, 'viewer'], [CARER, 'caregiver']] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: false, person_id: null } }));
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await api.dispose();
});

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

/** A date as this browser writes it. */
const shown = (page: Page, iso: string) =>
  page.evaluate((s) => {
    const [y, m, d] = s.split('-').map(Number);
    return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(y, m - 1, d));
  }, iso);

const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);

async function openLdl(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Labs');
  await press(page.getByRole('link', { name: /^LDL cholesterol/ }));
  await expect(page.getByRole('heading', { name: 'LDL cholesterol', level: 1 })).toBeVisible();
}

const chart = (page: Page) => page.getByRole('region', { name: 'LDL cholesterol over time' });
/** Where on the chart a result is drawn, by what it says it is. */
const pointY = async (page: Page, value: number) => {
  const box = (await chart(page).getByRole('button', { name: new RegExp(`^${value} mg/dL on`) }).boundingBox())!;
  return box.y + box.height / 2;
};
const targetLines = (page: Page) => chart(page).locator('line.c-target');

/** The compare table's row for a marker, cell by cell. */
/** A row of the compare table as text. Read with expect.poll: moving the pin draws the table again, and a row read
 * just as it's replaced came back empty on a slow phone. */
async function compareRow(table: Locator, name: string): Promise<string[]> {
  const row = table.getByRole('row').filter({ has: table.page().getByRole('rowheader', { name }) });
  await expect(row).toBeVisible();
  return (await row.locator('th, td').allTextContents()).map((t) => t.replace(/\s+/g, ' ').trim());
}

test('a target the doctor gave: saved, drawn where it belongs, changed and removed', async ({ page }) => {
  await openLdl(page);
  await expect(page.getByText('measured 4 times since January 2025')).toBeVisible();
  await expect(targetLines(page)).toHaveCount(0);

  await press(chart(page).getByRole('button', { name: 'Set target' }));
  const d = dialog(page, 'Set a personal target');
  await expect(d.getByText('For example, “my doctor wants LDL cholesterol under 70”.', { exact: false })).toBeVisible();
  await d.getByRole('textbox', { name: /^Under \(mg\/dL\)/ }).fill('about 100');
  await press(d.getByRole('button', { name: 'Save target' }));
  await expect(d.getByRole('alert')).toHaveText('Use numbers only.');
  await d.getByRole('textbox', { name: /^Under \(mg\/dL\)/ }).fill('100');
  await d.getByRole('textbox', { name: /^Note/ }).fill('Dr Demo, April visit');
  await press(d.getByRole('button', { name: 'Save target' }));
  await toast(page, 'Target saved');
  await expect(d).toHaveCount(0);

  // A dashed line at 100: below the 110 result and above the 98 one, named in the legend and the note.
  await expect(targetLines(page)).toHaveCount(1);
  await expect(chart(page).getByText('Your target')).toBeVisible();
  await expect(chart(page).getByText('Target: Dr Demo, April visit.', { exact: false })).toBeVisible();
  const box = (await targetLines(page).boundingBox())!;
  const line = box.y + box.height / 2;
  expect(line, 'the target is drawn below 110').toBeGreaterThan(await pointY(page, 110));
  expect(line, 'and above 98').toBeLessThan(await pointY(page, 98));

  // It's kept, and opens with what was saved.
  await page.reload();
  await expect(targetLines(page)).toHaveCount(1);
  await press(chart(page).getByRole('button', { name: 'Change target' }));
  await expect(d.getByRole('textbox', { name: /^Under/ })).toHaveValue('100');
  await expect(d.getByRole('textbox', { name: /^Note/ })).toHaveValue('Dr Demo, April visit');
  // A range: at least 50 as well, two lines.
  await d.getByRole('textbox', { name: /^At least/ }).fill('50');
  await press(d.getByRole('button', { name: 'Save target' }));
  await toast(page, 'Target saved');
  await expect(targetLines(page)).toHaveCount(2);

  await press(chart(page).getByRole('button', { name: 'Change target' }));
  await press(d.getByRole('button', { name: 'Remove target' }));
  await toast(page, 'Target removed');
  await expect(targetLines(page)).toHaveCount(0);
  await expect(chart(page).getByText('Your target')).toHaveCount(0);
  await expect(chart(page).getByRole('button', { name: 'Set target' })).toBeVisible();
});

test('remind to retest: on the Reminders list and on Today, and back to the marker', async ({ page }) => {
  await openLdl(page);
  await press(page.getByRole('region', { name: 'Actions' }).getByRole('button', { name: 'Retest reminder' }));
  const d = dialog(page, 'Remind me to retest LDL cholesterol');
  // Six months on is offered first; three months is a tap.
  const when = d.getByRole('group', { name: 'When' });
  await expect(when.getByRole('button', { name: 'In 6 months' })).toHaveAttribute('aria-pressed', 'true');
  await press(when.getByRole('button', { name: 'In 3 months' }));
  await expect(when.getByRole('button', { name: 'In 3 months' })).toHaveAttribute('aria-pressed', 'true');
  // A date of their own: a month from now.
  await d.getByLabel('Due on').fill(day(30));
  await expect(when.getByRole('button', { pressed: true })).toHaveCount(0);
  await press(d.getByRole('button', { name: 'Set reminder' }));
  await toast(page, `Reminder set for ${await shown(page, day(30))}`);
  await expect(d).toHaveCount(0);

  await go(page, 'Today');
  await expect(page.getByRole('region', { name: 'Coming up' }).getByText('Retest LDL cholesterol')).toBeVisible();
  await go(page, 'Reminders');
  const row = page.getByRole('region', { name: 'Coming up' }).getByRole('listitem').filter({ hasText: 'Retest LDL cholesterol' });
  await expect(row).toContainText(await shown(page, day(30)));
  await expect(row).toContainText('in 4 weeks');
  await press(row.getByRole('link', { name: /^LDL cholesterol/ }));
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/labs/ldl$`));
  await expect(page.getByRole('heading', { name: 'LDL cholesterol', level: 1 })).toBeVisible();
});

test('compare LDL and HDL before and after the statin, with the averages', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/labs`);
  await page.getByRole('checkbox', { name: 'Compare LDL cholesterol' }).check();
  const bar = page.getByRole('region', { name: 'Compare markers' });
  await expect(bar).toContainText('LDL cholesterol selected. Pick up to 3 more');
  await expect(bar.getByRole('button', { name: 'Compare' })).toBeDisabled();
  await page.getByRole('checkbox', { name: 'Compare HDL cholesterol' }).check();
  await press(bar.getByRole('button', { name: 'Compare' }));
  await expect(page).toHaveURL(/\/labs\/compare\?m=ldl,hdl$/);
  await expect(page.getByRole('heading', { name: 'LDL cholesterol · HDL cholesterol', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'LDL cholesterol', exact: true })).toContainText('98 mg/dL');
  await expect(page.getByRole('region', { name: 'HDL cholesterol', exact: true })).toContainText('48 mg/dL');

  // Pin on the statin's start, as offered.
  const periods = page.getByRole('region', { name: 'Compare periods' });
  await press(periods.getByRole('button', { name: `Atorvastatin start · ${await shown(page, STATIN_START)}` }));
  await expect(page).toHaveURL(new RegExp(`pivot=${STATIN_START}`));
  const table = periods.getByRole('table');
  // (160 + 150) / 2 = 155 before, (110 + 98) / 2 = 104 after: 33% lower. HDL 41 to 47: 15% higher.
  await expect.poll(() => compareRow(table, 'LDL cholesterol')).toEqual(['LDL cholesterol', '155 mg/dL', '104 mg/dL', '↓ 33%', '2 · 2']);
  await expect.poll(() => compareRow(table, 'HDL cholesterol')).toEqual(['HDL cholesterol', '41 mg/dL', '47 mg/dL', '↑ 15%', '2 · 2']);
  await expect(table.getByRole('rowheader', { name: 'Triglycerides' }), 'only the markers chosen').toHaveCount(0);
  await expect(periods.getByText("These moved together; that doesn't mean one caused the other.", { exact: false })).toBeVisible();

  // A date of their own: only January's results are before 1 March.
  await periods.getByLabel('Pin on', { exact: true }).fill('2025-03-01');
  await expect(page).toHaveURL(/pivot=2025-03-01/);
  // 160 before; (150 + 110 + 98) / 3 = 119.3 after: 25% lower.
  await expect.poll(() => compareRow(table, 'LDL cholesterol')).toEqual(['LDL cholesterol', '160 mg/dL', '119 mg/dL', '↓ 25%', '1 · 3']);
  // Before the first result, nothing has two sides.
  await periods.getByLabel('Pin on', { exact: true }).fill('2024-06-01');
  await expect(periods.getByText('No marker has results on both sides of this date yet.')).toBeVisible();
  await press(periods.getByRole('button', { name: 'Remove pin' }));
  await expect(periods.getByRole('table')).toHaveCount(0);
  await expect(page).not.toHaveURL(/pivot=/);
});

test('one marker\'s own before and after: the statin is offered, the numbers match', async ({ page }) => {
  await openLdl(page);
  await press(chart(page).getByRole('button', { name: 'Compare before / after Atorvastatin 20 mg' }));
  const section = page.getByRole('region', { name: `Before and after ${await shown(page, STATIN_START)}` });
  await expect(section).toBeVisible();
  await expect.poll(() => compareRow(section.getByRole('table'), 'LDL cholesterol')).toEqual(['LDL cholesterol', '155 mg/dL', '104 mg/dL', '↓ 33%', '2 · 2']);
  await press(chart(page).getByRole('button', { name: 'Stop comparing' }));
  await expect(section).toHaveCount(0);
});

test('a viewer can read the chart and compare, and can\'t set a target or a reminder', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/p/${sam}/labs/ldl`);
  await expect(chart(page).getByRole('img', { name: /^LDL cholesterol over time: 4 results/ })).toBeVisible();
  for (const name of [/target/, 'Retest reminder', 'Add to visit questions']) await expect(page.getByRole('button', { name })).toHaveCount(0);
  await page.goto(`${app.url}/p/${sam}/labs/compare?m=ldl,hdl&pivot=${STATIN_START}`);
  await expect.poll(() => compareRow(page.getByRole('region', { name: 'Compare periods' }).getByRole('table'), 'LDL cholesterol')).toEqual(['LDL cholesterol', '155 mg/dL', '104 mg/dL', '↓ 33%', '2 · 2']);

  for (const r of [
    await page.request.put(`${app.url}/api/people/${sam}/targets/ldl`, { data: { low: null, high: 70, note: null } }),
    await page.request.post(`${app.url}/api/people/${sam}/reminders`, { data: { text: 'Retest LDL cholesterol', due_on: day(10), analyte: 'ldl' } }),
  ]) expect([403, 404]).toContain(r.status());
  const series = await (await page.request.get(`${app.url}/api/people/${sam}/labs/ldl`)).json();
  expect(series.target).toBeNull();
});

test('a caregiver sets a target, and Sam sees it', async ({ page, anotherSession }) => {
  const carer = await anotherSession();
  await app.signIn(carer, CARER);
  await carer.goto(`${app.url}/p/${sam}/labs/ldl`);
  await press(chart(carer).getByRole('button', { name: 'Set target' }));
  const d = dialog(carer, 'Set a personal target');
  await d.getByRole('textbox', { name: /^Under/ }).fill('70');
  await press(d.getByRole('button', { name: 'Save target' }));
  await toast(carer, 'Target saved');

  await page.goto(`${app.url}/p/${sam}/labs/ldl`);
  await expect(targetLines(page)).toHaveCount(1);
  await expect(chart(page).getByRole('button', { name: 'Change target' })).toBeVisible();
});
