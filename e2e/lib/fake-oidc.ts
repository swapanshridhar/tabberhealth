// A small OpenID Connect provider standing in for Authentik, Keycloak or Pocket ID: discovery, a sign-in page listing
// made-up people, the authorization code flow with PKCE, and userinfo. The browser reaches it on 127.0.0.1 and the
// container through host.docker.internal, as each would reach a real one. One per spec file.
import { createHash, randomBytes } from 'node:crypto';
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';

export interface Person {
  sub: string;
  email: string;
  name: string;
  email_verified?: boolean;
  groups?: string[];
}

export const CLIENT = { id: 'tabberhealth', secret: 'a-made-up-client-secret' };

export class FakeOIDC {
  private server: Server;
  private codes = new Map<string, { who: Person; challenge: string; redirect: string }>();
  private tokens = new Map<string, Person>();
  people: Person[] = [];
  /** What the app asked for and sent, to check it used PKCE and its own redirect. */
  seen: { path: string; query: Record<string, string> }[] = [];
  port = 0;

  constructor() {
    this.server = createServer((req, res) => void this.handle(req, res));
  }

  async start(): Promise<this> {
    const host = process.platform === 'linux' ? '0.0.0.0' : '127.0.0.1';
    await new Promise<void>((ok) => this.server.listen(0, host, ok));
    this.port = (this.server.address() as AddressInfo).port;
    return this;
  }

  async stop(): Promise<void> {
    this.server.closeAllConnections();
    await new Promise((ok) => this.server.close(ok));
  }

  /** The issuer, as the container is told it in TABBERHEALTH_OIDC_ISSUER. */
  get issuer(): string {
    return `http://host.docker.internal:${this.port}`;
  }

  private async handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = new URL(req.url ?? '/', 'http://x');
    let body = '';
    for await (const chunk of req) body += chunk;
    const query = Object.fromEntries(url.searchParams);
    this.seen.push({ path: url.pathname, query });

    if (url.pathname === '/.well-known/openid-configuration') {
      return json(res, 200, {
        issuer: this.issuer,
        // The browser follows this one; the container calls the others.
        authorization_endpoint: `http://127.0.0.1:${this.port}/authorize`,
        token_endpoint: `${this.issuer}/token`,
        userinfo_endpoint: `${this.issuer}/userinfo`,
        jwks_uri: `${this.issuer}/jwks`,
        response_types_supported: ['code'],
        subject_types_supported: ['public'],
        id_token_signing_alg_values_supported: ['RS256'],
        code_challenge_methods_supported: ['S256'],
      });
    }

    if (url.pathname === '/authorize') {
      if (query.client_id !== CLIENT.id || query.response_type !== 'code' || query.code_challenge_method !== 'S256') {
        return html(res, 400, '<h1>Bad request</h1>');
      }
      const chosen = this.people.find((p) => p.sub === query.as);
      if (!chosen) {
        // The provider's own sign-in page: pick who you are.
        const links = this.people
          .map((p) => {
            const next = new URLSearchParams({ ...query, as: p.sub });
            return `<li><a href="/authorize?${next}">Continue as ${p.name}</a></li>`;
          })
          .join('');
        const back = new URL(query.redirect_uri);
        back.searchParams.set('error', 'access_denied');
        back.searchParams.set('state', query.state);
        const cancel = `<a href="${back}">Cancel</a>`;
        return html(res, 200, `<!doctype html><meta name="viewport" content="width=device-width"><title>Made-up provider</title><h1>Made-up sign-in provider</h1><ul>${links}</ul>${cancel}`);
      }
      const code = randomBytes(16).toString('hex');
      this.codes.set(code, { who: chosen, challenge: query.code_challenge, redirect: query.redirect_uri });
      const back = new URL(query.redirect_uri);
      back.searchParams.set('code', code);
      back.searchParams.set('state', query.state);
      res.writeHead(302, { location: back.toString() });
      return void res.end();
    }

    if (url.pathname === '/token' && req.method === 'POST') {
      const form = Object.fromEntries(new URLSearchParams(body));
      const basic = (req.headers.authorization ?? '').replace(/^Basic /, '');
      const [id, secret] = basic ? Buffer.from(basic, 'base64').toString().split(':').map(decodeURIComponent) : [form.client_id, form.client_secret];
      if (id !== CLIENT.id || secret !== CLIENT.secret) return json(res, 401, { error: 'invalid_client' });
      const c = this.codes.get(form.code);
      this.codes.delete(form.code); // a code works once
      if (!c || c.redirect !== form.redirect_uri) return json(res, 400, { error: 'invalid_grant' });
      const s256 = createHash('sha256').update(form.code_verifier ?? '').digest('base64url');
      if (s256 !== c.challenge) return json(res, 400, { error: 'invalid_grant', error_description: 'PKCE' });
      const access = randomBytes(16).toString('hex');
      this.tokens.set(access, c.who);
      return json(res, 200, { access_token: access, token_type: 'Bearer', expires_in: 300, scope: 'openid email profile' });
    }

    if (url.pathname === '/userinfo') {
      const who = this.tokens.get((req.headers.authorization ?? '').replace(/^Bearer /, ''));
      if (!who) return json(res, 401, { error: 'invalid_token' });
      return json(res, 200, { sub: who.sub, email: who.email, email_verified: who.email_verified ?? true, name: who.name, groups: who.groups });  // left out when undefined, as some providers do
    }

    json(res, 404, { error: 'not here' });
  }
}

function json(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body));
}

function html(res: ServerResponse, status: number, body: string): void {
  res.writeHead(status, { 'content-type': 'text/html; charset=utf-8' });
  res.end(body);
}
