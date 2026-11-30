// A stand-in for a Wyoming speech-to-text server (faster-whisper), so recording a visit can be tested offline. The
// container reaches it at host.docker.internal, as TABBERHEALTH_STT_URL. It answers as faster-whisper does, with the
// transcript's data in its own frame, and keeps what it was sent, so a test can say exactly what left the app.
import { createServer, type Server, type Socket } from 'node:net';
import type { AddressInfo } from 'node:net';

export interface Heard {
  format: { rate: number; width: number; channels: number } | null;
  language: string | null;
  bytes: number;
}

export class FakeWyoming {
  private server: Server;
  /** Each transcription, in order. */
  heard: Heard[] = [];
  /** What it says was said. */
  words = 'Come back in three months for a repeat cholesterol test, and book an eye check.';
  /** How many it was transcribing at once, at most: the app sends one at a time. */
  mostAtOnce = 0;
  private active = 0;
  port = 0;

  constructor() {
    this.server = createServer((s) => this.handle(s));
  }

  async start(): Promise<this> {
    // On a Linux host the container comes in through the docker bridge, not loopback.
    const host = process.platform === 'linux' ? '0.0.0.0' : '127.0.0.1';
    await new Promise<void>((ok) => this.server.listen(0, host, ok));
    this.port = (this.server.address() as AddressInfo).port;
    return this;
  }

  async stop(): Promise<void> {
    await new Promise((ok) => this.server.close(ok));
  }

  /** As the container sees it. */
  get url(): string {
    return `tcp://host.docker.internal:${this.port}`;
  }

  private handle(s: Socket): void {
    let buf = Buffer.alloc(0);
    const got: Heard = { format: null, language: null, bytes: 0 };
    const send = (type: string, data: object) => {
      const body = Buffer.from(JSON.stringify(data));
      s.write(Buffer.concat([Buffer.from(`${JSON.stringify({ type, data_length: body.length })}\n`), body]));
    };
    s.on('error', () => undefined);
    s.on('data', (chunk) => {
      buf = Buffer.concat([buf, chunk]);
      for (;;) {
        const nl = buf.indexOf(0x0a);
        if (nl < 0) return;
        const header = JSON.parse(buf.subarray(0, nl).toString()) as { type: string; data?: Record<string, unknown>; data_length?: number; payload_length?: number };
        const need = nl + 1 + (header.data_length ?? 0) + (header.payload_length ?? 0);
        if (buf.length < need) return;
        let data = header.data ?? {};
        if (header.data_length) data = JSON.parse(buf.subarray(nl + 1, nl + 1 + header.data_length).toString());
        const payload = header.payload_length ?? 0;
        buf = buf.subarray(need);
        if (header.type === 'describe') send('info', { asr: [{ name: 'faster-whisper' }] });
        else if (header.type === 'transcribe') got.language = (data.language as string) ?? null;
        else if (header.type === 'audio-start') {
          got.format = { rate: Number(data.rate), width: Number(data.width), channels: Number(data.channels) };
          this.active += 1;
          this.mostAtOnce = Math.max(this.mostAtOnce, this.active);
        } else if (header.type === 'audio-chunk') got.bytes += payload;
        else if (header.type === 'audio-stop') {
          this.active -= 1;
          this.heard.push({ ...got });
          send('transcript', { text: this.words });
          s.end();
          return;
        }
      }
    });
  }
}
