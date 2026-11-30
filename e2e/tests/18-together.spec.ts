// Reports that are one test: read together when added, or joined afterwards. A report added again is spotted.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { chooseFiles, dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('together', async (a) => {
  sam = (await a.setUp()).personId;
});

const foot = (side: string, peak: number, area: number, clinic = 'Gait Lab') => `${clinic}, Sample Clinic
Patient: Placeholder, Sam   DOB: 23/05/1979
Date of study: 12 Mar 2026
Foot pressure, ${side} foot

Peak pressure : ${peak} kPa
Contact area : ${area} cm2
`;

type File = { name: string; mimeType: string; buffer: Buffer };

async function openSheet(page: Page) {
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: /^Upload( a report)?$/ }).first());
  return dialog(page, 'Add a scan or its report');
}

async function review(page: Page, reading: ReturnType<typeof dialog>) {
  await press(reading.getByRole('link', { name: 'Review', exact: true }).first());
  await expect(page).toHaveURL(/\/review\//);
}

test('two reports added one by one are joined into one', async ({ page }) => {
  await app.signIn(page);
  const d = await openSheet(page);
  await chooseFiles(page, d, await app.textPdf('ankle-left.pdf', foot('left', 201, 55, 'Ankle Lab')), await app.textPdf('ankle-right.pdf', foot('right', 214, 57, 'Ankle Lab')));
  await expect(d.getByRole('switch', { name: /Read them together/ })).toBeVisible();
  await press(d.getByRole('button', { name: 'Add 2 files to Sam' }));
  const reading = dialog(page, 'Reading your reports');
  await expect(reading.getByRole('link', { name: 'Review', exact: true })).toHaveCount(2);
  await review(page, reading);

  await press(page.getByRole('button', { name: 'Join with another report' }));
  const join = dialog(page, 'Join with another report');
  await expect(join.getByRole('checkbox')).toHaveCount(1);
  await press(join.getByRole('checkbox'));
  await press(join.getByRole('button', { name: 'Join 2 reports' }));
  await toast(page, 'Joined. Reading them as one report');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('ankle-');
  const scan = page.getByRole('region', { name: 'The scan' });
  await expect(scan.getByText('page 2', { exact: false }).first()).toBeVisible();
  await expect(page.getByText('2 pages', { exact: false }).first()).toBeVisible();

  await go(page, 'Records');
  await expect(page.getByText(/ankle-left\.pdf \+ ankle-right\.pdf/).first()).toBeVisible();
});

test('printouts from two machines, added together, are one report', async ({ page }) => {
  await app.signIn(page);
  const d = await openSheet(page);
  await chooseFiles(page, d, await app.textPdf('left-foot.pdf', foot('left', 245, 59)), await app.textPdf('right-foot.pdf', foot('right', 262, 61)));
  await press(d.getByRole('switch', { name: /Read them together/ }));
  await press(d.getByRole('button', { name: 'Add as one report to Sam' }));
  const reading = dialog(page, 'Reading your reports');
  await expect(reading.getByRole('link', { name: 'Review', exact: true })).toHaveCount(1);
  await review(page, reading);

  const scan = page.getByRole('region', { name: 'The scan' });
  // each machine's figures, with the page they're printed on
  const figure = (text: string) => scan.getByRole('definition').filter({ hasText: text });
  await expect(figure('245 kPa')).toContainText('page 1');
  await expect(figure('262 kPa')).toContainText('page 2');
  await expect(figure('59 cm2')).toContainText('page 1');
  await expect(figure('61 cm2')).toContainText('page 2');
});

test('the same report added again is spotted, and "keep both" is the person\'s call', async ({ page }) => {
  await app.signIn(page);
  const knee = await app.textPdf('knee.pdf', `Sunrise Imaging Centre
Patient: Placeholder, Sam   DOB: 23/05/1979
Date of study: 02 Feb 2026
MRI LEFT KNEE WITHOUT CONTRAST

FINDINGS:
Small joint effusion. Meniscus 4 mm, cartilage 2.1 mm, ligament 7 mm, bursa 12 mm, patella 41 mm.

IMPRESSION:
Small effusion.
`);
  let d = await openSheet(page);
  await chooseFiles(page, d, knee);
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  await expect(dialog(page, 'Reading your reports').getByRole('link', { name: 'Review', exact: true })).toBeVisible();

  // a fresh download: other bytes, the same pages
  const again: File = { ...knee, name: 'knee (1).pdf', buffer: Buffer.concat([knee.buffer, Buffer.from('\n%again\n')]) };
  d = await openSheet(page);
  await chooseFiles(page, d, again);
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  const reading = dialog(page, 'Reading your reports');
  await expect(reading.getByText('looks like a copy', { exact: false })).toBeVisible();
  await review(page, reading);

  const notice = page.getByRole('alert').filter({ hasText: 'This looks like a report that’s already in the record.' });
  await expect(notice).toBeVisible();
  await expect(notice.getByRole('button', { name: 'Remove this copy' })).toBeVisible();
  await press(notice.getByRole('button', { name: 'It’s a different report, keep both' }));
  await toast(page, 'Kept both');
  await expect(notice).toHaveCount(0);
});
