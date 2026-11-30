// Whoop, connected rather than exported: the server allows it, an admin turns it on with the household's app, Sam
// connects through Whoop's own page, the readings arrive on Body as Whoop's and the workouts on Exercise, a sign-in from
// before TabberHealth asked for workouts says to sign in again, an account in someone else's name is held until someone
// says it's theirs, and disconnecting lets go of the access. Whoop is made up (lib/fake-whoop.ts).
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { IMAGE, must } from '../lib/app.js';
import { FakeWhoop, WHOOP_SECRET } from '../lib/fake-whoop.js';
import { dialog, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });
test.use({ ignoreHTTPSErrors: true }); // the made-up Whoop has its own certificate

let whoop: FakeWhoop | undefined;
let sam = '';
let alex = '';
test.afterAll(async () => {
  await whoop?.stop();
});

const app = useApp(
  'whoop',
  async (a) => {
    sam = (await a.setUp()).personId;
    const api = await a.as();
    alex = (await (await must(api.post('/api/people', { data: { name: 'Alex', full_name: 'Alex Example', birth_date: '2012-06-01', sex: 'male' } }))).json()).id;
    await api.dispose();
  },
  async () => {
    whoop = await new FakeWhoop().start(IMAGE);
    return {
      publicUrl: true,
      env: {
        TABBERHEALTH_WHOOP_URL: whoop.url,
        TABBERHEALTH_CONNECT_HOSTS: whoop.host,
        TABBERHEALTH_CONNECT_PRIVATE_HOSTS: whoop.host,
        TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem',
      },
      mounts: [`${whoop.certDir}:/certs:ro`],
    };
  },
);

test.beforeEach(async ({ page, context }) => {
  await whoop!.route(context);
  await app.signIn(page);
});

async function connections(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Connections');
  await expect(page.getByRole('heading', { name: 'Connections', level: 2 })).toBeVisible();
}

async function connectWhoop(page: Page, who: string) {
  await press(page.getByRole('group', { name: `${who}’s devices` }).getByRole('button', { name: 'Connect Whoop' }));
  await expect(page.getByRole('heading', { name: 'Made-up Whoop' })).toBeVisible();
  await expect(page.getByText(/offline read:profile read:recovery read:cycles read:sleep read:workout read:body_measurement/)).toBeVisible();
  await press(page.getByRole('link', { name: 'Grant' }));
  await expect(page).toHaveURL(/\/settings\/connections$/);
  await toast(page, 'Connected. Bringing records in now.');
}

test('an admin turns Whoop on, Sam connects, and the readings are on Body as Whoop’s', async ({ page }) => {
  await connections(page);
  await press(page.getByRole('switch', { name: /^Whoop/ }));
  await page.getByRole('textbox', { name: 'Whoop: client ID' }).fill('made-up-whoop-client');
  await page.getByLabel('Whoop: client secret').fill(WHOOP_SECRET);
  await press(page.getByRole('button', { name: 'Save Whoop' }));
  await toast(page, 'Whoop turned on');

  await connectWhoop(page, 'Sam');
  const row = page.getByRole('group', { name: 'Sam’s devices' }).getByRole('listitem').filter({ hasText: 'Whoop' });
  await expect(row.getByText(/Last check, .*: 60 readings over 3 days, from .* to today\. 1 workout added to Exercise\./)).toBeVisible({ timeout: 45_000 });

  await page.goto(`${app.url}/p/${sam}/body`);
  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await expect(cards.getByRole('button', { name: /^Whoop strain\s*11\.8/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Heart rate variability \(beat to beat\)\s*63\.4\s*ms/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Sleep\s*7\.5\s*h/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Deep sleep\s*1\.5\s*h/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Steps\s*9[,.]?122/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Energy burned\s*2[,.]?000\s*kcal/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Max heart rate\s*186\s*bpm/ })).toBeVisible();
  await press(cards.getByRole('button', { name: /^Whoop recovery\s*68\s*%.*3 readings$/ }));
  await expect(page.getByRole('heading', { name: 'Whoop recovery', level: 2 })).toBeVisible();
  await expect(page.getByText(/This is Whoop’s own score.*has no normal range/)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Recent readings' }).getByText(/· Whoop$/).first()).toBeVisible();

  // Only the sign-in and requests for the member's own data went to Whoop
  const sent = whoop!.requests.map((r) => `${r.method} ${r.url} ${r.body}`).join('\n');
  expect(sent).not.toMatch(/1979|Placeholder|Sam\b/);
});

test('Whoop’s workouts are on Exercise with what Whoop measured', async ({ page }) => {
  const api = await app.as();
  await must(api.put('/api/settings/sections', { data: { exercise: true } }));
  await api.dispose();
  await page.goto(`${app.url}/p/${sam}/exercise`);
  const list = page.getByRole('list', { name: 'Workouts' });
  await expect(list.getByText('Run · 42 min · 6.01 km')).toBeVisible();
  await expect(list.getByText('Whoop strain 9.1 · average 142 bpm · highest 171 bpm · 410 kcal')).toBeVisible();
  await expect(list.getByText('Minutes in heart-rate zones 1 to 5: 5, 10, 18, 7, 1')).toBeVisible();
  await expect(list.getByText(/· from Whoop$/)).toBeVisible();
  await checkLayout(page, 'exercise: a Whoop workout');
});

test('a Whoop sign-in from before workouts were asked for says to sign in again', async ({ page }) => {
  whoop!.refused = new Set(['activity/workout', 'user/measurement/body']);
  await connections(page);
  const row = page.getByRole('group', { name: 'Sam’s devices' }).getByRole('listitem').filter({ hasText: 'Whoop' });
  await press(row.getByRole('button', { name: 'Check now' }));
  await expect(row.getByText('Connected before TabberHealth asked for workouts, height, weight and max heart rate. Sign in again to bring those in too.', { exact: false }))
    .toBeVisible({ timeout: 45_000 });
  await expect(row.getByRole('button', { name: 'Sign in again' })).toBeVisible();
  whoop!.refused = new Set();
  await press(row.getByRole('button', { name: 'Check now' }));
  await expect(row.getByText(/Connected before TabberHealth asked for workouts/)).toHaveCount(0, { timeout: 45_000 });
});

test('a Whoop account in someone else’s name waits until someone says it’s theirs', async ({ page }) => {
  await connections(page);
  await connectWhoop(page, 'Alex');
  const row = page.getByRole('group', { name: 'Alex’s devices' }).getByRole('listitem').filter({ hasText: 'Whoop' });
  await expect(row.getByText('Waiting for you')).toBeVisible();
  await expect(row.getByText(/in the name of Sam Placeholder, which doesn’t look like Alex\. Nothing comes in until you say it’s theirs\./)).toBeVisible();
  await checkLayout(page, 'connections: a Whoop account held', [['It’s Alex’s', row.getByRole('button', { name: 'It’s Alex’s' })]]);
  await page.goto(`${app.url}/p/${alex}/body`);
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByRole('button', { name: /^Whoop recovery/ })).toHaveCount(0);

  await connections(page);
  await press(row.getByRole('button', { name: 'It’s Alex’s' }));
  await toast(page, 'Bringing records in now');
  await expect(row.getByText(/Last check, .*: 60 readings/)).toBeVisible({ timeout: 45_000 });
  await press(row.getByRole('button', { name: 'Disconnect' }));
  await press(dialog(page, 'Disconnect Whoop?').getByRole('button', { name: 'Disconnect' }));
  await toast(page, 'Disconnected, and its access was taken back');
});

test('disconnect: Whoop lets go of the access, and the readings stay', async ({ page }) => {
  await connections(page);
  const card = page.getByRole('group', { name: 'Sam’s devices' });
  const before = whoop!.revoked;
  await press(card.getByRole('listitem').filter({ hasText: 'Whoop' }).getByRole('button', { name: 'Disconnect' }));
  const d = dialog(page, 'Disconnect Whoop?');
  await expect(d.getByText(/What it already brought in stays in the record/)).toBeVisible();
  await press(d.getByRole('button', { name: 'Disconnect' }));
  await toast(page, 'Disconnected, and its access was taken back');
  await expect(card.getByRole('listitem').filter({ hasText: 'Whoop' }).getByText('Not connected')).toBeVisible(); // and it can be connected again
  expect(whoop!.revoked).toBe(before + 1);
  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByRole('button', { name: /^Whoop recovery/ })).toBeVisible();
});
