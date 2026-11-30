// A new household: the setup link, the wizard, "Before you start", and signing in and out.
import { expect, test } from '../lib/test.js';
import { App, ADMIN, BACKUP_PASSPHRASE } from '../lib/app.js';
import { checkLayout } from '../lib/layout.js';
import { fillSignIn, goSettings, press, signOut } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

async function fillYou(page: import('@playwright/test').Page, code: string) {
  await page.getByRole('textbox', { name: /^Setup code/ }).fill(code);
  await page.getByRole('textbox', { name: /^Your name/ }).fill(ADMIN.name);
  await page.getByRole('textbox', { name: 'Email' }).fill(ADMIN.email);
  await page.getByRole('textbox', { name: /^Password/ }).fill(ADMIN.password);
  await page.getByLabel('Birth date').fill(ADMIN.birth);
  await page.getByLabel(/^Sex/).selectOption('male');
}

test.describe('with an AI', () => {
  let app: App;
  test.beforeAll(async () => {
    test.setTimeout(180_000);
    app = await new App(`onboard-${test.info().project.name}`).start();
  });
  test.afterAll(async () => {
    await app.stop();
  });

  test('a wrong setup code is refused, and the right one starts the wizard', async ({ page }) => {
    await page.goto(`${app.url}/?setup=WRON-GCOD`);
    await expect(page).toHaveTitle(/Set up/);
    await expect(page.getByRole('heading', { name: 'Welcome to TabberHealth' })).toBeVisible();
    await expect(page.getByText('Step 1 of 4')).toBeVisible();
    await expect(page.getByRole('textbox', { name: /^Setup code/ }), 'the link fills in the code').toHaveValue('WRON-GCOD');

    // Empty fields are named, and nothing is sent.
    await page.getByRole('textbox', { name: /^Setup code/ }).fill('');
    await press(page.getByRole('button', { name: 'Create my account' }));
    await expect(page.getByText('Enter the setup code from TabberHealth’s log.')).toBeVisible();
    await expect(page.getByText('Enter the name you go by.')).toBeVisible();

    await fillYou(page, 'WRON-GCOD');
    await press(page.getByRole('button', { name: 'Create my account' }));
    await expect(page.getByRole('alert').filter({ hasText: 'That setup code isn’t right' })).toBeVisible();
    await expect(page.getByText('Step 1 of 4'), 'it stays on the first step').toBeVisible();
  });

  test('every wizard step, with the AI through "Your own server" and its Test', async ({ page }) => {
    await page.goto(`${app.url}/`);
    await checkLayout(page, 'wizard: you', [['Create my account', page.getByRole('button', { name: 'Create my account' })]]);
    await fillYou(page, await app.setupCode());
    await press(page.getByRole('button', { name: 'Create my account' }));

    // AI
    await expect(page.getByRole('heading', { name: 'Use an AI?' })).toBeVisible();
    await expect(page.getByText('Step 2 of 4')).toBeVisible();
    await page.getByLabel(/^Provider/).selectOption({ label: 'Your own server' });
    await page.getByRole('textbox', { name: /^Address/ }).fill(app.ai.url);
    await press(page.getByRole('button', { name: 'Test', exact: true }));
    await expect(page.getByText('Reached the server')).toBeVisible();
    await page.getByLabel(/^Model/).first().selectOption('fake-7b');
    await press(page.getByRole('button', { name: 'Test', exact: true }));
    await expect(page.getByText('Connected, and it answered')).toBeVisible();
    await expect(page.getByText('fake-7b answered in')).toBeVisible();
    // The check of the model starts by itself and comes to a verdict.
    await expect(page.locator('.model-verdict, .model-check').getByText(/Ready|Works, with limits|Not suitable/).first()).toBeVisible({ timeout: 45_000 });
    await checkLayout(page, 'wizard: AI', [['Save and continue', page.getByRole('button', { name: 'Save and continue' })]]);
    await press(page.getByRole('button', { name: 'Save and continue' }));

    // Backups
    await expect(page.getByRole('heading', { name: 'Back up every night' })).toBeVisible();
    await expect(page.getByText('Step 3 of 4')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save and continue' }), 'nothing to save yet').toBeDisabled();
    await page.getByRole('textbox', { name: /^Passphrase/ }).fill('too short');
    await page.getByRole('textbox', { name: 'Type it again' }).fill('too short');
    await expect(page.getByText('Use at least 12 characters.')).toBeVisible();
    await page.getByRole('textbox', { name: /^Passphrase/ }).fill(BACKUP_PASSPHRASE);
    await page.getByRole('textbox', { name: 'Type it again' }).fill(BACKUP_PASSPHRASE);
    await checkLayout(page, 'wizard: backups', [['Save and continue', page.getByRole('button', { name: 'Save and continue' })]]);
    await press(page.getByRole('button', { name: 'Save and continue' }));

    // Done
    await expect(page.getByRole('heading', { name: 'You’re set up' })).toBeVisible();
    await expect(page.getByText('Step 4 of 4')).toBeVisible();
    await expect(page.getByText('The AI is connected.')).toBeVisible();
    await expect(page.getByText('Backups run every night.')).toBeVisible();
    await checkLayout(page, 'wizard: done', [['Open TabberHealth', page.getByRole('button', { name: 'Open TabberHealth' })]]);
    await press(page.getByRole('button', { name: 'Open TabberHealth' }));

    // Before you start
    await expect(page.getByRole('heading', { name: 'Before you start' })).toBeVisible();
    await expect(page.getByText('Not a medical device, not a doctor')).toBeVisible();
    await checkLayout(page, 'before you start', [['I understand', page.getByRole('button', { name: 'I understand' })]]);
    await press(page.getByRole('button', { name: 'I understand' }));

    // Today
    await expect(page).toHaveURL(/\/p\/[^/]+\/today/);
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  });

  test('a reload stays signed in; sign out; a wrong password is refused; sign back in', async ({ page: first, context }) => {
    let page = first;
    await app.signIn(page);
    await page.goto(`${app.url}/`);
    await expect(page).toHaveURL(/\/today/);
    await page.reload();
    await expect(page).toHaveURL(/\/today/);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toHaveCount(0);

    await signOut(page);
    // A fresh page, not a reload: Playwright's WebKit crashes when told to navigate a page that has done
    // pushState and then location.reload(), as signing out does, even on a page with no app code at all.
    await first.close();
    page = await context.newPage();
    await page.goto(`${app.url}/`);
    await expect(page.getByRole('heading', { name: 'Sign in' }), 'still signed out when opened again').toBeVisible();

    await fillSignIn(page, { email: ADMIN.email, password: 'not the password' });
    await expect(page.getByRole('alert').filter({ hasText: "That email and password don't match." })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();

    await fillSignIn(page);
    await expect(page).toHaveURL(/\/today/);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toHaveCount(0);
  });

  test('a saved AI shows in Settings, and the setup code is gone', async ({ page }) => {
    await app.signIn(page);
    await page.goto(`${app.url}/`);
    await goSettings(page, 'AI');
    await expect(page.getByText('● Connected')).toBeVisible();
    await expect(page.getByText('fake-7b', { exact: true }).filter({ visible: true }).first()).toBeVisible();
    expect(await app.setupCode()).toContain('already set up');
  });

  test('About names whose trademarks Epic, MyChart, Whoop and Wyze are', async ({ page }) => {
    await app.signIn(page);
    await page.goto(`${app.url}/settings/about`);
    await expect(page.getByText(/^Epic and MyChart are trademarks of Epic Systems Corporation\..*isn’t affiliated with, sponsored by or endorsed by any of them\.$/)).toBeVisible();
  });
});

test.describe('without an AI', () => {
  let app: App;
  test.beforeAll(async () => {
    test.setTimeout(180_000);
    app = await new App(`onboard-noai-${test.info().project.name}`).start();
  });
  test.afterAll(async () => {
    await app.stop();
  });

  test('"Not now" says what is off, and the app still opens', async ({ page }) => {
    await page.goto(`${app.url}/?setup=${await app.setupCode()}`);
    await page.getByRole('textbox', { name: /^Your name/ }).fill(ADMIN.name);
    await page.getByRole('textbox', { name: 'Email' }).fill(ADMIN.email);
    await page.getByRole('textbox', { name: /^Password/ }).fill(ADMIN.password);
    await press(page.getByRole('button', { name: 'Create my account' }));

    await press(page.getByRole('group', { name: 'Use an AI' }).getByRole('button', { name: 'Not now' }));
    await expect(page.getByText('Ask is off.')).toBeVisible();
    await press(page.getByRole('button', { name: 'Continue without AI' }));

    await press(page.getByRole('button', { name: 'Skip for now' }));
    await expect(page.getByText('No AI yet; you can connect one any time in Settings.')).toBeVisible();
    await expect(page.getByText('Backups are off until you set a passphrase in Settings.')).toBeVisible();
    await press(page.getByRole('button', { name: 'Open TabberHealth' }));
    await press(page.getByRole('button', { name: 'I understand' }));
    await expect(page).toHaveURL(/\/today/);

    await page.goto(`${app.url}/settings/ai`);
    await expect(page.getByText('○ Not connected')).toBeVisible();
  });
});
