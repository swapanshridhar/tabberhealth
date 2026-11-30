// Scans and X-rays: a written report is read and checked; a picture is only kept.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { checkLayout } from '../lib/layout.js';
import { chooseFiles, dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('scans', async (a) => {
  sam = (await a.setUp()).personId;
});

/** From the Scans page, in the sheet for a scan. Returns the sheet once it's reading. */
async function uploadScan(page: Page, file: string | { name: string; mimeType: string; buffer: Buffer }) {
  await press(page.getByRole('button', { name: /^Upload( a report)?$/ }).first());
  const d = dialog(page, 'Add a scan or its report');
  await expect(d.getByText('A picture of the scan is only kept: no AI looks at it.')).toBeVisible();
  await chooseFiles(page, d, file);
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  return dialog(page, 'Reading your reports');
}

test('upload a scan\'s report: its words sit beside the page, and "It matches the report" confirms it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Tests and scans');
  await expect(page.getByRole('heading', { name: 'No tests or scans yet' })).toBeVisible();

  const reading = await uploadScan(page, 'sam-chest-xray-report.pdf');
  await press(reading.getByRole('link', { name: 'Review', exact: true }).or(reading.getByRole('link', { name: 'Open', exact: true })));
  await expect(page).toHaveURL(/\/review\//);

  const panel = page.getByRole('region', { name: 'Report page' });
  await expect(panel.getByRole('img', { name: /Page 1 of sam-chest-xray-report.pdf/ })).toBeVisible();
  const scan = page.getByRole('region', { name: 'The scan' });
  await expect(scan.getByRole('heading', { name: /^X-ray/ })).toBeVisible();
  await expect(scan.getByText('Normal chest radiograph.')).toBeVisible();
  await expect(scan.getByText('The lungs are clear.', { exact: false })).toBeVisible();
  await expect(scan.getByText('Repeat chest X-ray in 6 months.')).toBeVisible();
  await expect(scan.getByText('Copied from the report.', { exact: false })).toBeVisible();

  await press(scan.getByRole('button', { name: 'It matches the report' }));
  // Six months from the 15 Oct 2026 printed on the report.
  await toast(page, 'Saved. Reminder set for Apr 15, 2027');
  await expect(scan.getByRole('button', { name: 'It matches the report' })).toHaveCount(0);
});

test('a reminder from "repeat in N months" comes up on Today when it falls due', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  // Done five months ago, to repeat at six: due within Today's 60 days.
  const reading = await uploadScan(page, await app.datedScanReport(5, 6));
  await press(reading.getByRole('link', { name: 'Review', exact: true }).or(reading.getByRole('link', { name: 'Open', exact: true })));
  await press(page.getByRole('region', { name: 'The scan' }).getByRole('button', { name: 'It matches the report' }));
  await toast(page, /Saved\. Reminder set for/);
  await go(page, 'Today');
  const coming = page.getByRole('region', { name: 'Coming up' });
  await expect(coming.getByText('Ultrasound follow-up: Repeat ultrasound in 6 months.')).toBeVisible();
  // The X-ray's isn't due for a while yet, so it doesn't crowd the list.
  await expect(coming.getByText('X-ray follow-up')).toHaveCount(0);
  await press(coming.getByRole('button', { name: /Mark .*Ultrasound follow-up.* done/ }));
  await expect(coming.getByText('Ultrasound follow-up')).toHaveCount(0);
});

test('the scan is on the timeline, and opens from there', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Timeline');
  const row = page.getByRole('region', { name: 'October 2026' }).getByRole('link', { name: /X-ray/ });
  await expect(row).toBeVisible();
  await press(row);
  await expect(page).toHaveURL(/\/imaging/);
  await press(page.getByRole('button', { name: /^X-ray · chest/ }));
  await expect(page.getByText('Normal chest radiograph.').first()).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open the report' })).toBeVisible();
});

test('add one by hand, edit it, delete it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: 'Add test or scan' }));
  const d = dialog(page, 'Add a test or scan');
  await d.getByLabel('Type').selectOption({ label: 'MRI' });
  await d.getByRole('textbox', { name: 'Part of the body' }).fill('left knee');
  await d.getByLabel('Date of the test').fill('2026-06-01');
  await d.getByRole('textbox', { name: 'Clinic or hospital' }).fill('Example Imaging');
  await d.getByRole('textbox', { name: 'Impression or conclusion' }).fill('Small joint effusion.');
  await press(d.getByRole('button', { name: 'Add test or scan' }));
  await toast(page, 'Scan added');
  await expect(d).toHaveCount(0);
  const row = page.getByRole('button', { name: /MRI · left knee/ });
  await expect(row).toBeVisible();
  // The filter appears once there are two kinds of scan.
  await press(page.getByRole('group', { name: 'Which tests and scans' }).getByRole('button', { name: 'MRI' }));
  await expect(page.getByRole('button', { name: /^X-ray · chest/ })).toHaveCount(0);
  await press(page.getByRole('group', { name: 'Which tests and scans' }).getByRole('button', { name: 'All' }));

  await press(row);
  await press(page.getByRole('button', { name: 'Edit' }));
  const e = dialog(page, 'Edit this test or scan');
  await expect(e.getByRole('textbox', { name: 'Part of the body' })).toHaveValue('left knee');
  await e.getByRole('textbox', { name: 'Part of the body' }).fill('right knee');
  await press(e.getByRole('button', { name: 'Save' }));
  await expect(e).toHaveCount(0);
  await expect(page.getByRole('button', { name: /MRI · right knee/ })).toBeVisible();

  await press(page.getByRole('button', { name: 'Delete' }));
  const del = dialog(page, 'Delete this scan?');
  await press(del.getByRole('button', { name: 'Delete' }));
  await expect(del).toHaveCount(0);
  await expect(page.getByRole('button', { name: /MRI/ })).toHaveCount(0);
});

test('a picture uploaded as a scan shows "Nothing was read", and goes to no AI', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  const asked = app.ai.requests.length;
  const reading = await uploadScan(page, 'scan-picture.png');
  await press(reading.getByRole('link', { name: /^(Review|Open)$/ }));
  const scan = page.getByRole('region', { name: 'The scan' });
  await expect(scan.getByText('Nothing was read from this file.', { exact: false })).toBeVisible();
  await expect(scan.getByRole('button', { name: 'Add findings' })).toBeVisible();
  expect(app.ai.requests.length, 'nothing was asked of the AI').toBe(asked);

  // Who, where and when are filled in right on the page, as on a report.
  const doctor = scan.getByRole('textbox', { name: 'Doctor who asked for it' });
  await expect(doctor).toHaveValue('');
  await doctor.fill('Dr Morgan Demo');
  await doctor.press('Tab');
  await toast(page, 'Saved');
  const place = scan.getByRole('textbox', { name: 'Clinic or place' });
  await place.fill('Made-up Imaging Centre');
  await place.press('Enter');
  await expect(page.getByText('Made-up Imaging Centre').first()).toBeVisible();
  await expect(doctor).toHaveValue('Dr Morgan Demo');
  await expect(page.getByRole('button', { name: 'Read again' })).toBeVisible();
  await press(scan.getByRole('button', { name: 'Add findings' }));
  const e = dialog(page, 'Edit this test or scan');
  await press(e.getByRole('button', { name: 'Add a measurement' }));
  await e.getByRole('textbox', { name: 'Measurement 1: what it measures' }).fill('Made-up area');
  await e.getByRole('textbox', { name: 'Measurement 1: value' }).fill('59');
  await e.getByRole('textbox', { name: 'Measurement 1: unit' }).fill('cm2');
  await e.getByRole('textbox', { name: 'What the report says' }).fill('Made-up printed words');
  await checkLayout(page, 'editing a test\'s measurements');
  await press(e.getByRole('button', { name: 'Save' }));
  await expect(e).toHaveCount(0);
  await expect(scan.getByText('Made-up area')).toBeVisible();
  await expect(scan.getByText('What the report says, as read')).toBeVisible();
});
