// A lab report from upload to chart, and a report that prints someone else's name.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { chooseFiles, dialog, go, isPhone, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
let riley = '';
const app = useApp('reports', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const r = await must(api.post('/api/people', { data: { name: 'Riley', full_name: 'Riley Placeholder', birth_date: '2012-02-03', sex: 'female', my_role: 'caregiver', other_names: [] } }));
  riley = (await r.json()).id;
  await api.dispose();
});

/** Through the upload sheet, on whichever page has its button. */
async function upload(page: Page, file: string) {
  await press(page.getByRole('button', { name: 'Upload', exact: true }));
  const d = dialog(page, 'Add reports');
  await expect(d.getByRole('radio', { name: 'Sam' }), 'whose record is on screen').toBeChecked();
  await chooseFiles(page, d, file);
  await expect(d.getByRole('list', { name: 'Files to add' }).getByText(file)).toBeVisible();
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  return dialog(page, 'Reading your reports');
}

test('upload a lab report, see it being read, open review', async ({ page }) => {
  await app.ai.reset();
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Records');
  await expect(page.getByRole('heading', { name: 'No documents yet' })).toBeVisible();

  app.ai.delay = 1500; // long enough to see it being read
  const reading = await upload(page, 'sam-lab-report.pdf');
  await expect(reading.getByText(/Waiting to be read|Reading/).first()).toBeVisible();
  await expect(reading.getByText(/Reading in the background for Sam/)).toBeVisible();
  // You can close the sheet and it carries on.
  await expect(reading.getByText(/\d+ values? ready to review/)).toBeVisible({ timeout: 45_000 });
  app.ai.delay = 0;
  await expect(reading.getByText("Done reading. Check the values before they join Sam's charts.")).toBeVisible();
  await press(reading.getByRole('link', { name: 'Review', exact: true }));
  await expect(page).toHaveURL(/\/review\//);
  await expect(page.getByRole('heading', { name: /^Review: /, level: 1 })).toBeVisible();
  await expect(page.getByText('Name and date of birth match')).toBeVisible();
});

test('the page sits beside the values; a value is corrected and the report confirmed', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/review`);
  await expect(page.getByRole('heading', { name: 'To review' })).toBeVisible();
  await press(page.getByRole('link', { name: 'Review', exact: true }));

  // The page drawn from the PDF, actually loaded.
  const panel = page.getByRole('region', { name: 'Report page' });
  const img = panel.getByRole('img', { name: /Page 1 of sam-lab-report.pdf/ });
  await expect(img).toBeVisible();
  await expect.poll(() => img.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0)).toBe(true);
  // Beside the values on a computer, above them on a phone: both on the same page either way.
  const values = page.getByRole('region', { name: 'Values found' });
  await expect(values.getByText('LDL', { exact: false }).first()).toBeVisible();
  const [a, b] = [await panel.boundingBox(), await values.boundingBox()];
  if (!isPhone()) expect(b!.x, 'the values sit to the right of the page').toBeGreaterThan(a!.x + a!.width - 1);

  // Correct the LDL, which the lab printed as 158.
  const ldl = values.locator('.vrow').filter({ hasText: 'LDL' });
  await expect(ldl.getByText('158')).toBeVisible();
  await press(ldl.getByRole('button', { name: 'Edit' }));
  await ldl.getByRole('textbox', { name: 'Value' }).fill('148');
  await press(ldl.getByRole('button', { name: 'Save' }));
  await toast(page, 'Saved. Check it, then confirm.');
  await expect(ldl.getByText('148')).toBeVisible();

  // That one value on its own: it's saved, and still saved after a reload.
  const id = /review\/([^/?]+)/.exec(page.url())![1];
  const corrected = async () => {
    const d = await (await page.request.get(`${app.url}/api/documents/${id}`)).json();
    return d.results.find((r: { value: number }) => r.value === 148)?.status;
  };
  await press(ldl.getByRole('button', { name: /^(Looks right|Confirm)$/ }));
  await expect.poll(corrected).toBe('confirmed');
  await page.reload();
  await expect(values).toBeVisible();
  await expect.poll(corrected).toBe('confirmed');

  // Confirm the rest.
  const attention = values.getByRole('button', { name: /^Looks right$/ });
  for (let i = await attention.count(); i > 0 && (await values.getByRole('heading', { name: /^Check / }).count()) > 0; i--) {
    await press(attention.first());
  }
  await press(values.getByRole('button', { name: /Confirm the report|^Confirm these/ }));
  if (await values.getByRole('button', { name: /Confirm the report/ }).count()) await press(values.getByRole('button', { name: /Confirm the report/ }));
  await expect(page.getByText('Report confirmed')).toBeVisible();
  await expect(page.getByText(/\d+ values? now in the charts/)).toBeVisible();
});

test('it appears on Labs, on the marker\'s chart and on the timeline', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Labs');
  await expect(page.getByRole('heading', { name: 'Labs', level: 1 })).toBeVisible();
  const row = page.getByRole('link', { name: /LDL/ }).filter({ visible: true }).first();
  await expect(row).toBeVisible();
  await press(row);
  await expect(page).toHaveURL(/\/labs\/ldl/);
  await expect(page.getByRole('heading', { name: /LDL/, level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: /LDL.* over time/ })).toBeVisible();
  // The corrected value, in the list of results and on the chart's own label.
  await expect(page.getByRole('region', { name: 'All results' }).getByText('148', { exact: false }).first()).toBeVisible();
  await expect(page.getByRole('region', { name: 'All results' }).getByText('158')).toHaveCount(0);
  await expect(page.getByRole('region', { name: /LDL.* over time/ }).locator('svg').first()).toBeVisible();

  await go(page, 'Timeline');
  await expect(page.getByRole('heading', { name: 'Timeline', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'March 2026' }).getByRole('link', { name: /Westbridge/ })).toBeVisible();
});

test('deleting a report takes its values with it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Records');
  await press(page.getByRole('button', { name: 'Remove sam-lab-report.pdf' }));
  const d = dialog(page, 'Remove this document?');
  await press(d.getByRole('button', { name: 'Keep it' }));
  await expect(d).toHaveCount(0);
  await expect(page.getByText('sam-lab-report.pdf').first()).toBeVisible();

  await press(page.getByRole('button', { name: 'Remove sam-lab-report.pdf' }));
  await press(d.getByRole('button', { name: 'Remove document and its values' }));
  await toast(page, 'sam-lab-report.pdf removed');
  await expect(page.getByRole('heading', { name: 'No documents yet' })).toBeVisible();

  await go(page, 'Labs');
  await expect(page.getByRole('heading', { name: 'No lab results yet' })).toBeVisible();
  await go(page, 'Timeline');
  await expect(page.getByText(/Westbridge/)).toHaveCount(0);
  await page.goto(`${app.url}/p/${sam}/labs/ldl`);
  await expect(page.getByText(/No confirmed .* results yet/)).toBeVisible();
});

test('a report printing another name holds at "Whose report is this?" until chosen, then goes to the chosen person', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/records`);
  const reading = await upload(page, 'alex-lab-report.pdf');
  await expect(reading.getByText(/whose is it\?/)).toBeVisible({ timeout: 45_000 });
  await press(reading.getByRole('link', { name: 'Review', exact: true }));

  const held = page.getByRole('alert').filter({ hasText: 'Whose report is this?' });
  await expect(held).toBeVisible();
  await expect(held.getByText('Nothing on it goes into anyone’s record until you choose.')).toBeVisible();
  await expect(held.getByText(/EXAMPLE, ALEX|Alex Example/i).first()).toBeVisible();
  await expect(page.getByText('✕ Doesn’t match')).toBeVisible();
  // Held: nothing can be confirmed.
  await expect(page.getByRole('button', { name: /Confirm the report|^Confirm these/ })).toBeDisabled();
  const values = page.getByRole('region', { name: 'Values found' });
  await press(values.getByRole('button', { name: /^Looks right$/ }).first());
  await toast(page, 'Say whose report this is first.');

  // It isn't on anyone's charts yet.
  const before = await (await page.request.get(`${app.url}/api/people/${sam}/labs`)).json();
  expect(JSON.stringify(before)).not.toContain('"ldl"');

  // Riley is someone else on the list.
  await held.getByLabel('Someone else').selectOption({ label: 'Riley' });
  await press(held.getByRole('button', { name: 'It’s theirs' }));
  await toast(page, 'Moved to Riley’s record');
  await expect(page).toHaveURL(new RegExp(`/p/${riley}/review/`));
  await expect(page.getByRole('alert').filter({ hasText: 'Whose report is this?' })).toHaveCount(0);

  await press(values.getByRole('button', { name: /Confirm the report/ }));
  await expect(page.getByText('Report confirmed')).toBeVisible();

  await page.goto(`${app.url}/p/${riley}/labs/ldl`);
  await expect(page.getByRole('region', { name: 'All results' }).getByText('120').first()).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByRole('heading', { name: 'No lab results yet' })).toBeVisible();
});
