// Shared helpers for recording TabberHealth screencasts: captions, natural typing, and marks for the
// waits that are sped up afterwards (ffmpeg).
import { chromium } from 'playwright';

const CAPTION_CSS = `
#kc-cap{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;max-width:80%;
 background:rgba(17,19,28,.88);color:#fff;font:600 22px/1.35 Inter,system-ui,sans-serif;padding:12px 22px;border-radius:14px;
 box-shadow:0 8px 30px rgba(0,0,0,.25);text-align:center;transition:opacity .25s;pointer-events:none}
#kc-cap:empty{opacity:0}
#kc-cursor{position:fixed;z-index:99998;width:22px;height:22px;border-radius:50%;background:rgba(79,70,229,.35);
 border:2px solid rgba(79,70,229,.9);transform:translate(-50%,-50%);pointer-events:none;transition:left .25s,top .25s}`;

export async function start(out, { width = 1440, height = 900, colorScheme = 'light', zoom = 1 } = {}) {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width, height }, deviceScaleFactor: 1, colorScheme,
    recordVideo: { dir: out, size: { width, height } },
  });
  await context.addInitScript(([css, zoom]) => {
    const add = () => {
      if (zoom !== 1) document.documentElement.style.zoom = String(zoom);
      if (document.getElementById('kc-cap')) return;
      const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
      const c = document.createElement('div'); c.id = 'kc-cap'; c.textContent = sessionStorage.getItem('kc-cap') || '';
      document.body.appendChild(c);
      const k = document.createElement('div'); k.id = 'kc-cursor'; k.style.left = '-50px'; k.style.top = '-50px';
      document.body.appendChild(k);
      document.addEventListener('mousemove', (e) => { k.style.left = e.clientX / zoom + 'px'; k.style.top = e.clientY / zoom + 'px'; }, true);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
  }, [CAPTION_CSS, zoom]);
  const page = await context.newPage();
  const t0 = Date.now();
  const marks = [];
  const api = {
    page, context, browser, marks,
    now: () => (Date.now() - t0) / 1000,
    async caption(text) {
      await page.evaluate((t) => {
        sessionStorage.setItem('kc-cap', t);
        const c = document.getElementById('kc-cap'); if (c) c.textContent = t;
      }, text).catch(() => {});
    },
    async click(locator, pause = 700) {
      await locator.scrollIntoViewIfNeeded();
      const b = await locator.boundingBox();
      if (b) await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 12 });
      await page.waitForTimeout(250);
      await locator.click();
      await page.waitForTimeout(pause);
    },
    async type(locator, text, delay = 55) {
      await api.click(locator, 150);
      await locator.pressSequentially(text, { delay });
      await page.waitForTimeout(250);
    },
    // A wait to be sped up afterwards.
    async fast(fn, speed = 6) {
      const a = api.now(); await fn(); const b = api.now(); marks.push({ a, b, speed });
    },
    async finish(name) {
      await page.waitForTimeout(600);
      const video = page.video();
      await context.close(); await browser.close();
      const path = await video.path();
      const { renameSync, writeFileSync } = await import('node:fs');
      renameSync(path, `${out}/${name}.webm`);
      writeFileSync(`${out}/${name}.marks.json`, JSON.stringify(marks));
    },
  };
  return api;
}
