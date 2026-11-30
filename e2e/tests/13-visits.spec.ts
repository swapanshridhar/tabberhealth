// A visit: what changed since the last one, on a past visit's page and on an upcoming visit's prep sheet; and
// recording the visit, which becomes words through a stand-in Wyoming speech-to-text server (lib/fake-wyoming.ts),
// with follow-ups from the fake AI that are only added once ticked. Chromium records from a fake microphone playing a
// made-up tone (WebM with Opus). Playwright's WebKit has no fake microphone (it refuses the permission, and asking
// waits forever), so on the iPhone a recording in the iPhone's own format (AAC in MP4) is chosen as a file instead:
// the other way in, which goes the same way from the upload on.
// On a Mac, Chromium's fake microphone still needs the system's microphone permission for whatever runs the tests;
// without it, asking for the microphone waits forever.
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { must, readReport, type Account } from '../lib/app.js';
import { FakeWyoming } from '../lib/fake-wyoming.js';
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp } from '../lib/test.js';
import { press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const VIEWER: Account & { name: string } = { name: 'Vic', email: 'vic@example.com', password: 'made-up-viewer-password' };

/** A made-up recording: a few seconds of a tone that rises and falls, 16-bit mono WAV. */
function wav(seconds: number, rate = 16000): Buffer {
  const n = Math.floor(seconds * rate);
  const b = Buffer.alloc(44 + n * 2);
  b.write('RIFF', 0);
  b.writeUInt32LE(36 + n * 2, 4);
  b.write('WAVEfmt ', 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write('data', 36);
  b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(6000 * Math.sin((2 * Math.PI * (220 + 80 * Math.sin(i / 4000)) * i) / rate)), 44 + i * 2);
  return b;
}

const VOICE = join(mkdtempSync(join(tmpdir(), 'th-e2e-voice-')), 'visit.wav');
writeFileSync(VOICE, wav(4));

test.use({
  launchOptions: [
    async ({ browserName }, use) =>
      use(browserName === 'chromium' ? { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${VOICE}`] } : {}),
    { scope: 'worker' },
  ],
  permissions: async ({ browserName }, use) => use(browserName === 'chromium' ? ['microphone'] : []),
});

const DAY = 86_400_000;
const day = (n: number) => new Date(Date.now() - n * DAY).toISOString().slice(0, 10);
const at = (n: number) => `${day(n)}T10:00:00Z`;

test.describe('with a speech-to-text server', () => {
  const stt = new FakeWyoming();
  const ids = { sam: '', first: '', past: '', upcoming: '' };
  const app = useApp(
    'visits',
    async (a) => {
      ids.sam = (await a.setUp()).personId;
      const api = await a.as();
      const P = `/api/people/${ids.sam}`;
      const visit = async (n: number, provider: string, specialty: string | null = null) =>
        (await (await must(api.post(`${P}/visits`, { data: { at: at(n), provider, specialty, reason: null, notes: null, followups: [] } }))).json()).id as string;
      ids.first = await visit(60, 'Dr Casey Demo');
      ids.past = await visit(5, 'Dr Morgan Demo', 'Cardiology');
      ids.upcoming = await visit(-10, 'Dr Morgan Demo', 'Cardiology');

      const up = await must(api.post(`${P}/documents`, { multipart: { files: await a.labReport(day(30), { ldl: 162, hba1c: 5.4 }) } }));
      const doc = (await up.json()).added[0].id;
      await readReport(api, doc);
      await must(api.post(`/api/documents/${doc}/confirm`));

      const med = async (name: string, dose: string, started: number) =>
        (await (await must(api.post(`${P}/medications`, { data: { name, kind: 'rx', dose, times: [], schedule: null, food: null, reminders: false, started_on: day(started) } }))).json()).id as string;
      const statin = await med('Atorvastatin', '10 mg', 300);
      await must(api.post(`${P}/medications/${statin}/change`, { data: { dose: '20 mg', on: day(40) } }));
      await med('Metformin', '500 mg', 25);
      const ibu = await med('Ibuprofen', '200 mg', 400);
      await must(api.post(`${P}/medications/${ibu}/stop`, { data: { on: day(10), reason: 'Stomach upset' } }));

      for (const [sys, dia, n] of [[124, 78, 30], [142, 88, 20], [146, 92, 2]]) {
        await must(api.post(`${P}/vitals`, { data: { metric: 'bp', value: sys, value2: dia, unit: 'mmHg', at: at(n) } }));
      }
      for (const [kind, name, detail, n, sensitive] of [
        ['condition', 'Type 2 diabetes', null, 25, false],
        ['allergy', 'Penicillin', 'rash', 22, false],
        ['condition', 'Asthma', null, 3000, false],
        ['condition', 'Depression', null, 28, true],
      ] as const) {
        await must(api.post(`${P}/profile`, { data: { kind, name, detail, date_from: day(n), sensitive } }));
      }

      const acc = await must(api.post('/api/accounts', { data: { email: VIEWER.email, name: VIEWER.name, password: VIEWER.password, is_admin: false, simple_mode: false, person_id: null } }));
      await must(api.put(`${P}/access`, { data: { account_id: (await acc.json()).id, role: 'viewer', share_sensitive: false } }));
      await api.dispose();
      const them = await a.as(VIEWER);
      await must(them.patch('/api/me', { data: { understood: true } }));
      await them.dispose();
    },
    async () => {
      await stt.start();
      return { env: { TABBERHEALTH_STT_URL: stt.url } };
    },
  );
  test.afterAll(async () => {
    await stt.stop();
  });

  test.beforeEach(async ({ page }) => {
    await app.signIn(page);
  });

  test('a past visit says what changed since the one before, with any doctor; private entries only for those shared with', async ({ page, anotherSession }) => {
    await page.goto(`${app.url}/p/${ids.sam}/visits/${ids.past}`);
    const wc = page.getByRole('region', { name: 'What changed since the last visit' });
    await expect(wc.getByText(/^Since the visit with Dr Casey Demo on /)).toBeVisible();
    const item = (text: string | RegExp) => wc.getByRole('listitem').filter({ hasText: text });
    await expect(item(/LDL cholesterol\s*162 mg\/dL/)).toBeVisible();
    await expect(item('LDL cholesterol').getByText('High')).toBeVisible();
    await expect(item(/HbA1c\s*5\.4 %/)).toBeVisible();
    await expect(item('Started Metformin 500 mg')).toBeVisible();
    await expect(item('Dose changed Atorvastatin, 10 mg to 20 mg')).toBeVisible();
    await expect(item('Stopped Ibuprofen 200 mg')).toContainText('Stomach upset');
    await expect(item('Blood pressure 1 of 2 readings at or above 130/80')).toContainText('142/88');
    await expect(item('New: Type 2 diabetes')).toBeVisible();
    await expect(item('New: Penicillin (rash)')).toBeVisible();
    await expect(item('New: Depression'), 'Sam sees his own private entries').toBeVisible();
    await expect(wc.getByText('Asthma'), 'long-standing, not new').toHaveCount(0);
    await expect(wc.getByText('146/92'), 'after this visit').toHaveCount(0);

    const viewer = await anotherSession();
    await must(viewer.request.post(`${app.url}/api/login`, { data: { email: VIEWER.email, password: VIEWER.password } }));
    await viewer.goto(`${app.url}/p/${ids.sam}/visits/${ids.past}`);
    const theirs = viewer.getByRole('region', { name: 'What changed since the last visit' });
    await expect(theirs.getByRole('listitem').filter({ hasText: 'New: Type 2 diabetes' })).toBeVisible();
    await expect(theirs.getByText('Depression'), 'a private entry, not shared with them').toHaveCount(0);
  });

  test("an upcoming visit's prep sheet lists what changed since the last visit, up to today, and prints with it", async ({ page }) => {
    await page.goto(`${app.url}/p/${ids.sam}/visits/${ids.upcoming}/prep`);
    const sheet = page.getByRole('article', { name: 'Visit preparation sheet' });
    const wc = sheet.getByRole('region', { name: 'What changed since the last visit' });
    await expect(wc.getByText(/^Since the visit with Dr Morgan Demo on .*, up to today\.$/)).toBeVisible();
    await expect(wc.getByRole('listitem').filter({ hasText: 'Blood pressure 1 of 1 reading at or above 130/80' })).toContainText('146/92');
    await expect(wc.getByText('Metformin'), 'started before the last visit').toHaveCount(0);
    await page.emulateMedia({ media: 'print' });
    await expect(wc.getByText('146/92')).toBeVisible();
    await page.emulateMedia({ media: 'screen' });
  });

  test('record the visit: the words appear, nothing is added until ticked, and the ticked ones are', async ({ page, browserName }) => {
    await page.goto(`${app.url}/p/${ids.sam}/visits/${ids.past}`);
    const rec = page.getByRole('region', { name: 'Record the visit' });
    await expect(rec.getByText('Ask the doctor before you record.')).toBeVisible();
    if (browserName === 'chromium') {
      await press(rec.getByRole('button', { name: 'Record the visit' }));
      await expect(rec.getByRole('status').getByText(/Recording/)).toBeVisible();
      await page.waitForTimeout(2500);
      await press(rec.getByRole('button', { name: 'Stop and save' }));
    } else {
      // What an iPhone records: AAC in an MP4, made by the image's own ffmpeg from a made-up tone.
      await app.exec('ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=300:duration=3', '-c:a', 'aac', '/tmp/visit.m4a');
      const m4a = Buffer.from((await app.exec('base64', '-w0', '/tmp/visit.m4a')).trim(), 'base64');
      await app.exec('rm', '/tmp/visit.m4a');
      await rec.getByLabel('Choose a recording').setInputFiles({ name: 'visit.m4a', mimeType: 'audio/mp4', buffer: m4a });
    }
    await toast(page, /Recording saved/);
    await expect(rec.getByRole('textbox', { name: 'What was said' })).toHaveValue(stt.words, { timeout: 60_000 });
    const sent = stt.heard.at(-1)!;
    expect(sent.format).toEqual({ rate: 16000, width: 2, channels: 1 });
    expect(sent.bytes, 'more than a second of 16 kHz mono').toBeGreaterThan(16000 * 2);
    expect((await app.exec('ls', '-A', '/data/visit-audio')).trim(), 'the audio is deleted once it is words').toBe('');

    const sg = rec.getByRole('group', { name: 'Suggested from what was said' });
    await expect(sg.getByRole('checkbox')).toHaveCount(3);
    const api = await app.as();
    const P = `/api/people/${ids.sam}`;
    const reminders = async () => [...(await (await api.get(`${P}/reminders`)).json()).upcoming].map((r: { text: string }) => r.text);
    const questions = async () => (await (await api.get(`${P}/questions`)).json()).questions.map((q: { text: string }) => q.text);
    expect(await reminders(), 'suggested is not added').toEqual([]);
    expect(await questions()).toEqual([]);
    await checkLayout(page, 'a visit with its words and suggestions', [
      ['a suggestion to tick', sg.getByRole('checkbox').first()],
      ['its words', sg.getByRole('textbox', { name: /^Words for this/ }).first()],
    ]);

    await sg.getByRole('checkbox', { name: 'Add follow-up: Repeat cholesterol test' }).check();
    await sg.getByRole('checkbox', { name: 'Add question: Ask whether the tablets can be taken at night' }).check();
    await press(sg.getByRole('button', { name: 'Add ticked (2)' }));
    await toast(page, 'Added 1 follow-up, 1 question.');
    await expect(sg.getByText('✓ Added')).toHaveCount(2);
    await expect(sg.getByRole('checkbox')).toHaveCount(1);

    const fu = page.getByRole('region', { name: 'Follow-ups' });
    await expect(fu.getByRole('textbox', { name: 'Follow-up' })).toHaveValue('Repeat cholesterol test');
    await expect(fu.getByText('✓ Reminder set')).toBeVisible();
    expect(await reminders()).toEqual(['Repeat cholesterol test']);
    expect(await questions()).toEqual(['Ask whether the tablets can be taken at night']);
    await api.dispose();

    // The words can be corrected, and stay corrected.
    const words = rec.getByRole('textbox', { name: 'What was said' });
    await words.fill(`${stt.words} Keep walking every day.`);
    await press(rec.getByRole('button', { name: 'Save the words' }));
    await toast(page, 'Words saved');
    await page.reload();
    await expect(page.getByRole('region', { name: 'Record the visit' }).getByRole('textbox', { name: 'What was said' })).toHaveValue(/Keep walking every day\.$/);
  });

  test('someone who can only view reads the words but has nothing to record or tick', async ({ anotherSession }) => {
    const viewer = await anotherSession();
    await must(viewer.request.post(`${app.url}/api/login`, { data: { email: VIEWER.email, password: VIEWER.password } }));
    await viewer.goto(`${app.url}/p/${ids.sam}/visits/${ids.past}`);
    const rec = viewer.getByRole('region', { name: 'Record the visit' });
    await expect(rec.getByText(/Keep walking every day\./)).toBeVisible();
    await expect(rec.getByRole('button')).toHaveCount(0);
    await expect(rec.getByRole('checkbox')).toHaveCount(0);
    await expect(rec.getByText('Ask the doctor before you record.')).toHaveCount(0);
  });
});

test.describe('without one', () => {
  let sam = '';
  let vid = '';
  const app = useApp('visits-nostt', async (a) => {
    sam = (await a.setUp()).personId;
    const api = await a.as();
    vid = (await (await must(api.post(`/api/people/${sam}/visits`, { data: { at: at(1), provider: 'Dr Morgan Demo', specialty: null, reason: null, notes: null, followups: [] } }))).json()).id;
    await api.dispose();
  });

  test("recording says plainly it isn't set up on this server and offers nothing to press", async ({ page }) => {
    await app.signIn(page);
    await page.goto(`${app.url}/p/${sam}/visits/${vid}`);
    const rec = page.getByRole('region', { name: 'Record the visit' });
    await expect(rec.getByText("Recording a visit isn't set up on this server.")).toBeVisible();
    await expect(rec.getByRole('button')).toHaveCount(0);
    await expect(rec.locator('input')).toHaveCount(0);
    // No earlier visit: the last 12 months, and it says so.
    await expect(page.getByRole('region', { name: 'What changed since the last visit' }).getByText(/^No earlier visit is recorded, so this is the last 12 months/)).toBeVisible();
  });
});
