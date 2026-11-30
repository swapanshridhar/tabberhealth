// Stands in for what TabberHealth sends messages and check-ins to: an ntfy server, a Home Assistant webhook, an uptime
// monitor. It keeps every request exactly as it came, so a test can say what left the house. One per spec file.
import { createServer, type IncomingHttpHeaders, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';

export interface Received {
  method: string;
  path: string;
  headers: IncomingHttpHeaders;
  body: string;
}

export class FakeReceiver {
  private server: Server;
  received: Received[] = [];
  /** What it answers. 500 is a receiver that's broken. */
  status = 200;
  port = 0;

  constructor() {
    this.server = createServer(async (req, res) => {
      let body = '';
      for await (const chunk of req) body += chunk;
      this.received.push({ method: req.method ?? '', path: req.url ?? '', headers: req.headers, body });
      res.writeHead(this.status, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: this.status < 400 }));
    });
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

  /** An address on it, as the container sees it. */
  url(path: string): string {
    return `http://host.docker.internal:${this.port}${path}`;
  }

  to(prefix: string): Received[] {
    return this.received.filter((r) => r.path.startsWith(prefix));
  }
}
