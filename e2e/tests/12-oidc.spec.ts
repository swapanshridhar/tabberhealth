// Single sign-on through a made-up OpenID Connect provider, set up through the container's environment as
// docs/install.md says: someone the admin added signs in, a member of the admin group becomes an admin and stops being
// one on leaving it, and someone who wasn't added, or whose email the provider hasn't confirmed, is turned away in words.
import { CLIENT, FakeOIDC } from '../lib/fake-oidc.js';
import { must } from '../lib/app.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { dialog, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const BUTTON = 'Sign in with Household sign-in';
const CASEY = { sub: 'made-up-sub-casey', email: 'casey@example.com', name: 'Casey', groups: ['family'] };
const OLA: { sub: string; email: string; name: string; groups?: string[] } = { sub: 'made-up-sub-ola', email: 'ola@example.com', name: 'Ola', groups: ['family', 'tabberhealth-admins'] };
const STRANGER = { sub: 'made-up-sub-stranger', email: 'stranger@example.com', name: 'Stranger' };
const UMA = { sub: 'made-up-sub-uma', email: 'uma@example.com', name: 'Uma', email_verified: false };

const provider = new FakeOIDC();
provider.people = [CASEY, OLA, STRANGER, UMA];
let sam = '';

const app = useApp(
  'oidc',
  async (a) => {
    sam = (await a.setUp()).personId;
    const api = await a.as();
    await must(api.post('/api/accounts', { data: { email: UMA.email, name: UMA.name, password: null, is_admin: false, simple_mode: false, person_id: null } }));
    await api.dispose();
  },
  async () => {
    await provider.start();
    return {
      publicUrl: true, // TABBERHEALTH_PUBLIC_URL, the app's own address, as the docs say to set for single sign-on
      env: {
        TABBERHEALTH_OIDC_ISSUER: provider.issuer,
        TABBERHEALTH_OIDC_CLIENT_ID: CLIENT.id,
        TABBERHEALTH_OIDC_CLIENT_SECRET: CLIENT.secret,
        TABBERHEALTH_OIDC_NAME: 'Household sign-in',
        TABBERHEALTH_OIDC_ADMIN_GROUP: 'tabberhealth-admins',
      },
    };
  },
);
test.afterAll(async () => {
  await provider.stop();
});

/** From TabberHealth's sign-in page, through the provider's, and back. */
async function signOn(page: Page, who: { name: string }) {
  await page.goto(`${app.url}/`);
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await press(page.getByRole('link', { name: BUTTON }));
  await expect(page.getByRole('heading', { name: 'Made-up sign-in provider' })).toBeVisible();
  // A click: in Playwright's WebKit a tap that leads through redirects loses the load event (see e2e/README.md).
  await page.getByRole('link', { name: `Continue as ${who.name}` }).click();
}

async function addAccount(page: Page, who: { name: string; email: string }) {
  await page.goto(`${app.url}/settings/accounts`);
  await press(page.getByRole('button', { name: 'Add an account' }));
  const d = dialog(page, 'Add an account');
  await d.getByRole('textbox', { name: 'Name' }).fill(who.name);
  await d.getByRole('textbox', { name: 'Email' }).fill(who.email);
  // No password: they sign in through the provider.
  await press(d.getByRole('button', { name: 'Add account' }));
  await toast(page, `${who.name} can now sign in`);
}

test('the sign-in page offers the household\'s single sign-on beside the password', async ({ page }) => {
  await page.goto(`${app.url}/`);
  await expect(page.getByRole('link', { name: BUTTON })).toBeVisible();
  await expect(page.getByText('or with a password')).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Email' })).toBeVisible();
});

test('someone the admin added signs in through the provider, and isn\'t an admin', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await addAccount(page, CASEY);

  const casey = await anotherSession();
  provider.seen = [];
  await signOn(casey, CASEY);
  await expect(casey.getByRole('heading', { name: 'Before you start' })).toBeVisible();
  await press(casey.getByRole('button', { name: 'I understand' }));
  await expect(casey).toHaveURL(/\/welcome/);
  await expect(casey.getByText('No health records are shared with this account yet.')).toBeVisible();

  // It went as it should: PKCE, and back to the address the docs say to give the provider.
  const asked = provider.seen.find((s) => s.path === '/authorize')!.query;
  expect(asked.redirect_uri).toBe(`${app.url}/api/oidc/callback`);
  expect(asked.code_challenge_method).toBe('S256');
  expect(asked.scope).toBe('openid email profile');
  const me = await (await casey.request.get(`${app.url}/api/me`)).json();
  expect(me.email).toBe(CASEY.email);
  expect(me.is_admin).toBe(false);
  await expect(casey.getByText('Being household admin is not the same as seeing health data.')).toHaveCount(0);
  await press(casey.getByRole('main').getByRole('link', { name: 'Settings' }));
  await expect(casey.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'You and display' })).toBeVisible();
  await expect(casey.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Accounts' })).toHaveCount(0);
});

test('a member of the admin group becomes a household admin', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await addAccount(page, OLA);
  const ola = await anotherSession();
  await signOn(ola, OLA);
  await press(ola.getByRole('button', { name: 'I understand' }));
  await expect(ola.getByText('Being household admin is not the same as seeing health data.')).toBeVisible();
  await press(ola.getByRole('main').getByRole('link', { name: 'Settings' }));
  await press(ola.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Accounts' }));
  await expect(ola.getByText(CASEY.email)).toBeVisible();
  expect((await (await ola.request.get(`${app.url}/api/me`)).json()).is_admin).toBe(true);
});

test('leaving the admin group stops someone being an admin at their next sign-on', async ({ anotherSession }) => {
  const ola = await anotherSession();
  const isAdmin = async () => (await (await ola.request.get(`${app.url}/api/me`)).json()).is_admin;
  const accountsLink = ola.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Accounts' });
  try {
    // A provider that leaves the groups out says nothing about the group, so nothing changes.
    OLA.groups = undefined;
    await signOn(ola, OLA);
    await expect(ola).toHaveURL(/\/welcome/);
    expect(await isAdmin()).toBe(true);

    OLA.groups = ['family'];
    await ola.context().clearCookies(); // signed out, to sign on afresh
    await signOn(ola, OLA);
    await expect(ola).toHaveURL(/\/welcome/);
    expect(await isAdmin()).toBe(false);
    await ola.goto(`${app.url}/settings`);
    await expect(ola.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'You and display' })).toBeVisible();
    await expect(accountsLink).toHaveCount(0);
    expect((await ola.request.get(`${app.url}/api/accounts`)).status()).toBe(403);

    // and joining it again makes them one again
    OLA.groups = ['family', 'tabberhealth-admins'];
    await ola.context().clearCookies();
    await signOn(ola, OLA);
    await expect(ola).toHaveURL(/\/welcome/);
    expect(await isAdmin()).toBe(true);
  } finally {
    OLA.groups = ['family', 'tabberhealth-admins'];
  }
});

test('someone who wasn\'t added is turned away, in words, and isn\'t signed in', async ({ anotherSession }) => {
  const page = await anotherSession();
  await signOn(page, STRANGER);
  // On the sign-in page, in words: once, it showed the server's raw answer, {"detail": "Ask your…"}, on a blank page.
  await expect(page.getByRole('alert')).toHaveText('Ask your household admin to add you to TabberHealth first.');
  await expect(page.getByText(/"detail"|\{/)).toHaveCount(0);
  await expect(page.getByRole('link', { name: BUTTON })).toBeVisible();
  expect((await page.request.get(`${app.url}/api/me`)).status()).toBe(401);
});

test('an email the provider hasn\'t confirmed isn\'t linked to the account', async ({ anotherSession }) => {
  const page = await anotherSession();
  await signOn(page, UMA);
  await expect(page.getByRole('alert')).toHaveText('Your sign-in provider hasn’t confirmed this email address, so TabberHealth can’t link it. Ask your household admin.');
  await expect(page.getByRole('link', { name: BUTTON })).toBeVisible();
  expect((await page.request.get(`${app.url}/api/me`)).status()).toBe(401);
});

test('Cancel at the provider comes back to the sign-in page, which says so', async ({ anotherSession }) => {
  const page = await anotherSession();
  await page.goto(`${app.url}/`);
  await press(page.getByRole('link', { name: BUTTON }));
  await page.getByRole('link', { name: 'Cancel' }).click();
  await expect(page.getByRole('alert')).toHaveText('Sign-in was cancelled.');
  await expect(page).toHaveURL(`${app.url}/`);
  expect((await page.request.get(`${app.url}/api/me`)).status()).toBe(401);
});

test('signing on again finds the same account, with the record shared since', async ({ page, anotherSession }) => {
  await app.signIn(page);
  const me = await (await page.request.get(`${app.url}/api/me`)).json();
  const caseyId = (await (await page.request.get(`${app.url}/api/accounts`)).json()).accounts.find((x: { email: string }) => x.email === CASEY.email).id;
  await must(page.request.put(`${app.url}/api/people/${sam}/access`, { data: { account_id: caseyId, role: 'viewer', share_sensitive: false } }));
  expect(me.is_admin).toBe(true);
  const casey = await anotherSession();
  await signOn(casey, CASEY);
  await expect(casey).toHaveURL(new RegExp(`/p/${sam}/today`));
  await expect(casey.getByText("Sam's record ·")).toBeVisible();
});
