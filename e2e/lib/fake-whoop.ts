// Whoop's developer API, made up, for the Whoop connection journey: its sign-in page, OAuth with a client secret,
// a made-up member's recovery, cycles, sleep, workouts and body measurements (v2, 25 a page), and letting go of access. TabberHealth in its
// container and the browser both reach it at host.docker.internal, as they would reach Whoop at one address; a
// browser on this computer may not know that name, so `route` sends its requests to localhost instead.
import { createHash, randomBytes } from 'node:crypto';
import { rmSync } from 'node:fs';
import { createServer, type Server } from 'node:https';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { BrowserContext } from '@playwright/test';
import { testCertificate } from './fake-smart.js';

const s256 = (v: string) => createHash('sha256').update(v).digest('base64url');
export const WHOOP_SECRET = 'made-up-whoop-secret';

/** Three made-up mornings, the last one today's, waking at 06:30 at UTC-05:00. */
function nights(days: string[]) {
  const cycle = [] as object[];
  const sleep = [] as object[];
  const recovery = [] as object[];
  days.forEach((d, i) => {
    const sid = `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`;
    sleep.push({ id: sid, cycle_id: 500 + i, start: `${d}T03:00:00.000Z`, end: `${d}T11:30:00.000Z`, timezone_offset: '-05:00', nap: false, score_state: 'SCORED',
      score: { stage_summary: { total_light_sleep_time_milli: 14_400_000, total_slow_wave_sleep_time_milli: 5_400_000, total_rem_sleep_time_milli: 7_200_000,
          total_awake_time_milli: 1_800_000, disturbance_count: 6 },
        sleep_needed: { baseline_milli: 27_000_000, need_from_sleep_debt_milli: 1_800_000, need_from_recent_strain_milli: 0, need_from_recent_nap_milli: 0 },
        respiratory_rate: 15.4, sleep_performance_percentage: 86, sleep_efficiency_percentage: 92, sleep_consistency_percentage: 78 } });
    cycle.push({ id: 500 + i, start: `${d}T11:30:00.000Z`, end: i < days.length - 1 ? `${days[i + 1]}T11:00:00.000Z` : undefined, timezone_offset: '-05:00',
      score_state: 'SCORED', score: { strain: 9.84 + i, kilojoule: 8368 }, step_count: 9120 + i });
    recovery.push({ cycle_id: 500 + i, sleep_id: sid, score_state: 'SCORED',
      score: { recovery_score: 58 + i * 5, resting_heart_rate: 55, hrv_rmssd_milli: 63.37, spo2_percentage: 96.4, skin_temp_celsius: 33.62 } });
  });
  // a run on the middle morning, scored
  const workout = [{ id: '00000000-0000-4000-9000-000000000001', start: `${days[1]}T12:00:00.000Z`, end: `${days[1]}T12:42:00.000Z`, timezone_offset: '-05:00',
    sport_name: 'running', score_state: 'SCORED',
    score: { strain: 9.14, average_heart_rate: 142, max_heart_rate: 171, kilojoule: 1715, percent_recorded: 100, distance_meter: 6012.4,
      zone_durations: { zone_zero_milli: 60_000, zone_one_milli: 300_000, zone_two_milli: 600_000, zone_three_milli: 1_080_000, zone_four_milli: 420_000, zone_five_milli: 60_000 } } }];
  return { cycle, 'activity/sleep': sleep, recovery, 'activity/workout': workout } as Record<string, object[]>;
}

export class FakeWhoop {
  private server!: Server;
  port = 0;
  certDir = '';
  first = 'Sam';
  last = 'Placeholder';
  data: Record<string, object[]>;
  private codes = new Map<string, { challenge: string; redirect: string }>();
  private tokens = new Set<string>();
  private pending = new Map<string, URLSearchParams>();
  requests: { method: string; url: string; body: string }[] = [];
  revoked = 0;
  /** What this sign-in isn't allowed, as one from before TabberHealth asked for workouts and body measurements. */
  refused = new Set<string>();

  constructor() {
    const day = (n: number) => new Date(Date.now() - n * 86400_000).toISOString().slice(0, 10);
    this.data = nights([day(2), day(1), day(0)]);
  }

  async start(image: string): Promise<this> {
    const { cert, key, dir } = await testCertificate(image, 'whoop');
    this.certDir = dir;
    this.server = createServer({ cert, key }, (req, res) => void this.handle(req, res));
    const host = process.platform === 'linux' ? '0.0.0.0' : '127.0.0.1';
    await new Promise<void>((ok) => this.server.listen(0, host, ok));
    this.port = (this.server.address() as AddressInfo).port;
    return this;
  }

  async stop(): Promise<void> {
    this.server?.closeAllConnections();
    await new Promise((ok) => this.server?.close(ok));
    if (this.certDir) rmSync(this.certDir, { recursive: true, force: true });
  }

  /** Whoop's address, as TABBERHEALTH_WHOOP_URL. */
  get url(): string {
    return `https://host.docker.internal:${this.port}`;
  }

  get host(): string {
    return `host.docker.internal:${this.port}`;
  }

  /** The browser reaches the sign-in page here, through localhost; redirects are passed back for it to follow. */
  async route(context: BrowserContext): Promise<void> {
    await context.route(`${this.url}/**`, async (r) => {
      const res = await r.fetch({ url: r.request().url().replace('host.docker.internal', 'localhost'), maxRedirects: 0 });
      const to = res.status() >= 300 && res.status() < 400 ? res.headers().location : undefined;
      // WebKit can't be handed a redirect here: the page that says where to go next does the same for a browser.
      if (to) await r.fulfill({ status: 200, contentType: 'text/html', body: `<!doctype html><meta http-equiv="refresh" content="0;url=${to.replace(/"/g, '&quot;')}">` });
      else await r.fulfill({ response: res });
    });
  }

  private async handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = new URL(req.url ?? '/', `https://localhost:${this.port}`);
    let body = '';
    for await (const chunk of req) body += chunk;
    this.requests.push({ method: req.method ?? '', url: url.toString(), body });
    const json = (status: number, obj?: unknown) => {
      res.writeHead(status, { 'content-type': 'application/json' });
      res.end(obj === undefined ? '' : JSON.stringify(obj));
    };
    const path = url.pathname;
    if (path === '/oauth/oauth2/auth') {
      const id = randomBytes(8).toString('hex');
      this.pending.set(id, url.searchParams);
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Made-up Whoop</title>
<link rel="icon" href="data:,"></head><body style="font-family:sans-serif;padding:16px"><h1>Made-up Whoop</h1>
<p>An app would like to read: ${url.searchParams.get('scope') ?? ''}</p>
<a href="/oauth/oauth2/allow?id=${id}" style="display:inline-block;padding:12px 16px;border:1px solid">Grant</a></body></html>`);
      return;
    }
    if (path === '/oauth/oauth2/allow') {
      const q = this.pending.get(url.searchParams.get('id') ?? '');
      if (!q) return json(400, { error: 'unknown' });
      const back = new URL(q.get('redirect_uri') ?? '');
      const code = randomBytes(12).toString('hex');
      this.codes.set(code, { challenge: q.get('code_challenge') ?? '', redirect: q.get('redirect_uri') ?? '' });
      back.searchParams.set('code', code);
      back.searchParams.set('state', q.get('state') ?? '');
      res.writeHead(302, { location: back.toString() });
      res.end();
      return;
    }
    if (path === '/oauth/oauth2/token') {
      const f = new URLSearchParams(body);
      if (f.get('client_secret') !== WHOOP_SECRET) return json(401, { error: 'invalid_client' });
      if (f.get('grant_type') === 'authorization_code') {
        const asked = this.codes.get(f.get('code') ?? '');
        if (!asked || s256(f.get('code_verifier') ?? '') !== asked.challenge || f.get('redirect_uri') !== asked.redirect) return json(400, { error: 'invalid_grant' });
        this.codes.delete(f.get('code') ?? '');
      } else if (f.get('grant_type') !== 'refresh_token') return json(400, { error: 'unsupported_grant_type' });
      const access = randomBytes(16).toString('hex');
      this.tokens.add(access);
      return json(200, { access_token: access, refresh_token: randomBytes(16).toString('hex'), expires_in: 3600, scope: 'offline' });
    }
    if (!this.tokens.has((req.headers.authorization ?? '').replace(/^Bearer /, ''))) return json(401, { error: 'unauthorized' });
    if (path === '/developer/v2/user/profile/basic') return json(200, { user_id: 4242, email: 'member@example.com', first_name: this.first, last_name: this.last });
    if (this.refused.has(path.replace('/developer/v2/', ''))) return json(401, { error: 'insufficient_scope' });
    if (path === '/developer/v2/user/measurement/body') return json(200, { height_meter: 1.78, weight_kilogram: 78.4, max_heart_rate: 186 });
    if (path === '/developer/v2/user/access' && req.method === 'DELETE') {
      this.revoked += 1;
      // Whoop ends the app's access for the member. Here each connection is let go of on its own, as two people's would be.
      this.tokens.delete((req.headers.authorization ?? '').replace(/^Bearer /, ''));
      return json(204);
    }
    const rows = this.data[path.replace('/developer/v2/', '')];
    if (!rows) return json(404, {});
    const start = Number(url.searchParams.get('nextToken') ?? '0');
    const next = start + 25 < rows.length ? String(start + 25) : null;
    return json(200, { records: rows.slice(start, start + 25), next_token: next });
  }
}
