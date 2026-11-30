// Wyze, made up, for the Wyze scale journey: its sign-in with a developer key and a code from an authenticator app,
// renewing access, and a Scale X's weigh-ins at the "pluto" service, the way the wyze-sdk describes them. Only
// TabberHealth in its container reaches it (at host.docker.internal): the person types their Wyze sign-in into
// TabberHealth, never into a Wyze page.
import { createHash } from 'node:crypto';
import { rmSync } from 'node:fs';
import { createServer, type Server } from 'node:https';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import { testCertificate } from './fake-smart.js';

const md5 = (s: string) => createHash('md5').update(s).digest('hex');
export const WYZE = { email: 'sam@example.com', password: 'made-up-wyze-password', keyId: 'made-up-key-id', apiKey: 'made-up-api-key', code: '123456' };

export class FakeWyze {
  private server!: Server;
  port = 0;
  certDir = '';
  private tokens = new Set<string>();
  private n = 0;
  requests: { method: string; url: string; body: string; headers: string }[] = [];
  /** Two weigh-ins, yesterday and this morning, and one by someone else in the family on the same scale. */
  records: object[];

  constructor() {
    const ms = (daysAgo: number) => Date.now() - daysAgo * 86400_000 - 3600_000;
    this.records = [
      { data_id: 1, family_member_id: 'wyze-sam', measure_ts: ms(1), weight: 82.4, body_fat: 24.1 },
      { data_id: 2, family_member_id: 'wyze-sam', measure_ts: ms(0), weight: 82.1, body_fat: 23.9, muscle: 58.62, body_water: 55.1, bmr: 1702 },
      { data_id: 3, family_member_id: 'wyze-other', measure_ts: ms(0), weight: 61.0, body_fat: 30.2 },
    ];
  }

  async start(image: string): Promise<this> {
    const { cert, key, dir } = await testCertificate(image, 'wyze');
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

  /** As TABBERHEALTH_WYZE_URL: one stand-in for all of Wyze's hosts. */
  get url(): string {
    return `https://host.docker.internal:${this.port}`;
  }

  get host(): string {
    return `host.docker.internal:${this.port}`;
  }

  private access(): { access_token: string; refresh_token: string; user_id: string } {
    this.n += 1;
    const a = `access-${this.n}`;
    this.tokens.add(a);
    return { access_token: a, refresh_token: `refresh-${this.n}`, user_id: 'wyze-sam' };
  }

  private async handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = new URL(req.url ?? '/', `https://localhost:${this.port}`);
    let body = '';
    for await (const chunk of req) body += chunk;
    this.requests.push({ method: req.method ?? '', url: url.toString(), body, headers: JSON.stringify(req.headers) });
    const json = (status: number, obj: unknown) => {
      res.writeHead(status, { 'content-type': 'application/json' });
      res.end(JSON.stringify(obj));
    };
    const b = body ? (JSON.parse(body) as Record<string, string>) : {};
    const path = url.pathname;
    if (path === '/api/user/login' || path === '/user/login') {
      if (req.headers.keyid !== WYZE.keyId || req.headers.apikey !== WYZE.apiKey) return json(400, { description: 'Invalid API key' });
      if (b.email !== WYZE.email || b.password !== md5(md5(md5(WYZE.password)))) return json(400, { description: 'Invalid credentials' });
      if (path === '/api/user/login') {
        return json(200, { access_token: '', user_id: 'wyze-sam', mfa_options: ['TotpVerificationCode'], mfa_details: { totp_apps: [{ app_id: 'totp-1' }] } });
      }
      if (b.verification_code !== WYZE.code || b.verification_id !== 'totp-1') return json(400, { description: 'Wrong code' });
      return json(200, this.access());
    }
    if (path === '/app/user/refresh_token') return json(200, { code: '1', data: this.access() });
    if (path === '/plugin/pluto/get_record_range' || path === '/plugin/scale/get_record_range') {
      if (!this.tokens.has(String(req.headers.access_token ?? ''))) return json(200, { code: 2001, message: 'access token is error' });
      if (path === '/plugin/scale/get_record_range') return json(400, { code: 3001, message: 'no such device' }); // a Scale X is at pluto
      const lo = Number(url.searchParams.get('start_time'));
      const hi = Number(url.searchParams.get('end_time'));
      return json(200, { code: 1, data: this.records.filter((r) => (r as { measure_ts: number }).measure_ts >= lo && (r as { measure_ts: number }).measure_ts < hi) });
    }
    return json(404, {});
  }
}
