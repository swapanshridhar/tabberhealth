// Health Connect, Whoop and ABHA files, from the Upload page to their numbers on Body and Labs.
import { abhaBundle, healthConnectZip, whoopZip } from '../lib/importfiles.js';
import { ADMIN, must } from '../lib/app.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { dialog, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('imports', async (a) => {
  sam = (await a.setUp()).personId;
});

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

/** From the Upload page, as a phone would: choose the file, add it, wait for it to be read, open what came in. */
async function upload(page: Page, file: { name: string; mimeType: string; buffer: Buffer }) {
  await page.goto(`${app.url}/p/${sam}/upload`);
  await expect(page.getByRole('heading', { name: 'Add a report', level: 1 })).toBeVisible();
  const chooser = page.waitForEvent('filechooser');
  await press(page.getByRole('button', { name: /Choose files/ }));
  await (await chooser).setFiles(file);
  const d = dialog(page, 'Add reports');
  await expect(d.getByRole('list', { name: 'Files to add' }).getByText(file.name)).toBeVisible();
  await press(d.getByRole('button', { name: 'Add 1 file to Sam' }));
  const reading = dialog(page, 'Reading your reports');
  await expect(reading.getByRole('link', { name: /^(Open|Review)$/ })).toBeVisible({ timeout: 45_000 });
  return reading;
}

test('a Health Connect export: what came in, then the readings on Body', async ({ page }) => {
  const reading = await upload(page, { name: 'Health Connect.zip', mimeType: 'application/zip', buffer: healthConnectZip() });
  await expect(reading.getByText(/^Health Connect export · 5 new readings$/)).toBeVisible();
  await expect(reading.getByText('Added 2 weight readings, 1 blood pressure reading, 1 day of sleep and 1 day of steps.')).toBeVisible();
  await press(reading.getByRole('link', { name: 'Open' }));

  const note = page.getByRole('region', { name: 'What came in' });
  await expect(note.getByText(/^From \d+ \w+ \d{4} to \d+ \w+ \d{4}\.$/)).toBeVisible();
  await expect(note.getByText('Left out 1 reading that can’t be right, such as a heart rate of 900 or a weight of 0.')).toBeVisible();
  await expect(note.getByText(/Left out 1 heart rate sample/)).toBeVisible();
  await press(note.getByRole('link', { name: 'See them on Body' }));

  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await expect(cards.getByRole('button', { name: /^Weight\s*78\.1\s*kg.*2 readings$/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Blood pressure\s*128\/82\s*mmHg/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Steps\s*7,500\s*steps.*1 reading$/ })).toBeVisible(); // the phone and the watch: one walk
  await expect(cards.getByRole('button', { name: /^Sleep\s*7\s*h/ })).toBeVisible();
  await press(cards.getByRole('button', { name: /^Weight/ }));
  await expect(page.getByRole('region', { name: 'Recent readings' }).getByText(/· Health Connect · Health Connect\.zip$/).first()).toBeVisible();
});

test('a Whoop export: its own scores shown as Whoop’s, the journal left out', async ({ page }) => {
  const reading = await upload(page, { name: 'my_whoop_data.zip', mimeType: 'application/zip', buffer: whoopZip() });
  await press(reading.getByRole('link', { name: 'Open' }));
  const note = page.getByRole('region', { name: 'What came in' });
  await expect(note.getByText(/Whoop recovery scores/)).toBeVisible();
  await expect(note.getByText('1 workout kept; switch on Exercise in Settings to see them.')).toBeVisible(); // Exercise is off at first
  await expect(note.getByText(/journal answers were left out, and aren’t kept/)).toBeVisible();
  await press(note.getByRole('link', { name: 'See them on Body' }));

  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await press(cards.getByRole('button', { name: /^Whoop recovery\s*64\s*%.*2 readings$/ }));
  await expect(page.getByRole('heading', { name: 'Whoop recovery', level: 2 })).toBeVisible();
  await expect(page.getByText(/This is Whoop’s own score.*has no normal range/)).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Whoop strain\s*11\.2/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Heart rate variability \(beat to beat\)\s*71\.5\s*ms/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Skin temperature\s*33\.4\s*°C/ })).toBeVisible();
  await expect(cards.getByRole('button', { name: /^Breathing rate\s*15\.2/ })).toBeVisible();
  // Not something a person types in
  await press(page.getByRole('button', { name: 'Add reading' }));
  const add = dialog(page, /^Add /);
  await expect(add.getByLabel('What').locator('option', { hasText: 'Whoop recovery' })).toHaveCount(0);
  await press(add.getByRole('button', { name: 'Cancel' }));

  // Switched on, Exercise has the workout, as Whoop named it and only once.
  const api = await app.as();
  await must(api.put('/api/settings/sections', { data: { exercise: true } }));
  await api.dispose();
  await page.goto(`${app.url}/p/${sam}/exercise`);
  const history = page.getByRole('list', { name: 'Workouts' });
  await expect(history.getByRole('listitem')).toHaveCount(1);
  await expect(history.getByText('Run · 60 min')).toBeVisible();
  await expect(history.getByText(/· from Whoop$/)).toBeVisible();
});

test('an ABHA record: its lab value on Labs, its blood pressure on Body, its medicine named', async ({ page }) => {
  const reading = await upload(page, { name: 'abha-record.json', mimeType: 'application/json', buffer: abhaBundle(ADMIN.fullName, ADMIN.birth) });
  await expect(reading.getByText(/ABHA record · Diagnostic Report- Lab/)).toBeVisible();
  await press(reading.getByRole('link', { name: /^(Open|Review)$/ }));
  const note = page.getByRole('region', { name: 'What came in' });
  await expect(note.getByText(/Medicines in this record: Azithromycin 250 mg oral tablet/)).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByRole('button', { name: /^Blood pressure\s*128\/82/ })).toBeVisible();
  await press(page.getByRole('group', { name: 'Choose a reading to chart' }).getByRole('button', { name: /^Blood pressure/ }));
  const recent = page.getByRole('region', { name: 'Recent readings' });
  await expect(recent.getByRole('listitem').filter({ hasText: '124/79' }).getByText(/· ABHA record · abha-record\.json$/)).toBeVisible();
  await page.goto(`${app.url}/p/${sam}/labs`);
  await expect(page.getByRole('link', { name: /LDL/ }).first()).toBeVisible();
});
