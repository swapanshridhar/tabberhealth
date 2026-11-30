// An ANA profile, where every result is a word: the negatives are confirmed together, a positive is looked at on its own,
// and on Labs a repeat test shows the result before it.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { go, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('worded', async (a) => {
  sam = (await a.setUp()).personId;
});

const profile = (collected: string, ku: string) => `Sample Diagnostics   Immunology
Patient: PLACEHOLDER, SAM   DOB: 05/23/1979   Collected: ${collected}

ANA PROFILE
ANTI MI 2   Negative   Negative
ANTI KU   ${ku}   Negative
DFS70   Negative   Negative
ANTI-JO-1(IMMUNOBLOT)   Negative
DS DNA ANTIBODIES   Negative
`;

async function add(page: Page, collected: string, ku: string): Promise<string> {
  const api = await app.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await app.textPdf(`ana-${collected.replaceAll('/', '-')}.pdf`, profile(collected, ku)) } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await api.dispose();
  await page.goto(`${app.url}/p/${sam}/review/${id}`);
  return id;
}

test('an ANA profile: the negatives go together, a positive is looked at on its own', async ({ page }) => {
  await app.signIn(page);
  await add(page, '05/02/2023', 'Negative');
  const values = page.getByRole('region', { name: 'Values found' });
  await expect(values.getByText('Check these', { exact: false })).toHaveCount(0); // nothing held back one by one
  // a lab's "DR. SELF": booked by the person, no doctor
  const about = page.getByRole('region', { name: 'About this report' });
  await about.getByRole('textbox', { name: 'Doctor who asked for it' }).fill('DR. SELF');
  await about.getByRole('textbox', { name: 'Doctor who asked for it' }).press('Enter');
  await expect(about.getByText('Booked by the person themselves, so no doctor')).toBeVisible();
  await expect(page.getByText('Booked themselves, no doctor')).toBeVisible();

  await expect(values.getByRole('button', { name: '5 look right · Confirm the report' })).toBeVisible(); // below the list
  const all = values.getByRole('button', { name: 'Confirm all 5' }); // and above it
  await press(all);
  await expect(all).toHaveCount(0);

  await add(page, '07/08/2024', 'Positive (++)');
  await expect(values.getByRole('heading', { name: 'Check this one first' })).toBeVisible();
  const ku = values.locator('.vrow').filter({ hasText: 'ANTI KU' });
  await expect(ku).toContainText('Positive (++)');
  await expect(ku).toContainText('Abnormal');
  await expect(ku).toContainText('isn’t the usual result for this test');
  await press(values.getByRole('button', { name: 'Confirm these 4' }));
  await press(ku.getByRole('button', { name: 'Looks right' }));

  await go(page, 'Labs');
  const others = page.getByRole('region', { name: 'Other results' });
  const row = others.getByRole('listitem').filter({ hasText: 'ANTI KU' });
  await expect(row).toContainText('Positive (++)');
  await expect(row).toContainText('Abnormal');
  await expect(row).toContainText('Before: Negative');
  await expect(others.getByRole('listitem').filter({ hasText: 'DFS70' })).toContainText('Normal');
});
