// Reports turn up late. One from 2023 added after 2026's goes where its date says, one with no date is asked about, and
// an urgent value from years ago asks what became of it instead of saying to call the doctor today.
import { expect, test, useApp } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { checkLayout } from '../lib/layout.js';
import { dialog, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const csv = (text: string) => ({ name: 'labs.csv', mimeType: 'text/csv', buffer: Buffer.from(text) });
let sam = '';
const docs: Record<string, string> = {};

const app = useApp('late-reports', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const add = async (key: string, text: string, confirm = true) => {
    const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: csv(text) } }));
    docs[key] = (await up.json()).added[0].id;
    await readReport(api, docs[key]);
    if (confirm) await must(api.post(`/api/documents/${docs[key]}/confirm`));
  };
  await add('new', 'date,test,value,unit\n2026-02-01,LDL,110,mg/dL\n');
  await add('old', 'date,test,value,unit\n2023-02-01,LDL,190,mg/dL\n');
  await add('urgent', 'date,test,value,unit\n2023-03-03,Fasting glucose,600,mg/dL\n', false);
  await add('undated', 'test,value,unit\nHDL,52,mg/dL\n', false);
  const wordy = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: {
    name: 'hospital.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ resourceType: 'Bundle', type: 'collection', entry: [{ resource: {
      resourceType: 'Observation', id: 'made-up-1', status: 'final', effectiveDateTime: '2026-03-03', code: { text: 'Made-up urine note' },
      valueString: 'Made-up comment from the lab about this sample. '.repeat(12), referenceRange: [{ text: 'Made-up wording of what counts as normal. '.repeat(12) }],
    } }] })),
  } } }));
  docs.wordy = (await wordy.json()).added[0].id;
  await readReport(api, docs.wordy);
  // Sam's own record, so what it holds goes straight on: a test with no chart here, and how a count was done.
  const worded = (id: string, name: string, valueString: string) => ({ resource: { resourceType: 'Observation', id, status: 'final', effectiveDateTime: '2026-03-04', code: { text: name }, valueString } });
  const own = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: {
    name: 'own-record.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ resourceType: 'Bundle', type: 'collection', entry: [
      { resource: { resourceType: 'Patient', id: 'made-up-1', name: [{ given: ['Sam'], family: 'Placeholder' }], birthDate: '1979-05-23' } },
      worded('made-up-2', 'Made-up urine shade', 'Made-up pale'), worded('made-up-3', 'Differential Type', 'Made-up method'),
    ] })),
  } } }));
  await readReport(api, (await own.json()).added[0].id);
});

test('a 2023 report added after 2026’s goes in 2023, and doesn’t become the latest', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/labs/ldl`);
  const rows = page.getByRole('region', { name: 'All results' }).getByRole('row');
  await expect(rows.nth(1)).toContainText('2026');
  await expect(rows.nth(1)).toContainText('110');
  await expect(rows.nth(2)).toContainText('2023');
  await expect(rows.nth(2)).toContainText('190');
  await page.goto(`${app.url}/p/${sam}/timeline`);
  await expect(page.getByRole('listitem').filter({ hasText: 'Feb' }).filter({ hasText: /labs\.csv|lab/i }).first()).toBeVisible();
  await expect(page.getByText(/Shown on the day it was added/)).toHaveCount(1); // only the one with no date
});

test('a result that is a paragraph stays whole and fits the screen', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/review/${docs.wordy}`);
  await expect(page.getByText(/Made-up comment from the lab about this sample/)).toBeVisible();
  await expect(page.getByText(/Made-up wording of what counts as normal/)).toBeVisible();
  await checkLayout(page, 'a paragraph-long result');
  await expect(page.getByRole('button', { name: 'Read again' })).toBeVisible(); // a coded record can be read again as TabberHealth learns more
});

test('a report waiting in the inbox can be removed, from Records or from its own page', async ({ page }) => {
  await app.signIn(page);
  const api = await app.as();
  const waiting = async (name: string, text: string) => {
    const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { ...csv(text), name } } }));
    const id = (await up.json()).added[0].id;
    await readReport(api, id);
    return id;
  };
  await waiting('to-remove.csv', 'test,value,unit\nHDL,53,mg/dL\n');
  await page.goto(`${app.url}/p/${sam}/records`);
  await press(page.getByRole('button', { name: 'Remove to-remove.csv' }));
  await press(dialog(page, 'Remove this document?').getByRole('button', { name: 'Remove document and its values' }));
  await toast(page, 'to-remove.csv removed');
  await expect(page.getByText('to-remove.csv')).toHaveCount(0);

  const id = await waiting('remove-me-too.csv', 'test,value,unit\nHDL,54,mg/dL\n');
  await page.goto(`${app.url}/p/${sam}/review/${id}`);
  await press(page.getByRole('button', { name: 'Remove report' }));
  await press(dialog(page, 'Remove this document?').getByRole('button', { name: 'Remove document and its values' }));
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/records$`));
  await expect(page.getByText('remove-me-too.csv')).toHaveCount(0);
});

test('a confirmed result on a finished report can still be put right', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/review/${docs.new}`);
  await press(page.getByRole('button', { name: 'Edit' }));
  await expect(page.getByRole('button', { name: 'Save' }).first()).toBeVisible();
  await checkLayout(page, 'editing a confirmed result');
});

test('a result TabberHealth has no chart for is still there to find on Labs', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByRole('heading', { name: 'Other results' })).toBeVisible();
  await expect(page.getByText('Made-up urine shade')).toBeVisible();
  await expect(page.getByText('Differential Type')).toHaveCount(0); // how a test was done isn't a result
  await checkLayout(page, 'other results');
});

test('a report with no date says so, and takes the date before its values count', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/records`);
  await expect(page.getByText(/no test date/i).first()).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/review/${docs.undated}`);
  await expect(page.getByText(/couldn’t find when this test was taken/)).toBeVisible();
  await expect(page.getByText(/No test date was found for this value/)).toBeVisible();
  await press(page.getByRole('button', { name: 'Looks right' }));
  await toast(page, 'Add the date this test was taken first.');

  const when = page.getByRole('textbox', { name: 'Collection date' }).or(page.getByLabel('Collection date'));
  await when.fill('2024-05-06');
  await when.blur();
  await expect(page.getByText(/couldn’t find when this test was taken/)).toHaveCount(0);
  await expect(page.getByText(/No test date was found for this value/)).toHaveCount(0);
  await press(page.getByRole('button', { name: 'Looks right' }));
  await page.goto(`${app.url}/p/${sam}/labs/hdl`);
  await expect(page.getByRole('region', { name: 'All results' }).getByRole('row').nth(1)).toContainText('2024');
});

test('an old urgent value doesn’t say to call today, and Today asks what became of it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/review/${docs.urgent}`);
  await expect(page.getByText(/it’s from Mar 3, 2023, so it isn’t new/)).toBeVisible();
  await expect(page.getByText('Labs treat this value as urgent. Contact your doctor today.')).toHaveCount(0);
  await press(page.getByRole('button', { name: 'Looks right' }));

  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('alert').filter({ hasText: 'Contact your doctor today' })).toHaveCount(0);
  const card = page.getByRole('region', { name: 'Older urgent results' });
  await expect(card).toContainText('600');
  await press(card.getByRole('button', { name: 'Was it followed up?' }));
  const d = dialog(page, 'Was it followed up?');
  await expect(d.getByRole('button', { name: 'Save' })).toBeDisabled();
  await checkLayout(page, 'was it followed up', [['Save', d.getByRole('radio', { name: 'I don’t know' })]]);

  // Not knowing is an answer, and it goes on the questions for the next visit.
  await press(d.getByRole('radio', { name: 'I don’t know' }));
  await expect(d.getByText(/It will go on your questions for the next visit/)).toBeVisible();
  await press(d.getByRole('button', { name: 'Save' }));
  await toast(page, 'Added to your questions for the next visit');
  await expect(page.getByRole('region', { name: 'Older urgent results' })).toHaveCount(0);
  const api = await app.as();
  const questions = await (await must(api.get(`/api/people/${sam}/questions`))).json();
  expect(questions.questions.map((q: { text: string }) => q.text).join()).toMatch(/urgent .*600.*Mar 3, 2023/);

  // It can be changed from the test's own page, and then the question comes off.
  await page.goto(`${app.url}/p/${sam}/labs/glucose_fasting`);
  const row = page.getByRole('region', { name: 'All results' }).getByRole('row').nth(1);
  await expect(row).toContainText('I don’t know');
  await press(row.getByRole('button', { name: 'Change' }));
  const change = dialog(page, 'Was it followed up?');
  await press(change.getByRole('radio', { name: 'It was tested again' }));
  await change.getByRole('textbox', { name: /Anything to remember/ }).fill('Normal a week later');
  await press(change.getByRole('button', { name: 'Save' }));
  await expect(row).toContainText('It was tested again');
  await expect(row).toContainText('Normal a week later');
  const after = await (await must(api.get(`/api/people/${sam}/questions`))).json();
  expect(after.questions).toHaveLength(0);
});
