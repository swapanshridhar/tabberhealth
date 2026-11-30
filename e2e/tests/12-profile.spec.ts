// A person's profile, changed the way a parent would, and the emergency card made from it: what it shows, what it
// never shows, and how it prints. Then who may change any of it.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { chooseFiles, dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };
const MEDIC = { name: 'Milo', email: 'milo@example.com', password: 'made-up-emergency-password' };

let sam = '';
const app = useApp('profile', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '10 mg', times: ['08:00'], schedule: null, food: null, reminders: true } }));
  for (const [who, role] of [[VIEWER, 'viewer'], [CARER, 'caregiver'], [MEDIC, 'emergency']] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: false, person_id: null } }));
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await must(api.put('/api/settings/sections', { data: { paperwork: true, exercise: true } }));
  await api.dispose();
});

/** A date as this browser writes it, the way the page does. */
const shown = (page: Page, iso: string) =>
  page.evaluate((s) => {
    const [y, m, d] = s.split('-').map(Number);
    return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(y, m - 1, d));
  }, iso);

const ageOn = (iso: string) => {
  const b = new Date(`${iso}T00:00:00Z`);
  const now = new Date();
  let a = now.getUTCFullYear() - b.getUTCFullYear();
  if (now.getUTCMonth() < b.getUTCMonth() || (now.getUTCMonth() === b.getUTCMonth() && now.getUTCDate() < b.getUTCDate())) a--;
  return a;
};

const section = (page: Page, name: string) => page.getByRole('region', { name, exact: true });
const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);

async function addItem(page: Page, kind: string, fields: { name: string; detail?: string; from?: [string, string]; to?: [string, string]; sensitive?: boolean }) {
  await press(page.getByRole('button', { name: `Add ${kind}`, exact: true }));
  const d = dialog(page, `Add ${kind}`);
  // Empty, as a person sees it before typing. For a frame it can still hold the last item's words.
  await expect(d.getByRole('textbox').first()).toHaveValue('');
  await d.getByRole('textbox').first().fill(fields.name);
  if (fields.detail) await d.getByRole('textbox').nth(1).fill(fields.detail);
  if (fields.from) await d.getByLabel(fields.from[0]).fill(fields.from[1]);
  if (fields.to) await d.getByLabel(fields.to[0]).fill(fields.to[1]);
  if (fields.sensitive) await press(d.getByRole('switch', { name: /^Sensitive/ }));
  await press(d.getByRole('button', { name: 'Add', exact: true }));
  await toast(page, `${fields.name} added`);
  await expect(d).toHaveCount(0);
}

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

test('an empty card says what\'s missing, and links to the profile', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Emergency card');
  await expect(page.getByRole('heading', { name: 'Emergency card', level: 1 })).toBeVisible();
  await expect(page.getByText('Add blood group, allergies (or that there are none), an emergency contact to make the card complete.')).toBeVisible();
  const card = page.getByLabel('Wallet card, front and back');
  await expect(card).toContainText('Sam Placeholder');
  await expect(card).toContainText('None known');
  await expect(card).toContainText('Atorvastatin 10 mg');
  await press(page.getByRole('link', { name: 'Open the profile' }));
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();
});

test('change the name, birth date, sex and blood group', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Profile');
  const details = section(page, 'Details');
  await expect(details).toContainText(`${await shown(page, '1979-05-23')} · ${ageOn('1979-05-23')}`);
  await expect(details).toContainText('Male');
  await expect(details).toContainText('Not known');

  await press(details.getByRole('button', { name: 'Edit' }));
  const d = dialog(page, 'Edit details');
  await expect(d.getByRole('textbox', { name: /^Name/ })).toHaveValue('Sam');
  await expect(d.getByLabel(/^Birth date/)).toHaveValue('1979-05-23');
  await expect(d.getByLabel(/^Sex/)).toHaveValue('male');
  // A name is needed.
  await d.getByRole('textbox', { name: /^Name/ }).fill('  ');
  await press(d.getByRole('button', { name: 'Save' }));
  await expect(d.getByText('A short name is needed.')).toBeVisible();

  await d.getByRole('textbox', { name: /^Name/ }).fill('Sammy');
  await d.getByLabel(/^Birth date/).fill('1980-06-15');
  await d.getByLabel(/^Sex/).selectOption('female');
  await d.getByLabel('Blood group').selectOption('B+');
  await press(d.getByRole('button', { name: 'Save' }));
  await toast(page, 'Saved');
  await expect(d).toHaveCount(0);
  await expect(details).toContainText('Sammy');
  await expect(details).toContainText(`${await shown(page, '1980-06-15')} · ${ageOn('1980-06-15')}`);
  await expect(details).toContainText('Female');
  await expect(details).toContainText('B+');
  await expect(page.getByRole('link', { name: 'Sammy, showing now' }).filter({ visible: true })).toHaveCount(1);

  // The card follows.
  await go(page, 'Emergency card');
  await expect(page.getByLabel('Wallet card, front and back')).toContainText(`Born ${await shown(page, '1980-06-15')} (${ageOn('1980-06-15')})`);
  await expect(page.getByLabel('Blood group B+')).toBeVisible();

  // Cancel keeps what was there; then put Sam back as he was, and with no birth date it says so.
  await go(page, 'Profile');
  await press(section(page, 'Details').getByRole('button', { name: 'Edit' }));
  await d.getByRole('textbox', { name: /^Name/ }).fill('Someone Else');
  await press(d.getByRole('button', { name: 'Cancel' }));
  await expect(section(page, 'Details')).toContainText('Sammy');
  await press(section(page, 'Details').getByRole('button', { name: 'Edit' }));
  await expect(d.getByRole('textbox', { name: /^Name/ })).toHaveValue('Sammy');
  await d.getByRole('textbox', { name: /^Name/ }).fill('Sam');
  await d.getByLabel(/^Birth date/).fill('');
  await d.getByLabel(/^Sex/).selectOption('male');
  await press(d.getByRole('button', { name: 'Save' }));
  await expect(d).toHaveCount(0);
  await expect(section(page, 'Details').getByText('Not set')).toHaveCount(1);
  await press(section(page, 'Details').getByRole('button', { name: 'Edit' }));
  await d.getByLabel(/^Birth date/).fill('1979-05-23');
  await press(d.getByRole('button', { name: 'Save' }));
  await expect(d).toHaveCount(0);

  // And it stays.
  await page.reload();
  await expect(section(page, 'Details')).toContainText('Sam');
  await expect(section(page, 'Details')).toContainText(await shown(page, '1979-05-23'));
  await expect(section(page, 'Details')).toContainText('Male');
  await expect(section(page, 'Details')).toContainText('B+');
});

test('conditions, allergies, a vaccination and a contact: added, shown, removed', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(page.getByText('No allergies recorded. If there are none, that is worth knowing too.')).toBeVisible();

  // The name is the one thing needed.
  await press(page.getByRole('button', { name: 'Add allergy', exact: true }));
  const d = dialog(page, 'Add allergy');
  await press(d.getByRole('button', { name: 'Add', exact: true }));
  await expect(d.getByText('Fill in “Allergic to”.')).toBeVisible();
  await press(d.getByRole('button', { name: 'Cancel' }));

  await addItem(page, 'allergy', { name: 'Penicillin', detail: 'Rash, moderate' });
  await addItem(page, 'condition', { name: 'High cholesterol', detail: 'Diagnosed by Dr Demo', from: ['Since', '2019-04-01'] });
  await addItem(page, 'condition', { name: 'Broken wrist', from: ['Since', '2020-01-10'], to: ['Resolved on', '2020-03-01'] });
  await addItem(page, 'condition', { name: 'Anxiety', sensitive: true });
  await addItem(page, 'vaccination', { name: 'Tetanus booster', from: ['Given on', '2016-02-01'], to: ['Next due', day(40)] });
  await addItem(page, 'contact', { name: 'Jamie Example', detail: '555 0100 · partner' });

  const conditions = section(page, 'Conditions');
  await expect(conditions.getByRole('listitem').filter({ hasText: 'High cholesterol' })).toContainText('Diagnosed by Dr Demo · since 2019');
  await expect(conditions.getByRole('listitem').filter({ hasText: 'Broken wrist' })).toContainText(`resolved ${await shown(page, '2020-03-01')}`);
  await expect(conditions.getByRole('listitem').filter({ hasText: 'Anxiety' }).getByText('Sensitive')).toBeVisible();
  await expect(section(page, 'Allergies').getByRole('listitem')).toContainText('Penicillin');
  await expect(section(page, 'Allergies').getByRole('listitem')).toContainText('Rash, moderate');
  await expect(section(page, 'Vaccinations').getByRole('listitem')).toContainText(`next due ${await shown(page, day(40))} (in 6 weeks)`);
  await expect(section(page, 'Emergency contacts').getByRole('listitem')).toContainText('555 0100 · partner');

  // Removing one takes it away, and it stays away.
  await press(page.getByRole('button', { name: 'Remove Tetanus booster' }));
  await toast(page, 'Tetanus booster removed');
  await page.reload();
  await expect(section(page, 'Vaccinations').getByRole('listitem')).toHaveCount(0);
  await expect(section(page, 'Conditions').getByRole('listitem')).toHaveCount(3);
});

test('the card: what a paramedic needs, and nothing sensitive or past', async ({ page }) => {
  await must(page.request.patch(`${app.url}/api/people/${sam}`, { data: { blood_group: 'O+' } }));
  await page.goto(`${app.url}/p/${sam}/profile`);
  await press(page.getByRole('link', { name: 'Emergency card' }).filter({ visible: true }).last());
  await expect(page).toHaveURL(/\/emergency$/);
  await expect(page.getByText(/to make the card complete/)).toHaveCount(0);

  const wallet = page.getByLabel('Wallet card, front and back');
  await expect(wallet).toContainText('Sam Placeholder');
  await expect(page.getByLabel('Blood group O+')).toBeVisible();
  await expect(wallet).toContainText('Penicillin (Rash, moderate)');
  await expect(wallet).toContainText('High cholesterol');
  await expect(wallet).toContainText('Atorvastatin 10 mg');
  await expect(wallet).toContainText('Jamie Example · 555 0100 · partner');
  await expect(wallet, 'a sensitive condition is never printed').not.toContainText('Anxiety');
  await expect(wallet, 'a resolved one isn\'t current').not.toContainText('Broken wrist');

  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  const a4 = page.getByRole('article', { name: 'Emergency information, full page' });
  await expect(a4.getByRole('heading', { name: 'Sam Placeholder' })).toBeVisible();
  await expect(a4).toContainText('Blood group');
  await expect(a4).toContainText('O+');
  await expect(a4).toContainText('High cholesterol · Diagnosed by Dr Demo · since 2019');
  await expect(a4).toContainText('Sensitive items are never printed here.');
  await expect(a4).not.toContainText('Anxiety');
  await expect(a4).not.toContainText('Broken wrist');
});

// A4 less the 14 mm margins of print.css, at the 96 CSS pixels to an inch a printer is laid out with.
const MM = 96 / 25.4;
const PRINTABLE = { width: (210 - 28) * MM, height: (297 - 28) * MM };

/** Laid out as a printer would: at the paper's width, with the print styles. */
async function asPrinted(page: Page) {
  await page.setViewportSize({ width: Math.floor(PRINTABLE.width), height: Math.floor(PRINTABLE.height) });
  await page.emulateMedia({ media: 'print' });
}

async function chromeHidden(page: Page) {
  for (const sel of ['.sidebar', '.topbar', '.tabbar', '.askbar-wrap', '.toasts']) {
    for (const el of await page.locator(sel).all()) await expect(el, `${sel} is printed`).toBeHidden();
  }
  await expect(page.getByRole('heading', { name: 'Emergency card', level: 1 })).toBeHidden();
  await expect(page.getByRole('button', { name: 'Print' })).toBeHidden();
  await expect(page.getByRole('group', { name: 'Format' })).toBeHidden();
  await expect(page.getByText(/Printed or saved on this device only/)).toBeHidden();
}

/** Chromium can make the PDF itself: one page, as the person asked for. */
async function pdfPages(page: Page): Promise<number | null> {
  if (test.info().project.name === 'iphone') return null; // WebKit makes no PDF here
  const pdf = (await page.pdf({ preferCSSPageSize: true, format: 'A4', printBackground: true })).toString('latin1');
  return (pdf.match(/\/Type\s*\/Page(?!s)/g) ?? []).length;
}

test('Print prints the card alone, on one page, without the app around it', async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { printed: number };
    w.printed = 0;
    window.print = () => void w.printed++;
  });
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await press(page.getByRole('button', { name: 'Print' }));
  await expect.poll(() => page.evaluate(() => (window as unknown as { printed: number }).printed)).toBe(1);

  await asPrinted(page);
  await chromeHidden(page);
  // Credit-card size, front and back side by side, as the page says.
  const [front, back] = await page.locator('.wallet').all();
  const f = (await front.boundingBox())!;
  const b = (await back.boundingBox())!;
  expect(Math.abs(f.width - 85.6 * MM), 'front is 85.6 mm wide').toBeLessThan(2);
  expect(Math.abs(f.height - 54 * MM), 'front is 54 mm high').toBeLessThan(2);
  expect(Math.abs(b.y - f.y), 'back beside the front').toBeLessThan(1);
  expect(b.x + b.width).toBeLessThanOrEqual(PRINTABLE.width + 1);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Penicillin (Rash, moderate)');
  // Nothing is cut off inside the card.
  const clipped = await page.locator('.wallet').evaluateAll((els) => els.filter((e) => e.scrollHeight > e.clientHeight + 1).length);
  expect(clipped, 'card text cut off').toBe(0);
  const pages = await pdfPages(page);
  if (pages !== null) expect(pages, 'wallet card pages').toBe(1);

  await page.emulateMedia({ media: 'screen' });
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  await asPrinted(page);
  await chromeHidden(page);
  const a4 = (await page.getByRole('article', { name: 'Emergency information, full page' }).boundingBox())!;
  expect(a4.y + a4.height, 'the full page fits one A4 page').toBeLessThanOrEqual(PRINTABLE.height);
  expect(a4.width).toBeLessThanOrEqual(PRINTABLE.width + 1);
  const scroll = await page.evaluate(() => document.documentElement.scrollHeight);
  expect(scroll, 'nothing else after it on the page').toBeLessThanOrEqual(PRINTABLE.height + 1);
  const a4Pages = await pdfPages(page);
  if (a4Pages !== null) expect(a4Pages, 'full page pages').toBe(1);
});

test('a viewer sees the profile and the card, and can\'t change either', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(section(page, 'Allergies')).toContainText('Penicillin');
  await expect(section(page, 'Conditions')).toContainText('High cholesterol');
  await expect(section(page, 'Conditions'), 'not shared with them').not.toContainText('Anxiety');
  for (const name of ['Edit', /^Add (condition|allergy|vaccination|procedure|family history item|contact)$/, /^Remove /]) await expect(page.getByRole('button', { name })).toHaveCount(0);

  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Penicillin (Rash, moderate)');
  await expect(page.getByRole('button', { name: 'Print' })).toBeVisible();

  // The server refuses too.
  const items = (await (await page.request.get(`${app.url}/api/people/${sam}/profile`)).json()).items;
  expect(items.map((i: { name: string }) => i.name)).not.toContain('Anxiety');
  const penicillin = items.find((i: { name: string }) => i.name === 'Penicillin').id;
  for (const r of [
    await page.request.patch(`${app.url}/api/people/${sam}`, { data: { name: 'Changed' } }),
    await page.request.post(`${app.url}/api/people/${sam}/profile`, { data: { kind: 'allergy', name: 'Peanuts' } }),
    await page.request.delete(`${app.url}/api/people/${sam}/profile/${penicillin}`),
  ]) expect([403, 404]).toContain(r.status());
  await page.reload();
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Penicillin (Rash, moderate)');
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Sam Placeholder');
});

test('a caregiver can add to the profile, and the card shows it', async ({ page, anotherSession }) => {
  const carer = await anotherSession();
  await app.signIn(carer, CARER);
  await carer.goto(`${app.url}/p/${sam}/profile`);
  await expect(section(carer, 'Conditions'), 'not shared with them').not.toContainText('Anxiety');
  await addItem(carer, 'allergy', { name: 'Peanuts', detail: 'Swelling, severe' });

  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Peanuts (Swelling, severe)');
  // Sam still sees his own sensitive item.
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(section(page, 'Conditions')).toContainText('Anxiety');
});

test('emergency-only access opens the card and the parts of the profile it prints, nothing else', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, MEDIC);
  await page.goto(`${app.url}/`);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/emergency$`));
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Penicillin (Rash, moderate)');
  for (const sub of ['medicines', 'reminders', 'paperwork', 'exercise', 'imaging', 'imaging/view/made-up-study']) {
    await page.goto(`${app.url}/p/${sam}/${sub}`);
    await expect(page, `${sub} goes back to the card`).toHaveURL(new RegExp(`/p/${sam}/emergency$`));
  }
  await page.goto(`${app.url}/p/${sam}/profile`);
  await expect(section(page, 'Allergies')).toContainText('Penicillin');
  await expect(section(page, 'Conditions')).toContainText('High cholesterol');
  await expect(section(page, 'Conditions')).not.toContainText('Broken wrist');
  await expect(section(page, 'Conditions')).not.toContainText('Anxiety');
  await expect(page.getByRole('button', { name: /^(Edit|Add |Remove )/ })).toHaveCount(0);
  // Nothing on screen offers what this access doesn't have: no Ask bar, no tab bar of sections that bounce back,
  // and the search box finds only the card and the profile. (The app asked for the labs, and offered all of it.)
  await expect(page.getByRole('textbox', { name: "Ask about Sam's records" })).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Sections' })).toHaveCount(0);
  await press(page.getByRole('button', { name: /^Search or ask/ }).filter({ visible: true }).first());
  const search = page.getByRole('combobox').filter({ visible: true });
  await search.fill('labs');
  await expect(page.getByRole('option')).toHaveCount(0);
  await search.fill('');
  // Paperwork and Exercise are switched on for the household; this access still finds only these.
  await expect(page.getByRole('group', { name: 'Go to' }).getByRole('option')).toHaveText([/Profile/, /Emergency card/, /Settings/]);
  await expect(page.getByRole('group', { name: 'Add' })).toHaveCount(0);
  await search.fill('allergies');
  await expect(page.getByRole('option', { name: /^Ask/ })).toHaveCount(0);
  await press(page.getByRole('option', { name: /Profile/ }));
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();
  expect([403, 404]).toContain((await page.request.get(`${app.url}/api/people/${sam}/medications`)).status());
});

const INSURANCE = { title: 'Example Health card', insurer: 'Example Health', plan: 'Gold PPO', member: 'XQ123456789', group: 'G-4410', phone: '1-800-555-0100' };
const WALLET_LINE = 'Example Health Gold PPO · ID XQ123456789 · Group G-4410';

/** Every picture in it has loaded, not a broken image. */
async function picturesShown(within: ReturnType<Page['getByRole']>, n: number) {
  const imgs = within.getByRole('img', { name: new RegExp(`${INSURANCE.title}, picture`) });
  await expect(imgs).toHaveCount(n);
  for (const img of await imgs.all()) {
    await expect.poll(() => img.evaluate((i: HTMLImageElement) => (i.complete ? i.naturalWidth : 0))).toBeGreaterThan(0);
  }
}

test('an insurance card from Paperwork goes on the card, for emergency-only access too, unless unticked', async ({ page, anotherSession }) => {
  await page.goto(`${app.url}/p/${sam}/emergency`);
  const choose = page.getByRole('region', { name: 'Insurance on the card' });
  await expect(choose).toContainText('No insurance card in Sam’s paperwork yet.');
  await expect(page.getByLabel('Wallet card, front and back')).not.toContainText('Insurance');
  await press(choose.getByRole('link', { name: 'Add one' }));

  const d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'insurance-card-front.png', 'insurance-card-back.png');
  await d.getByRole('textbox', { name: 'Title' }).fill(INSURANCE.title);
  await d.getByRole('textbox', { name: /^Insurer(?!’)/ }).fill(INSURANCE.insurer);
  await d.getByLabel('Card applies from').fill('2026-01-01');
  await d.getByRole('textbox', { name: 'Plan' }).fill(INSURANCE.plan);
  await d.getByRole('textbox', { name: 'Member ID' }).fill(INSURANCE.member);
  await d.getByRole('textbox', { name: 'Group number' }).fill(INSURANCE.group);
  await d.getByRole('textbox', { name: 'Insurer’s phone' }).fill(INSURANCE.phone);
  const tick = d.getByRole('checkbox', { name: /Show on Sam’s emergency card/ });
  await expect(tick).toBeChecked(); // on, for a new card, unless someone says not
  await press(d.getByRole('button', { name: 'Add paper' }));
  await toast(page, 'Added to paperwork');
  await expect(page.getByRole('button', { name: new RegExp(INSURANCE.title) })).toContainText('On the emergency card');
  // Not for any other kind of paper.
  await press(page.getByRole('button', { name: 'Add paperwork' }).first());
  await dialog(page, 'Add paperwork').getByLabel('What it is').selectOption('letter');
  await expect(dialog(page, 'Add paperwork').getByRole('checkbox', { name: /emergency card/ })).toHaveCount(0);
  await press(dialog(page, 'Add paperwork').getByRole('button', { name: 'Cancel' }));

  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByRole('region', { name: 'Insurance on the card' }).getByRole('checkbox', { name: new RegExp(`Show ${INSURANCE.title}`) })).toBeChecked();
  await expect(page.getByLabel('Wallet card, front and back')).toContainText(WALLET_LINE);
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  const a4 = page.getByRole('article', { name: 'Emergency information, full page' });
  const ins = a4.getByLabel(INSURANCE.title);
  for (const text of [INSURANCE.insurer, INSURANCE.plan, INSURANCE.member, INSURANCE.group, INSURANCE.phone]) await expect(ins).toContainText(text);
  await picturesShown(ins, 2);

  // Printed, the full page with both pictures is still one page, and the wallet card still fits its size.
  await asPrinted(page);
  await chromeHidden(page);
  await expect(page.getByRole('region', { name: 'Insurance on the card' })).toBeHidden();
  const box = (await a4.boundingBox())!;
  expect(box.y + box.height, 'the full page fits one A4 page').toBeLessThanOrEqual(PRINTABLE.height);
  const a4Pages = await pdfPages(page);
  if (a4Pages !== null) expect(a4Pages, 'full page pages').toBe(1);
  await page.emulateMedia({ media: 'screen' });
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Wallet size' }));
  await asPrinted(page);
  const clipped = await page.locator('.wallet').evaluateAll((els) => els.filter((e) => e.scrollHeight > e.clientHeight + 1).length);
  expect(clipped, 'card text cut off').toBe(0);
  await page.emulateMedia({ media: 'screen' });

  // Emergency-only access sees it, pictures and all, though Paperwork itself stays closed to it.
  const medic = await anotherSession();
  await app.signIn(medic, MEDIC);
  await medic.goto(`${app.url}/p/${sam}/emergency`);
  await expect(medic.getByLabel('Wallet card, front and back')).toContainText(WALLET_LINE);
  await expect(medic.getByRole('region', { name: 'Insurance on the card' })).toHaveCount(0);
  await press(medic.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  await picturesShown(medic.getByRole('article', { name: 'Emergency information, full page' }).getByLabel(INSURANCE.title), 2);

  // Unticked on the card's page, it comes off, for them too.
  await page.setViewportSize(test.info().project.use.viewport ?? { width: 1280, height: 800 });
  await page.getByRole('region', { name: 'Insurance on the card' }).getByRole('checkbox', { name: new RegExp(`Show ${INSURANCE.title}`) }).uncheck();
  await toast(page, 'Taken off the card');
  await expect(page.getByLabel('Wallet card, front and back')).not.toContainText(INSURANCE.member);
  await medic.reload();
  await expect(medic.getByRole('heading', { name: 'Emergency card', level: 1 })).toBeVisible();
  await expect(medic.getByRole('article', { name: 'Emergency information, full page' }).or(medic.getByLabel('Wallet card, front and back'))).not.toContainText(INSURANCE.member);
});
