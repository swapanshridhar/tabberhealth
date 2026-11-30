// A household: more people, more accounts, and who gets to see and change what.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, type Account } from '../lib/app.js';
import { fillSignIn, go, goSettings, isPhone, press, dialog, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER = { name: 'Vera', email: 'vera@example.com', password: 'made-up-viewer-password' };
const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };
const NOBODY = { name: 'Nia', email: 'nia@example.com', password: 'made-up-outsider-password' };

let sam = '';
let riley = '';
const app = useApp('family', async (a) => {
  const { personId } = await a.setUp();
  sam = personId;
  // Something to see in Sam's record.
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '10 mg', times: ['08:00'], schedule: null, food: null, reminders: true } }));
  await api.dispose();
});

async function addAccount(page: Page, who: typeof VIEWER) {
  await press(page.getByRole('button', { name: 'Add an account' }));
  const d = dialog(page, 'Add an account');
  await d.getByRole('textbox', { name: 'Name' }).fill(who.name);
  await d.getByRole('textbox', { name: 'Email' }).fill(who.email);
  await d.getByRole('textbox', { name: /^Password/ }).fill(who.password);
  await press(d.getByRole('button', { name: 'Add account' }));
  await toast(page, `${who.name} can now sign in`);
  await expect(d).toHaveCount(0);
}

/** A person card in Settings → People and access. */
const card = (page: Page, name: string) => page.locator('section.person-card').filter({ has: page.getByRole('heading', { name, level: 3 }) });

async function grant(page: Page, on: string, who: typeof VIEWER, role: 'Viewer' | 'Caregiver') {
  const c = card(page, on);
  await c.getByLabel('Give access to').selectOption({ label: `${who.name} · ${who.email}` });
  await c.getByRole('combobox', { name: 'As', exact: true }).selectOption({ label: role });
  await press(c.getByRole('button', { name: 'Give access' }));
  await toast(page, `${who.name} can now see ${on}'s record as ${role.toLowerCase()}`);
  await expect(c.getByRole('list').getByText(who.email)).toBeVisible();
}

/** First sign-in of a new account, past "Before you start". */
async function firstSignIn(page: Page, who: Account) {
  await page.goto(`${app.url}/`);
  await fillSignIn(page, who);
  await expect(page.getByRole('heading', { name: 'Before you start' })).toBeVisible();
  await press(page.getByRole('button', { name: 'I understand' }));
}

test('add a family member in Settings', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/`);
  await goSettings(page);
  await press(page.getByRole('button', { name: 'Add a person' }));
  const d = dialog(page, 'Add a person');
  await expect(d.getByRole('button', { name: 'Add person' })).toBeVisible();
  await press(d.getByRole('button', { name: 'Add person' }));
  await expect(d.getByText('Enter a name.'), 'a name is required').toBeVisible();
  // Cancelling forgets what was typed.
  await d.getByRole('textbox', { name: /^Name/ }).fill('Someone Else');
  await press(d.getByRole('button', { name: 'Cancel' }));
  await expect(d).toHaveCount(0);
  await press(page.getByRole('button', { name: 'Add a person' }));
  await expect(d.getByRole('textbox', { name: /^Name/ })).toHaveValue('');
  await d.getByRole('textbox', { name: /^Name/ }).fill('Riley');
  await d.getByRole('textbox', { name: /^Full name as printed/ }).fill('Riley Placeholder');
  await d.getByLabel(/^Birth date/).fill('2012-02-03');
  await d.getByLabel(/^Sex/).selectOption('female');
  await d.getByLabel('Blood group').selectOption('O+');
  await press(d.getByRole('button', { name: 'Add Riley' }));
  await expect(d).toHaveCount(0);
  await expect(card(page, 'Riley')).toBeVisible();
  await expect(card(page, 'Riley').getByText('Riley Placeholder')).toBeVisible();
  await expect(card(page, 'Riley').getByText('You: Caregiver')).toBeVisible();

  // They're in the switcher, and their record opens.
  await press(page.getByRole('link', { name: 'Switch to Riley' }).filter({ visible: true }).first());
  await expect(page).toHaveURL(/\/p\/[^/]+\/today/);
  riley = /\/p\/([^/]+)\//.exec(page.url())![1];
  expect(riley).not.toBe(sam);
  await expect(page.getByText("Riley's record ·")).toBeVisible();
});

test('create accounts and give them access', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/settings/accounts`);
  await addAccount(page, VIEWER);
  await addAccount(page, CARER);
  await addAccount(page, NOBODY);
  await expect(page.getByText(VIEWER.email)).toBeVisible();
  await expect(page.getByText(CARER.email)).toBeVisible();

  await goSettings(page, 'People and access');
  await grant(page, 'Sam', VIEWER, 'Viewer');
  await grant(page, 'Sam', CARER, 'Caregiver');
});

test('a viewer sees the record but can\'t change or upload anything', async ({ anotherSession }) => {
  const page = await anotherSession();
  await firstSignIn(page, VIEWER);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/today`));

  // Only Sam's record is on offer: Riley isn't in the switcher, and opening her link goes elsewhere.
  await expect(page.getByRole('link', { name: /Switch to Riley/ })).toHaveCount(0);
  await page.goto(`${app.url}/p/${riley}/today`);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/today`));

  // Reads.
  await go(page, 'Medicines');
  await expect(page.getByRole('heading', { name: 'Atorvastatin', level: 3 })).toBeVisible();
  // No way to change it.
  await expect(page.getByRole('button', { name: 'Add medicine' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Change dose' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Stop' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /^Delete/ })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Taken\?|Mark .* taken/ })).toHaveCount(0);

  await go(page, 'Records');
  await expect(page.getByRole('heading', { name: 'Records', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /Upload/ })).toHaveCount(0);

  await page.goto(`${app.url}/p/${sam}/upload`);
  await expect(page.getByRole('heading', { name: 'View only' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Take a photo|Photograph a report|Choose files/ })).toHaveCount(0);

  await page.goto(`${app.url}/p/${sam}/visits`);
  await expect(page.getByRole('heading', { name: 'Visits', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /Add( a)? visit/ })).toHaveCount(0);
  await expect(page.getByLabel('New question')).toHaveCount(0);

  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(page.getByRole('heading', { name: 'Body', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /Add reading|Add today|Weight$/ })).toHaveCount(0);

  await page.goto(`${app.url}/p/${sam}/imaging`);
  await expect(page.getByRole('heading', { name: 'Tests and scans', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /Upload|Add test or scan/ })).toHaveCount(0);

  if (isPhone()) {
    await press(page.getByRole('button', { name: "Add to Sam's record" }));
    await expect(dialog(page, 'Add').getByText("You can view Sam's record but not add to it.")).toBeVisible();
    await press(dialog(page, 'Add').getByRole('button', { name: 'Close' }));
  }

  // The server refuses too, whatever a page offers.
  const refused = await page.request.post(`${app.url}/api/people/${sam}/medications`, { data: { name: 'Aspirin', kind: 'otc', times: [] } });
  expect([403, 404]).toContain(refused.status());
  const refused2 = await page.request.post(`${app.url}/api/people/${sam}/documents`, { multipart: { files: { name: 'x.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') } } });
  expect([403, 404]).toContain(refused2.status());
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page.getByRole('heading', { name: 'Atorvastatin', level: 3 })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Aspirin/ })).toHaveCount(0);
});

test('a caregiver can change the record', async ({ anotherSession }) => {
  const page = await anotherSession();
  await firstSignIn(page, CARER);
  await expect(page).toHaveURL(new RegExp(`/p/${sam}/today`));
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await press(page.getByRole('button', { name: 'Add medicine' }));
  const d = dialog(page, 'Add a medicine');
  await d.getByRole('combobox', { name: /^Name/ }).fill('Vitamin D3');
  await press(d.getByRole('button', { name: 'Add medicine' }));
  await toast(page, 'Vitamin D3 added');
  await expect(page.getByRole('heading', { name: /Vitamin D3/, level: 3 })).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/upload`);
  await expect(page.getByRole('button', { name: /Choose files/ })).toBeVisible();
});

test('no access means no sight of anyone\'s record', async ({ anotherSession }) => {
  const page = await anotherSession();
  await firstSignIn(page, NOBODY);
  await expect(page).toHaveURL(/\/welcome/);
  await expect(page.getByText('No health records are shared with this account yet.')).toBeVisible();
  await expect(page.getByText('Atorvastatin')).toHaveCount(0);
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page, 'a direct link goes nowhere').toHaveURL(/\/welcome/);
  await expect(page.getByText('Atorvastatin')).toHaveCount(0);
  for (const path of ['medications', 'today', 'documents', 'labs']) {
    const r = await page.request.get(`${app.url}/api/people/${sam}/${path}`);
    expect([403, 404], `GET ${path}`).toContain(r.status());
  }
});

test('removing access works, straight away', async ({ page, anotherSession }) => {
  const viewer = await anotherSession();
  await app.signIn(viewer, VIEWER);
  await viewer.goto(`${app.url}/p/${sam}/medicines`);
  await expect(viewer.getByRole('heading', { name: 'Atorvastatin', level: 3 })).toBeVisible();

  await app.signIn(page);
  await page.goto(`${app.url}/settings`);
  page.once('dialog', (d) => void d.accept());
  await press(card(page, 'Sam').getByRole('button', { name: `Remove ${VIEWER.name}'s access` }));
  await toast(page, `${VIEWER.name} no longer sees Sam's record`);
  await expect(card(page, 'Sam').getByRole('list').getByText(VIEWER.email)).toHaveCount(0);

  await viewer.reload();
  await expect(viewer).toHaveURL(/\/welcome/);
  await expect(viewer.getByText('Atorvastatin')).toHaveCount(0);
  const r = await viewer.request.get(`${app.url}/api/people/${sam}/medications`);
  expect([403, 404]).toContain(r.status());
});
