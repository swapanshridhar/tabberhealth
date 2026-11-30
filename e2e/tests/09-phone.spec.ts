// Adding reports from a phone: sharing to the installed app (Android), the key for an iPhone Shortcut, and
// photographing a paper report. A browser here isn't a phone: what only a real one can show is in docs/phone.md
// and the report that came with this. The "installed app" is the page told it's in one (display-mode: standalone).
import { readFileSync } from 'node:fs';
import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { request } from '@playwright/test';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { ADMIN, must, readReport } from '../lib/app.js';
import { fixture, goSettings, isPhone, press, signOut, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const VIEWER = { email: 'viewer@example.com', password: 'made-up-viewer-password' };
const app = useApp('phone', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: 'Vic', password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
  await api.dispose();
  const viewer = await a.as(VIEWER);
  await must(viewer.patch('/api/me', { data: { understood: true } }));
  await viewer.dispose();
});

const android = () => test.info().project.name === 'android';
const chromium = () => test.info().project.name !== 'iphone';

async function documents(): Promise<{ id: string; filename: string; source: string; kind: string; pages: number | null; mime: string; status: string }[]> {
  const api = await app.as();
  const out = (await (await must(api.get(`/api/people/${sam}/documents`))).json()).documents;
  await api.dispose();
  return out;
}

/** The page believes it's the installed app's own window, as the share sheet opens it. */
async function asInstalledApp(page: Page) {
  await page.addInitScript(() => {
    const real = window.matchMedia.bind(window);
    window.matchMedia = (q: string) => (q.includes('display-mode: standalone') ? ({ ...real(q), matches: true, media: q } as MediaQueryList) : real(q));
  });
}

async function withServiceWorker(page: Page) {
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  await page.waitForFunction(async () => !!(await navigator.serviceWorker.ready) && !!navigator.serviceWorker.controller);
}

const waiting = (page: Page) =>
  page.evaluate(async () => ((await caches.has('tabberhealth-share')) ? (await (await caches.open('tabberhealth-share')).keys()).length : 0));

/** A form that posts a file to /share, from a page with no address: what Android's share sheet does. */
async function shareFromAnotherApp(page: Page, file: string, type = 'application/pdf') {
  await page.goto('about:blank');
  await page.evaluate(
    ([action, name, b64, type]) => {
      const form = document.createElement('form');
      form.action = action;
      form.method = 'POST';
      form.enctype = 'multipart/form-data';
      const input = document.createElement('input');
      input.type = 'file';
      input.name = 'files';
      const dt = new DataTransfer();
      dt.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], name, { type }));
      input.files = dt.files;
      form.append(input);
      document.body.append(form);
      form.submit();
    },
    [`${app.url}/share`, file, readFileSync(fixture(file)).toString('base64'), type],
  );
  await page.waitForURL(/\/share$/);
}

// ---------------------------------------------------------------- Android: the share sheet

test('a report shared to the installed app goes in with no tap, and the service worker keeps nothing after', async ({ page }) => {
  test.skip(!android(), 'share targets are an Android feature');
  await asInstalledApp(page);
  await app.signIn(page);
  await withServiceWorker(page);
  const before = (await documents()).length;

  await shareFromAnotherApp(page, 'sam-lab-report.pdf');
  await expect(page.getByRole('heading', { name: /Reading…|values? ready to check/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /\d+ values? ready to check/ })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('link', { name: 'Review now' })).toBeVisible();
  const docs = await documents();
  expect(docs.length).toBe(before + 1);
  expect(docs[0]).toMatchObject({ filename: 'sam-lab-report.pdf', source: 'share', pages: 1 });
  expect(await waiting(page), 'sent, so no longer kept on the phone').toBe(0);
});

test('a scan picture shared from another app goes to Scans, and to no AI', async ({ page }) => {
  test.skip(!android(), 'share targets are an Android feature');
  await asInstalledApp(page);
  await app.signIn(page);
  await withServiceWorker(page);
  const asked = app.ai.requests.length;
  await shareFromAnotherApp(page, 'scan-picture.png', 'image/png');
  await expect(page.getByRole('heading', { name: 'Ready to check' })).toBeVisible({ timeout: 60_000 });
  const doc = (await documents())[0];
  expect(doc).toMatchObject({ filename: 'scan-picture.png', kind: 'imaging', status: 'review' });
  expect(app.ai.requests.length, 'nothing was asked of the AI').toBe(asked);
});

test('another website can\'t put a file in a record without a tap, and "Don\'t add it" forgets it', async ({ page, guard }) => {
  test.skip(!android(), 'share targets are an Android feature');
  // A page on another site (localhost is another site to 127.0.0.1), trying three ways.
  const evil: Server = createServer((req, res) => {
    const action = `${app.url}/share`;
    const file = `<input type="file" name="files"><script>
      const dt = new DataTransfer(); dt.items.add(new File(['%PDF-1.4 made-up'], 'not-yours.pdf', { type: 'application/pdf' }));
      document.querySelector('input').files = dt.files;</script>`;
    res.setHeader('Content-Type', 'text/html');
    if (req.url === '/frame') {
      res.end(`<form method="post" enctype="multipart/form-data" action="${action}" target="f">${file}</form><iframe name="f"></iframe>
        <script>document.forms[0].submit()</script>`);
    } else if (req.url === '/fetch') {
      res.end(`<script>const f = new FormData(); f.append('files', new File(['%PDF-1.4 made-up'], 'not-yours.pdf'));
        fetch('${app.url}/api/reports', { method: 'POST', body: f, credentials: 'include', mode: 'no-cors' }).then(() => document.title = 'sent');</script>`);
    } else {
      res.end(`<form method="post" enctype="multipart/form-data" action="${action}">${file}</form><script>document.forms[0].submit()</script>`);
    }
  });
  await new Promise<void>((ok) => evil.listen(0, '127.0.0.1', ok));
  const evilUrl = `http://localhost:${(evil.address() as AddressInfo).port}`;
  guard.allowed.push(/Refused to display|X-Frame-Options|frame-ancestors/);
  try {
    await asInstalledApp(page);
    await app.signIn(page);
    await withServiceWorker(page);
    const before = (await documents()).length;

    // 1. A form posted from the other site, in the installed app's window even: it asks.
    await page.goto(evilUrl);
    await page.waitForURL(/\/share$/);
    await expect(page.getByRole('heading', { name: 'Add to TabberHealth?' })).toBeVisible();
    await expect(page.getByText('not-yours.pdf')).toBeVisible();
    await press(page.getByRole('button', { name: 'Don’t add it' }));
    await expect(page.getByRole('heading', { name: 'Nothing to add' })).toBeVisible();
    expect(await waiting(page)).toBe(0);

    // 2. Into a hidden frame: the service worker leaves it alone, the server keeps nothing, the frame stays empty.
    await page.goto(`${evilUrl}/frame`);
    await page.waitForTimeout(1500);
    await withServiceWorker(page);
    expect(await waiting(page)).toBe(0);

    // 3. Straight at the API, with the session if it could: it can't.
    await page.goto(`${evilUrl}/fetch`);
    await expect(page).toHaveTitle('sent');
    expect((await documents()).length).toBe(before);
  } finally {
    evil.close();
  }
});

test('in an ordinary tab a shared file asks first, and again at the next open', async ({ page }) => {
  test.skip(!android(), 'share targets are an Android feature');
  await app.signIn(page);
  await withServiceWorker(page);
  const before = (await documents()).length;
  await shareFromAnotherApp(page, 'alex-lab-report.pdf');
  await expect(page.getByRole('heading', { name: 'Add to TabberHealth?' })).toBeVisible();
  expect(await waiting(page)).toBe(1);
  // Left unanswered, it's asked again the next time the app opens.
  await page.goto(`${app.url}/p/${sam}/labs`);
  await page.waitForURL(/\/share$/);
  await expect(page.getByRole('heading', { name: 'Add to TabberHealth?' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Don’t add it' }));
  await expect(page.getByRole('heading', { name: 'Nothing to add' })).toBeVisible();
  expect((await documents()).length).toBe(before);
});

test('signing out forgets a file still waiting on the phone', async ({ page }) => {
  test.skip(!chromium(), 'checked in Chromium, where the share target is');
  await app.signIn(page);
  await withServiceWorker(page);
  // As the service worker leaves one when TabberHealth can't be reached.
  await page.evaluate(async () => {
    const cache = await caches.open('tabberhealth-share');
    await cache.put('/share/pending/1-0', new Response('%PDF-1.4 made-up', { headers: { 'Content-Type': 'application/pdf', 'X-Filename': 'waiting.pdf' } }));
  });
  expect(await waiting(page)).toBe(1);
  await signOut(page);
  expect(await waiting(page), 'nothing left on a shared phone').toBe(0);
});

// ---------------------------------------------------------------- the service worker stays out of the way

test('the service worker keeps the app itself and never an API answer, and an update takes over', async ({ page }) => {
  test.skip(!chromium(), 'checked in Chromium, where the share target is');
  await app.signIn(page);
  await withServiceWorker(page);
  const fromWorker: string[] = [];
  page.on('response', (r) => {
    if (r.fromServiceWorker()) fromWorker.push(new URL(r.url()).pathname);
  });
  for (const sub of ['labs', 'records', 'more']) {
    await page.goto(`${app.url}/p/${sam}/${sub}`);
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  }
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  // The page itself comes from the server while it answers (the worker only passes it on), and its scripts
  // from what the worker keeps for no connection. Nothing of the record does.
  expect(fromWorker.filter((u) => u.startsWith('/api/')), 'every API answer from the network').toEqual([]);
  expect(fromWorker).toContain(`/p/${sam}/more`);
  const kept = await page.evaluate(async () => {
    const out: Record<string, string[]> = {};
    for (const k of await caches.keys()) out[k] = (await (await caches.open(k)).keys()).map((r) => new URL(r.url).pathname);
    return out;
  });
  const shell = Object.keys(kept).filter((k) => k.startsWith('tabberhealth-shell-'));
  expect(shell, 'one version of the app').toHaveLength(1);
  expect(kept[shell[0]]).toContain('/index.html');
  expect(kept[shell[0]].filter((u) => !u.startsWith('/assets/') && !/^\/[\w.-]+\.(html|svg|png|webmanifest)$/.test(u)), 'the app\'s own files and nothing else').toEqual([]);
  // Besides those, only shared files waiting. (The emergency cards kept for no connection are the page's, in
  // IndexedDB: 12-offline-card.)
  expect(Object.keys(kept).filter((k) => k !== 'tabberhealth-share' && !shell.includes(k))).toEqual([]);

  // A new version of the worker is picked up and takes over without a sign of it.
  await app.exec('sh', '-c', "echo '// a newer version' >> /app/backend/tabberhealth/web/sw.js");
  try {
    const swapped = await page.evaluate(async () => {
      const reg = (await navigator.serviceWorker.getRegistration())!;
      const changed = new Promise<boolean>((ok) => {
        navigator.serviceWorker.addEventListener('controllerchange', () => ok(true), { once: true });
        setTimeout(() => ok(false), 15_000);
      });
      await reg.update();
      return changed;
    });
    expect(swapped).toBe(true);
    await page.reload();
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  } finally {
    await app.exec('sed', '-i', '$d', '/app/backend/tabberhealth/web/sw.js');
  }
});

// ---------------------------------------------------------------- the iPhone's key

test('a key made in Settings adds a report, reads nothing, and stops when removed', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'You and display');
  const card = page.getByRole('region', { name: 'Add reports from your phone' });
  if (test.info().project.name !== 'iphone') {
    const summary = card.locator('summary', { hasText: 'On iPhone' });
    await summary.evaluate((el) => el.scrollIntoView({ block: 'center' })); // clear of the tab bar
    await press(summary);
  }
  await card.getByRole('textbox', { name: 'Name' }).fill('Sam’s test phone');
  await press(card.getByRole('button', { name: 'Make a key for this phone' }));
  await expect(card.getByText('Copy these into the Shortcut now: the key isn’t shown again.')).toBeVisible();
  const address = (await card.locator('code').filter({ hasText: '/api/phone/reports' }).innerText()).trim();
  const header = (await card.locator('code').filter({ hasText: /^Bearer thp_/ }).innerText()).trim();
  expect(address).toBe(`${app.url}/api/phone/reports`);

  // What the Shortcut does: no cookies, only the key.
  const shortcut = await request.newContext();
  const send = (auth: string | null, file = 'sam-lab-report.pdf', buffer?: Buffer) =>
    shortcut.post(address, {
      headers: auth ? { Authorization: auth } : {},
      multipart: { files: { name: file, mimeType: 'application/pdf', buffer: buffer ?? readFileSync(fixture(file)) } },
    });
  try {
    const before = (await documents()).length;
    const ok = await send(header, 'alex-lab-report.pdf');
    expect(ok.status()).toBe(200);
    expect(ok.headers()['content-type']).toMatch(/^text\/plain/);
    expect(await ok.text()).toBe('TabberHealth has it. Today will show anything to check.');
    const doc = (await documents())[0];
    expect(doc).toMatchObject({ filename: 'alex-lab-report.pdf', source: 'phone' });
    const api = await app.as();
    // Alex isn't in this family, so it waits on Sam's record for someone to say whose it is.
    expect((await readReport(api, doc.id)).status).toBe('review');
    await api.dispose();

    // The same file again: the same answer, so a lost key can't ask what's on record.
    expect(await (await send(header, 'alex-lab-report.pdf')).text()).toBe(await ok.text());
    expect((await documents()).length).toBe(before + 1);

    // It reads nothing.
    for (const path of ['/api/me', '/api/review', `/api/people/${sam}/documents`, '/api/phone-keys']) {
      expect((await shortcut.get(`${app.url}${path}`, { headers: { Authorization: header } })).status(), path).toBe(401);
    }
    // A wrong key, or none, and a file too big for a phone's key.
    expect((await send('Bearer thp_not-a-real-key')).status()).toBe(401);
    expect(await (await send(null)).text()).toContain('doesn’t know this phone');
    const big = await send(header, 'big.pdf', Buffer.concat([Buffer.from('%PDF-1.4\n'), Buffer.alloc(51_000_000, 32)])).catch((e: Error) => e);
    expect(big instanceof Error ? big.message : big.status(), 'refused, by its size').toEqual(big instanceof Error ? expect.stringMatching(/ECONNRESET|EPIPE|socket hang up/) : 413);
    expect((await documents()).length).toBe(before + 1);

    // Settings says when it was used; removing it stops it.
    await page.reload();
    const row = page.getByRole('region', { name: 'Add reports from your phone' }).getByRole('listitem').filter({ hasText: 'Sam’s test phone' });
    await expect(row.getByText(/^Last used/)).toBeVisible();
    page.once('dialog', (d) => void d.accept());
    await press(row.getByRole('button', { name: 'Remove' }));
    await expect(row).toHaveCount(0);
    const after = await send(header, 'sam-lab-report.pdf');
    expect(after.status()).toBe(401);
    expect((await documents()).length).toBe(before + 1);
  } finally {
    await shortcut.dispose();
  }
});

test('a view-only account is offered no key, and can\'t make one', async ({ anotherSession }) => {
  const page = await anotherSession();
  await app.signIn(page, VIEWER);
  await page.goto(`${app.url}/settings/display`);
  await expect(page.getByRole('heading', { name: 'You and display', level: 2 })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Add reports from your phone' })).toHaveCount(0);
  expect((await page.request.post(`${app.url}/api/phone-keys`, { data: {} })).status()).toBe(403);
});

// ---------------------------------------------------------------- photographing a paper report

/** The camera, showing a made-up page lying on a desk: a canvas stream stands in for the phone's camera. */
async function cameraShowing(page: Page, file: string) {
  await page.addInitScript((b64: string) => {
    const getUserMedia = async () => {
      const img = new Image();
      img.src = `data:image/png;base64,${b64}`;
      await img.decode();
      const c = document.createElement('canvas');
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      const ctx = c.getContext('2d')!;
      const draw = () => ctx.drawImage(img, 0, 0);
      draw();
      setInterval(draw, 100);
      return c.captureStream(10);
    };
    Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia }, configurable: true });
  }, readFileSync(fixture(file)).toString('base64'));
}

test('photograph a report: the page is found, cropped, made into a PDF and read', async ({ page }) => {
  await cameraShowing(page, 'sam-lab-report-photo.png');
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/upload`);
  await expect(page.getByRole('heading', { name: 'Add a report', level: 1 })).toBeVisible();
  // Told when it's ready if the app has gone to the background: as if allowed, and what it says is recorded here.
  await page.evaluate(() => {
    (window as unknown as { told: unknown[] }).told = [];
    if ('Notification' in window) Object.defineProperty(Notification, 'permission', { get: () => 'granted', configurable: true });
    ServiceWorkerRegistration.prototype.showNotification = async function (title: string, options?: NotificationOptions) {
      (window as unknown as { told: unknown[] }).told.push({ title, body: options?.body });
    };
  });
  const before = (await documents()).length;

  await press(page.getByRole('button', { name: /Photograph a report/ }));
  const cam = page.getByRole('dialog', { name: 'Photograph a report' });
  await expect(cam).toBeVisible();
  const shutter = cam.getByRole('button', { name: 'Photograph page 1' });
  await expect(shutter).toBeEnabled();
  await press(shutter);
  const thumb = cam.getByRole('button', { name: 'Page 1: adjust or remove' });
  await expect(thumb).toBeEnabled();

  // It found the page: "Whole photo" is there to undo the crop.
  await press(thumb);
  const editor = cam.getByRole('dialog', { name: 'Adjust page 1' });
  await expect(editor.getByRole('button', { name: 'Whole photo' })).toBeEnabled();
  await press(editor.getByRole('button', { name: 'Use this' }));
  await expect(editor).toHaveCount(0);

  // As if the phone moved on to another app as soon as it was sent.
  if (chromium()) await page.evaluate(() => Object.defineProperty(document, 'visibilityState', { get: () => 'hidden', configurable: true }));
  await press(cam.getByRole('button', { name: 'Add 1 page' }));
  await toast(page, 'Added. It’s being read now.');
  await expect(cam).toHaveCount(0);

  // "Reading…" on every screen, then the count, with a badge on Today on a phone.
  await expect(page.getByRole('status').filter({ hasText: /Reading|ready to review/ }).first()).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: /\d+ values? ready to review/ })).toBeVisible({ timeout: 60_000 });
  if (isPhone()) await expect(page.getByRole('navigation', { name: 'Sections' }).getByLabel(/\d+ to review/)).toBeVisible();

  const docs = await documents();
  expect(docs.length).toBe(before + 1);
  expect(docs[0]).toMatchObject({ source: 'camera', mime: 'application/pdf', pages: 1, kind: 'lab', status: 'review' });
  expect(docs[0].filename).toMatch(/^Photographed \d{4}-\d\d-\d\d \(1 page\)\.pdf$/);

  if (chromium()) {
    // A count for the lock screen, and nothing about whose or what.
    const told = await page.evaluate(() => (window as unknown as { told: { title: string; body: string }[] }).told);
    expect(told).toEqual([{ title: 'TabberHealth', body: expect.stringMatching(/^\d+ values? ready to review$/) }]);
  }
});

test('a photo with no clear page is kept whole, and a page can be removed', async ({ page }) => {
  await cameraShowing(page, 'scan-picture.png');
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/upload`);
  await press(page.getByRole('button', { name: /Photograph a report/ }));
  const cam = page.getByRole('dialog', { name: 'Photograph a report' });
  await press(cam.getByRole('button', { name: 'Photograph page 1' }));
  await press(cam.getByRole('button', { name: 'Page 1: adjust or remove' }));
  const editor = cam.getByRole('dialog', { name: 'Adjust page 1' });
  // Nothing to undo: it wasn't sure, so it kept everything.
  await expect(editor.getByRole('button', { name: 'Whole photo' })).toBeDisabled();
  await press(editor.getByRole('button', { name: 'Remove' }));
  await expect(cam.getByRole('button', { name: /^Page 1/ })).toHaveCount(0);
  await press(cam.getByRole('button', { name: 'Close' }));
  await expect(cam).toHaveCount(0);
});

test('with no camera on the page, the phone\'s own camera is used, one photo a page', async ({ page }) => {
  await page.addInitScript(() => {
    const getUserMedia = async () => {
      throw new DOMException('no camera here', 'NotAllowedError');
    };
    Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia }, configurable: true });
  });
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/upload`);
  await press(page.getByRole('button', { name: /Photograph a report/ }));
  const cam = page.getByRole('dialog', { name: 'Photograph a report' });
  const chooser = page.waitForEvent('filechooser');
  await press(cam.getByRole('button', { name: 'Open the camera' }));
  await (await chooser).setFiles(fixture('sam-lab-report-photo.png'));
  await expect(cam.getByRole('button', { name: 'Page 1: adjust or remove' })).toBeEnabled();
  await expect(cam.getByRole('button', { name: 'Photograph the next page' })).toBeVisible();
  page.once('dialog', (d) => void d.accept()); // "Discard 1 page?"
  await press(cam.getByRole('button', { name: 'Close' }));
  await expect(cam).toHaveCount(0);
});

test('signed out, the share page is behind sign-in like everything else', async ({ page }) => {
  await page.goto(`${app.url}/share`);
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  expect(ADMIN.email).toBeTruthy();
});
