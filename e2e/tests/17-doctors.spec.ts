// Any test has a home, a person's own notes stay apart from a report's words, and the Doctors page shows what connects
// each doctor to the record: only ever from a record or by hand. Made-up people only.
import { expect, test, useApp } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { checkLayout } from '../lib/layout.js';
import { dialog, fixture, go, press, toast } from '../lib/ui.js';
import { readFileSync } from 'node:fs';

test.describe.configure({ mode: 'serial' });

let sam = '';
let reportId = '';
const app = useApp('doctors', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/visits`, { data: { at: '2026-03-03T10:00:00Z', provider: 'Dr. A. Rao', reason: 'Knee pain', referred_by: 'Dr Family Demo', followups: [{ text: 'Come back in June' }] } }));
  await must(api.post(`/api/people/${sam}/visits`, { data: { at: '2026-04-04T10:00:00Z', provider: 'Anil Rao MD', reason: 'Knee again', followups: [] } }));
  await must(api.post(`/api/people/${sam}/profile`, { data: { kind: 'condition', name: 'Flat feet' } }));
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } } }));
  reportId = (await up.json()).added[0].id;
  await readReport(api, reportId);
  await api.dispose();
});

test('a foot pressure study is added with its own name, its details and the person’s own notes', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Tests and scans');
  await expect(page.getByRole('heading', { name: 'Tests and scans', level: 1 })).toBeVisible();
  await press(page.getByRole('button', { name: 'Add test or scan' }));
  const d = dialog(page, 'Add a test or scan');
  await d.getByRole('combobox', { name: 'Type' }).selectOption({ label: 'Foot pressure or gait study' });
  await d.getByRole('textbox', { name: /^Name of the test/ }).fill('Walking pressure map');
  await d.getByLabel('Date of the test').fill('2026-03-10');
  await d.getByRole('textbox', { name: 'Clinic or hospital' }).fill('Example Gait Lab');
  await d.getByRole('textbox', { name: 'Clinic address' }).fill('12 Made-up Road, Exampleville');
  await d.getByRole('textbox', { name: 'Done or read by' }).fill('Jamie Technologist');
  await d.getByRole('textbox', { name: 'Doctor who asked for it' }).fill('Dr. A. Rao');
  await d.getByLabel('Asked for on').fill('2026-03-03');
  await d.getByRole('textbox', { name: /^Impression/ }).fill('Raised pressure under the right heel.');
  await press(d.getByRole('button', { name: 'Add test or scan' }));
  await toast(page, 'Scan added');

  const row = page.getByRole('button', { name: /^Walking pressure map/ });
  await press(row);
  await expect(page.getByText('12 Made-up Road, Exampleville')).toBeVisible();
  await expect(page.getByText('To check')).toHaveCount(0);

  const notes = page.getByRole('region', { name: 'Your notes' });
  await expect(notes.getByText('Your notes, not from the report')).toBeVisible();
  await press(notes.getByRole('button', { name: 'Add your notes' }));
  await notes.getByRole('textbox', { name: 'What I understood' }).fill('My right heel takes too much of the load.');
  await notes.getByRole('textbox', { name: 'What the doctor said' }).fill('Try an insole for three months.');
  await press(notes.getByRole('button', { name: 'Save notes' }));
  await toast(page, 'Notes saved');

  await page.reload();
  await press(page.getByRole('button', { name: /^Walking pressure map/ }));
  const again = page.getByRole('region', { name: 'Your notes' });
  await expect(again.getByText('Try an insole for three months.')).toBeVisible();
  await expect(again.getByText('Raised pressure under the right heel.')).toHaveCount(0);
  await checkLayout(page, 'a test with its details and notes');
});

test('a report’s details can be corrected and checked, and it has notes of its own', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/review/${reportId}`);
  const about = page.getByRole('region', { name: 'About this report' });
  // each detail is changed where it's shown, and kept when the field is left
  await about.getByRole('textbox', { name: 'Clinic address' }).fill('5 Example Street');
  await about.getByRole('textbox', { name: 'Doctor who asked for it' }).press('Tab');
  await about.getByRole('textbox', { name: 'Doctor who asked for it' }).fill('Dr Family Demo');
  await about.getByRole('textbox', { name: 'Doctor who asked for it' }).press('Enter');
  await expect(about.getByText('To check')).toHaveCount(0);
  await page.reload();
  await expect(about.getByRole('textbox', { name: 'Clinic address' })).toHaveValue('5 Example Street');
  await expect(about.getByRole('textbox', { name: 'Doctor who asked for it' })).toHaveValue('Dr Family Demo');
  await press(about.getByRole('button', { name: 'Add your notes' }));
  await about.getByRole('textbox', { name: 'What the doctor said' }).fill('Fine for now.');
  await press(about.getByRole('button', { name: 'Save notes' }));
  await expect(about.getByText('Fine for now.')).toBeVisible();
});

test('Doctors: from the profile, each doctor’s connections link back to the record', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/profile`);
  await press(page.getByRole('link', { name: 'Doctors' }).last());
  await expect(page.getByRole('heading', { name: 'Doctors', level: 1 })).toBeVisible();
  await checkLayout(page, 'the doctors page');

  await press(page.getByRole('button', { name: /^Dr\. A\. Rao/ }));
  await expect(page.getByText('Follow-up: Come back in June')).toBeVisible();
  await press(page.getByRole('link', { name: /Walking pressure map/ }));
  await expect(page).toHaveURL(/\/imaging\?scan=/);
  await expect(page.getByText('12 Made-up Road, Exampleville')).toBeVisible();
});

test('two printings of a name stay apart until someone joins them, and can be separated again', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/doctors`);
  const anil = page.getByRole('button', { name: /^Anil Rao MD/ });
  await expect(page.getByRole('button', { name: /^Dr\. A\. Rao/ })).toBeVisible();
  await press(anil);
  await press(page.getByRole('button', { name: 'Join with another name' }));
  const d = dialog(page, 'Join with Anil Rao MD');
  await d.getByRole('combobox', { name: 'The same as' }).selectOption({ label: 'Dr. A. Rao' });
  await checkLayout(page, 'joining two names');
  await press(d.getByRole('button', { name: 'Join' }));
  await expect(page.getByRole('button', { name: /^Dr\. A\. Rao/ })).toHaveCount(0);
  await expect(page.getByText('Also printed as')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Knee pain' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Separate Dr. A. Rao' }));
  await expect(page.getByRole('button', { name: /^Dr\. A\. Rao/ })).toBeVisible();
});

test('a diagnosis with no doctor against it is connected by hand, and that can be undone', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/doctors`);
  await press(page.getByRole('button', { name: /^Anil Rao MD/ }));
  await press(page.getByRole('button', { name: 'Connect something' }));
  const d = dialog(page, 'Connect to Anil Rao MD');
  await d.getByRole('combobox', { name: 'What to connect' }).selectOption({ label: 'Diagnosis: Flat feet' });
  await press(d.getByRole('button', { name: 'Connect' }));
  await expect(page.getByRole('link', { name: 'Flat feet' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Remove the connection to Flat feet' }));
  await expect(page.getByRole('link', { name: 'Flat feet' })).toHaveCount(0);
});
