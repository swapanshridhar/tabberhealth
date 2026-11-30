// Figures TabberHealth has no test for. A foot scan's widths and angles are one test, found when it's read or made so
// on the review screen; a lab's own tests are kept under the names on the report, all at once.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('unknown', async (a) => {
  sam = (await a.setUp()).personId;
});

const report = (rows: string[]) => `Sample Foot Clinic   Gait lab
Patient: PLACEHOLDER, SAM   DOB: 05/23/1979   Collected: 07/09/2024

${rows.join('\n')}
`;
const FOOT = ['Foot Width (Left)   100.8   mm', 'Foot Width (Right)   101.2   mm', 'Foot Length (Left)   254   mm', 'Met Width (Right)   96.3   mm',
  'Hallux Angle Right   11   deg', 'Heel Angle Left   7   deg', 'Peak Pressure Left   245   kPa', 'Contact Area Left   59   cm2'];

async function add(page: Page, name: string, rows: string[]): Promise<void> {
  const api = await app.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await app.textPdf(name, report(rows)) } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await api.dispose();
  await page.goto(`${app.url}/p/${sam}/review/${id}`);
}

test('a foot scan read as lab values is one test, not eight values to map', async ({ page }) => {
  await app.signIn(page);
  await add(page, 'foot-scan.pdf', FOOT);
  const scan = page.getByRole('region', { name: 'The scan' });
  await expect(scan.getByRole('definition').filter({ hasText: '100.8 mm' })).toBeVisible();
  await expect(scan.getByRole('definition').filter({ hasText: '245 kPa' })).toBeVisible();
  await expect(page.getByText('Check these', { exact: false })).toHaveCount(0);
});

test('a report with too few figures to tell is made a test on the review screen', async ({ page }) => {
  await app.signIn(page);
  await add(page, 'foot-widths.pdf', FOOT.slice(0, 3));
  const values = page.getByRole('region', { name: 'Values found' });
  await expect(values.getByRole('heading', { name: 'Check these 3 first' })).toBeVisible();
  await press(page.getByRole('button', { name: 'It’s a test, not lab values' }));
  const d = dialog(page, 'Make it a test');
  await expect(d).toContainText('3 figures become one test');
  await press(d.getByRole('button', { name: 'Make it a test' }));
  await toast(page, 'Now a test. Check its figures, then save it.');
  await expect(page.getByRole('region', { name: 'The scan' }).getByRole('definition').filter({ hasText: '254 mm' })).toBeVisible();
});

test('a lab’s own tests are kept as printed, all at once, and found on Labs', async ({ page }) => {
  await app.signIn(page);
  await add(page, 'own-tests.pdf', ['Lab Special Index   4.2   U', 'Clinic Marker B   17   ng/mL', 'LDL Cholesterol   88   mg/dL']);
  const values = page.getByRole('region', { name: 'Values found' });
  await expect(values.getByRole('heading', { name: 'Check these 2 first' })).toBeVisible();
  await press(values.getByRole('button', { name: 'Keep all 2 as printed' }));
  await toast(page, '2 values kept as printed');
  await press(values.getByRole('button', { name: /Confirm the report/ }));
  await expect(values.getByRole('button', { name: /Confirm the report/ })).toHaveCount(0);

  await go(page, 'Labs');
  const others = page.getByRole('region', { name: 'Other results' });
  await expect(others.getByRole('listitem').filter({ hasText: 'Lab Special Index' })).toContainText('4.2 U');
  await expect(others.getByRole('listitem').filter({ hasText: 'Clinic Marker B' })).toContainText('17 ng/mL');
});
