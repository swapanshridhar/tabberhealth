// Files waiting on this phone: put there by the service worker when Android's
// share sheet hands them over (public/sw.js), or by the camera screen when the
// server can't be reached. They leave as soon as TabberHealth has them, or when
// someone signs out.

const SHARED = 'tabberhealth-share';

export function registerServiceWorker() {
  if (!('serviceWorker' in navigator)) return; // only on https (or localhost)
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}

export interface WaitingFile {
  key: string;
  file: File;
  /** posted to /share by a page on another site, as far as the browser said */
  elsewhere: boolean;
}

export async function waitingFiles(): Promise<WaitingFile[]> {
  if (!('caches' in window)) return [];
  try {
    const cache = await caches.open(SHARED);
    const out: WaitingFile[] = [];
    for (const req of await cache.keys()) {
      const res = await cache.match(req);
      if (!res) continue;
      const blob = await res.blob();
      let name = 'file';
      try {
        name = decodeURIComponent(res.headers.get('X-Filename') ?? 'file');
      } catch {
        /* a name that isn't one */
      }
      out.push({ key: req.url, file: new File([blob], name, { type: blob.type }), elsewhere: !!res.headers.get('X-Elsewhere') });
    }
    return out;
  } catch {
    return []; // storage may be blocked
  }
}

export async function anyWaiting(): Promise<boolean> {
  if (!('caches' in window)) return false;
  try {
    return (await caches.has(SHARED)) && (await (await caches.open(SHARED)).keys()).length > 0;
  } catch {
    return false;
  }
}

export async function forgetWaiting(keys?: string[]): Promise<void> {
  if (!('caches' in window)) return;
  try {
    if (!keys) {
      await caches.delete(SHARED);
      return;
    }
    const cache = await caches.open(SHARED);
    await Promise.all(keys.map((k) => cache.delete(k)));
  } catch {
    /* nothing more to do */
  }
}

/** Keep a file on this phone for next time; false if this browser can't. */
export async function keepForLater(file: File): Promise<boolean> {
  if (!('caches' in window)) return false;
  try {
    const cache = await caches.open(SHARED);
    await cache.put(
      `/share/pending/${Date.now()}-0`,
      new Response(file, { headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) } }),
    );
    return true;
  } catch {
    return false;
  }
}
