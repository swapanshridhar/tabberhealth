// Quick entry on Today: a typed line is read into a reading, a note and a dose taken, nothing is added until it's
// ticked, a changed value is the one kept, and what's added is on Body and in Medicines. No AI here, so it's the
// readings in the usual shapes that are picked out (backend/tests/test_quick.py covers the AI reading it).
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp } from '../lib/test.js';
import { must } from '../lib/app.js';
import { press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('quick', async (a) => {
  sam = (await a.setUp({ ai: false })).personId;
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Paracetamol', kind: 'otc', times: [], schedule: null } }));
  // something already on Today, so its quick-add section shows
  await must(api.post(`/api/people/${sam}/vitals`, { data: { metric: 'weight', value: 80, unit: 'kg' } }));
  await api.dispose();
});

test('typed, read, ticked, added: a blood pressure, a symptom and a dose', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  const box = page.getByRole('textbox', { name: 'Type what happened' });
  await box.fill('BP 128/82 sitting, headache since lunch, took paracetamol');
  await press(page.getByRole('button', { name: 'Read it' }));
  const list = page.getByRole('list', { name: 'What it was read as' });
  await expect(list.getByRole('listitem')).toHaveCount(3);
  await expect(page.getByText('Picked out without the AI. Check each one.')).toBeVisible();
  await expect(list.getByLabel('Blood pressure: value', { exact: true })).toHaveValue('128');
  await expect(list.getByLabel('Blood pressure: lower value')).toHaveValue('82');
  await list.getByLabel('Blood pressure: value', { exact: true }).fill('126'); // what's kept is what's on screen
  await expect(list.getByLabel('Words for this note')).toHaveValue('BP 128/82 sitting, headache since lunch, took paracetamol');
  await list.getByLabel('Words for this note').fill('Headache since lunch');
  await checkLayout(page, 'quick entry, read');
  await press(page.getByRole('button', { name: 'Add ticked' }));
  await toast(page, '3 entries added');
  await expect(box).toHaveValue('');

  const api = await app.as();
  const vitals = (await (await must(api.get(`/api/people/${sam}/vitals?metric=bp`))).json()).vitals;
  expect(vitals.map((v: { value: number; value2: number; context: object }) => [v.value, v.value2, v.context])).toEqual([[126, 82, { position: 'sitting' }]]);
  const notes = (await (await must(api.get(`/api/people/${sam}/journal`))).json()).entries;
  expect(notes.map((e: { text: string }) => e.text)).toEqual(['Headache since lunch']);
  const today = await (await must(api.get(`/api/people/${sam}/today`))).json();
  expect(today.meds_today.find((m: { name: string }) => m.name === 'Paracetamol')?.status).toBe('taken');
  await api.dispose();
});

test('unticked is never added, and nothing in it says so', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  const box = page.getByRole('textbox', { name: 'Type what happened' });
  await box.fill('BP 300/400');
  await press(page.getByRole('button', { name: 'Read it' }));
  await expect(page.getByText('Nothing to add was found in that.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add ticked' })).toHaveCount(0);
  await press(page.getByRole('button', { name: 'Start again' }));
  await box.fill('pulse 64');
  await press(page.getByRole('button', { name: 'Read it' }));
  await page.getByRole('checkbox', { name: 'Add: Pulse' }).uncheck();
  await expect(page.getByRole('button', { name: 'Add ticked' })).toBeDisabled();
  const api = await app.as();
  expect((await (await must(api.get(`/api/people/${sam}/vitals?metric=heart_rate`))).json()).vitals).toEqual([]);
  await api.dispose();
});
