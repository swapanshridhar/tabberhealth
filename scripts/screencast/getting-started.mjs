// Screenshots for the README's "Get started" steps, with the made-up demo family. Run against a fresh TabberHealth:
// first with SETUP_CODE (the setup wizard, choosing no AI), then add the demo family, then again without it.
// Start the server with TABBERHEALTH_PUBLIC_URL=https://health.example.com and
// TABBERHEALTH_CONNECT_HOSTS=fhir.epic.com,api.prod.whoop.com so Settings → Connections shows its setup.
import { chromium } from 'playwright';
import { mkdirSync } from 'node:fs';

const URL = process.env.TABBERHEALTH_URL ?? 'http://localhost:8080';
const OUT = process.env.OUT ?? 'docs/media';
const EMAIL = process.env.TABBERHEALTH_EMAIL ?? 'sam@example.com';
const PASSWORD = process.env.TABBERHEALTH_PASSWORD ?? 'a long made-up password';
const REPORT = process.env.REPORT_PDF; // a made-up report, shown chosen in the Add reports sheet
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: 'light' });
await ctx.addInitScript(() => localStorage.setItem('tabberhealth.theme', 'light'));
const page = await ctx.newPage();
const shot = async (name, target = page, settle = 1200) => {
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(settle);
  await target.screenshot({ path: `${OUT}/${name}.png` });
  console.log('saved', name);
};

if (process.env.SETUP_CODE) {
  await page.goto(`${URL}/?setup=${process.env.SETUP_CODE}`);
  await page.getByLabel('Your name').fill('Sam');
  await page.getByLabel('Email').fill(EMAIL);
  await page.locator('input[type=password]').first().fill(PASSWORD);
  await page.getByLabel('Full name as printed on reports').fill('Sam Example');
  await page.getByLabel('Birth date').fill('2001-09-14');
  await shot('setup');
  await page.getByRole('button', { name: 'Create my account' }).click();
  await page.getByRole('button', { name: 'Not now' }).click();
  await page.getByRole('button', { name: 'Continue without AI' }).click();
  await page.locator('input[autocomplete="new-password"]').nth(0).fill('four unrelated made-up words');
  await page.locator('input[autocomplete="new-password"]').nth(1).fill('four unrelated made-up words');
  await page.getByRole('button', { name: 'Save and continue' }).click();
  await page.waitForTimeout(1500);
  await browser.close();
  process.exit(0);
}

await page.goto(URL + '/');
const r = await page.request.post(URL + '/api/login', { data: { email: EMAIL, password: PASSWORD } });
if (!r.ok()) throw new Error('sign-in failed ' + r.status());
await page.request.patch(URL + '/api/me', { data: { understood: true } });
const me = await (await page.request.get(URL + '/api/me')).json();
const alex = me.people.find((p) => p.name === 'Alex').id;

await page.goto(`${URL}/settings/people`);
await page.getByRole('button', { name: 'Add a person' }).click();
const person = page.getByRole('dialog');
await person.getByLabel('Name', { exact: false }).first().fill('Robin Example');
await person.getByLabel('Full name as printed on reports').fill('Robin Example');
await person.getByLabel('Birth date').first().fill('2019-04-02');
await shot('add-person');
await person.getByRole('button', { name: 'Cancel' }).click();

await page.goto(`${URL}/p/${alex}/today`);
await page.getByRole('button', { name: 'Add', exact: true }).click();
if (REPORT) await page.getByRole('dialog').locator('input[type=file]').first().setInputFiles(REPORT);
await shot('add-reports');
await page.keyboard.press('Escape');

await page.goto(`${URL}/settings/connections`);
await page.getByRole('switch').first().click();  // hospital records, switched on but not saved: its client ID box and redirect address
await page.waitForTimeout(800);
await page.getByText('What this server may reach').click();  // where the redirect address to register is shown
const household = page.getByText('For the household', { exact: true }).locator('xpath=ancestor::section[1]');
await page.evaluate(() => {  // the floating Ask box would cover the redirect address in a shot of the whole card
  for (const el of document.querySelectorAll('body *')) if (getComputedStyle(el).position === 'fixed') el.style.visibility = 'hidden';
});
await shot('connections', household);

await browser.close();
