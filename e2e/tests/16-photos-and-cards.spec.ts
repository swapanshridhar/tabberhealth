// A person's photo, added and changed the way a parent would, and their insurance and medical cards over time: a new
// card takes over from an old one, the old one stays, marked expired, and the emergency card shows what's in force.
import { expect, test, useApp, type Locator, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { checkLayout } from '../lib/layout.js';
import { chooseFiles, dialog, fixture, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const MEDIC = { name: 'Milo', email: 'milo@example.com', password: 'made-up-emergency-password' };

const OLD = 'Old Example Insurance card';
const NEW = 'New Example Insurance card';
const DENTAL = 'Example Dental plan';
const NEXT = 'Next Example Insurance card';

let sam = '';
const app = useApp('photos-and-cards', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  for (const [who, role] of [[VIEWER, 'viewer'], [MEDIC, 'emergency']] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: false, person_id: null } }));
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await must(api.put('/api/settings/sections', { data: { paperwork: true, exercise: false } }));
  await api.dispose();
});

const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);

async function pickPhoto(page: Page, within: Locator, button: string, file: string) {
  const chooser = page.waitForEvent('filechooser');
  await press(within.getByRole('button', { name: button }));
  await (await chooser).setFiles(fixture(file));
}

const shows = async (avatar: Locator) => {
  await expect.poll(() => avatar.locator('img').evaluate((i: HTMLImageElement) => (i.complete ? i.naturalWidth : 0))).toBeGreaterThan(0);
};

test('a photo: added from the profile, shown wherever the person is, replaced and removed', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/profile`);
  const head = page.getByRole('region', { name: 'Details' });
  await expect(head.locator('.avatar img')).toHaveCount(0);
  await press(head.getByRole('button', { name: 'Add a photo' }));

  const d = dialog(page, 'Edit details');
  await d.getByRole('textbox', { name: /^Name/ }).fill('Sammy');
  await pickPhoto(page, d, 'Add a photo', 'insurance-card-front.png');
  await toast(page, 'Photo added');
  await shows(d.locator('.avatar'));
  await expect(d.getByRole('textbox', { name: /^Name/ }), 'what was being typed is still there').toHaveValue('Sammy');
  await checkLayout(page, 'photo in the edit dialog');
  await press(d.getByRole('button', { name: 'Cancel' }));
  await shows(head.locator('.avatar'));
  const first = await head.locator('.avatar img').getAttribute('src');

  // Elsewhere the person's avatar appears.
  await page.goto(`${app.url}/p/${sam}/upload`);
  await shows(page.locator('.avatar').filter({ has: page.locator('img') }).first());

  // Anyone who can see the person sees it, emergency-only access too; only someone who can edit gets the buttons.
  const viewer = await anotherSession();
  await app.signIn(viewer, VIEWER);
  await viewer.goto(`${app.url}/p/${sam}/profile`);
  await shows(viewer.getByRole('region', { name: 'Details' }).locator('.avatar'));
  await expect(viewer.getByRole('button', { name: /photo/ })).toHaveCount(0);
  const medic = await anotherSession();
  await app.signIn(medic, MEDIC);
  await medic.goto(`${app.url}/p/${sam}/emergency`);
  expect((await medic.request.get(`${app.url}${first}`)).status()).toBe(200);

  await page.goto(`${app.url}/p/${sam}/profile`);
  await press(head.getByRole('button', { name: 'Change photo' }));
  await pickPhoto(page, d, 'Replace photo', 'insurance-card-back.png');
  await toast(page, 'Photo replaced');
  await expect.poll(() => d.locator('.avatar img').getAttribute('src')).not.toBe(first);
  await press(d.getByRole('button', { name: 'Remove photo' }));
  await toast(page, 'Photo removed');
  await expect(d.locator('.avatar img')).toHaveCount(0);
  await expect(d.getByRole('button', { name: 'Add a photo' })).toBeVisible();
  await press(d.getByRole('button', { name: 'Cancel' }));
  await expect(head.locator('.avatar img')).toHaveCount(0);
  await expect(head.locator('.avatar')).toHaveText('S');
});

test('a new card takes over from the old one, which stays in the history marked expired', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/paperwork?add=1`);
  const d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'insurance-card-front.png', 'insurance-card-back.png');
  await d.getByRole('textbox', { name: 'Title' }).fill(OLD);
  await d.getByLabel('Card applies from').fill('2025-01-01');
  await d.getByRole('textbox', { name: /^Insurer or provider/ }).fill('Old Example Insurance');
  await d.getByRole('textbox', { name: 'Member ID' }).fill('OLD123456');
  await expect(d.getByRole('checkbox', { name: /Show on Sam’s emergency card/ })).toBeChecked();
  await press(d.getByRole('button', { name: 'Add paper' }));
  await toast(page, 'Added to paperwork');
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);

  const current = page.getByRole('list', { name: 'Current cards' });
  const oldRow = page.getByRole('button', { name: new RegExp(OLD) });
  await expect(current).toContainText(OLD);
  await expect(current).toContainText('Current');
  await expect(page.getByRole('list', { name: 'Card history' })).toHaveCount(0);
  await checkLayout(page, 'paperwork with one card');

  // Changing insurer. The form says the old card stays, and works out its last day.
  await press(oldRow);
  await press(page.getByRole('button', { name: 'Replace with a new card' }));
  const r = dialog(page, 'Replace with a new card');
  await expect(r.getByText(`“${OLD}” stays in Sam’s history`, { exact: false })).toBeVisible();
  await expect(r.getByLabel('What it is')).toBeDisabled();
  await chooseFiles(page, r, 'insurance-card-back.png');
  await r.getByRole('textbox', { name: 'Title' }).fill(NEW);
  await r.getByLabel('Card applies from').fill(day(-1));
  await expect(r.getByLabel('Old card’s last day')).toHaveValue(day(-2));
  await expect(r.getByRole('checkbox', { name: /Show on Sam’s emergency card/ })).toBeChecked();
  await checkLayout(page, 'replace dialog');
  await press(r.getByRole('button', { name: 'Add new card' }));
  await toast(page, 'New card added. The old one is kept in the history.');
  await expect(dialog(page, 'Replace with a new card')).toHaveCount(0);

  const history = page.getByRole('list', { name: 'Card history' });
  await expect(current).toContainText(NEW);
  await expect(current).not.toContainText(OLD);
  await expect(history).toContainText(OLD);
  await expect(history).toContainText('Expired');
  await press(history.getByRole('button', { name: new RegExp(OLD) }));
  await expect(history).toContainText('OLD123456');
  // Its pictures are all still there, and an old card can't be replaced again.
  await expect(history.getByRole('img')).toHaveCount(2);
  for (const img of await history.getByRole('img').all()) {
    await expect.poll(() => img.evaluate((i: HTMLImageElement) => (i.complete ? i.naturalWidth : 0))).toBeGreaterThan(0);
  }
  await expect(history.getByRole('button', { name: 'Replace with a new card' })).toHaveCount(0);
  await expect(history.getByRole('button', { name: 'Move to Records to be read' })).toHaveCount(0);
  await checkLayout(page, 'paperwork with a history');

  // The emergency card: the current one, and the old one only in the history below it.
  await page.goto(`${app.url}/p/${sam}/emergency`);
  const wallet = page.getByLabel('Wallet card, front and back');
  await expect(wallet).toContainText(NEW);
  await expect(wallet).not.toContainText(OLD);
  const past = page.getByRole('region', { name: 'Card history' });
  await expect(past).toContainText(OLD);
  await expect(past).toContainText('Expired');
  await expect(page.getByRole('region', { name: 'Insurance on the card' })).not.toContainText(OLD);
  await checkLayout(page, 'emergency card with a history');
  await press(past.getByRole('link', { name: OLD }));
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/paperwork\\?paper=`));
  await expect(page.getByRole('list', { name: 'Card history' }).getByRole('img')).toHaveCount(2);

  // Someone who can only read sees the history and can't change it; emergency-only access sees only what's in force.
  const viewer = await anotherSession();
  await app.signIn(viewer, VIEWER);
  await viewer.goto(`${app.url}/p/${sam}/emergency`);
  await expect(viewer.getByRole('region', { name: 'Card history' })).toContainText(OLD);
  await expect(viewer.getByRole('region', { name: 'Insurance on the card' })).toHaveCount(0);
  await viewer.goto(`${app.url}/p/${sam}/paperwork`);
  await press(viewer.getByRole('button', { name: new RegExp(NEW) }));
  await expect(viewer.getByRole('button', { name: 'Replace with a new card' })).toHaveCount(0);
  await expect(viewer.getByRole('button', { name: 'Add a card' })).toHaveCount(0);

  const medic = await anotherSession();
  await app.signIn(medic, MEDIC);
  await medic.goto(`${app.url}/p/${sam}/emergency`);
  await expect(medic.getByLabel('Wallet card, front and back')).toContainText(NEW);
  await expect(medic.getByText(OLD)).toHaveCount(0);
  await expect(medic.getByRole('region', { name: 'Card history' })).toHaveCount(0);
});

test('several cards can be in force at once, and one that starts later waits for its day', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/paperwork`);
  await press(page.getByRole('button', { name: 'Add a card' }));
  let d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'sam-lab-report-photo.png');
  await d.getByRole('textbox', { name: 'Title' }).fill(DENTAL);
  await d.getByLabel('Card applies from').fill('2026-01-01');
  await press(d.getByRole('button', { name: 'Add paper' }));
  await toast(page, 'Added to paperwork');
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);

  await press(page.getByRole('button', { name: 'Add a card' }));
  d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'scan-picture.png');
  await d.getByRole('textbox', { name: 'Title' }).fill(NEXT);
  await d.getByLabel('Card applies from').fill(day(30));
  await d.getByLabel('Card applies until').fill(day(10));
  await press(d.getByRole('button', { name: 'Add paper' }));
  await expect(d.getByText('A card can’t end before it starts.')).toBeVisible();
  await d.getByLabel('Card applies until').fill('');
  await press(d.getByRole('button', { name: 'Add paper' }));
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);

  const current = page.getByRole('list', { name: 'Current cards' });
  await expect(current.getByRole('listitem')).toHaveCount(3);
  await expect(current).toContainText('Starts');

  await page.goto(`${app.url}/p/${sam}/emergency`);
  const wallet = page.getByLabel('Wallet card, front and back');
  await expect(wallet).toContainText(NEW);
  await expect(wallet).toContainText(DENTAL);
  await expect(wallet).not.toContainText(NEXT);
  await expect(page.getByRole('region', { name: 'Insurance on the card' })).toContainText('shows on the card from then');
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  const a4 = page.getByRole('article', { name: 'Emergency information, full page' });
  await expect(a4.getByLabel(NEW)).toBeVisible();
  await expect(a4.getByLabel(DENTAL)).toBeVisible();
  await expect(a4.getByLabel(NEXT)).toHaveCount(0);
  await expect(a4.getByLabel(OLD)).toHaveCount(0);
  await checkLayout(page, 'full page, several cards');
});
