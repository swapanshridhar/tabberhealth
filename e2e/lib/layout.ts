// What makes a screen usable on a phone, measured in the browser rather than looked at.
import { expect, test, type Locator, type Page } from './test.js';

const PHONE_WIDTH = 768;
const MIN_FIELD_PX = 16; // iPhone Safari zooms the page when a smaller field is tapped
const MIN_TAP_PX = 40;

/** Primary controls: what a person has to hit on a phone to get anything done. */
const PRIMARY = [
  '.btn-primary', '.btn-dark', '.btn-danger', '.btn-ok', '.taken-btn', '.person-btn', '.tabbar a', '.tabbar button',
  '.dialog-foot .btn', '.dialog-head .icon-btn', '.simple-tabs a', '.simple-footer .btn', '.account-btn', '.send',
].join(',');

export interface Measure {
  width: number;
  sideways: number;
  pastEdge: string[];
  smallFields: string[];
  smallTargets: string[];
}

export async function measure(page: Page): Promise<Measure> {
  return page.evaluate(
    ([PRIMARY, MIN_FIELD_PX, MIN_TAP_PX, PHONE_WIDTH]) => {
      const vw = document.documentElement.clientWidth;
      const vh = window.innerHeight;
      const say = (el: Element) => {
        const id = el.id ? `#${el.id}` : '';
        const cls = typeof el.className === 'string' && el.className ? `.${el.className.trim().split(/\s+/).slice(0, 3).join('.')}` : '';
        const text = ((el as HTMLElement).innerText ?? '').trim().replace(/\s+/g, ' ').slice(0, 40);
        const label = el.getAttribute('aria-label') ?? (el as HTMLInputElement).placeholder ?? '';
        return `${el.tagName.toLowerCase()}${id}${cls}${text || label ? ` "${text || label}"` : ''}`;
      };
      const shown = (el: Element) => {
        const s = getComputedStyle(el);
        if (s.visibility === 'hidden' || s.display === 'none' || Number(s.opacity) === 0) return false;
        const r = el.getBoundingClientRect();
        if (r.width <= 1 || r.height <= 1) return false;
        return true;
      };
      const open = (document.querySelector('dialog[open]') as HTMLElement | null) ?? document.body;
      const hiddenByUs = (el: Element) => !!el.closest('.sr-only, .skip-link, .print-only, dialog:not([open])');
      const inScroller = (el: Element) => {
        for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
          const o = getComputedStyle(p).overflowX;
          if ((o === 'auto' || o === 'scroll') && p !== document.body) return true;
        }
        return false;
      };

      const pastEdge: string[] = [];
      for (const el of open.querySelectorAll('*')) {
        if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') continue;
        if (hiddenByUs(el) || !shown(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.right <= vw + 1 && r.left >= -1) continue;
        if (getComputedStyle(el).position === 'fixed' && r.left >= vw) continue; // parked off screen on purpose
        if (inScroller(el)) continue;
        // A parent already past the edge says enough.
        if (el.parentElement) {
          const pr = el.parentElement.getBoundingClientRect();
          if (pr.right > vw + 1 || pr.left < -1) continue;
        }
        pastEdge.push(`${say(el)} spans ${Math.round(r.left)}..${Math.round(r.right)} of ${vw}`);
      }

      const smallFields: string[] = [];
      const smallTargets: string[] = [];
      if (vw < PHONE_WIDTH) {
        for (const el of open.querySelectorAll('input, select, textarea')) {
          const t = (el as HTMLInputElement).type;
          if (['checkbox', 'radio', 'hidden', 'file', 'range'].includes(t)) continue;
          if (hiddenByUs(el) || !shown(el)) continue;
          const px = parseFloat(getComputedStyle(el).fontSize);
          if (px < MIN_FIELD_PX) smallFields.push(`${say(el)} is ${px}px`);
        }
        for (const el of open.querySelectorAll(PRIMARY)) {
          if (hiddenByUs(el) || !shown(el)) continue;
          const r = el.getBoundingClientRect();
          if (r.height < MIN_TAP_PX - 0.5 || r.width < MIN_TAP_PX - 0.5) smallTargets.push(`${say(el)} is ${Math.round(r.width)}x${Math.round(r.height)}`);
        }
      }
      void vh;
      return { width: vw, sideways: document.documentElement.scrollWidth - vw, pastEdge, smallFields, smallTargets };
    },
    [PRIMARY, MIN_FIELD_PX, MIN_TAP_PX, PHONE_WIDTH] as const,
  );
}

function expectClean(m: Measure, where: string, touch: boolean): void {
  expect.soft(m.sideways, `${where}: the page doesn't scroll sideways at ${m.width}px`).toBeLessThanOrEqual(1);
  expect.soft(m.pastEdge, `${where}: nothing past the screen's edge at ${m.width}px`).toEqual([]);
  expect.soft(m.smallFields, `${where}: fields are at least ${MIN_FIELD_PX}px at ${m.width}px`).toEqual([]);
  if (touch) expect.soft(m.smallTargets, `${where}: primary controls are at least ${MIN_TAP_PX}px at ${m.width}px`).toEqual([]);
}

async function settled(page: Page): Promise<void> {
  await page.waitForLoadState('networkidle');
  await expect(page.locator('[aria-busy="true"]:not(.btn)')).toHaveCount(0);
  await page.waitForTimeout(350); // entrance animations move things about
}

/** On screen, and the thing a tap at its middle would land on. */
export async function reachable(l: Locator, what: string): Promise<void> {
  const one = l.filter({ visible: true }).first();
  await expect.soft(one, `${what} is on screen`).toBeVisible();
  await one.click({ trial: true, timeout: 5000 }).catch((e: Error) => {
    expect.soft(e.message.split('\n')[0], `${what} can be reached`).toBe('');
  });
}

/**
 * The whole check, at this project's size and again at 320px. Nothing stays behind a fixed bar either: every
 * link or button in the page can be brought clear of the tab bar and the Ask bar.
 */
export async function checkLayout(page: Page, where: string, actions: [string, Locator][] = []): Promise<void> {
  const size = page.viewportSize()!;
  await settled(page);
  const touch = !!test.info().project.use.hasTouch;
  expectClean(await measure(page), where, touch);
  for (const [what, l] of actions) await reachable(l, `${where}: ${what}`);
  await expect.soft(await lastControlCovered(page), `${where}: the last control on the page isn't stuck under a fixed bar`).toBeNull();

  await page.setViewportSize({ width: 320, height: 568 });
  await settled(page);
  expectClean(await measure(page), where, touch);
  for (const [what, l] of actions) await reachable(l, `${where}: ${what} at 320px`);
  await page.setViewportSize(size);
}

/** Scrolled all the way down, is the lowest control still free to tap? */
async function lastControlCovered(page: Page): Promise<string | null> {
  return page.evaluate(() => {
    if (document.querySelector('dialog[open]')) return null;
    const main = document.querySelector('main');
    if (!main) return null;
    window.scrollTo(0, document.documentElement.scrollHeight);
    const all = [...main.querySelectorAll('a, button, summary, input, select, textarea')].filter((el) => {
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && !el.closest('.sr-only, .print-only') && s.position !== 'fixed';
    });
    const lowest = all.sort((a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom)[0];
    let out: string | null = null;
    if (lowest) {
      const r = lowest.getBoundingClientRect();
      const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (at && at !== lowest && !lowest.contains(at) && !at.contains(lowest) && at.closest('main') !== main) {
        out = `${lowest.tagName} "${(lowest as HTMLElement).innerText?.slice(0, 30)}" is under ${at.tagName}.${(at as HTMLElement).className}`;
      }
    }
    window.scrollTo(0, 0);
    return out;
  });
}
