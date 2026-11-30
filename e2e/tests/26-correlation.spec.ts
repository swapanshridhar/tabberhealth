// Two readings against each other: from Body, weight against blood pressure, the pattern in words, the caution, and
// the pairs as a table; with too few pairs it says so instead of finding a pattern.
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp } from '../lib/test.js';
import { must } from '../lib/app.js';
import { go, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('correlation', async (a) => {
  sam = (await a.setUp({ ai: false })).personId;
  const api = await a.as();
  for (let i = 0; i < 8; i++) {
    const at = new Date(Date.now() - (10 - i) * 86_400_000).toISOString();
    await must(api.post(`/api/people/${sam}/vitals`, { data: { metric: 'weight', value: 80 + i, unit: 'kg', at } }));
    await must(api.post(`/api/people/${sam}/vitals`, { data: { metric: 'bp', value: 120 + 2 * i, value2: 80, unit: 'mmHg', at } }));
    if (i < 3) await must(api.post(`/api/people/${sam}/vitals`, { data: { metric: 'heart_rate', value: 60 + i, unit: 'bpm', at } }));
  }
  await api.dispose();
});

test('from Body: weight against blood pressure, in words, with the caution and a table', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Body');
  await press(page.getByRole('link', { name: 'Compare two readings' }));
  const section = page.getByRole('region', { name: 'Against each other' });
  await expect(section.getByLabel('Across')).toHaveValue('vital:weight');
  await section.getByLabel('Up').selectOption('vital:bp');
  await expect(section.getByRole('status').filter({ hasText: 'When one was higher' })).toHaveText('When one was higher, the other was mostly higher too.');
  await expect(section.getByRole('img', { name: 'Blood pressure, top number against Weight, 8 pairs' })).toBeVisible();
  await expect(section.getByText(/8 pairs\. Spearman’s rank correlation: 1/)).toBeVisible();
  await expect(section.getByText(/don’t show that one causes the other/)).toBeVisible();
  await section.getByText('The pairs as a table').click();
  await expect(section.getByRole('row')).toHaveCount(9);
  await checkLayout(page, 'correlation');

  await section.getByLabel('Up').selectOption('vital:heart_rate');
  await expect(section.getByText('Only 3 pairs: too few to say whether these move together.')).toBeVisible();
  await expect(section.getByText(/Spearman/)).toHaveCount(0);
});
