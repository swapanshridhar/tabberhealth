// A reading says when it was taken and how: the time is chosen and defaults to now, each kind asks only what changes
// what its number means, a chart can show one kind at a time, and simple mode can add a weight or a blood pressure.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { checkLayout } from '../lib/layout.js';
import { dialog, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const SIMPLE = { name: 'Pat', email: 'pat@example.com', password: 'made-up-simple-password' };

let sam = '';
const app = useApp('reading-context', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const acc = await must(api.post('/api/accounts', { data: { email: SIMPLE.email, name: SIMPLE.name, password: SIMPLE.password, is_admin: false, simple_mode: true, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(SIMPLE);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});

const P = () => `/api/people/${sam}/vitals`;
const readings = async (metric: string) => {
  const api = await app.as();
  const vitals = (await (await must(api.get(`${P()}?metric=${metric}`))).json()).vitals as { value: number; value2: number | null; at: string; source: string; context: Record<string, unknown> | null }[];
  await api.dispose();
  return vitals;
};
const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000);
/** What a date and time field holds for this moment, in the browser's own time zone. */
const fieldValue = (page: Page, at: Date) =>
  page.evaluate((ms) => {
    const d = new Date(ms);
    const p = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  }, at.getTime());
const addDialog = (page: Page) => dialog(page, /^Add /);
const save = async (page: Page, saved: string) => {
  await press(addDialog(page).getByRole('button', { name: 'Save' }));
  await toast(page, saved);
};
const open = async (page: Page, add: string) => {
  await page.goto(`${app.url}/p/${sam}/body?add=${add}`);
  await expect(addDialog(page)).toBeVisible();
};

test('a weight: when it was taken, not when it was typed, and whether it was first thing', async ({ page }) => {
  await app.signIn(page);
  await open(page, 'weight');
  const add = addDialog(page);
  const when = add.getByLabel('When it was taken');
  const defaulted = await page.evaluate((v) => new Date(v).getTime(), await when.inputValue());
  expect(Math.abs(defaulted - Date.now())).toBeLessThan(120_000);
  await add.getByRole('spinbutton', { name: 'Weight' }).fill('70.5');

  // Not from the future, and not left empty.
  await when.fill(await fieldValue(page, new Date(Date.now() + 2 * 3600_000)));
  await press(add.getByRole('button', { name: 'Save' }));
  await expect(add.getByText('That time is in the future. Choose when it was taken.')).toBeVisible();
  await when.fill('');
  await press(add.getByRole('button', { name: 'Save' }));
  await expect(add.getByText('Choose when it was taken.')).toBeVisible();

  const taken = hoursAgo(26);
  await when.fill(await fieldValue(page, taken));
  await press(add.getByRole('checkbox', { name: 'First thing in the morning, empty stomach' }));
  await press(add.locator('summary', { hasText: 'More details' }));
  await press(add.getByRole('button', { name: 'Light clothes' }));
  await checkLayout(page, 'adding a weight, with more details', [['Save', add.getByRole('button', { name: 'Save' })]]);
  await save(page, 'Weight saved');

  const [v] = await readings('weight');
  expect(v.context).toEqual({ morning: true, clothing: 'light' });
  expect(Math.abs(new Date(v.at).getTime() - taken.getTime())).toBeLessThan(60_000);
  await expect(page.getByRole('region', { name: 'Recent readings' }).getByText(/Morning, empty stomach · Light clothes/)).toBeVisible();
});

test('nothing but the number is needed', async ({ page }) => {
  await app.signIn(page);
  await open(page, 'weight');
  await addDialog(page).getByRole('spinbutton', { name: 'Weight' }).fill('71');
  await save(page, 'Weight saved');
  const vs = await readings('weight');
  expect(vs[vs.length - 1].context).toBeNull();
  expect(Math.abs(new Date(vs[vs.length - 1].at).getTime() - Date.now())).toBeLessThan(120_000);
});

test('blood pressure: the pulse in plain sight, and position and arm remembered where they can be seen', async ({ page }) => {
  await app.signIn(page);
  await open(page, 'bp');
  let add = addDialog(page);
  await add.getByRole('spinbutton', { name: 'Systolic (top)' }).fill('128');
  await add.getByRole('spinbutton', { name: 'Diastolic (bottom)' }).fill('82');
  await add.getByRole('spinbutton', { name: 'Pulse' }).fill('900');
  await press(add.getByRole('button', { name: 'Save' }));
  await expect(add.getByText('Pulse should be a number, for example 72.')).toBeVisible();
  await add.getByRole('spinbutton', { name: 'Pulse' }).fill('72');
  await expect(add.getByRole('button', { name: 'Sitting' })).toBeHidden();
  await press(add.locator('summary', { hasText: 'More details' }));
  await press(add.getByRole('button', { name: 'Sitting' }));
  await press(add.getByRole('button', { name: 'Left arm' }));
  await press(add.getByRole('button', { name: 'Before medicine' }));
  await press(add.getByRole('checkbox', { name: 'Rested 5 minutes first' }));
  await save(page, 'Blood pressure saved');
  expect((await readings('bp'))[0].context).toEqual({ pulse: 72, position: 'sitting', arm: 'left', medicine: 'before', rested: true });
  await expect(page.getByRole('region', { name: 'Recent readings' }).getByText(/Pulse 72 · Sitting · Left arm · Before medicine · Rested first/)).toBeVisible();

  // The next time: habits are filled in and showing, what changes each time isn't.
  await open(page, 'bp');
  add = addDialog(page);
  await expect(add.getByRole('button', { name: 'Sitting' })).toHaveAttribute('aria-pressed', 'true');
  await expect(add.getByRole('button', { name: 'Left arm' })).toHaveAttribute('aria-pressed', 'true');
  await expect(add.getByRole('button', { name: 'Before medicine' })).toHaveAttribute('aria-pressed', 'false');
  await expect(add.getByRole('checkbox', { name: 'Rested 5 minutes first' })).not.toBeChecked();
  await expect(add.getByRole('spinbutton', { name: 'Pulse' })).toHaveValue('');
  // A choice can be taken back.
  await press(add.getByRole('button', { name: 'Left arm' }));
  await expect(add.getByRole('button', { name: 'Left arm' })).toHaveAttribute('aria-pressed', 'false');
  await press(add.getByRole('button', { name: 'Cancel' }));
});

test('each other reading asks only its own questions', async ({ page }) => {
  await app.signIn(page);
  await open(page, 'vital');
  const add = addDialog(page);
  const what = add.getByLabel('What');

  await what.selectOption('glucose_home');
  await add.getByRole('spinbutton', { name: 'Home glucose' }).fill('142');
  await expect(add.getByRole('group', { name: 'How long after' })).toHaveCount(0);
  await press(add.getByRole('button', { name: 'After a meal' }));
  await press(add.getByRole('group', { name: 'How long after' }).getByRole('button', { name: '2 hours' }));
  await save(page, 'Home glucose saved');
  expect((await readings('glucose_home'))[0].context).toEqual({ timing: 'after_meal', after_meal: '2h' });

  await open(page, 'vital');
  await what.selectOption('temperature');
  await add.getByRole('spinbutton', { name: 'Temperature' }).fill('37.8');
  await press(add.getByRole('button', { name: 'Ear' }));
  await press(add.getByRole('checkbox', { name: 'Fever medicine in the last 4 hours' }));
  await save(page, 'Temperature saved');
  expect((await readings('temperature'))[0].context).toEqual({ site: 'ear', fever_medicine: true });

  await open(page, 'vital');
  await what.selectOption('spo2');
  await add.getByRole('spinbutton', { name: 'Oxygen (SpO₂)' }).fill('96');
  await press(add.getByRole('button', { name: 'After activity' }));
  await press(add.getByRole('checkbox', { name: 'On extra oxygen' }));
  await save(page, 'Oxygen (SpO₂) saved');
  expect((await readings('spo2'))[0].context).toEqual({ activity: 'after_activity', on_oxygen: true });

  await open(page, 'vital');
  await what.selectOption('waist');
  await expect(add.getByRole('checkbox')).toHaveCount(0);
  await expect(add.locator('summary')).toHaveCount(0);
  await press(add.getByRole('button', { name: 'Cancel' }));
});

test('a chart shows one kind at a time, and only when there is more than one', async ({ page }) => {
  const api = await app.as();
  const at = (d: number) => new Date(Date.now() - d * 86400_000).toISOString();
  for (const [value, d, context] of [[80, 5, { morning: true }], [80.4, 4, { morning: true }], [82, 3, null], [82.6, 2, null]] as const) {
    await must(api.post(P(), { data: { metric: 'body_fat', value: value / 4, unit: '%', at: at(d), context } }));
  }
  for (const d of [3, 2]) await must(api.post(P(), { data: { metric: 'height', value: 175, unit: 'cm', at: at(d) } }));
  await api.dispose();

  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/body`);
  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await press(cards.getByRole('button', { name: /^Body fat/ }));
  const show = page.getByRole('group', { name: 'Show which readings' });
  const recent = page.getByRole('region', { name: 'Recent readings' }).getByRole('listitem');
  await expect(recent).toHaveCount(4);
  await press(show.getByRole('button', { name: 'Morning only' }));
  await expect(show.getByRole('button', { name: 'Morning only' })).toHaveAttribute('aria-pressed', 'true');
  await expect(recent).toHaveCount(2);
  await expect(page.getByRole('img', { name: /^Body fat: 2 readings/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Body fat.*4 readings/ })).toBeVisible();
  await checkLayout(page, 'a chart of one kind', [['All readings', show.getByRole('button', { name: 'All readings' })]]);

  await press(show.getByRole('button', { name: 'All readings' }));
  await expect(recent).toHaveCount(4);

  await press(cards.getByRole('button', { name: /^Height/ }));
  await expect(page.getByRole('heading', { name: 'Height', level: 2 })).toBeVisible();
  await expect(show).toHaveCount(0);
});

test.describe('simple mode', () => {
  test('a weight in big buttons: now, unless they say otherwise, and the morning box', async ({ page }) => {
    await app.signIn(page, SIMPLE);
    await page.goto(`${app.url}/p/${sam}/today`);
    const card = page.getByRole('region', { name: 'Add a reading' });
    await press(card.getByRole('button', { name: 'Weight' }));
    await card.getByRole('spinbutton', { name: /^Weight in/ }).fill('69.9');
    await expect(card.getByText('Taken now')).toBeVisible();
    await press(card.getByRole('checkbox', { name: 'First thing in the morning, empty stomach' }));
    await checkLayout(page, 'simple add a weight', [['Save', card.getByRole('button', { name: 'Save' })]]);
    await press(card.getByRole('button', { name: 'Save' }));
    await toast(page, 'Weight saved');
    await expect(card.getByRole('button', { name: 'Weight' })).toBeVisible();
    const vs = await readings('weight');
    const last = vs[vs.length - 1];
    expect(last.value).toBe(69.9);
    expect(last.context).toEqual({ morning: true });
    expect(last.source).toBe('manual');
    expect(Math.abs(new Date(last.at).getTime() - Date.now())).toBeLessThan(120_000);
  });

  test('a blood pressure taken earlier, and one in the wrong order is caught', async ({ page }) => {
    await app.signIn(page, SIMPLE);
    await page.goto(`${app.url}/p/${sam}/today`);
    const card = page.getByRole('region', { name: 'Add a reading' });
    await press(card.getByRole('button', { name: 'Blood pressure' }));
    await expect(card.getByRole('checkbox')).toHaveCount(0);
    await card.getByRole('spinbutton', { name: 'Systolic (top)' }).fill('80');
    await card.getByRole('spinbutton', { name: 'Diastolic (bottom)' }).fill('120');
    await press(card.getByRole('button', { name: 'Save' }));
    await expect(card.getByRole('alert')).toHaveText('The first number (systolic) is usually the larger one. Check the order.');
    await card.getByRole('spinbutton', { name: 'Systolic (top)' }).fill('121');
    await card.getByRole('spinbutton', { name: 'Diastolic (bottom)' }).fill('79');
    await press(card.getByRole('button', { name: 'Change the time' }));
    const taken = hoursAgo(5);
    await card.getByLabel('When it was taken').fill(await fieldValue(page, taken));
    await press(card.getByRole('button', { name: 'Save' }));
    await toast(page, 'Blood pressure saved');
    const v = (await readings('bp')).find((b) => b.value === 121)!;
    expect(v.value2).toBe(79);
    expect(v.context).toBeNull();
    expect(Math.abs(new Date(v.at).getTime() - taken.getTime())).toBeLessThan(60_000);
  });

  test('in Hindi, at the size of a phone', async ({ page }) => {
    const them = await app.as(SIMPLE);
    await must(them.patch('/api/me', { data: { language: 'hi' } }));
    await them.dispose();
    await app.signIn(page, SIMPLE);
    await page.goto(`${app.url}/p/${sam}/today`);
    const card = page.getByRole('region', { name: 'रीडिंग जोड़ें' });
    await press(card.getByRole('button', { name: 'वज़न' }));
    await expect(card.getByRole('checkbox', { name: 'सुबह सबसे पहले, खाली पेट' })).toBeVisible();
    await expect(card.getByText('अभी लिया')).toBeVisible();
    await checkLayout(page, 'simple add a weight, in Hindi', [['Save', card.getByRole('button', { name: 'सहेजें' })]]);
    await press(card.getByRole('button', { name: 'वापस' }));
    const back = await app.as(SIMPLE);
    await must(back.patch('/api/me', { data: { language: 'en' } }));
    await back.dispose();
  });
});
