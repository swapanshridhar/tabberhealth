// The shared test: a run fails on an uncaught page error, a console error, or any 5xx from the app.
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { test as base, expect, type Browser, type BrowserContext, type ConsoleMessage, type Locator, type Page, type TestInfo } from '@playwright/test';
import { App, type StartOptions } from './app.js';

export { expect };
export type { Page, Locator };

// A lazy chunk whose load was cut off by the page going away. Only a problem if the page stayed.
const CUT_OFF = /Unable to preload CSS|Importing a module script failed|error loading dynamically imported module|due to access control checks|Load failed/i;

export class Guard {
  problems: string[] = [];
  /** A console error matching one of these was expected by the test. */
  allowed: RegExp[] = [];
  private cutOff = new Map<Page, { at: number; text: string }[]>();

  /** Called when the test ends: what wasn't explained by a navigation. */
  all(): string[] {
    return [...this.problems, ...[...this.cutOff.values()].flat().map((x) => x.text)];
  }

  private note(p: Page, raw: string, text: string): void {
    if (!CUT_OFF.test(raw)) {
      this.problems.push(text);
      return;
    }
    this.cutOff.set(p, [...(this.cutOff.get(p) ?? []), { at: Date.now(), text }]);
  }

  watch(context: BrowserContext): void {
    context.on('page', (p) => this.page(p));
    context.pages().forEach((p) => this.page(p));
    // 5xx from the app itself, including requests made through page.request.
    context.on('response', (r) => {
      const missing = (r.status() === 404 || r.status() === 405) && r.url().includes('/api/');
      if ((r.status() >= 500 || missing) && !this.isAllowed(`${r.status()} ${r.url()}`)) this.problems.push(`${r.status()} from ${r.request().method()} ${r.url()}`);
    });
  }

  private page(p: Page): void {
    p.on('pageerror', (e) => {
      if (!this.isAllowed(e.message)) this.note(p, e.message, `uncaught error on ${p.url()}: ${e.message}`);
    });
    p.on('console', (m) => this.console(m, p));
    p.on('framenavigated', (f) => {
      if (f !== p.mainFrame()) return;
      const left = (this.cutOff.get(p) ?? []).filter((x) => Date.now() - x.at > 2000);
      this.cutOff.set(p, left);
    });
  }

  private console(m: ConsoleMessage, p: Page): void {
    if (m.type() !== 'error') return;
    const text = m.text();
    const url = m.location().url ?? '';
    // A browser logs every 4xx from fetch as an error. Refusals from the API are how a wrong password or a
    // viewer's limits show up: tests check those on screen. A 4xx for anything else is a missing file, and a
    // 404 or 405 from the API is the app calling something that isn't there, which watch() catches.
    if (/status of 4\d\d/.test(text) && /\/api\//.test(url)) return;
    if (this.isAllowed(text)) return;
    this.note(p, text, `console error on ${p.url()}: ${text}${url ? ` (${url})` : ''}`);
  }

  private isAllowed(s: string): boolean {
    return this.allowed.some((a) => a.test(s));
  }
}

// The machine's own network changed under the browser: Chromium on Linux drops whatever a page is loading when a
// network link comes or goes, and each spec's container adds one. Nothing the app does causes it. playwright.config.ts
// allows retries only for this. A test that failed with it marks its spec file and screen (a serial spec's
// retry runs the whole file again); a test that failed for any other reason marks itself, and its retry fails at
// once, so no other flake can pass on a second go.
const NETWORK_CHANGED = /ERR_NETWORK_CHANGED/;
const MARKS = (info: TestInfo) => join(info.project.outputDir, '.retry-marks');
const safe = (s: string) => s.replace(/[^\w.-]+/g, '_');
const changedMark = (info: TestInfo) => join(MARKS(info), `network-${info.project.name}-${safe(info.file)}`);
const flakeMark = (info: TestInfo) => join(MARKS(info), `flake-${info.project.name}-${safe(info.testId)}`);

interface Fixtures {
  guard: Guard;
  /** Another person at another device: a new browser context, watched like the first. */
  anotherSession: () => Promise<Page>;
}

export const test = base.extend<Fixtures>({
  timezoneId: 'UTC', // the container's: a household's browser and server agree
  guard: [
    async ({ context }, use, info) => {
      if (info.retry > 0 && existsSync(flakeMark(info))) {
        throw new Error('A retry is only for the machine\'s network changing under the browser, and that wasn\'t why this failed: it is a real flake.');
      }
      // Run again only because another test in this serial file failed, for some other reason: it isn't blamed for that.
      info.skip(info.retry > 0 && !existsSync(changedMark(info)), 'No second go: another test in this file failed, and not because of the network');
      const g = new Guard();
      g.watch(context);
      await use(g);
      const errors = g.all();
      if (errors.length || info.status !== info.expectedStatus) {
        mkdirSync(MARKS(info), { recursive: true });
        writeFileSync(errors.some((e) => NETWORK_CHANGED.test(e)) ? changedMark(info) : flakeMark(info), errors.join('\n'));
      }
      expect(errors, 'errors seen in the browser or from the app').toEqual([]);
    },
    { auto: true },
  ],
  anotherSession: async ({ browser, guard }, use) => {
    const open: BrowserContext[] = [];
    await use(async () => {
      const c = await (browser as Browser).newContext();
      open.push(c);
      guard.watch(c);
      return c.newPage();
    });
    await Promise.all(open.map((c) => c.close()));
  },
});

/** One container for a spec file: fresh, started in beforeAll, removed afterAll. `opts` says how to start it, if not as usual. */
export function useApp(label: string, after?: (app: App) => Promise<void>, opts?: () => Promise<StartOptions>): App {
  const app = new AppHandle(label, opts);
  test.beforeAll(async () => {
    test.setTimeout(240_000);
    await app.begin();
    if (after) await after(app.current);
  });
  test.afterAll(async () => {
    await app.end();
  });
  return app.proxy;
}

class AppHandle {
  current!: App;
  proxy: App;
  constructor(
    private label: string,
    private opts?: () => Promise<StartOptions>,
  ) {
    this.proxy = new Proxy({} as App, {
      get: (_t, k) => {
        const v = Reflect.get(this.current, k);
        return typeof v === 'function' ? v.bind(this.current) : v;
      },
    });
  }
  async begin() {
    this.current = new App(`${this.label}-${test.info().project.name}`);
    await this.current.start(undefined, await this.opts?.());
  }
  async end() {
    await this.current?.stop();
  }
}
