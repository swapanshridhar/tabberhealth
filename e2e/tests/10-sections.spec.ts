// Sections a household switches on: Paperwork and Exercise. Off at first and nowhere to be seen; switched on in
// Settings; used, by the family, a viewer and a parent in simple mode; switched off, hidden everywhere with nothing
// lost; switched on again, all of it back. Ask is offered exercise only while it's on, and never sees paperwork.
import { mkdirSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { App, BACKUP_PASSPHRASE, must } from '../lib/app.js';
import { chooseFiles, dialog, fixture, go, goSettings, isPhone, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const day = (n: number) => new Date(Date.now() + n * 86400_000).toISOString().slice(0, 10);

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const SIMPLE = { name: 'Pat', email: 'pat@example.com', password: 'made-up-simple-password' };
const CARD = 'Example Health Plan card';
const ON_THE_CARD = 'ZX778899'; // printed on the photo, found only by reading it

let sam = '';
const app = useApp('sections', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  for (const [who, role, simple] of [[VIEWER, 'viewer', false], [SIMPLE, 'caregiver', true]] as const) {
    const acc = await must(api.post('/api/accounts', { data: { email: who.email, name: who.name, password: who.password, is_admin: false, simple_mode: simple, person_id: null } }));
    await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role, share_sensitive: false } }));
    const them = await a.as(who);
    await must(them.patch('/api/me', { data: { understood: true } }));
    await them.dispose();
  }
  await api.dispose();
});

test.beforeEach(async ({ page }) => {
  app.ai.reset();
  await app.signIn(page);
});

const region = (page: Page, name: string) => page.getByRole('region', { name });

/** The sections this device's menu lists: the sidebar, or More on a phone. */
async function menu(page: Page): Promise<string> {
  if (isPhone()) {
    await page.goto(`${app.url}/p/${sam}/more`);
    return (await page.getByRole('navigation', { name: 'More sections' }).innerText()).replace(/\s+/g, ' ');
  }
  await page.goto(`${app.url}/p/${sam}/today`);
  return (await page.getByRole('navigation', { name: 'Main' }).innerText()).replace(/\s+/g, ' ');
}

async function search(page: Page, words: string) {
  await press(page.getByRole('button', { name: /Search or ask/ }).filter({ visible: true }).first());
  await page.getByRole('combobox').filter({ visible: true }).fill(words);
}

async function switchTo(page: Page, name: 'Paperwork' | 'Exercise', on: boolean) {
  const s = page.getByRole('switch', { name: new RegExp(`^${name}`) });
  if ((await s.isChecked()) === on) return;
  await press(s);
  await toast(page, on ? `${name} is on for everyone` : `${name} is off. Nothing in it was deleted.`);
  await expect(s).toBeChecked({ checked: on });
}

async function askAbout(page: Page, text: string) {
  await page.goto(`${app.url}/p/${sam}/ask`);
  const box = page.locator('#q-page'); // the Ask page's own box, not the passing Ask bar (06-ask.spec.ts)
  await box.fill(text);
  await press(page.locator('.composer').filter({ has: box }).getByRole('button', { name: 'Ask', exact: true }));
  await expect(page.getByRole('article', { name: 'Answer' }).last()).toBeVisible();
}

const offered = () => new Set(app.ai.requests.flatMap((r) => (r.tools ?? []).map((t) => t.function.name)));

test('off at first, and nowhere to be seen', async ({ page }) => {
  const listed = await menu(page);
  expect(listed).toContain('Reminders');
  expect(listed).not.toContain('Paperwork');
  expect(listed).not.toContain('Exercise');
  await page.goto(`${app.url}/p/${sam}/today`);
  await search(page, 'insurance');
  await expect(page.getByRole('option', { name: /Paperwork/ })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.goto(`${app.url}/p/${sam}/paperwork`);
  await expect(page.getByRole('heading', { name: 'Paperwork is switched off' })).toBeVisible();
  await expect(page.getByText('You can switch it on again in Settings, under Sections. Nothing in it was deleted.')).toBeVisible();
});

test('an admin switches them on in Settings, each with what it\'s for', async ({ page }) => {
  await page.goto(`${app.url}/`);
  await goSettings(page, 'Sections');
  await expect(page.getByText('Each is off until you switch it on', { exact: false })).toBeVisible();
  await expect(page.getByText('Switching a section off hides it everywhere, for everyone, but deletes nothing', { exact: false })).toBeVisible();
  const paper = page.getByRole('switch', { name: /^Paperwork/ });
  await expect(paper).not.toBeChecked();
  await expect(page.getByText('Insurance cards, letters from doctors, referrals, bills and receipts', { exact: false })).toBeVisible();
  await expect(page.getByText('A simple log of walks, runs, swims and other exercise', { exact: false })).toBeVisible();
  await switchTo(page, 'Paperwork', true);
  await switchTo(page, 'Exercise', true);
  const listed = await menu(page);
  expect(listed).toContain('Paperwork');
  expect(listed).toContain('Exercise');
});

test('paperwork: an insurance card, front and back, found by the words on it, with a reminder', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Paperwork');
  await expect(page.getByRole('heading', { name: 'No paperwork yet' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Add paperwork' }).first());
  const d = dialog(page, 'Add paperwork');
  await expect(d.getByText('It’s never sent to an AI or read for lab values.', { exact: false })).toBeVisible();
  // Both are needed.
  await press(d.getByRole('button', { name: 'Add paper' }));
  await expect(d.getByText('Add a file or a photo of it.')).toBeVisible();
  await chooseFiles(page, d, 'insurance-card-front.png', 'insurance-card-back.png');
  await expect(d.getByRole('list', { name: 'Files to add' }).getByRole('listitem')).toHaveCount(2);
  await press(d.getByRole('button', { name: 'Add paper' }));
  await expect(d.getByText('Give it a title, so it can be found.')).toBeVisible();
  await expect(d.getByLabel('What it is')).toHaveValue('insurance');
  await d.getByRole('textbox', { name: 'Title' }).fill(CARD);
  await press(d.getByRole('button', { name: 'Add paper' }));
  await expect(d.getByText('Say from which date this card applied.')).toBeVisible();
  await d.getByLabel('Card applies from').fill('2026-01-01');
  await d.getByLabel('Card applies until').fill(day(100));
  await d.getByRole('checkbox', { name: /Remind me a month before it runs out/ }).check();
  await d.getByRole('textbox', { name: 'Notes' }).fill('Call the number on the back first');
  await press(d.getByRole('button', { name: 'Add paper' }));
  await toast(page, /^Added\. Reminder set for/);
  await expect(d).toHaveCount(0);

  // Found by the number printed on the photo, once the server has read it.
  await page.getByRole('searchbox', { name: 'Search paperwork' }).fill(ON_THE_CARD);
  const row = page.getByRole('button', { name: new RegExp(CARD) });
  await expect(row).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(ON_THE_CARD, { exact: false }).filter({ visible: true }).first()).toBeVisible();
  await page.getByRole('searchbox', { name: 'Search paperwork' }).fill('nothing like it');
  await expect(page.getByRole('heading', { name: 'Nothing matches' })).toBeVisible();
  await page.getByRole('searchbox', { name: 'Search paperwork' }).fill('');

  // Open it: both sides are shown, and each downloads.
  await press(row);
  for (const side of ['front', 'back']) {
    const img = page.getByRole('img', { name: `${CARD}, insurance-card-${side}.png` });
    await expect(img).toBeVisible();
    await expect.poll(() => img.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  }
  const download = page.getByRole('link', { name: 'Download insurance-card-front.png' });
  const r = await page.request.get(`${app.url}${await download.getAttribute('href')}`);
  expect(r.status()).toBe(200);
  expect(r.headers()['content-disposition']).toMatch(/^attachment/);
  expect(Buffer.compare(await r.body(), readFileSync(fixture('insurance-card-front.png')))).toBe(0);
  await expect(page.getByText('Call the number on the back first')).toBeVisible();

  // The reminder is on the Reminders page, and leads back here.
  await press(page.getByRole('link', { name: /^Reminder set for/ }));
  const coming = region(page, 'Coming up');
  await expect(coming.getByText(`${CARD}: runs out on`, { exact: false })).toBeVisible();
  await press(coming.getByRole('link', { name: CARD }));
  await expect(page).toHaveURL(/\/paperwork\?paper=/);
  await expect(page.getByRole('button', { name: 'Change' })).toBeVisible();
});

test('paperwork: filtered by kind, and a lab report added by mistake moves to Records', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/paperwork?add=1`);
  const d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'sam-lab-report.pdf');
  await d.getByLabel('What it is').selectOption({ label: 'Other' });
  await d.getByRole('textbox', { name: 'Title' }).fill('Blood test from March');
  await press(d.getByRole('button', { name: 'Add paper' }));
  await toast(page, 'Added to paperwork');
  const kinds = page.getByRole('group', { name: 'Which papers' });
  await press(kinds.getByRole('button', { name: 'Insurance or medical card' }));
  await expect(page.getByRole('button', { name: /Blood test from March/ })).toHaveCount(0);
  await press(kinds.getByRole('button', { name: 'Other' }));
  await expect(page.getByRole('button', { name: new RegExp(CARD) })).toHaveCount(0);
  await press(page.getByRole('button', { name: /Blood test from March/ }));
  await press(page.getByRole('button', { name: 'Move to Records to be read' }));
  const m = dialog(page, 'Move this to Records?');
  await expect(m.getByText('TabberHealth reads its values for you to check', { exact: false })).toBeVisible();
  await press(m.getByRole('button', { name: 'Move to Records' }));
  await toast(page, 'Moved to Records. Reading it now.');
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/records`));
  const api = await app.as();
  const docs = (await (await must(api.get(`/api/people/${sam}/documents`))).json()).documents;
  expect(docs.map((x: { filename: string; kind: string }) => [x.filename, x.kind])).toEqual([['sam-lab-report.pdf', 'lab']]);
  const left = (await (await must(api.get(`/api/people/${sam}/paperwork`))).json()).papers;
  expect(left.map((p: { title: string }) => p.title)).toEqual([CARD]);
  await api.dispose();
});

test('exercise: log it, the week adds up, change and delete, and Today shows the week', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Exercise');
  await expect(page.getByRole('heading', { name: 'Nothing logged yet' })).toBeVisible();
  const week = region(page, 'This week');
  await expect(week.locator('.value-lg')).toHaveText('0');

  await press(page.getByRole('button', { name: 'Log exercise' }).first());
  let d = dialog(page, 'Log exercise');
  await press(d.getByRole('button', { name: 'Log it' }));
  await expect(d.getByText('Say how many minutes, as a whole number.')).toBeVisible();
  await press(d.getByRole('button', { name: 'Walk', exact: true }));
  await press(d.getByRole('button', { name: '30 min' }));
  await d.getByRole('textbox', { name: 'Distance' }).fill('2.5');
  await press(d.getByRole('group', { name: 'How hard it felt' }).getByRole('button', { name: 'Easy' }));
  await press(d.getByRole('button', { name: 'Log it' }));
  await toast(page, 'Logged');
  await expect(week.locator('.value-lg')).toHaveText('30');

  await press(page.getByRole('button', { name: 'Log exercise' }).first());
  d = dialog(page, 'Log exercise');
  await press(d.getByRole('button', { name: 'Swim', exact: true }));
  await d.getByRole('spinbutton', { name: 'Minutes' }).fill('45');
  await press(d.getByRole('button', { name: 'Log it' }));
  await expect(week.locator('.value-lg')).toHaveText('75');
  await expect(week.getByRole('img', { name: /^Minutes of exercise each day:/ })).toBeVisible();
  const history = page.getByRole('list', { name: 'Workouts' });
  await expect(history.getByText('Walk · 30 min · 2.5 km · easy')).toBeVisible();
  await expect(history.getByText('Swim · 45 min')).toBeVisible();

  await press(page.getByRole('button', { name: /^Change walk on/ }));
  d = dialog(page, 'Change this workout');
  await expect(d.getByRole('spinbutton', { name: 'Minutes' })).toHaveValue('30');
  await d.getByRole('spinbutton', { name: 'Minutes' }).fill('40');
  await press(d.getByRole('button', { name: 'Save' }));
  await expect(week.locator('.value-lg')).toHaveText('85');
  await press(page.getByRole('button', { name: /^Delete swim on/ }));
  await press(dialog(page, 'Delete this workout?').getByRole('button', { name: 'Delete' }));
  await expect(week.locator('.value-lg')).toHaveText('40');
  await expect(history.getByText('Swim · 45 min')).toHaveCount(0);
  await expect(page.getByText('Weight, blood pressure and other measurements are under', { exact: false }).getByRole('link', { name: 'Body' })).toBeVisible();

  await go(page, 'Today');
  await expect(region(page, 'Exercise this week').locator('.value-lg')).toHaveText('40');
});

test('Ask is offered exercise and never sees paperwork', async ({ page }) => {
  app.ai.onAsk = (b) => {
    if (!b.messages.some((m) => m.role === 'tool' && m.name === 'exercise')) return { tool_calls: [{ name: 'exercise', args: { days: 30 } }] };
    return { content: 'You logged a 40 minute walk.' };
  };
  await askAbout(page, 'How much did I walk lately? And what is on my insurance card?');
  await expect(page.getByText('You logged a 40 minute walk.')).toBeVisible();
  expect(offered().has('exercise')).toBe(true);
  const looked = app.ai.requests.flatMap((r) => r.messages).find((m) => m.role === 'tool' && m.name === 'exercise');
  expect(JSON.parse(String(looked?.content)).workouts).toEqual([{ date: day(0), kind: 'Walk', minutes: 40, distance: '2.5 km', effort: 'easy' }]);
  const sent = JSON.stringify(app.ai.requests.map((r) => r.messages.filter((m) => m.role !== 'user')));
  expect(sent).not.toContain(ON_THE_CARD);
  expect(sent).not.toContain(CARD);
  expect(sent).not.toContain('Call the number on the back');
});

test('a viewer reads both and can\'t change anything', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/p/${sam}/paperwork`);
  await press(page.getByRole('button', { name: new RegExp(CARD) }));
  await expect(page.getByRole('img', { name: `${CARD}, insurance-card-back.png` })).toBeVisible();
  for (const name of ['Add paperwork', 'Change', 'Delete', 'Move to Records to be read']) {
    await expect(page.getByRole('button', { name, exact: true })).toHaveCount(0);
  }
  await page.goto(`${app.url}/p/${sam}/exercise`);
  await expect(page.getByRole('list', { name: 'Workouts' }).getByText('Walk · 40 min · 2.5 km · easy')).toBeVisible();
  for (const name of ['Log exercise', /^Change walk/, /^Delete walk/]) {
    await expect(page.getByRole('button', { name })).toHaveCount(0);
  }
  // Nor does the server let them, whatever the page shows.
  const api = await app.as(VIEWER);
  const papers = (await (await must(api.get(`/api/people/${sam}/paperwork`))).json()).papers;
  expect((await api.delete(`/api/people/${sam}/paperwork/${papers[0].id}`)).status()).toBe(404);
  expect((await api.post(`/api/people/${sam}/exercise`, { data: { kind: 'run', day: day(0), minutes: 5 } })).status()).toBe(404);
  await api.dispose();
});

test('simple mode: exercise in two taps, and the papers to show at a desk', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, SIMPLE);
  await page.goto(`${app.url}/p/${sam}/today`);
  const ex = region(page, 'Exercise');
  await expect(ex.getByText('This week: 40 minutes')).toBeVisible();
  await press(ex.getByRole('button', { name: 'Walk' }));
  await expect(ex.getByRole('heading', { name: 'For how long?' })).toBeVisible();
  await press(ex.getByRole('button', { name: '15 minutes' }));
  await toast(page, 'Saved: Walk, 15 minutes');
  await expect(ex.getByText('This week: 55 minutes')).toBeVisible();
  await press(region(page, 'Papers').getByRole('link', { name: 'See the papers' }));
  await expect(page.getByRole('heading', { name: 'Sam’s papers', level: 1 })).toBeVisible();
  await expect(page.getByRole('article').filter({ hasText: CARD }).getByRole('img', { name: `${CARD}, insurance-card-front.png` })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Sections' }).getByRole('link')).toHaveCount(3);
  // In Hindi too.
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'hi' } }));
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(region(page, 'व्यायाम').getByText('इस हफ़्ते: 55 मिनट')).toBeVisible();
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'en' } }));
});

test('switched off: hidden everywhere, refused, and nothing is lost; switched on: all of it back', async ({ page, anotherSession }) => {
  await page.goto(`${app.url}/`);
  await goSettings(page, 'Sections');
  await switchTo(page, 'Paperwork', false);
  await switchTo(page, 'Exercise', false);

  const listed = await menu(page);
  expect(listed).not.toContain('Paperwork');
  expect(listed).not.toContain('Exercise');
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(region(page, 'Quick add')).toBeVisible(); // the report moved to Records waits for review, so Today isn't empty
  await expect(region(page, 'Exercise this week')).toHaveCount(0);
  await expect(region(page, 'Quick add').getByRole('link', { name: 'Exercise' })).toHaveCount(0);
  await search(page, 'insurance');
  await expect(page.getByRole('option', { name: /Paperwork/ })).toHaveCount(0);
  await page.getByRole('combobox').filter({ visible: true }).fill('workout');
  await expect(page.getByRole('option', { name: /Exercise/ })).toHaveCount(0);
  await page.keyboard.press('Escape');
  for (const [sub, name] of [['paperwork', 'Paperwork'], ['exercise', 'Exercise']]) {
    await page.goto(`${app.url}/p/${sam}/${sub}`);
    await expect(page.getByRole('heading', { name: `${name} is switched off` })).toBeVisible();
  }
  await page.goto(`${app.url}/p/${sam}/reminders`);
  await expect(page.getByRole('heading', { name: 'Reminders', level: 1 })).toBeVisible();
  // An insurance card is coverage, on the Profile too, so its renewal reminder stays; the rest of Paperwork goes.
  await expect(page.getByText(CARD, { exact: false }).first()).toBeVisible();
  expect((await page.request.get(`${app.url}/api/people/${sam}/paperwork`)).status()).toBe(403);
  expect((await page.request.get(`${app.url}/api/people/${sam}/paperwork?kind=insurance`)).status()).toBe(200);
  expect((await page.request.get(`${app.url}/api/people/${sam}/exercise`)).status()).toBe(403);
  // Ask isn't offered it.
  app.ai.requests.length = 0;
  await askAbout(page, 'How much did I walk lately?');
  expect(offered().size).toBeGreaterThan(0);
  expect(offered().has('exercise')).toBe(false);
  // Simple mode doesn't show them.
  const parent = await anotherSession();
  await app.signIn(parent, SIMPLE);
  await parent.goto(`${app.url}/p/${sam}/today`);
  await expect(parent.getByRole('heading', { name: 'Medicines today' })).toBeVisible();
  await expect(region(parent, 'Exercise')).toHaveCount(0);
  await expect(region(parent, 'Papers')).toHaveCount(0);

  // On again: everything is where it was.
  await goSettings(page, 'Sections');
  await switchTo(page, 'Paperwork', true);
  await switchTo(page, 'Exercise', true);
  await page.goto(`${app.url}/p/${sam}/paperwork`);
  await expect(page.getByRole('button', { name: new RegExp(CARD) })).toBeVisible();
  await page.getByRole('searchbox', { name: 'Search paperwork' }).fill(ON_THE_CARD);
  await expect(page.getByRole('button', { name: new RegExp(CARD) })).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/exercise`);
  await expect(region(page, 'This week').locator('.value-lg')).toHaveText('55');
  await page.goto(`${app.url}/p/${sam}/reminders`);
  await expect(region(page, 'Coming up').getByText(`${CARD}: runs out on`, { exact: false })).toBeVisible();
  await parent.reload();
  await expect(region(parent, 'Exercise').getByText('This week: 55 minutes')).toBeVisible();
});

test('a backup keeps both, and they come back on restore', async () => {
  test.skip(isPhone(), 'the backup is the same on every device: once is enough');
  const api = await app.as();
  await must(api.put('/api/settings/backup', { data: { passphrase: BACKUP_PASSPHRASE, recipient: null, keep: 14, hour: 3 } }));
  const before = new Set(app.backupFiles());
  await must(api.post('/api/backup/run'));
  await expect.poll(() => app.backupFiles().filter((f) => !before.has(f)).length, { timeout: 60_000 }).toBe(1);
  const file = app.backupFiles().find((f) => !before.has(f))!;
  await api.dispose();

  const root = mkdtempSync(join(process.env.E2E_TMP ?? tmpdir(), 'th-e2e-'));
  const data = join(root, 'data');
  mkdirSync(data);
  expect(await App.restoreInto(data, app.backups, file, BACKUP_PASSPHRASE)).toContain('Restored.');
  const again = new App(`restored-sections-${test.info().project.name}`, { data, backups: app.backups });
  await again.start(app.ai);
  try {
    const back = await again.as();
    const papers = (await (await must(back.get(`/api/people/${sam}/paperwork`))).json()).papers;
    expect(papers.map((p: { title: string }) => p.title)).toEqual([CARD]);
    const front = await must(back.get(`/api/people/${sam}/paperwork/${papers[0].id}/files/0`));
    expect(Buffer.compare(await front.body(), readFileSync(fixture('insurance-card-front.png')))).toBe(0);
    const ex = (await (await must(back.get(`/api/people/${sam}/exercise`))).json()).history;
    expect(ex.map((w: { kind: string; minutes: number }) => `${w.kind} ${w.minutes}`).sort()).toEqual(['walk 15', 'walk 40']);
    await back.dispose();
  } finally {
    await again.stop({ keepData: true });
    await again.wipeData();
  }
});

test('on a phone they\'re under More, with what each is for', async ({ page }) => {
  test.skip(!isPhone(), 'the tab bar is only on a phone');
  await page.goto(`${app.url}/p/${sam}/more`);
  const more = page.getByRole('navigation', { name: 'More sections' });
  await expect(more.getByRole('link', { name: /^Paperwork/ })).toContainText('Insurance cards, letters, bills and forms');
  await expect(more.getByRole('link', { name: /^Exercise/ })).toContainText('the week’s minutes');
  await press(page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: /^Add to Sam/ }));
  const add = dialog(page, /^Add to Sam/);
  await expect(add.getByRole('button', { name: /^Paperwork/ })).toBeVisible();
  await press(add.getByRole('button', { name: /^Exercise/ }));
  await expect(dialog(page, 'Log exercise')).toBeVisible();
});
