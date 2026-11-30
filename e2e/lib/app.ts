// The app under test: the real Docker image, one fresh container per spec file, with its own data on disk.
import { execFile as execFileCb } from 'node:child_process';
import { mkdtempSync, mkdirSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { randomBytes } from 'node:crypto';
import { request as apiRequest, type APIRequestContext, type Page } from '@playwright/test';
import { FakeAI } from './fake-ai.js';

const execFile = promisify(execFileCb);
export const IMAGE = process.env.E2E_IMAGE ?? 'tabberhealth:e2e';

export async function docker(...args: string[]): Promise<string> {
  const { stdout } = await execFile('docker', args, { maxBuffer: 16 * 1024 * 1024 });
  return stdout;
}

export const ADMIN = { email: 'sam@example.com', name: 'Sam', fullName: 'Sam Placeholder', birth: '1979-05-23', sex: 'male', password: 'made-up-password-for-tests' };
export const BACKUP_PASSPHRASE = 'a made-up backup passphrase';

/** How a container is started, beyond the defaults. */
export interface StartOptions {
  /** Settings for the container, as whoever runs the server would set them. */
  env?: Record<string, string>;
  /** More `-v` mounts, "host:container[:ro]". */
  mounts?: string[];
  /** Publish on a port chosen now, and tell the app its own address (TABBERHEALTH_PUBLIC_URL), as sign-ins elsewhere need. */
  publicUrl?: boolean;
}

async function freePort(): Promise<number> {
  const { createServer } = await import('node:net');
  return new Promise((ok, fail) => {
    const s = createServer();
    s.once('error', fail);
    s.listen(0, '127.0.0.1', () => {
      const port = (s.address() as { port: number }).port;
      s.close(() => ok(port));
    });
  });
}

export interface Account {
  email: string;
  password: string;
}

export class App {
  readonly name: string;
  url = '';
  ai!: FakeAI;
  private dirs: { data: string; backups: string };
  private readonly onVolumes: boolean;

  /**
   * `volumes`: keep the data on Docker volumes rather than folders on this computer. Docker Desktop hides who owns a
   * shared folder's files, so a mistake about ownership that fails on Linux passes on a Mac. On a volume it fails on both.
   */
  constructor(label: string, dirs?: { data: string; backups: string }, opts: { volumes?: boolean } = {}) {
    this.name = `th-e2e-${label}-${randomBytes(3).toString('hex')}`;
    this.onVolumes = !!opts.volumes;
    if (this.onVolumes) {
      this.dirs = { data: `${this.name}-data`, backups: `${this.name}-backups` };
    } else if (dirs) {
      this.dirs = dirs;
    } else {
      // Docker Desktop shares the system's temp folder with its VM.
      const root = mkdtempSync(join(process.env.E2E_TMP ?? tmpdir(), 'th-e2e-'));
      this.dirs = { data: join(root, 'data'), backups: join(root, 'backups') };
      mkdirSync(this.dirs.data);
      mkdirSync(this.dirs.backups);
    }
  }

  get data(): string {
    return this.dirs.data;
  }
  get backups(): string {
    return this.dirs.backups;
  }

  async start(ai?: FakeAI, opts: StartOptions = {}): Promise<this> {
    this.ai = ai ?? (await new FakeAI().start());
    const port = opts.publicUrl ? await freePort() : 0;
    const env = { ...(opts.publicUrl ? { TABBERHEALTH_PUBLIC_URL: `http://127.0.0.1:${port}` } : {}), ...opts.env };
    await docker(
      'run', '-d', '--name', this.name,
      '--add-host', 'host.docker.internal:host-gateway',
      '-p', `127.0.0.1:${port}:8080`,
      '-v', `${this.dirs.data}:/data`,
      '-v', `${this.dirs.backups}:/backups`,
      ...(opts.mounts ?? []).flatMap((m) => ['-v', m]),
      ...Object.entries(env).flatMap(([k, v]) => ['-e', `${k}=${v}`]),
      IMAGE,
    );
    await this.findPort();
    await this.ready();
    return this;
  }

  private async findPort(): Promise<void> {
    for (let i = 0; i < 40; i++) {
      const out = (await docker('port', this.name, '8080/tcp').catch(() => '')).trim();
      const port = /:(\d+)\s*$/m.exec(out.split('\n')[0] ?? '')?.[1];
      if (port) {
        this.url = `http://127.0.0.1:${port}`;
        return;
      }
      await new Promise((ok) => setTimeout(ok, 250));
    }
    throw new Error(`${this.name} published no port`);
  }

  async ready(ms = 90_000): Promise<void> {
    const until = Date.now() + ms;
    let last: unknown;
    while (Date.now() < until) {
      try {
        const r = await fetch(`${this.url}/api/state`);
        if (r.ok) return;
        last = r.status;
      } catch (e) {
        last = e;
      }
      await new Promise((ok) => setTimeout(ok, 300));
    }
    const logs = await docker('logs', '--tail', '40', this.name).catch(() => '');
    throw new Error(`${this.name} wasn't ready after ${ms} ms (${String(last)})\n${logs}`);
  }

  async restart(): Promise<void> {
    await docker('restart', '-t', '20', this.name);
    await this.findPort(); // a random port is chosen again
    await this.ready();
  }

  async exec(...args: string[]): Promise<string> {
    return docker('exec', this.name, ...args);
  }

  /** What whoever runs the server reads. Its last line is the code. */
  async setupCode(): Promise<string> {
    const out = await this.exec('tabberhealth', 'setup-code');
    return out.trim().split('\n').at(-1)!.trim();
  }

  async addDemoFamily(email = ADMIN.email): Promise<void> {
    await this.exec('tabberhealth', 'demo', '--account-email', email);
  }

  /**
   * A scan report dated relative to today, made with the image's own reportlab. Today lists reminders due in the
   * next 60 days, so a committed file with a fixed date would stop showing one as the months pass.
   */
  async datedScanReport(monthsAgo: number, repeatInMonths: number): Promise<{ name: string; mimeType: string; buffer: Buffer }> {
    const code = `
import base64, io, datetime as d
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
t = d.date.today(); m = t.month - 1 - ${monthsAgo}; on = d.date(t.year + m // 12, m % 12 + 1, 10)
text = f'''Sunrise Imaging Centre
Patient: Placeholder, Sam   DOB: 23/05/1979
Date of study: {on:%d %b %Y}
Referred by: Dr Morgan Demo
ULTRASOUND ABDOMEN

FINDINGS:
The liver is of normal size.

IMPRESSION:
Normal abdominal ultrasound.

RECOMMENDATION:
Repeat ultrasound in ${repeatInMonths} months.
Electronically signed by Dr Casey Demo, Radiologist
'''
buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=A4); y = 780
for line in text.splitlines():
    c.drawString(40, y, line); y -= 16
c.save(); print(base64.b64encode(buf.getvalue()).decode())
`;
    const b64 = await this.exec('python', '-c', code);
    return { name: 'sam-ultrasound-report.pdf', mimeType: 'application/pdf', buffer: Buffer.from(b64.trim(), 'base64') };
  }

  /** A one-page PDF of these lines, made by the image. */
  async textPdf(name: string, text: string): Promise<{ name: string; mimeType: string; buffer: Buffer }> {
    const code = `
import base64, io, sys
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=A4); y = 780
for line in sys.argv[1].splitlines():
    c.drawString(40, y, line); y -= 16
c.save(); print(base64.b64encode(buf.getvalue()).decode())
`;
    const b64 = await this.exec('python', '-c', code, text);
    return { name, mimeType: 'application/pdf', buffer: Buffer.from(b64.trim(), 'base64') };
  }

  /** A made-up lab report for Sam with these values, collected on that day, in the demo's layout, made by the image. */
  async labReport(collectedOn: string, values: Record<string, number>): Promise<{ name: string; mimeType: string; buffer: Buffer }> {
    const code = `
import base64, datetime as d, json, sys
from tabberhealth.demo import reports as R
sam = R.Patient("Sam", "Placeholder", d.date(1979, 5, 23), "male")
pdf, _ = R.us_report(sam, d.date.fromisoformat(sys.argv[1]), json.loads(sys.argv[2]))
print(base64.b64encode(pdf).decode())
`;
    const b64 = await this.exec('python', '-c', code, collectedOn, JSON.stringify(values));
    return { name: `sam-labs-${collectedOn}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(b64.trim(), 'base64') };
  }

  /** The demo's made-up C-CDA health summary for Sam (LDL 101, HbA1c 5.8, weight 78.4 kg, 128/82 and the rest), dated that day. */
  async ccda(on: string): Promise<Buffer> {
    const code = `
import base64, datetime as d, sys
from tabberhealth.demo import ccda, reports as R
sam = R.Patient("Sam", "Placeholder", d.date(1979, 5, 23), "male")
xml, _ = ccda.make_ccda(sam, d.date.fromisoformat(sys.argv[1]))
print(base64.b64encode(xml).decode())
`;
    return Buffer.from((await this.exec('python', '-c', code, on)).trim(), 'base64');
  }

  /**
   * Made-up scan files, drawn by the image's own tabberhealth.demo.scans for a made-up person: never anyone's real
   * scans, and nothing downloaded. Keys are file names: cd.zip (a CD with a DICOMDIR and no extensions), us-clip.dcm,
   * xray-jpeg, ct-lossless, ct-rle, IM000001 (an MRI), broken.dcm and someone-else.dcm.
   */
  async scanFiles(who: 'SAM' | 'ALEX' = 'SAM'): Promise<Record<string, Buffer>> {
    const code = `import base64, json\nfrom tabberhealth.demo import scans as S\nprint(json.dumps({k: base64.b64encode(v).decode() for k, v in S.demo_set(S.${who}).items()}))`;
    const out = JSON.parse(await this.exec('python', '-c', code)) as Record<string, string>;
    return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, Buffer.from(v, 'base64')]));
  }

  /** Remove this container, and its data unless it's wanted for later. Files in there belong to the container's user. */
  async stop({ keepData = false } = {}): Promise<void> {
    await docker('rm', '-f', this.name).catch(() => undefined);
    if (keepData) return;
    await this.wipe();
    await this.ai?.stop().catch(() => undefined);
  }

  /** For a container that shares a backups folder with another: only its own data goes. */
  async wipeData(): Promise<void> {
    await docker('run', '--rm', '-v', `${this.dirs.data}:/d`, '--entrypoint', 'sh', IMAGE, '-c', 'rm -rf /d/* /d/.[!.]*').catch(() => undefined);
    rmSync(join(this.dirs.data, '..'), { recursive: true, force: true });
  }

  private async wipe(): Promise<void> {
    await docker('run', '--rm', '-v', `${this.dirs.data}:/d`, '-v', `${this.dirs.backups}:/b`, '--entrypoint', 'sh', IMAGE, '-c', 'rm -rf /d/* /d/.[!.]* /b/* /b/.[!.]*').catch(() => undefined);
    if (this.onVolumes) await docker('volume', 'rm', this.dirs.data, this.dirs.backups);
    else rmSync(join(this.dirs.data, '..'), { recursive: true, force: true });
  }

  /** The docs' restore command, into this app's empty data folder, from the backups folder of another. */
  static async restoreInto(data: string, backups: string, file: string, passphrase: string): Promise<string> {
    return docker(
      'run', '--rm', '-v', `${data}:/data`, '-v', `${backups}:/backups`,
      '-e', `TABBERHEALTH_RESTORE_PASSPHRASE=${passphrase}`,
      '--entrypoint', '/usr/local/bin/tabberhealth-restore', IMAGE, `/backups/${file}`,
    );
  }

  backupFiles(): string[] {
    return readdirSync(this.dirs.backups).filter((f) => f.endsWith('.age'));
  }

  async api(): Promise<APIRequestContext> {
    return apiRequest.newContext({ baseURL: this.url });
  }

  /**
   * The first account, through the API for speed, past "Before you start", with the fake AI connected unless
   * `ai: false`. Specs that aren't about onboarding start here, and use the UI for what they test.
   */
  async setUp({ ai = true }: { ai?: boolean } = {}): Promise<{ personId: string }> {
    const api = await this.api();
    const r = await api.post('/api/setup', {
      data: { setup_code: await this.setupCode(), email: ADMIN.email, name: ADMIN.name, password: ADMIN.password, full_name: ADMIN.fullName, birth_date: ADMIN.birth, sex: ADMIN.sex, other_names: [] },
    });
    if (!r.ok()) throw new Error(`setup failed: ${r.status()} ${await r.text()}`);
    const { person_id: personId } = await r.json();
    await must(api.patch('/api/me', { data: { understood: true } }));
    if (ai) {
      await must(api.put('/api/settings/llm', { data: { provider: 'server', base_url: this.ai.url, api_key: null, headers: null, model: 'fake-7b', vision_model: '', supports_tools: true, quirks: {}, check: {} } }));
    }
    await api.dispose();
    return { personId };
  }

  /** Signed in without going through the form: the form has its own test. */
  async signIn(page: Page, account: Account = ADMIN): Promise<void> {
    await must(page.request.post(`${this.url}/api/login`, { data: { email: account.email, password: account.password } }));
  }

  async as(account: Account = ADMIN): Promise<APIRequestContext> {
    const api = await this.api();
    await must(api.post('/api/login', { data: { email: account.email, password: account.password } }));
    return api;
  }
}

export async function must<T extends { ok(): boolean; status(): number; text(): Promise<string>; url(): string }>(p: Promise<T>): Promise<T> {
  const r = await p;
  if (!r.ok()) throw new Error(`${r.url()} answered ${r.status()}: ${await r.text()}`);
  return r;
}

/** Imports scan files through the API, as the import dialog does, and waits for them to be read. */
export async function importScans(api: APIRequestContext, pid: string, files: Buffer[], ms = 90_000): Promise<{ studies: { study_id: string; held: boolean }[] }> {
  const { id } = await (await must(api.post(`/api/people/${pid}/scan-imports`))).json();
  for (const [n, data] of files.entries()) await must(api.put(`/api/people/${pid}/scan-imports/${id}/files/${n}?offset=0`, { data }));
  await must(api.post(`/api/people/${pid}/scan-imports/${id}/finish`));
  const until = Date.now() + ms;
  for (;;) {
    const all = await (await must(api.get(`/api/people/${pid}/scans`))).json();
    const imp = all.imports.find((i: { id: string }) => i.id === id);
    if (imp?.status === 'done' || imp?.status === 'failed') return imp;
    if (Date.now() > until) throw new Error(`scan import ${id} still ${imp?.status}`);
    await new Promise((ok) => setTimeout(ok, 400));
  }
}

/** Waits for a report to finish being read, and returns it. */
export async function readReport(api: APIRequestContext, docId: string, ms = 90_000): Promise<{ status: string }> {
  const until = Date.now() + ms;
  for (;;) {
    const d = await (await must(api.get(`/api/documents/${docId}`))).json();
    if (d.document.status !== 'queued' && d.document.status !== 'processing') return d.document;
    if (Date.now() > until) throw new Error(`report ${docId} still ${d.document.status}`);
    await new Promise((ok) => setTimeout(ok, 400));
  }
}
