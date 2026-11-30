// Google's sign-in and a Gmail mailbox, made up, for lab reports by email: the consent page, OAuth with PKCE and a
// client secret (read-only scope), the mailbox's own address, and messages with attachments, searched by the address
// they were delivered to. Read-only, as Google makes it: anything but GET to the mailbox is refused. TabberHealth in
// its container and the browser both reach it at host.docker.internal; `route` sends the browser's requests to
// localhost instead.
import { createHash, randomBytes } from 'node:crypto';
import { readFileSync, rmSync } from 'node:fs';
import { createServer, type Server } from 'node:https';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { BrowserContext } from '@playwright/test';
import { testCertificate } from './fake-smart.js';

const s256 = (v: string) => createHash('sha256').update(v).digest('base64url');
export const GOOGLE_SECRET = 'made-up-google-secret';
export const MAILBOX = 'household@example.com';
export const LABS = 'household+labs@example.com';
const SCOPE = 'https://www.googleapis.com/auth/gmail.readonly';

type Mail = { id: string; to: string; from: string; files: { name: string; mime: string; data: Buffer }[] };

export class FakeGmail {
  private server!: Server;
  port = 0;
  certDir = '';
  mail: Mail[] = [];
  private codes = new Map<string, { challenge: string; redirect: string }>();
  private tokens = new Set<string>();
  private refresh = new Set<string>();
  private pending = new Map<string, URLSearchParams>();
  requests: { method: string; url: string; body: string }[] = [];

  add(to: string, from: string, files: { name: string; mime: string; path: string }[]): void {
    this.mail.push({ id: `m${this.mail.length + 1}`, to, from, files: files.map((f) => ({ name: f.name, mime: f.mime, data: readFileSync(f.path) })) });
  }

  async start(image: string): Promise<this> {
    const { cert, key, dir } = await testCertificate(image, 'gmail');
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

  /** One address for Gmail, Google's tokens and its sign-in page: TABBERHEALTH_GMAIL_URL and the two GOOGLE_ ones. */
  get url(): string {
    return `https://host.docker.internal:${this.port}`;
  }

  get host(): string {
    return `host.docker.internal:${this.port}`;
  }

  async route(context: BrowserContext): Promise<void> {
    await context.route(`${this.url}/**`, async (r) => {
      const res = await r.fetch({ url: r.request().url().replace('host.docker.internal', 'localhost'), maxRedirects: 0 });
      const to = res.status() >= 300 && res.status() < 400 ? res.headers().location : undefined;
      if (to) await r.fulfill({ status: 200, contentType: 'text/html', body: `<!doctype html><meta http-equiv="refresh" content="0;url=${to.replace(/"/g, '&quot;')}">` });
      else await r.fulfill({ response: res });
    });
  }

  private message(m: Mail) {
    const domain = m.from.split('@')[1];
    return {
      id: m.id,
      payload: {
        mimeType: 'multipart/mixed',
        headers: [
          { name: 'From', value: `Made-up Lab <${m.from}>` },
          { name: 'Delivered-To', value: m.to },
          { name: 'Authentication-Results', value: `mx.google.com; dkim=pass header.i=@${domain}; dmarc=pass header.from=${domain}` },
        ],
        parts: [
          { mimeType: 'text/plain', filename: '', body: { size: 5, data: Buffer.from('Hello').toString('base64url') } },
          ...m.files.map((f, i) => ({ mimeType: f.mime, filename: f.name, body: { size: f.data.length, attachmentId: `${m.id}-a${i}` } })),
        ],
      },
    };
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
    if (path === '/o/oauth2/v2/auth') {
      const id = randomBytes(8).toString('hex');
      this.pending.set(id, url.searchParams);
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Made-up Google</title>
<link rel="icon" href="data:,"></head><body style="font-family:sans-serif;padding:16px"><h1>Made-up Google</h1>
<p>Signed in as ${url.searchParams.get('login_hint') ?? ''}. An app would like to: ${url.searchParams.get('scope') ?? ''}</p>
<a href="/o/oauth2/allow?id=${id}" style="display:inline-block;padding:12px 16px;border:1px solid">Allow</a></body></html>`);
      return;
    }
    if (path === '/o/oauth2/allow') {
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
    if (path === '/token') {
      const f = new URLSearchParams(body);
      if (f.get('client_secret') !== GOOGLE_SECRET) return json(401, { error: 'invalid_client' });
      let refresh: string | undefined;
      if (f.get('grant_type') === 'authorization_code') {
        const asked = this.codes.get(f.get('code') ?? '');
        if (!asked || s256(f.get('code_verifier') ?? '') !== asked.challenge || f.get('redirect_uri') !== asked.redirect) return json(400, { error: 'invalid_grant' });
        this.codes.delete(f.get('code') ?? '');
        refresh = randomBytes(16).toString('hex');
        this.refresh.add(refresh);
      } else if (f.get('grant_type') !== 'refresh_token' || !this.refresh.has(f.get('refresh_token') ?? '')) return json(400, { error: 'invalid_grant' });
      const access = randomBytes(16).toString('hex');
      this.tokens.add(access);
      return json(200, { access_token: access, expires_in: 3599, scope: SCOPE, ...(refresh ? { refresh_token: refresh } : {}) });
    }
    if (path === '/revoke') {
      this.refresh.delete(new URLSearchParams(body).get('token') ?? '');
      return json(200, {});
    }
    if (req.method !== 'GET') return json(405, { error: 'read-only' });
    if (!this.tokens.has((req.headers.authorization ?? '').replace(/^Bearer /, ''))) return json(401, { error: 'unauthorized' });
    const p = path.replace('/gmail/v1/users/me', '');
    if (p === '/profile') return json(200, { emailAddress: MAILBOX });
    if (p === '/messages') {
      const q = url.searchParams.get('q') ?? '';
      const to = /deliveredto:(\S+)/.exec(q)?.[1];
      const found = this.mail.filter((m) => m.to === to && m.files.length).map((m) => ({ id: m.id }));
      return json(200, found.length ? { messages: found } : {});
    }
    for (const m of this.mail) {
      if (p === `/messages/${m.id}`) return json(200, this.message(m));
      const i = m.files.findIndex((_, k) => p === `/messages/${m.id}/attachments/${m.id}-a${k}`);
      if (i >= 0) return json(200, { size: m.files[i].data.length, data: m.files[i].data.toString('base64url') });
    }
    return json(404, {});
  }
}
