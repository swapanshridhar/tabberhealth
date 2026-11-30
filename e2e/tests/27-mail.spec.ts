// Lab reports by email: the server allows Gmail, an admin enters the household's Google app and the tagged address,
// links the mailbox on Google's own page, read-only, and the report mailed to that address is in Records, waiting in
// Review; mail to the rest of the mailbox is never read. Google is made up (lib/fake-gmail.ts).
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { IMAGE } from '../lib/app.js';
import { FakeGmail, GOOGLE_SECRET, LABS, MAILBOX } from '../lib/fake-gmail.js';
import { fixture, go, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });
test.use({ ignoreHTTPSErrors: true }); // the made-up Google has its own certificate

let gmail: FakeGmail | undefined;
let sam = '';
test.afterAll(async () => {
  await gmail?.stop();
});

const app = useApp(
  'mail',
  async (a) => {
    sam = (await a.setUp()).personId;
  },
  async () => {
    gmail = await new FakeGmail().start(IMAGE);
    gmail.add(LABS, 'results@example.org', [{ name: 'sam-lab-report.pdf', mime: 'application/pdf', path: fixture('sam-lab-report.pdf') }]);
    gmail.add(MAILBOX, 'friend@example.com', [{ name: 'alex-lab-report.pdf', mime: 'application/pdf', path: fixture('alex-lab-report.pdf') }]);
    return {
      publicUrl: true,
      env: {
        TABBERHEALTH_GMAIL_URL: gmail.url,
        TABBERHEALTH_GOOGLE_OAUTH_URL: gmail.url,
        TABBERHEALTH_GOOGLE_ACCOUNTS_URL: gmail.url,
        TABBERHEALTH_CONNECT_HOSTS: gmail.host,
        TABBERHEALTH_CONNECT_PRIVATE_HOSTS: gmail.host,
        TABBERHEALTH_CONNECT_CA_FILE: '/certs/ca.pem',
      },
      mounts: [`${gmail.certDir}:/certs:ro`],
    };
  },
);

test.beforeEach(async ({ page, context }) => {
  await gmail!.route(context);
  await app.signIn(page);
});

async function mailCard(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'Connections');
  const card = page.getByRole('region', { name: 'Lab reports by email' });
  await expect(card).toBeVisible();
  return card;
}

test('an admin links the mailbox read-only and the report mailed to the address waits in Review', async ({ page }) => {
  const card = await mailCard(page);
  await press(card.getByRole('switch', { name: /^Read lab reports from a Gmail address/ }));
  await card.getByRole('textbox', { name: 'Address whose mail is read' }).fill(LABS);
  await card.getByRole('textbox', { name: 'Google app: client ID' }).fill('made-up-google-client.apps.googleusercontent.com');
  await card.getByLabel(/^Google app: client secret/).fill(GOOGLE_SECRET);
  await press(card.getByRole('button', { name: 'Save' }));
  await toast(page, 'Lab reports by email turned on');
  await card.getByText('Setting up the Google app').click();
  await expect(card.getByText(`${app.url}/api/mail/callback`)).toBeVisible();
  await checkLayout(page, 'mail import, before linking');

  await press(card.getByRole('button', { name: 'Link the mailbox' }));
  await expect(page.getByRole('heading', { name: 'Made-up Google' })).toBeVisible();
  await expect(page.getByText(`Signed in as ${MAILBOX}. An app would like to: https://www.googleapis.com/auth/gmail.readonly`)).toBeVisible();
  await press(page.getByRole('link', { name: 'Allow' }));
  await expect(page).toHaveURL(/\/settings\/connections$/);
  await toast(page, 'Mailbox linked. Reading its lab mail now.');
  const linked = page.getByRole('region', { name: 'Lab reports by email' });
  await expect(linked.getByText(`Reading mail sent to ${LABS} in ${MAILBOX}, every hour.`)).toBeVisible();
  await expect(linked.getByText(/Last check, .*: 1 report from 1 email, in Review\./)).toBeVisible({ timeout: 45_000 });

  await go(page, 'Records');
  await expect(page.getByText('sam-lab-report.pdf').first()).toBeVisible();
  await expect(page.getByText('alex-lab-report.pdf')).toHaveCount(0); // not sent to the address: never read
  // read-only: nothing but reading was asked of the mailbox
  expect(gmail!.requests.filter((r) => r.url.includes('/gmail/')).every((r) => r.method === 'GET')).toBe(true);
});

test('unlinking tells Google, and the card says to link it again', async ({ page }) => {
  const card = await mailCard(page);
  await press(card.getByRole('button', { name: 'Unlink' }));
  await toast(page, 'Mailbox unlinked');
  await expect(card.getByRole('button', { name: 'Link the mailbox' })).toBeVisible();
});
