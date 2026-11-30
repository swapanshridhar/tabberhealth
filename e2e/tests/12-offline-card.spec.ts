// The emergency card with no connection: kept on the device for each person this login sees, opening at its own
// address and from the start page, saying how old it is, insurance pictures and all. And when it goes: signing
// out, the server saying nobody is signed in, the switch on the card's page, access taken away, another login.
import { readFileSync } from 'node:fs';
import type { BrowserContext } from '@playwright/test';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { fixture, go, press, signOut, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const MEDIC = { name: 'Milo', email: 'milo@example.com', password: 'made-up-emergency-password' };
const NEWCOMER = { name: 'Nia', email: 'nia@example.com', password: 'made-up-newcomer-password' };
const INSURANCE = 'Example Health card';
const KEEP = 'Keep a copy on this device to open without a connection';

let sam = '';
let alex = '';
let medicId = '';
let paper = '';
const app = useApp('offline', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.put('/api/settings/sections', { data: { paperwork: true, exercise: false } }));
  await must(api.patch(`/api/people/${sam}`, { data: { blood_group: 'O+' } }));
  await must(api.post(`/api/people/${sam}/profile`, { data: { kind: 'allergy', name: 'Penicillin', detail: 'hives' } }));
  await must(api.post(`/api/people/${sam}/profile`, { data: { kind: 'contact', name: 'Robin Placeholder', detail: '555 0100' } }));
  const form = new FormData();
  for (const f of ['insurance-card-front.png', 'insurance-card-back.png']) form.append('files', new Blob([readFileSync(fixture(f))], { type: 'image/png' }), f);
  for (const [k, v] of Object.entries({ kind: 'insurance', title: INSURANCE, dated_on: '2026-01-01', insurer: 'Example Health', member_id: 'XQ123456789', on_emergency_card: 'true' })) form.append(k, v);
  paper = (await (await must(api.post(`/api/people/${sam}/paperwork`, { multipart: form }))).json()).id;
  const child = await must(api.post('/api/people', { data: { name: 'Alex', full_name: 'Alex Placeholder', birth_date: '2015-03-02', sex: null, my_role: 'caregiver', other_names: [] } }));
  alex = (await child.json()).id;
  const medic = await must(api.post('/api/accounts', { data: { email: MEDIC.email, name: MEDIC.name, password: MEDIC.password, is_admin: false, simple_mode: false, person_id: null } }));
  medicId = (await medic.json()).id;
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: medicId, role: 'emergency', share_sensitive: false } }));
  const them = await a.as(MEDIC);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
  // Sees no one, and hasn't said "I understand" yet.
  await must(api.post('/api/accounts', { data: { email: NEWCOMER.email, name: NEWCOMER.name, password: NEWCOMER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await api.dispose();
});

/** Every emergency card kept in this browser: by the account it was kept for, each person's card and how many
 *  of the insurance card's pictures it holds. What a person's device has on it. */
const keptHere = (page: Page) =>
  page.evaluate(
    (paper) =>
      new Promise<Record<string, Record<string, number>>>((ok, fail) => {
        const open = indexedDB.open('tabberhealth-cards', 1);
        open.onupgradeneeded = () => open.result.createObjectStore('cards');
        open.onerror = () => fail(open.error);
        open.onsuccess = () => {
          const all = open.result.transaction('cards').objectStore('cards').getAll();
          all.onsuccess = () => {
            open.result.close();
            const out: Record<string, Record<string, number>> = {};
            for (const e of all.result as { account: string; pid: string; pictures: Record<string, string> }[]) {
              // the pictures, and that they're the insurance card's own
              const n = Object.entries(e.pictures ?? {}).filter(([k, v]) => k.startsWith(`${paper}/`) && v.startsWith('data:image/png;base64,')).length;
              (out[e.account] ??= {})[e.pid] = n;
            }
            ok(out);
          };
        };
      }),
    paper,
  );
/** The cards kept, whoever they were kept for: each person's, and its pictures. */
const kept = async (page: Page) => Object.assign({}, ...Object.values(await keptHere(page))) as Record<string, number>;
const BOTH = () => ({ [alex]: 0, [sam]: 2 });

/** The app is kept by the service worker, which is what opens it with no connection at all. */
async function workerReady(page: Page) {
  await page.waitForFunction(async () => !!(await navigator.serviceWorker.ready) && !!navigator.serviceWorker.controller);
}

/** In Playwright's WebKit the service worker does control the page, but `setOffline` fails every request the page
 *  makes before the worker sees it, even one it would answer from what it keeps ("Load failed"; a reload is
 *  "WebKit encountered an internal error"). So opening the app from nothing, offline, is only seen in Chromium.
 *  The copies themselves, what deletes them, and the card from them with the app open are checked everywhere. */
const noWorker = () => test.info().project.name === 'iphone';

/** Going offline is the test's doing: the browser's own lines about requests that couldn't go out are expected. */
function offlineLines(guard: { allowed: RegExp[] }) {
  guard.allowed.push(/ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|Internet connection appears to be offline|network connection was lost|Failed to fetch|NetworkError|Load failed/i);
}

async function offline(context: BrowserContext, on: boolean) {
  await context.setOffline(on);
}

const banner = (page: Page) => page.getByRole('status').filter({ hasText: 'Saved on this device' });
const SAVED = /^Saved on this device today at .+\. It may be out of date\.$/;

async function picturesShown(page: Page) {
  const imgs = page.getByRole('article', { name: 'Emergency information, full page' }).getByLabel(INSURANCE).getByRole('img', { name: new RegExp(`${INSURANCE}, picture`) });
  await expect(imgs).toHaveCount(2);
  for (const img of await imgs.all()) {
    await expect.poll(() => img.evaluate((i: HTMLImageElement) => (i.complete ? i.naturalWidth : 0))).toBeGreaterThan(0);
  }
}

test('opened once online, the card opens with no connection: from the device, saying how old, pictures and all', async ({ page, context, guard }) => {
  test.skip(noWorker(), 'Playwright’s WebKit fails every request offline before the service worker can answer it');
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Sam Placeholder');
  await expect(page.getByRole('switch', { name: KEEP })).toBeChecked(); // on unless switched off
  await expect(banner(page)).toHaveCount(0); // live, so nothing to say
  await workerReady(page);
  // This card with both pictures, and Alex's too: opening the app keeps every card this login can see.
  await expect.poll(() => kept(page)).toEqual(BOTH());

  offlineLines(guard);
  await offline(context, true);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Emergency card', level: 1 })).toBeVisible();
  await expect(banner(page)).toHaveText(SAVED);
  const wallet = page.getByLabel('Wallet card, front and back');
  for (const text of ['Sam Placeholder', 'O+', 'Penicillin (hives)', 'Robin Placeholder · 555 0100', 'Example Health · ID XQ123456789']) await expect(wallet).toContainText(text);
  await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
  await picturesShown(page);

  // The start page offers the cards kept here, and nothing else of anyone's record.
  await page.goto(`${app.url}/`);
  await expect(page.getByRole('heading', { name: 'TabberHealth can’t be reached', level: 1 })).toBeVisible();
  const list = page.getByRole('list', { name: 'Emergency cards on this device' });
  await expect(list.getByRole('link')).toHaveText([/^Alex’s emergency card\s*Saved today at/, /^Sam’s emergency card\s*Saved today at/]);
  await press(list.getByRole('link', { name: /Alex’s emergency card/ }));
  await expect(page).toHaveURL(`${app.url}/p/${alex}/emergency`);
  await expect(banner(page)).toHaveText(SAVED);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Alex Placeholder');
  // Any other page of the app says it can't be reached, and offers the cards.
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByRole('list', { name: 'Emergency cards on this device' }).getByRole('link')).toHaveCount(2);

  // At its usual address; and when the connection is back, the live card takes over by itself.
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(banner(page)).toHaveText(SAVED);
  await offline(context, false);
  await expect(page.getByRole('navigation', { name: 'Main' }).or(page.getByRole('navigation', { name: 'Sections' })).first()).toBeAttached();
  await expect(banner(page)).toHaveCount(0);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Sam Placeholder');
});

test('losing the connection with the app open, the card comes from the device and says so', async ({ page, context, guard }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByLabel('Wallet card, front and back')).toContainText('Sam Placeholder');
  await expect.poll(() => kept(page)).toMatchObject({ [sam]: 2 });
  await go(page, 'Profile');
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();

  offlineLines(guard);
  await offline(context, true);
  try {
    await go(page, 'Emergency card');
    await expect(banner(page)).toHaveText(SAVED); // the card was in memory a moment ago, and still isn't shown as live
    await expect(page.getByLabel('Wallet card, front and back')).toContainText('Penicillin (hives)');
    await press(page.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
    await picturesShown(page);
  } finally {
    await offline(context, false);
  }
  await expect(banner(page)).toHaveCount(0);
});

test('signing out deletes every card kept here, pictures too; so does the server saying nobody is signed in', async ({ page, context, guard }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect.poll(() => kept(page)).toEqual(BOTH());
  await signOut(page);
  // A new page after signing out: Playwright's WebKit loses its way on the page that reloaded (e2e/README.md).
  const next = await context.newPage();
  await next.goto(app.url);
  await expect(next.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  expect(await keptHere(next), 'nothing left on a shared device').toEqual({});
  if (!noWorker()) {
    offlineLines(guard);
    await offline(context, true);
    await next.goto(`${app.url}/p/${sam}/emergency`);
    await expect(next.getByText('Can\'t reach TabberHealth. Check that the server is running.')).toBeVisible();
    await expect(banner(next)).toHaveCount(0);
    await offline(context, false);
  }

  // Signed out somewhere else, or the session ran out: the next time the app opens online they go as well.
  await app.signIn(next);
  await next.goto(`${app.url}/p/${sam}/emergency`);
  await expect.poll(() => kept(next)).toEqual(BOTH());
  await context.clearCookies();
  await next.reload();
  await expect(next.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect.poll(() => keptHere(next)).toEqual({});
});

test('the switch on the card deletes its copy at once, and it stays off on this device', async ({ page, context, guard }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect.poll(() => kept(page)).toEqual(BOTH());
  const keep = page.getByRole('switch', { name: KEEP });
  await expect(keep).toBeChecked();
  await press(keep);
  await toast(page, 'Deleted from this device');
  await expect(keep).not.toBeChecked();
  expect(await kept(page), 'the card and its pictures, at once').toEqual({ [alex]: 0 });

  // Opening the app again keeps Alex's card fresh, and leaves Sam's off.
  const savedAt = () =>
    page.evaluate(
      (pid) =>
        new Promise<string>((ok) => {
          const open = indexedDB.open('tabberhealth-cards', 1);
          open.onsuccess = () => {
            const all = open.result.transaction('cards').objectStore('cards').getAll();
            all.onsuccess = () => {
              open.result.close();
              ok((all.result as { pid: string; saved_at: string }[]).find((e) => e.pid === pid)?.saved_at ?? '');
            };
          };
        }),
      alex,
    );
  const before = await savedAt();
  await page.reload();
  await expect(page.getByRole('switch', { name: KEEP })).not.toBeChecked();
  await expect.poll(async () => (await savedAt()) > before, 'kept again, later').toBe(true);
  expect(await kept(page)).toEqual({ [alex]: 0 });

  if (!noWorker()) {
    await workerReady(page);
    offlineLines(guard);
    await offline(context, true);
    await page.goto(`${app.url}/p/${sam}/emergency`);
    // nothing of Sam's here, so the cards that are
    await expect(page.getByRole('list', { name: 'Emergency cards on this device' }).getByRole('link')).toHaveText([/^Alex’s emergency card/]);
    await expect(page).toHaveURL(`${app.url}/`);
    await offline(context, false);
    await page.goto(`${app.url}/p/${sam}/emergency`);
  }

  // Switched on again, the copy is kept again.
  await press(page.getByRole('switch', { name: KEEP }));
  await toast(page, 'A copy is kept on this device');
  await expect.poll(() => kept(page)).toEqual(BOTH());
});

test('another login in the same browser never sees the cards kept for the last one', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect.poll(() => kept(page)).toEqual(BOTH());
  // Someone else signs in here without signing the first one out. Before they've even said "I understand",
  // the first login's cards are gone.
  await app.signIn(page, NEWCOMER);
  await page.goto(app.url);
  await expect(page.getByRole('heading', { name: /Before you start/ })).toBeVisible();
  await expect.poll(() => keptHere(page)).toEqual({});
});

test('emergency-only access keeps the card too, until the access is taken away', async ({ anotherSession, guard }) => {
  const medic = await anotherSession();
  await app.signIn(medic, MEDIC);
  await medic.goto(app.url);
  await expect(medic).toHaveURL(`${app.url}/p/${sam}/emergency`);
  await expect.poll(() => keptHere(medic)).toEqual({ [medicId]: { [sam]: 2 } });

  if (!noWorker()) {
    await workerReady(medic);
    offlineLines(guard);
    await offline(medic.context(), true);
    await medic.reload();
    await expect(banner(medic)).toHaveText(SAVED);
    await press(medic.getByRole('group', { name: 'Format' }).getByRole('button', { name: 'Full page' }));
    await picturesShown(medic);
    await offline(medic.context(), false);
  }

  // The household takes the access away: the next time the app opens online, the card leaves this device. A refresh
  // of the card already on its way is refused (404), which is how the app learns to delete it: expected here.
  guard.allowed.push(new RegExp(`^404 .*/api/people/${sam}/emergency\\?kept=1$`));
  const api = await app.as();
  await must(api.delete(`/api/people/${sam}/access/${medicId}`));
  await api.dispose();
  await medic.goto(app.url);
  await expect(medic.getByRole('heading', { level: 1 }).first()).toBeVisible();
  await expect.poll(() => keptHere(medic)).toEqual({});
});

test('someone who reads Hindi finds the cards kept here in Hindi, and the card itself in English', async ({ page, context, guard }) => {
  test.skip(noWorker(), 'Playwright’s WebKit fails every request offline before the service worker can answer it');
  await app.signIn(page);
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'hi' } }));
  try {
    await page.goto(`${app.url}/p/${sam}/emergency`);
    await expect(page.getByRole('heading', { name: 'आपातकालीन कार्ड', level: 1 })).toBeVisible();
    await workerReady(page);
    await expect.poll(() => kept(page)).toEqual(BOTH());

    offlineLines(guard);
    await offline(context, true);
    await page.goto(`${app.url}/`);
    // Nobody is signed in to say which language: the one last used here.
    await expect(page.getByRole('heading', { name: 'TabberHealth से जुड़ नहीं पा रहे', level: 1 })).toBeVisible();
    const list = page.getByRole('list', { name: 'इस डिवाइस पर रखे आपातकालीन कार्ड' });
    await expect(list.getByRole('link', { name: /^Sam का आपातकालीन कार्ड/ })).toContainText(/आज .+ बजे सेव किया गया/);
    await press(list.getByRole('link', { name: /^Sam का आपातकालीन कार्ड/ }));
    await expect(page.getByRole('status').filter({ hasText: 'इस डिवाइस पर' })).toHaveText(/^इस डिवाइस पर आज .+ बजे सेव किया गया। हो सकता है यह पुराना हो।$/);
    await expect(page.getByLabel('Wallet card, front and back')).toContainText('Medical information');
    await expect(page.locator('body')).not.toContainText(/\{\w+\}|undefined/);
    await offline(context, false);
  } finally {
    await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'en' } }));
  }
});
