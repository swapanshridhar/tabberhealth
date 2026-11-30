// What came of a visit: a diagnosis, a medicine started for a course, one stopped, and the next visit. Each lands in
// Profile and Medicines with the doctor and the day filled in, so Medicines knows what's current and what's past.
import { expect, test, useApp } from '../lib/test.js';
import { must } from '../lib/app.js';
import { dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
let vid = '';
const day = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const app = useApp('after-visit', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const P = `/api/people/${sam}`;
  vid = (await (await must(api.post(`${P}/visits`, { data: { at: `${day(-2)}T10:00:00.000Z`, provider: 'Dr Morgan Demo', specialty: 'Cardiology', reason: null, notes: null, followups: [] } }))).json()).id;
  await must(api.post(`${P}/medications`, { data: { name: 'Aspirin', dose: '75 mg', times: ['08:00'], started_on: '2024-06-01' } }));
  await api.dispose();
});

test('a diagnosis and medicines from a visit go to Profile and Medicines', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/visits/${vid}`);
  const after = page.getByRole('region', { name: 'After the visit' });

  await after.getByRole('textbox', { name: 'What was diagnosed' }).fill('High cholesterol');
  await press(after.getByRole('button', { name: 'Add diagnosis' }));
  await toast(page, 'Diagnosis added to Profile');
  await expect(after.getByText('High cholesterol')).toBeVisible();

  await press(after.getByRole('button', { name: 'Start a medicine' }));
  const add = dialog(page, 'Add a medicine');
  await expect(add.getByRole('textbox', { name: 'Prescribed by' })).toHaveValue('Dr Morgan Demo');
  await expect(add.getByLabel('Started on', { exact: true })).toHaveValue(day(-2));
  await expect(add.getByRole('textbox', { name: 'Why' })).toHaveValue('High cholesterol');
  await add.getByRole('combobox', { name: 'Name' }).fill('Amoxicillin');
  await add.getByRole('textbox', { name: 'Dose' }).fill('500 mg');
  await add.getByLabel('Stops on').fill(day(5));
  await press(add.getByRole('button', { name: 'Add medicine' }));
  await toast(page, 'Amoxicillin added to Medicines');
  await expect(after.getByText('Started Amoxicillin 500 mg')).toBeVisible();

  await press(after.getByRole('button', { name: 'Stop a medicine' }));
  await press(dialog(page, 'Which medicine was stopped?').getByRole('button', { name: 'Aspirin 75 mg' }));
  await press(dialog(page, 'Stop Aspirin').getByRole('button', { name: 'Stop medicine' }));
  await toast(page, 'Stopped in Medicines');
  await expect(after.getByText('Stopped Aspirin 75 mg')).toBeVisible();

  await press(after.getByRole('button', { name: /Book the next visit/ }));
  const next = dialog(page, 'Add a visit');
  await expect(next.getByRole('textbox', { name: 'With' })).toHaveValue('Dr Morgan Demo');
  await press(next.getByRole('button', { name: 'Add visit' }));
  await toast(page, 'Next visit added');

  await go(page, 'Medicines');
  const amox = page.getByRole('article', { name: 'Amoxicillin' });
  await expect(amox).toContainText('Stops');
  await expect(page.getByRole('article', { name: 'Aspirin' })).toHaveCount(0); // past now
  await expect(page.getByRole('region', { name: 'Past' }).getByText('Aspirin 75 mg')).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(page.getByText('High cholesterol').first()).toBeVisible();
  await expect(page.getByText('diagnosed by Dr Morgan Demo', { exact: false }).first()).toBeVisible();
});

test('a visit added after it happened takes its diagnosis, then opens for medicines', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/visits`);
  await press(page.getByRole('button', { name: 'Add visit' }));
  const d = dialog(page, 'Add a visit');
  // a visit coming up says where its outcome goes later
  await expect(d.getByText('After the visit, open it to add the diagnosis')).toBeVisible();
  await expect(d.getByRole('textbox', { name: /^Diagnosis/ })).toHaveCount(0);
  await d.getByRole('textbox', { name: /^With/ }).fill('Dr Riley Demo');
  await d.getByLabel('When').fill(`${day(-1)}T09:30`);
  await d.getByRole('textbox', { name: /^Diagnosis/ }).fill('Iron deficiency');
  await press(d.getByRole('button', { name: 'Add visit' }));
  await toast(page, 'Visit with Dr Riley Demo added');

  await expect(page.getByRole('heading', { name: 'Dr Riley Demo', level: 1 })).toBeVisible();
  const after = page.getByRole('region', { name: 'After the visit' });
  await expect(after.getByText('Iron deficiency')).toBeVisible();
  await expect(after.getByRole('button', { name: 'Start a medicine' })).toBeInViewport();
});
