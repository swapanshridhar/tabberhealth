// Choosing a cloud AI, and what the household is shown before a question goes to it: a made-up "cloud" stands in for
// the provider. The dialog says what goes out and what stays; Cancel sends nothing; hiding who it's about keeps the
// name out of what's sent. A cloud AI needs TABBERHEALTH_AI_LOCAL_ONLY=0; then the same data started again with the
// default, where no cloud AI is used at all.
import { readFileSync } from 'node:fs';
import { FakeAI } from '../lib/fake-ai.js';
import { App, must, readReport } from '../lib/app.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { fixture, goSettings, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };
const KEY = 'made-up-cloud-key';
const MODEL = 'mistral-made-up';
/** Who Sam is, and where his report came from: what hiding who it's about keeps here. */
const IDENTITY = /Sam\b|Placeholder|1979|Westbridge|Morgan/;

const cloud = new FakeAI([MODEL]);
let sam = '';
const app = useApp('cloud', async (a) => {
  await cloud.start();
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await must(api.post(`/api/documents/${id}/confirm`));
  const acc = await must(api.post('/api/accounts', { data: { email: CARER.email, name: CARER.name, password: CARER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(CARER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
}, async () => ({ env: { TABBERHEALTH_AI_LOCAL_ONLY: '0' } }));
test.afterAll(async () => {
  await cloud.stop();
});

test.beforeEach(async ({ page }) => {
  cloud.reset();
  cloud.requests = [];
  cloud.headers = [];
  cloud.onAsk = (b) => {
    const looked = b.messages.some((m) => m.role === 'tool');
    if (!looked) return { tool_calls: [{ name: 'lab_series', args: { analyte: 'ldl' } }] };
    return { content: 'The LDL was 158 mg/dL on 2026-03-09. Whether that needs anything done is a question for the doctor.' };
  };
  await app.signIn(page);
});

async function ask(page: Page, text: string) {
  const box = page.locator('#q-page'); // the Ask page's own box, not the passing Ask bar (06-ask.spec.ts)
  await box.fill(text);
  await expect(box).toHaveValue(text);
  await press(page.locator('.composer').filter({ has: box }).getByRole('button', { name: 'Ask', exact: true }));
}

const sendDialog = (page: Page) => page.getByRole('dialog', { name: 'Send this question to Mistral?' });
const aiForm = (page: Page) => page.locator('section').filter({ has: page.getByRole('heading', { name: /^(Change|Connect) (the|an) AI$/ }) });

test('choose a cloud AI in Settings: it says the address is outside, tests it, and saves it', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'AI');
  const f = aiForm(page);
  await f.getByLabel('Provider').selectOption({ label: 'Mistral' });
  await expect(f.getByLabel(/^Address/)).toHaveValue('https://api.mistral.ai/v1');
  await expect(f.getByRole('note').filter({ hasText: 'This address is outside your network.' })).toBeVisible();
  await expect(f.getByRole('button', { name: 'Test' }), 'a key is needed first').toBeDisabled();
  // The made-up cloud, where Mistral's address would be.
  await f.getByLabel(/^Address/).fill(cloud.url);
  await f.getByLabel(/^API key/).fill(KEY);
  await press(f.getByRole('button', { name: 'Test' }));
  await expect(f.getByRole('status').filter({ hasText: 'Reached the server' }).or(f.getByRole('status').filter({ hasText: 'Connected' }))).toBeVisible({ timeout: 30_000 });
  await f.getByRole('combobox', { name: 'Model', exact: true }).selectOption(MODEL);
  await press(f.getByRole('button', { name: 'Test' }));
  await expect(f.getByRole('status').filter({ hasText: 'Connected, and it answered' })).toBeVisible({ timeout: 30_000 });
  await press(f.getByRole('button', { name: 'Save' }));
  await toast(page, 'AI settings saved');
  // (The status and the privacy card judge by the address, which here is on this computer; Ask goes by the provider.)
  await expect(page.locator('.status-list')).toContainText('Mistral');
  await expect(page.locator('.status-list')).toContainText(MODEL);
  // The key went to the cloud with the test, and nowhere else.
  expect(cloud.headers.at(-1)!.authorization).toBe(`Bearer ${KEY}`);
  const settings = await (await page.request.get(`${app.url}/api/settings`)).json();
  expect(JSON.stringify(settings), 'the key is never shown back').not.toContain(KEY);
});

test('before a question goes out, the dialog says what goes and what stays; Cancel sends nothing', async ({ page }) => {
  const before = cloud.requests.length;
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is Sam\'s LDL?');
  const d = sendDialog(page);
  await expect(d.getByText('TabberHealth hides who this is about.')).toBeVisible();
  await expect(d.locator('.sent-box')).toContainText('Question: “How is');
  await expect(d.locator('.sent-box'), 'the name is taken out of the question').not.toContainText('Sam');
  await expect(d.locator('.sent-box')).toContainText('About: the person (male, in their 40s)');
  await expect(d.getByRole('listitem')).toHaveText(['names, birth date and age', 'labs and doctors', 'contact details and record numbers', 'journal notes, cycle records, scan reports and document text']);
  await press(d.getByRole('button', { name: 'Cancel' }));
  await expect(d).toHaveCount(0);
  await page.waitForTimeout(1500);
  expect(cloud.requests.length, 'Cancel sent something').toBe(before);
  await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(0);
  // And the server won't take an unconfirmed question for it either.
  const r = await page.request.post(`${app.url}/api/people/${sam}/chats`, { data: { question: 'How is my LDL?' } });
  expect(r.status()).toBe(428);
  expect(cloud.requests.length).toBe(before);
});

test('Send: the answer comes back, and what went out had no name in it', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is Sam\'s LDL?');
  await press(sendDialog(page).getByRole('button', { name: 'Send to Mistral' }));
  const answer = page.getByRole('article', { name: 'Answer' });
  await expect(answer.getByText('The LDL was 158 mg/dL', { exact: false })).toBeVisible({ timeout: 30_000 });
  await expect(answer.getByText(/Sent to Mistral, without who it’s about/)).toBeVisible();
  const sent = JSON.stringify(cloud.requests);
  expect(sent).toContain('158'); // the value it needed
  expect(sent, 'who it\'s about went out').not.toMatch(IDENTITY);
  expect(cloud.headers.every((h) => h.authorization === `Bearer ${KEY}`)).toBe(true);
});

test('with hiding turned off, the dialog says names go too, and they do', async ({ page }) => {
  await page.goto(`${app.url}/settings/ai`);
  page.once('dialog', (d) => {
    expect(d.message()).toBe('Send names, birth date, labs and doctors to cloud AIs with every question?');
    void d.accept();
  });
  const hide = page.getByRole('switch', { name: /^Hide who it’s about/ });
  await press(hide);
  await toast(page, 'Names and details will be sent');
  await expect(hide).not.toBeChecked();
  try {
    await page.goto(`${app.url}/p/${sam}/ask`);
    await ask(page, 'How is my LDL?');
    const d = sendDialog(page);
    await expect(d.getByText('Names and details are included.')).toBeVisible();
    await expect(d.locator('.sent-box')).toContainText('About: Sam Placeholder');
    await expect(d.getByRole('listitem')).toHaveText(['journal notes, cycle records, scan reports and document text']);
    await press(d.getByRole('button', { name: 'Send to Mistral' }));
    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible({ timeout: 30_000 });
    expect(JSON.stringify(cloud.requests)).toContain('Sam');
  } finally {
    await must(page.request.put(`${app.url}/api/settings/ai-privacy`, { data: { hide_identity: true } }));
  }
});

test('a caregiver is asked too, and can\'t turn the asking off', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, CARER);
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is the LDL?');
  const d = sendDialog(page);
  await expect(d.getByText('TabberHealth hides who this is about.')).toBeVisible();
  await expect(d.getByRole('checkbox', { name: /Don’t ask before each question/ })).toHaveCount(0);
  await press(d.getByRole('button', { name: 'Cancel' }));
  expect(cloud.requests).toEqual([]);
  expect([401, 403]).toContain((await page.request.put(`${app.url}/api/settings/ai-privacy`, { data: { confirm: false } })).status());
});

test('"Don\'t ask before each question": the next one goes without the dialog', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is my LDL?');
  const d = sendDialog(page);
  await d.getByRole('checkbox', { name: /Don’t ask before each question/ }).check();
  await press(d.getByRole('button', { name: 'Send to Mistral' }));
  await expect(page.getByRole('article', { name: 'Answer' }).first()).toBeVisible({ timeout: 30_000 });
  await ask(page, 'And my HDL?');
  await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(2, { timeout: 30_000 });
  await expect(sendDialog(page)).toHaveCount(0);
  await page.goto(`${app.url}/settings/ai`);
  await expect(page.getByRole('switch', { name: /^Ask before each question goes out/ })).not.toBeChecked();
  await must(page.request.put(`${app.url}/api/settings/ai-privacy`, { data: { confirm: true } }));
});

test('by default (TABBERHEALTH_AI_LOCAL_ONLY) no cloud AI is used, even one saved before, and none can be chosen', async ({ page }) => {
  test.setTimeout(240_000);
  // Saved while the setting was off: a cloud AI at an address that can't exist, so nothing could reach it anyway.
  await must(page.request.put(`${app.url}/api/settings/llm`, { data: { provider: 'openai', base_url: 'https://api.openai.invalid/v1', api_key: KEY, headers: null, model: 'gpt-made-up', vision_model: '', supports_tools: true, quirks: {}, check: {} } }));
  // The same data, started again with nothing set: local-only is the default.
  await app.stop({ keepData: true });
  const locked = new App(`cloud-locked-${test.info().project.name}`, { data: app.data, backups: app.backups });
  await locked.start(app.ai);
  try {
    await locked.signIn(page);
    await page.goto(`${locked.url}/p/${sam}/ask`);
    await ask(page, 'How is my LDL?');
    const info = page.getByRole('alert').filter({ hasText: /AI/ });
    await expect(info.getByRole('link', { name: 'Connect an AI' })).toBeVisible();

    await page.goto(`${locked.url}/settings/ai`);
    await expect(page.getByText('○ Not connected')).toBeVisible();
    const f = aiForm(page);
    await expect(f.getByText('This TabberHealth only allows an AI on your own network.')).toBeVisible();
    for (const name of ['Mistral', 'OpenAI', 'Google Gemini']) {
      const option = f.getByRole('combobox', { name: /^Provider/ }).locator('option', { hasText: `${name} (off on this server)` });
      await expect.poll(() => option.evaluate((o) => (o as HTMLOptionElement).disabled), `${name} can't be chosen`).toBe(true);
    }
    // An address outside, typed in for "your own server", is refused when saved.
    await f.getByLabel('Provider').selectOption({ label: 'Your own server' });
    await f.getByLabel(/^Address/).fill('https://ai.example.invalid/v1');
    // Typed a key at a time, as a person does before pressing Test.
    const modelBox = f.getByPlaceholder('Model name');
    await modelBox.pressSequentially('made-up-model');
    await expect(modelBox, 'the box stays a box while typing').toHaveValue('made-up-model');
    await press(f.getByRole('button', { name: 'Save' }));
    await expect(f.getByRole('alert')).toHaveText('This TabberHealth only allows an AI on your own network (TABBERHEALTH_AI_LOCAL_ONLY), and that address isn’t one.');
    const r = await page.request.put(`${locked.url}/api/settings/llm`, { data: { provider: 'mistral', base_url: 'https://api.mistral.ai/v1', api_key: KEY, headers: null, model: MODEL, vision_model: '', supports_tools: true, quirks: {}, check: {} } });
    expect(r.status()).toBe(400);

    // One on the network is fine, and answers.
    await f.getByLabel(/^Address/).fill(app.ai.url);
    await modelBox.fill('fake-7b');
    await press(f.getByRole('button', { name: 'Save' }));
    await toast(page, 'AI settings saved');
    await page.goto(`${locked.url}/p/${sam}/ask`);
    await ask(page, 'How is my LDL?');
    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible({ timeout: 30_000 });
    await expect(sendDialog(page)).toHaveCount(0);
    expect(cloud.requests, 'the made-up cloud heard nothing').toEqual([]);
  } finally {
    await locked.stop({ keepData: true });
  }
});
