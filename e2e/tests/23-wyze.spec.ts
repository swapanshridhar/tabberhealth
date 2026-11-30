// A Wyze scale, connected: an admin turns it on (nothing to register), Sam signs in with their own Wyze account and
// developer key and a code from an authenticator app, the weigh-ins arrive on Body as Wyze's (not the family member's on
// the same scale), and disconnecting forgets the access. Wyze is made up (lib/fake-wyze.ts).
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { IMAGE } from '../lib/app.js';
import { FakeWyze, WYZE } from '../lib/fake-wyze.js';
import { dialog, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let wyze: FakeWyze | undefined;
let sam = '';
test.afterAll(async () => {
  await wyze?.stop();
});

const app = useApp(
  'wyze',
  async (a) => {
    sam = (await a.setUp()).personId;
  },
  async () => {
    wyze = await new FakeWyze().start(IMAGE);
    return {
      publicUrl: true,
      env: {
        TABBERHEALTH_WYZE_URL: wyze.url,
        TABBERHEALTH_CONNECT_HOSTS: wyze.host,
        TABBERHEALTH_CONNECT_PRIVATE_HOSTS: wyze.host,
        TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem',
      },
      mounts: [`${wyze.certDir}:/certs:ro`],
    };
  },
);

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

async function connections(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Connections');
  await expect(page.getByRole('heading', { name: 'Connections', level: 2 })).toBeVisible();
}

test('an admin turns Wyze on, Sam signs in with a code, and the weigh-ins are on Body as Wyze’s', async ({ page }) => {
  await connections(page);
  await press(page.getByRole('switch', { name: /^Wyze scale/ }));
  await expect(page.getByRole('textbox', { name: 'Wyze scale: client ID' })).toHaveCount(0); // nothing for the household to register
  await press(page.getByRole('button', { name: 'Save Wyze scale' }));
  await toast(page, 'Wyze scale turned on');

  const devices = page.getByRole('group', { name: 'Sam’s devices' });
  await press(devices.getByRole('button', { name: 'Connect Wyze' }));
  const d = dialog(page, 'Connect Sam’s Wyze scale');
  await press(d.getByText('Getting a Wyze key ID and API key'));
  await expect(d.getByRole('link', { name: 'developer-api-console.wyze.com' })).toBeVisible();
  await d.getByRole('textbox', { name: 'Wyze email' }).fill(WYZE.email);
  await d.getByLabel('Wyze password').fill('not the password');
  await d.getByRole('textbox', { name: 'Key ID' }).fill(WYZE.keyId);
  await d.getByLabel('API key').fill(WYZE.apiKey);
  await press(d.getByRole('button', { name: 'Connect' }));
  await expect(d.getByText(/Wyze didn’t accept that email, password or key/)).toBeVisible();
  await d.getByLabel('Wyze password').fill(WYZE.password);
  await checkLayout(page, 'connect a Wyze scale', [['Connect', d.getByRole('button', { name: 'Connect' })]]);
  await press(d.getByRole('button', { name: 'Connect' }));

  await d.getByRole('textbox', { name: 'Code' }).fill(WYZE.code);
  await press(d.getByRole('button', { name: 'Finish' }));
  await toast(page, 'Connected. Bringing readings in now.');

  const row = devices.getByRole('listitem').filter({ hasText: 'Wyze scale' });
  await expect(row.getByText(/Last check, .*: 7 readings from 2 weigh-ins, the newest/)).toBeVisible({ timeout: 45_000 });
  await expect(row.getByText(/Newest reading /)).toBeVisible();

  await page.goto(`${app.url}/p/${sam}/body`);
  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await expect(cards.getByRole('button', { name: /^Muscle mass\s*58\.6\s*kg/ })).toBeVisible(); // the rest of a weigh-in
  await expect(cards.getByRole('button', { name: /^Body water\s*55\.1\s*%/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^BMR\s*1[,.]?702\s*kcal/ })).toBeVisible();
  await press(cards.getByRole('button', { name: /^Weight/ }));
  const recent = page.getByRole('region', { name: 'Recent readings' });
  await expect(recent.getByText(/· Wyze scale$/).first()).toBeVisible();
  await expect(recent.getByText(/61(\.0)?\s*kg/)).toHaveCount(0); // the family member's weigh-in stays out

  // The password went as Wyze's hash, the key only to sign in, and nothing from the record went at all
  const sent = wyze!.requests.map((r) => `${r.method} ${r.url} ${r.body} ${r.headers}`).join('\n');
  expect(sent).not.toContain(WYZE.password);
  expect(sent).not.toMatch(/Placeholder|1979|Sam\b/);
  expect(wyze!.requests.filter((r) => r.headers.includes(WYZE.apiKey)).every((r) => /\/user\/login/.test(r.url))).toBe(true);
});

test('disconnecting Wyze forgets the access, and the weigh-ins stay', async ({ page }) => {
  await connections(page);
  const row = page.getByRole('group', { name: 'Sam’s devices' }).getByRole('listitem').filter({ hasText: 'Wyze scale' });
  await press(row.getByRole('button', { name: 'Disconnect' }));
  await press(dialog(page, 'Disconnect Wyze scale?').getByRole('button', { name: 'Disconnect' }));
  await toast(page, 'Disconnected. TabberHealth forgot its access.');
  await expect(page.getByRole('group', { name: 'Sam’s devices' }).getByRole('button', { name: 'Connect Wyze' })).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByRole('button', { name: /^Weight/ })).toBeVisible();
});
