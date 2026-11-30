// Screenshots of TabberHealth with the made-up demo family, for the README.
// Needs a TabberHealth at $TABBERHEALTH_URL with the demo family added to $TABBERHEALTH_EMAIL's account and an AI connected.
import { chromium } from 'playwright';
import { mkdirSync } from 'node:fs';

const URL = process.env.TABBERHEALTH_URL ?? 'http://localhost:8080';
const OUT = process.env.OUT ?? 'docs/media';
const EMAIL = process.env.TABBERHEALTH_EMAIL ?? 'sam@example.com';
const PASSWORD = process.env.TABBERHEALTH_PASSWORD;
const UPLOAD = process.env.WRONG_PERSON_PDF; // a made-up report of Mom's, uploaded to Alex for "Whose report is this?"
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
async function session(opts = {}, theme = 'light') {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: theme,
    timezoneId: process.env.TABBERHEALTH_TZ ?? 'UTC', ...opts });  // the server's time zone, as a household would have
  await ctx.addInitScript((t) => localStorage.setItem('tabberhealth.theme', t), theme);
  const page = await ctx.newPage();
  await page.goto(URL + '/');
  const r = await page.request.post(URL + '/api/login', { data: { email: EMAIL, password: PASSWORD } });
  if (!r.ok()) throw new Error('sign-in failed ' + r.status());
  await page.request.patch(URL + '/api/me', { data: { understood: true } });  // the made-up demo account, past "Before you start"
  return page;
}
const { existsSync } = await import('node:fs');
const have = (name) => process.env.ONLY_MISSING && existsSync(`${OUT}/${name}.png`);
// The floating Ask box sits over the bottom of the page; on Review it would hide the first value to check.
const hideFloating = (page) => page.evaluate(() => {
  for (const el of document.querySelectorAll('body *')) if (getComputedStyle(el).position === 'fixed') el.style.visibility = 'hidden';
});
const shot = async (page, name, settle = 1200) => {
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(settle);
  await page.screenshot({ path: `${OUT}/${name}.png` });
  console.log('saved', name);
};

const page = await session();
const me = await (await page.request.get(URL + '/api/me')).json();
const id = (n) => me.people.find((p) => p.name === n).id;
const alex = id('Alex');

await page.goto(`${URL}/p/${alex}/today`);
await shot(page, 'today');

await page.goto(`${URL}/p/${alex}/labs/ldl`);
await shot(page, 'trend');

const queue = await (await page.request.get(URL + '/api/review')).json();
const pending = queue.documents.find((d) => d.person_id === alex && d.person_check === 'match');
await page.goto(`${URL}/p/${alex}/review/${pending.id}`);
await page.waitForLoadState('networkidle');
await hideFloating(page);
await shot(page, 'review', 2500);

const held = queue.documents.find((d) => d.person_id === alex && d.person_check !== 'match');
if (held) {
  await page.goto(`${URL}/p/${alex}/review/${held.id}`);
  await page.waitForLoadState('networkidle');
  await hideFloating(page);
  await shot(page, 'whose-report', 2500);
} else if (UPLOAD) {
  const { readFileSync } = await import('node:fs');
  const up = await page.request.post(`${URL}/api/people/${alex}/documents`, {
    multipart: { files: { name: 'Westbridge_30Oct2026.pdf', mimeType: 'application/pdf', buffer: readFileSync(UPLOAD) } },
  });
  const did = (await up.json()).added[0].id;
  for (let i = 0; i < 60; i++) {
    const d = await (await page.request.get(`${URL}/api/documents/${did}`)).json();
    if (d.document.status === 'review') break;
    await page.waitForTimeout(2000);
  }
  await page.goto(`${URL}/p/${alex}/review/${did}`);
  await shot(page, 'whose-report', 2500);
}

if (!have('ask')) {
// start from no conversations, so the list shows just this one
const chats = await (await page.request.get(`${URL}/api/people/${alex}/chats`)).json();
for (const c of chats.chats) await page.request.delete(`${URL}/api/people/${alex}/chats/${c.id}`);
await page.goto(`${URL}/p/${alex}/ask`);
await page.waitForTimeout(1500);
const box = page.locator('textarea').first();
await box.fill('How has my LDL changed since I started the statin?');
await box.press('Enter');
await page.locator('article.msg-bot').last().waitFor({ timeout: 300000 });
await page.waitForFunction(() => !document.querySelector('.msg-bot.thinking'), null, { timeout: 300000 });
await shot(page, 'ask', 2500);
}

const visits = await (await page.request.get(`${URL}/api/people/${alex}/visits`)).json();
const next = visits.upcoming[0];
if (next) {
  await page.goto(`${URL}/p/${alex}/visits/${next.id}/prep`);
  await shot(page, 'visit-prep');
}

await page.goto(`${URL}/settings/ai`);
await shot(page, 'ai-settings');

const phone = await session({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true });
await phone.goto(`${URL}/p/${alex}/today`);
await shot(phone, 'phone-today');

const dark = await session({}, 'dark');
await dark.goto(`${URL}/p/${alex}/labs/ldl`);
await shot(dark, 'trend-dark');

await browser.close();
