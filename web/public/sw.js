// TabberHealth's service worker does four small things:
//  1. Keeps the app itself (its page, scripts, styles, fonts and icons) so the emergency card opens with no
//     connection. Never an API answer: every request for the record goes to the network untouched, and the
//     cards kept for no connection are put away by the page itself (src/lib/offline.ts), not here.
//  2. Android's share sheet posts files to /share: keep them until the page sends them.
//  3. If the server can't be reached (away from home), say whether a file is safe on this phone.
//  4. Open the right page when a "ready to review" notification is tapped.
//
// Any website can post a form to /share as well. So the page sends a file without
// asking only in the installed app's own window, and never one that came from
// another site, as far as the browser says (see Share.tsx). Signing out deletes
// whatever is still waiting.
//
// Updates: the page itself always comes from the server while it answers, so a new version shows at the next
// open and nobody is left on an old one. The kept copy is only for when the server can't be reached. A new
// worker takes over at once, keeps the new version's files and deletes the old ones.

const SHARED = 'tabberhealth-share';
const MAX_FILES = 10;
const MAX_SIZE = 200 * 1000 * 1000; // what the server takes
const REPORT = /\.(pdf|jpe?g|png|webp|heic|heif)$/i;

// The app's files, written in by web/scripts/sw-shell.mjs when the app is built: { version, files }. Null while
// developing (vite serves this file as it is), and then nothing is kept.
const SHELL = /* shell */ null;
const SHELL_CACHE = SHELL ? `tabberhealth-shell-${SHELL.version}` : '';
const SHELL_FILES = new Set(SHELL ? SHELL.files : []);
// How long a page waits for the server before opening the kept app. Away from home a server on the home
// network often doesn't refuse, it just never answers.
const PATIENCE = 4000;

self.addEventListener('install', (e) => {
  self.skipWaiting();
  // From the server, not the browser's cache, so the files kept are this version's. If any is missing the
  // install fails, the worker before stays, and the browser tries again at the next open.
  if (SHELL) e.waitUntil(caches.open(SHELL_CACHE).then((c) => c.addAll(SHELL.files.map((f) => new Request(f, { cache: 'reload' })))));
});

self.addEventListener('activate', (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys()) if (k.startsWith('tabberhealth-shell-') && k !== SHELL_CACHE) await caches.delete(k);
      await self.clients.claim();
    })(),
  ),
);

self.addEventListener('fetch', (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // only the share page opened as a page: not in a frame, not fetched by a script
  if (url.pathname === '/share' && req.mode === 'navigate' && req.destination === 'document') {
    if (req.method === 'POST') e.respondWith(keepShared(req));
    else if (req.method === 'GET') e.respondWith(fetch(req).catch(savedPage));
    return;
  }
  if (!SHELL || req.method !== 'GET' || url.pathname.startsWith('/api/') || url.pathname.startsWith('/mcp')) return;
  if (req.mode === 'navigate' && req.destination === 'document') {
    // a page of the app, not a file such as /licenses.txt
    if (!/\.[a-z0-9]+$/i.test(url.pathname)) e.respondWith(appPage(req));
    return;
  }
  if (SHELL_FILES.has(url.pathname) || url.pathname.startsWith('/assets/')) e.respondWith(appFile(req, url));
});

/** The server's page while it answers; the kept one when it can't be reached, or answers that it's down. */
async function appPage(req) {
  const live = fetch(req);
  live.catch(() => undefined); // answered by the kept page already, if it comes to that
  const kept = () => caches.match('/index.html', { cacheName: SHELL_CACHE });
  const late = new Promise((ok) => setTimeout(() => ok('late'), PATIENCE));
  try {
    const first = await Promise.race([live, late]);
    if (first !== 'late' && ![502, 503, 504].includes(first.status)) return first;
    const page = await kept();
    if (page) return page;
    return first === 'late' ? await live : first;
  } catch {
    const page = await kept();
    if (page) return page;
    throw new TypeError('TabberHealth can’t be reached');
  }
}

/** Scripts, styles and fonts have their version in their name, so a kept one is never out of date. */
async function appFile(req, url) {
  const cache = await caches.open(SHELL_CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  // a newer page's files, fetched before its worker has kept them
  if (res.ok && res.type === 'basic' && url.pathname.startsWith('/assets/')) await cache.put(req, res.clone()).catch(() => undefined);
  return res;
}

async function keepShared(request) {
  try {
    const form = await request.formData();
    const files = form
      .getAll('files')
      .filter((f) => f instanceof File && f.size > 0 && f.size <= MAX_SIZE && (f.type === 'application/pdf' || f.type.startsWith('image/') || REPORT.test(f.name)))
      .slice(0, MAX_FILES);
    if (!files.length) return Response.redirect('/share?nofile=1', 303);
    // The share sheet sends no referrer. A page on another site usually does, unless it chose not to.
    const from = request.referrer ? new URL(request.referrer).origin : '';
    const elsewhere = from && from !== self.location.origin ? '1' : '';
    const cache = await caches.open(SHARED);
    const batch = Date.now();
    await Promise.all(
      files.map((f, i) =>
        cache.put(
          `/share/pending/${batch}-${i}`,
          new Response(f, {
            headers: { 'Content-Type': f.type || 'application/octet-stream', 'X-Filename': encodeURIComponent(f.name || 'file'), 'X-Elsewhere': elsewhere },
          }),
        ),
      ),
    );
    return Response.redirect('/share', 303);
  } catch {
    return Response.redirect('/share?lost=1', 303);
  }
}

async function savedPage() {
  let waiting = false;
  try {
    waiting = (await (await caches.open(SHARED)).keys()).length > 0;
  } catch {
    /* storage may be blocked */
  }
  const say = waiting
    ? '<h1>Saved on this phone</h1><p>TabberHealth can’t be reached from here. Your report is kept on this phone, and it will be added the next time you open TabberHealth at home.</p>'
    : '<h1>TabberHealth can’t be reached</h1><p>Open it again when you’re at home, or on the network it’s on.</p>';
  const html = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>TabberHealth</title><style>:root{color-scheme:light dark}body{font:17px/1.5 system-ui,sans-serif;margin:0;min-height:100dvh;display:grid;place-items:center;padding:24px;box-sizing:border-box}main{max-width:26em}h1{font-size:22px;margin:0 0 8px}</style>
<main>${say}</main></html>`;
  return new Response(html, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const asked = e.notification.data?.url;
  const to = typeof asked === 'string' && asked.startsWith('/') && !asked.startsWith('//') ? asked : '/review';
  e.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (open) => {
      if (!open.length) return self.clients.openWindow(to);
      const win = await open[0].focus();
      return win.navigate(to).catch(() => self.clients.openWindow(to));
    }),
  );
});
