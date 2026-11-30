// Scan images: a CD imported, its images looked at, someone else's held until someone chooses, and only looking for a viewer.
import { mkdirSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { ADMIN, App, BACKUP_PASSPHRASE, must } from '../lib/app.js';
import { dialog, fillSignIn, go, isPhone, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
let files: Record<string, Buffer> = {};
const VIEWER = { email: 'viewer@example.com', name: 'Robin', password: 'made-up-viewer-password' };

const app = useApp('scan-images', async (a) => {
  sam = (await a.setUp()).personId;
  files = await a.scanFiles('SAM');
  const api = await a.as();
  const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: VIEWER.name, password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
  await api.dispose();
});

const file = (name: string) => ({ name, mimeType: 'application/octet-stream', buffer: files[name] });

async function openRow(page: Page, name: RegExp) {
  await press(page.getByRole('button', { name }).first());
}

test('import a CD and other scan files; the summary says what was found and what was left out', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Tests and scans');
  await press(page.getByRole('button', { name: 'Import a CD' }).first());
  const d = dialog(page, 'Import scan images');
  await expect(d.getByText('no AI looks at them', { exact: false })).toBeVisible();
  const chooser = page.waitForEvent('filechooser');
  await press(d.getByRole('button', { name: 'Choose files' }));
  await (await chooser).setFiles(['cd.zip', 'us-clip.dcm', 'xray-jpeg', 'broken.dcm', 'someone-else.dcm'].map(file));
  await expect(d.getByText('5 files', { exact: true })).toBeVisible();
  await press(d.getByRole('button', { name: 'Import 5 files to Sam' }));

  const found = d.getByRole('list', { name: 'Scans found' });
  await expect(found).toBeVisible({ timeout: 60_000 });
  await expect(found.getByText(/^CT scan · chest · /)).toHaveCount(2); // the CD's, and the one with someone else's name
  await expect(found.getByText('1 series, 8 images', { exact: false })).toBeVisible();
  await expect(found.getByText(/^Ultrasound · abdomen/)).toBeVisible();
  await expect(found.getByText(/^X-ray · chest/)).toBeVisible();
  await expect(found.getByText('waiting: whose scan is this?', { exact: false })).toBeVisible();
  await expect(d.getByText('1 file looked like a scan but couldn’t be read, so it was left out.')).toBeVisible();
  await expect(d.getByText('had no pictures in it', { exact: false })).toBeVisible(); // the written report on the CD
  await expect(d.getByText('also a PDF on this disc', { exact: false })).toBeVisible();
  await press(d.getByRole('button', { name: 'Done' }));

  await expect(page.getByRole('button', { name: /^CT scan · chest/ })).toBeVisible();
  await expect(page.getByText('Whose scan is this?', { exact: true })).toBeVisible();
});

test('the same files again add nothing', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: 'Import a CD' }).first());
  const d = dialog(page, 'Import scan images');
  const chooser = page.waitForEvent('filechooser');
  await press(d.getByRole('button', { name: 'Choose files' }));
  await (await chooser).setFiles([file('cd.zip')]);
  await press(d.getByRole('button', { name: 'Import 1 file to Sam' }));
  await expect(d.getByText('already here: nothing added', { exact: false })).toBeVisible({ timeout: 60_000 });
  await press(d.getByRole('button', { name: 'Done' }));
  await expect(page.getByRole('button', { name: /^CT scan · chest/ })).toHaveCount(1);
});

test('someone else\'s scan waits, unopenable, until someone says whose it is', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  const needs = page.getByRole('region', { name: 'Needs you' });
  await expect(needs.getByText('EXAMPLE, PAT', { exact: false })).toBeVisible();
  await press(needs.getByRole('link', { name: 'Choose' }));
  await expect(page).toHaveURL(/\/imaging/);
  const held = page.getByRole('alert').filter({ hasText: 'Whose scan is this?' });
  await expect(held.getByText('The files are for “EXAMPLE, PAT”', { exact: false })).toBeVisible();
  await expect(held.getByText('Nobody can open these images until you choose.')).toBeVisible();
  await press(held.getByRole('button', { name: 'It’s Sam’s' }));
  await toast(page, 'Added to the scans');
  await expect(page.getByText('Whose scan is this?', { exact: true })).toHaveCount(0);
  await expect(page.getByText('waiting: whose scan is this?', { exact: false }), 'the summary of the import follows').toHaveCount(0);
  await expect(page.getByRole('button', { name: /^CT scan · chest/ })).toHaveCount(2);
});

test('look through a CT: page, brightness presets, invert, and the note that it isn\'t for diagnosis', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  const row = page.locator('.scan-row').filter({ hasText: '1 series, 8 images' });
  await press(row.getByRole('button', { name: /^CT scan · chest/ }));
  await press(row.getByRole('link', { name: 'Look at the images' }));
  const v = page.getByRole('region', { name: 'Scan viewer' });
  await expect(v.getByRole('note')).toHaveText(/For looking at with your doctor\. It isn’t for making a diagnosis/);
  await expect(v.getByRole('img', { name: /image 1 of 8/ })).toBeVisible();
  await press(v.getByRole('button', { name: 'Next image' }));
  await expect(v.getByRole('img', { name: /image 2 of 8/ })).toBeVisible();
  await v.getByRole('slider', { name: 'Image' }).fill('7');
  await expect(v.getByRole('img', { name: /image 8 of 8/ })).toBeVisible();
  if (!isPhone()) {
    await v.getByRole('img').hover();
    await page.mouse.wheel(0, -200);
    await expect(v.getByRole('img', { name: /image [1-7] of 8/ })).toBeVisible();
  } else {
    // A swipe down moves back through the images.
    const box = (await v.getByRole('img').boundingBox())!;
    const x = box.x + box.width / 2;
    await v.locator('.viewer-stage').dispatchEvent('pointerdown', { pointerId: 1, clientX: x, clientY: box.y + 10, isPrimary: true, pointerType: 'touch' });
    await v.locator('.viewer-stage').dispatchEvent('pointermove', { pointerId: 1, clientX: x, clientY: box.y + 90, isPrimary: true, pointerType: 'touch' });
    await v.locator('.viewer-stage').dispatchEvent('pointerup', { pointerId: 1, clientX: x, clientY: box.y + 90, isPrimary: true, pointerType: 'touch' });
    await expect(v.getByRole('img', { name: /image [1-7] of 8/ })).toBeVisible();
    // Two fingers apart zoom in.
    const stage = v.locator('.viewer-stage');
    const y = box.y + box.height / 2;
    const touch = (type: string, id: number, x: number) => stage.dispatchEvent(type, { pointerId: id, clientX: x, clientY: y, pointerType: 'touch', isPrimary: id === 1 });
    await touch('pointerdown', 1, x - 20);
    await touch('pointerdown', 2, x + 20);
    await touch('pointermove', 1, x - 60);
    await touch('pointermove', 2, x + 60);
    await touch('pointerup', 1, x - 60);
    await touch('pointerup', 2, x + 60);
    await expect(v.locator('.viewer-picture')).toHaveAttribute('style', /scale\((2\.|[3-8])/);
  }
  const presets = v.getByRole('combobox', { name: 'Brightness and contrast' });
  await expect(presets.locator('option')).toHaveText(['As saved in the file', 'Fitted to this image', 'Soft tissue', 'Lung', 'Bone', 'Brain']);
  await presets.selectOption({ label: 'Bone' });
  await press(v.getByRole('button', { name: 'Invert' }));
  await expect(v.getByRole('button', { name: 'Invert' })).toHaveAttribute('aria-pressed', 'true');
  await press(v.getByRole('button', { name: 'Reset' }));
  await expect(presets).toHaveValue('file');
  await press(v.getByRole('link', { name: 'Tests and scans' }));
  await expect(page.getByRole('heading', { name: 'Tests and scans', level: 1 })).toBeVisible();
});

test('an ultrasound clip plays, and an X-ray in JPEG opens', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: /^Ultrasound · abdomen/ }));
  await press(page.getByRole('link', { name: 'Look at the images' }));
  const v = page.getByRole('region', { name: 'Scan viewer' });
  await expect(v.getByRole('img', { name: /frame 1 of 6/ })).toBeVisible();
  await press(v.getByRole('button', { name: 'Play' }));
  await expect(v.getByRole('img', { name: /frame [2-6] of 6/ })).toBeVisible();
  await press(v.getByRole('button', { name: 'Pause' }));
  await page.goBack();
  await press(page.getByRole('button', { name: /^X-ray · chest/ }));
  await press(page.getByRole('link', { name: 'Look at the images' }));
  await expect(v.getByRole('img', { name: /image 1 of 1/ })).toBeVisible();
  await expect(v.getByRole('status')).toHaveCount(0); // no "can't be opened"
});

test('a viewer can look but not import or delete', async ({ anotherSession }) => {
  const p = await anotherSession();
  await app.signIn(p, VIEWER);
  await must(p.request.patch(`${app.url}/api/me`, { data: { understood: true } }));
  await p.goto(`${app.url}/p/${sam}/imaging`);
  await expect(p.getByRole('heading', { name: 'Tests and scans', level: 1 })).toBeVisible();
  await expect(p.getByRole('button', { name: 'Import a CD' })).toHaveCount(0);
  await press(p.getByRole('button', { name: /^Ultrasound · abdomen/ }));
  await expect(p.getByRole('button', { name: 'Delete' })).toHaveCount(0);
  await press(p.getByRole('link', { name: 'Look at the images' }));
  await expect(p.getByRole('region', { name: 'Scan viewer' }).getByRole('img', { name: /frame 1 of 6/ })).toBeVisible();
  await p.close();
});

test('scan images come back from a backup', async ({ anotherSession }) => {
  const api = await app.as();
  await must(api.put('/api/settings/backup', { data: { passphrase: BACKUP_PASSPHRASE, recipient: null, keep: 14, hour: 3 } }));
  await must(api.post('/api/backup/run'));
  await expect.poll(() => app.backupFiles().length, { timeout: 60_000 }).toBe(1);
  await api.dispose();
  const root = mkdtempSync(join(process.env.E2E_TMP ?? tmpdir(), 'th-e2e-'));
  const data = join(root, 'data');
  mkdirSync(data);
  expect(await App.restoreInto(data, app.backups, app.backupFiles()[0], BACKUP_PASSPHRASE)).toContain('Restored.');
  const again = new App(`scans-restored-${test.info().project.name}`, { data, backups: app.backups });
  await again.start(app.ai);
  try {
    const p = await anotherSession();
    await p.goto(`${again.url}/`);
    await fillSignIn(p, ADMIN);
    await expect(p).toHaveURL(/\/today/);
    await p.goto(`${again.url}/p/${sam}/imaging`);
    await press(p.getByRole('button', { name: /^Ultrasound · abdomen/ }));
    await press(p.getByRole('link', { name: 'Look at the images' }));
    await expect(p.getByRole('region', { name: 'Scan viewer' }).getByRole('img', { name: /frame 1 of 6/ })).toBeVisible();
    await expect(p.getByRole('region', { name: 'Scan viewer' }).getByRole('status')).toHaveCount(0);
    await p.close();
  } finally {
    await again.stop({ keepData: true });
    await again.wipeData();
  }
});

test('deleting a scan takes its images with it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/imaging`);
  await press(page.getByRole('button', { name: /^X-ray · chest/ }));
  await press(page.getByRole('button', { name: 'Delete' }));
  const del = dialog(page, 'Delete this scan?');
  await expect(del.getByText('Its image is deleted too.', { exact: false })).toBeVisible();
  await press(del.getByRole('button', { name: 'Delete' }));
  await expect(page.getByRole('button', { name: /^X-ray · chest/ })).toHaveCount(0);
  const api = await app.as();
  const left = await (await must(api.get(`/api/people/${sam}/imaging`))).json();
  expect(left.studies.map((s: { modality: string }) => s.modality)).not.toContain('xray');
  await api.dispose();
});
