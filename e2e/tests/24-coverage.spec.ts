// Coverage and care, on the Profile and always on: an insurance card's front and back are read on the server (by rules,
// never an AI) for checking, corrected in place, and replaced by a new one that keeps the old in Past cards; a primary
// care doctor changes and the last one stays in the history; the pharmacy is added; and all of it shows on the Summary
// and the emergency card.
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp } from '../lib/test.js';
import { dialog, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('coverage', async (a) => {
  sam = (await a.setUp()).personId;
});

const FRONT = `UnitedHealthcare
Choice Plus
Subscriber: SAM PLACEHOLDER
Member ID: 912345678
Group Number: 704512
RxBIN: 610279
PCP $25  Specialist $50
Effective Date: 01/01/2026`;
const BACK = `Member Services: 1-866-555-0100
For Providers: (877) 555-0199`;

test('an insurance card is read, checked, corrected and replaced, and the old one is kept', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/profile`);
  const cards = page.getByRole('region', { name: 'Insurance cards' });
  await expect(cards.getByText('No card in force.', { exact: false })).toBeVisible();
  await press(cards.getByRole('button', { name: 'Add a card' }));
  let d = dialog(page, 'Add an insurance card');
  await d.getByLabel('Front of the card').setInputFiles(await app.textPdf('front.pdf', FRONT));
  await d.getByLabel('Back of the card').setInputFiles(await app.textPdf('back.pdf', BACK));
  await press(d.getByRole('button', { name: 'Add card' }));
  await toast(page, 'Card added. Reading it now.');

  const card = cards.getByRole('article', { name: 'UnitedHealthcare medical card' });
  await expect(card).toBeVisible({ timeout: 45_000 });
  await expect(card.getByRole('textbox', { name: /^Member ID/ })).toHaveValue('912345678');
  await expect(card.getByRole('textbox', { name: /^Rx BIN/ })).toHaveValue('610279');
  await expect(card.getByRole('textbox', { name: /^Member services/ })).toHaveValue('866-555-0100');
  await expect(card.getByText('Medical · From Jan 1, 2026')).toBeVisible(); // the card's own effective date
  await expect(card.getByText('In force')).toBeVisible();
  await expect(card.getByText('To check')).toBeVisible();
  await checkLayout(page, 'profile: an insurance card to check', [['These look right', card.getByRole('button', { name: 'These look right' })]]);

  const group = card.getByRole('textbox', { name: /^Group number/ });
  await group.fill('704513');
  await group.press('Tab');
  await toast(page, 'Saved');
  await expect(card.getByText('To check')).toHaveCount(0); // corrected by hand is looked at

  await press(card.getByRole('button', { name: 'Replace with a new card' }));
  d = dialog(page, 'Replace with a new card');
  await d.getByLabel('Front of the card').setInputFiles(await app.textPdf('aetna.pdf', 'Aetna\nMember ID: W998877665'));
  await press(d.getByRole('button', { name: 'Add card' }));
  await expect(cards.getByRole('article', { name: 'Aetna medical card' })).toBeVisible({ timeout: 45_000 });
  await press(cards.getByText('Past cards (1)'));
  const old = cards.getByRole('article', { name: 'UnitedHealthcare medical card' });
  await expect(old.getByText('Ended')).toBeVisible();
  await expect(old.getByRole('textbox', { name: /^Group number/ })).toHaveValue('704513');
});

test('a primary care doctor, a new one, and the pharmacy, on the Summary and the emergency card', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/profile`);
  const team = page.getByRole('region', { name: 'Care team' });
  await press(team.getByRole('button', { name: 'Add primary care doctor' }));
  let d = dialog(page, 'Add primary care doctor');
  await d.getByRole('textbox', { name: 'Name' }).fill('Dr Morgan Demo');
  await d.getByRole('textbox', { name: 'Practice or clinic' }).fill('Example Family Medicine');
  await d.getByRole('textbox', { name: 'Phone' }).fill('555-0100');
  await press(d.getByRole('button', { name: 'Save' }));
  await toast(page, 'Dr Morgan Demo added');

  await press(team.getByRole('button', { name: 'Change' }));
  d = dialog(page, 'New primary care doctor');
  await d.getByRole('textbox', { name: 'Name' }).fill('Dr Casey Demo');
  await press(d.getByRole('button', { name: 'Save' }));
  await toast(page, /Dr Casey Demo added\. Dr Morgan Demo moved to past\./);
  await press(team.getByText('Past (1)'));
  await expect(team.getByText('Dr Morgan Demo')).toBeVisible();

  await page.reload(); // no toast left over the page while it's measured
  await expect(team.getByText('Dr Casey Demo')).toBeVisible();
  await checkLayout(page, 'profile: coverage and care');
  const contact = page.getByRole('region', { name: 'Contact and pharmacy' });
  const pharmacy = contact.getByRole('textbox', { name: 'Pharmacy', exact: true });
  await pharmacy.fill('Example Pharmacy');
  await pharmacy.press('Tab');
  await toast(page, 'Saved');

  await page.goto(`${app.url}/p/${sam}/summary`);
  const glance = page.getByRole('region', { name: 'At a glance' });
  await expect(glance.getByText('Dr Casey Demo')).toBeVisible();
  await expect(glance.getByText('Aetna')).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Dr Casey Demo');
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  const full = page.getByLabel('Emergency information, full page');
  await expect(full).toContainText('Dr Casey Demo');
  await expect(full).toContainText('Example Pharmacy');
});
