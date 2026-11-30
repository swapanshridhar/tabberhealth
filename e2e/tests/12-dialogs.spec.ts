// A form in a dialog isn't lost to a stray tap. On a phone the dialog is a sheet with a strip of page above it, and
// a tap there closed a half-filled form, photos and all (found by hand, adding an insurance card). Untouched, a tap
// beside it still closes it; once something is typed or chosen, only Close or Cancel do.
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { chooseFiles, dialog, isPhone, press } from '../lib/ui.js';

let sam = '';
const app = useApp('dialogs', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.put('/api/settings/sections', { data: { paperwork: true } }));
  await api.dispose();
});

/** A tap on the page beside the dialog: the top-left corner, above a phone's sheet and outside a computer's box. */
async function tapBeside(page: Page) {
  if (isPhone()) await page.touchscreen.tap(6, 6);
  else await page.mouse.click(6, 6);
}

test('untouched, a tap beside the dialog closes it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/paperwork?add=1`);
  await expect(dialog(page, 'Add paperwork')).toBeVisible();
  await tapBeside(page);
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);
});

test('once something is typed or chosen, a tap beside it keeps it, and Cancel still closes it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/paperwork?add=1`);
  const d = dialog(page, 'Add paperwork');
  await chooseFiles(page, d, 'insurance-card-front.png');
  await tapBeside(page);
  await expect(d, 'a chosen photo is kept').toBeVisible();
  await expect(d.getByRole('list', { name: 'Files to add' }).getByRole('listitem')).toHaveCount(1);
  await d.getByRole('textbox', { name: 'Title' }).fill('Example Health card');
  await tapBeside(page);
  await expect(d).toBeVisible();
  await expect(d.getByRole('textbox', { name: 'Title' })).toHaveValue('Example Health card');
  await press(d.getByRole('button', { name: 'Cancel' }));
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);
  // Opened again, it starts untouched.
  await press(page.getByRole('button', { name: 'Add paperwork' }).first());
  await expect(dialog(page, 'Add paperwork').getByRole('textbox', { name: 'Title' })).toHaveValue('');
  await tapBeside(page);
  await expect(dialog(page, 'Add paperwork')).toHaveCount(0);
});
