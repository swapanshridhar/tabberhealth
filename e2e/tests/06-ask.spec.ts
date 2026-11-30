// Ask: an ordinary answer, the help message when the AI gives nothing, and an AI that can't be reached.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { fixture, go, press } from '../lib/ui.js';
import { readFileSync } from 'node:fs';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('ask', async (a) => {
  sam = (await a.setUp()).personId;
  // A confirmed report, so there's something to ask about.
  const api = await a.as();
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await must(api.post(`/api/documents/${id}/confirm`));
  await api.dispose();
});

test.beforeEach(async ({ page }) => {
  app.ai.reset();
  await app.signIn(page);
});

const question = (page: Page) => page.getByRole('textbox', { name: "Ask about Sam's records" }).filter({ visible: true }).last();

async function ask(page: Page, text: string) {
  // The Ask page's own box, by its id: the app's other Ask bar (a .composer too) shows for a moment while this page
  // loads, then goes, and on a slow machine the text went into it just before it went (GitHub's computer run).
  const box = page.locator('#q-page');
  await box.fill(text);
  await expect(box).toHaveValue(text);
  await press(page.locator('.composer').filter({ has: box }).getByRole('button', { name: 'Ask', exact: true }));
}

test('an ordinary question gets an answer, with its numbers checked and cited', async ({ page }) => {
  app.ai.onAsk = (b) => {
    const looked = b.messages.some((m) => m.role === 'tool' && m.name === 'lab_series');
    if (!looked) return { tool_calls: [{ name: 'lab_series', args: { analyte: 'ldl' } }] };
    return { content: 'Your LDL was 158 mg/dL on 2026-03-09. Whether that needs anything done is a question for your doctor.' };
  };
  // Counted on every change to the page, since two copies may last less than a frame.
  await page.addInitScript(() => {
    const w = window as unknown as { mostAnswers: number };
    w.mostAnswers = 0;
    new MutationObserver(() => {
      w.mostAnswers = Math.max(w.mostAnswers, document.querySelectorAll('article[aria-label="Answer"]').length);
    }).observe(document, { childList: true, subtree: true });
  });
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Ask');
  await expect(page.getByText('Asking about Sam')).toBeVisible();
  await ask(page, 'How is my LDL?');

  const answer = page.getByRole('article', { name: 'Answer' });
  await expect(answer.getByText('Your LDL was 158 mg/dL on 2026-03-09.', { exact: false })).toBeVisible();
  await expect(answer.getByText(/number.* match(es)? your records/)).toBeVisible();
  await expect(answer.getByRole('link', { name: /LDL.*158/ })).toBeVisible();
  await expect(answer.locator('.ask-figure').getByText('Drawn by TabberHealth')).toBeVisible();
  await expect(page).toHaveURL(/\/ask\/[^/]+$/);
  await expect.poll(() => page.evaluate(() => (window as unknown as { mostAnswers: number }).mostAnswers)).toBe(1);

  // It was sent the record's tools, and the question.
  const last = app.ai.requests.at(-1)!;
  expect(JSON.stringify(last.messages)).toContain('How is my LDL?');

  // It's kept: open it again.
  await page.reload();
  await expect(page.getByRole('article', { name: 'Answer' }).getByText('Your LDL was 158 mg/dL', { exact: false })).toBeVisible();
});

test('a number the record doesn\'t have is not passed off as checked', async ({ page }) => {
  app.ai.onAsk = () => ({ content: 'Your LDL was 123 mg/dL on 2026-03-09.' });
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'And my other LDL?');
  const answer = page.getByRole('article', { name: 'Answer' }).last();
  await expect(answer.getByText(/couldn.t match the numbers/)).toBeVisible();
  await expect(answer.getByText('123 mg/dL')).toHaveCount(0);
});

test('chest pain with the AI returning nothing shows the emergency line and the help note', async ({ page }) => {
  app.ai.mode = 'silent';
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'I have crushing chest pain right now');
  const answer = page.getByRole('article', { name: 'Answer' });
  await expect(answer.getByText('Call your local emergency number now', { exact: false })).toBeVisible();
  await expect(answer.getByText('If this is happening now, call your local emergency number.', { exact: false })).toBeVisible();
});

test('the help note comes up while the answer is still on its way', async ({ page }) => {
  app.ai.delay = 4000;
  app.ai.mode = 'silent';
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'I have crushing chest pain right now');
  await expect(page.getByText("Looking up Sam's records…")).toBeVisible();
  await expect(page.getByText('If this is happening now, call your local emergency number.', { exact: false })).toBeVisible({ timeout: 3500 });
  await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible({ timeout: 30_000 });
});

test('an AI that can\'t be reached gives a plain message, doesn\'t hang, and Try again works', async ({ page, guard }) => {
  guard.allowed.push(/\b502\b/); // how the app says the AI failed; what matters here is what's on screen
  app.ai.mode = 'down';
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is my thyroid?');
  const trouble = page.getByRole('alert').filter({ hasText: /reach|answer|AI/ });
  await expect(trouble).toBeVisible({ timeout: 30_000 });
  await expect(trouble.getByText('If something is happening now, call your local emergency number.')).toBeVisible();
  // Plain words: no status codes, addresses or exception names.
  await expect(trouble).toContainText('couldn’t reach the AI');
  await expect(trouble).not.toContainText(/httpx|Traceback|Exception|Errno|host\.docker\.internal|disconnected|ConnectError/);
  await expect(page.getByText("Looking up Sam's records…"), 'it isn\'t left thinking').toHaveCount(0);

  app.ai.mode = 'normal';
  await press(trouble.getByRole('button', { name: 'Try again' }));
  await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible();
});

test('a broken AI gives the same plain message', async ({ page, guard }) => {
  guard.allowed.push(/\b502\b/);
  app.ai.mode = 'error';
  await page.goto(`${app.url}/p/${sam}/ask`);
  await ask(page, 'How is my thyroid?');
  const trouble = page.getByRole('alert').filter({ hasText: /reach|answer|AI/ });
  await expect(trouble).toBeVisible({ timeout: 30_000 });
  await expect(trouble).toContainText('couldn’t reach the AI');
  await expect(trouble, 'not the raw words of the AI\'s error').not.toContainText(/Traceback|Exception|broken on purpose|500/);
});

test('with no AI connected Ask says so, and the admin is offered the way to connect one', async ({ page }) => {
  const api = await app.as();
  const was = (await (await api.get('/api/settings')).json()).llm;
  await must(api.delete('/api/settings/llm'));
  try {
    await page.goto(`${app.url}/p/${sam}/ask`);
    await ask(page, 'How is my thyroid?');
    const info = page.getByRole('alert').filter({ hasText: /AI/ });
    await expect(info).toBeVisible();
    await expect(info.getByRole('link', { name: 'Connect an AI' })).toBeVisible();
  } finally {
    await must(api.put('/api/settings/llm', { data: { provider: was.provider, base_url: was.base_url, api_key: null, headers: null, model: was.model, vision_model: '', supports_tools: true, quirks: {}, check: {} } }));
    await api.dispose();
  }
});
