// How a person gets around: the sidebar on a computer, the tab bar and More on a phone.
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Locator, type Page } from './test.js';
import { ADMIN, type Account } from './app.js';

const here = dirname(fileURLToPath(import.meta.url));
export const fixture = (name: string) => join(here, '..', 'fixtures', name);

export const isPhone = () => !!test.info().project.use.hasTouch;

/** A tap on a phone, a click otherwise. */
export async function press(l: Locator): Promise<void> {
  if (isPhone()) await l.tap();
  else await l.click();
}

/** Fill the sign-in form. */
export async function fillSignIn(page: Page, account: Account = ADMIN): Promise<void> {
  await page.getByRole('textbox', { name: 'Email' }).fill(account.email);
  await page.getByRole('textbox', { name: /^Password/ }).fill(account.password);
  await press(page.getByRole('button', { name: 'Sign in' }));
}

/** Sections reachable from anywhere. On a phone some are behind More. */
const ON_TAB_BAR = new Set(['Today', 'Labs', 'Ask', 'More']);

export async function go(page: Page, section: string): Promise<void> {
  if (!isPhone()) {
    await press(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: section, exact: false }).first());
  } else if (ON_TAB_BAR.has(section)) {
    await press(page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name: section }));
  } else {
    await press(page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name: 'More' }));
    await press(page.getByRole('navigation', { name: 'More sections' }).getByRole('link', { name: new RegExp(`^${section}`) }));
  }
}

/** Open the account menu, wherever it lives on this screen. */
export async function openAccountMenu(page: Page): Promise<void> {
  if (isPhone()) await go(page, 'More');
  await press(page.locator('.account-btn:visible'));
  await expect(page.getByRole('menu')).toBeVisible();
}

export async function signOut(page: Page): Promise<void> {
  await openAccountMenu(page);
  const reloaded = page.waitForEvent('load'); // signing out reloads the page, so nothing of the record stays in memory
  // A click, not a tap: in Playwright's WebKit a tap that starts a location.reload() loses the load event.
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await reloaded;
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
}

export async function goSettings(page: Page, tab?: string): Promise<void> {
  if (isPhone()) {
    await go(page, 'More');
    await press(page.getByRole('navigation', { name: 'More sections' }).getByRole('link', { name: 'Settings' }));
  } else {
    await openAccountMenu(page);
    await press(page.getByRole('menuitem', { name: 'Settings' }));
  }
  await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible();
  if (tab) await press(page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: tab, exact: true }));
}

/** Choose files through the real file picker of the upload sheet. */
export async function chooseFiles(page: Page, within: Locator, ...files: (string | { name: string; mimeType: string; buffer: Buffer })[]): Promise<void> {
  const chooser = page.waitForEvent('filechooser');
  await press(within.getByRole('button', { name: 'Choose files' }));
  await (await chooser).setFiles(files.map((f) => (typeof f === 'string' ? fixture(f) : f)) as string[]);
}

/** The upload sheet is open: add one file and wait for its result to be ready. */
export const dialog = (page: Page, name: string | RegExp) => page.getByRole('dialog', { name });

export async function toast(page: Page, text: string | RegExp): Promise<void> {
  await expect(page.getByText(text).first()).toBeVisible();
}
