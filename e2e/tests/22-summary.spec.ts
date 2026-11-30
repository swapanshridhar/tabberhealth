// One page for where things stand: what needs a look, what to raise with the doctor, what's ongoing, what's better.
import { expect, test, useApp } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('summary', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const P = `/api/people/${sam}`;
  for (const [on, values] of [['2026-03-04', { ldl: 220, hdl: 35 }], ['2026-09-04', { ldl: 180, hdl: 48 }]] as const) {
    const up = await must(api.post(`${P}/documents`, { multipart: { files: await a.labReport(on, values) } }));
    const id = (await up.json()).added[0].id;
    await readReport(api, id);
    await must(api.post(`/api/documents/${id}/confirm`));
  }
  await must(api.post(`${P}/medications`, { data: { name: 'Atorvastatin', dose: '10 mg', times: ['21:00'], started_on: '2026-09-10', reason: 'High cholesterol' } }));
  await must(api.post(`${P}/profile`, { data: { kind: 'condition', name: 'High cholesterol', date_from: '2026-09-10', diagnosed_by: 'Dr Morgan Demo' } }));
  await must(api.post(`${P}/profile`, { data: { kind: 'allergy', name: 'Penicillin' } }));
  await must(api.post(`${P}/questions`, { data: { text: 'Should I keep taking vitamin D?' } }));
  await api.dispose();
});

test('the summary says what needs a look, what to ask, what is ongoing and what is better', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Summary');
  await expect(page.getByRole('heading', { name: 'Summary', level: 1 })).toBeVisible();

  const look = page.getByRole('region', { name: 'Needs a look' });
  await expect(look.getByRole('listitem').filter({ hasText: 'LDL' })).toContainText('180');

  const ask = page.getByRole('region', { name: 'To discuss with the doctor' });
  await expect(ask.getByText('Should I keep taking vitamin D?')).toBeVisible();
  const suggestion = ask.getByRole('listitem').filter({ hasText: /What should be done about .*LDL/ });
  await press(suggestion.getByRole('button', { name: 'Ask it' }));
  await toast(page, 'Added to questions for the doctor');
  // now one of the questions, so no longer suggested
  await expect(suggestion.getByRole('button', { name: 'Ask it' })).toHaveCount(0);
  await expect(suggestion).toHaveCount(1);

  const ongoing = page.getByRole('region', { name: 'Ongoing' });
  await expect(ongoing.getByText('Atorvastatin 10 mg')).toBeVisible();
  await expect(ongoing.getByText('High cholesterol').first()).toBeVisible();
  await expect(ongoing.getByText('Penicillin')).toBeVisible();

  const better = page.getByRole('region', { name: 'Moving the right way, and steady' });
  await expect(better.getByRole('listitem').filter({ hasText: 'HDL' })).toContainText('back in range');
  await expect(better.getByRole('listitem').filter({ hasText: 'LDL' })).toContainText('closer to the range');
});
