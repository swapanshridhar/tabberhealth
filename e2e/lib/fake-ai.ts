// A small OpenAI-compatible server, so runs are deterministic and offline. TabberHealth in its container
// reaches it through host.docker.internal. Each spec file gets its own, on a random port.
import { createServer, type IncomingHttpHeaders, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';

export interface ChatBody {
  model: string;
  messages: { role: string; content: unknown; name?: string; tool_calls?: unknown[] }[];
  tools?: { function: { name: string } }[];
  response_format?: unknown;
}

export type Reply = { content?: string | null; tool_calls?: { name: string; args: object }[]; finish_reason?: string };
export type Mode = 'normal' | 'silent' | 'down' | 'error';

const textOf = (content: unknown): string => {
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) return content.map((p) => (typeof p?.text === 'string' ? p.text : '')).join('\n');
  return '';
};

const lastUser = (b: ChatBody) => textOf([...b.messages].reverse().find((m) => m.role === 'user')?.content);
const systemOf = (b: ChatBody) => textOf(b.messages.find((m) => m.role === 'system')?.content);

/** "Patient: PLACEHOLDER, SAM  DOB: 05/23/1979" and the like, from the text the app sends. */
function header(asked: string) {
  const text = asked.split('instructions from:\n').at(-1) ?? asked;
  const name = /Patient:\s*([A-Za-z, ]+?)\s{2,}/.exec(text)?.[1]?.trim() ?? null;
  const us = (s?: string) => (s ? `${s.slice(6, 10)}-${s.slice(0, 2)}-${s.slice(3, 5)}` : null);
  return {
    patient_name: name,
    birth_date: us(/DOB:\s*(\d\d\/\d\d\/\d{4})/.exec(text)?.[1]),
    collected_on: us(/Collected:\s*(\d\d\/\d\d\/\d{4})/.exec(text)?.[1]),
    lab_name: text.split('\n').find((l) => l.trim())?.split(/\s{3,}/)[0]?.trim() ?? null,
    ordering_doctor: /Ordering Physician:\s*(.+?)(\s{2,}|$)/m.exec(text)?.[1] ?? null,
    fasting: /Fasting:\s*Yes/.test(text) ? true : null,
    kind: 'lab',
  };
}

/** Copies rows the way a careful model does: name, value, flag, unit, range. A result printed as a word ("Negative") too. */
export function readLabReport(text: string): object {
  // [ \t], not \s, after the name: a row with no range mustn't take the next line as its range
  const rows = [...text.matchAll(/^\s*([A-Za-z][A-Za-z0-9 ,()\-/%.]*?)[ \t]{2,}([<>]?\d[\d.,]*)[ \t]+(?:([HL])[ \t]+)?(\S+)(?:[ \t]+(.+?))?[ \t]*$/gm)];
  const worded = [...text.matchAll(/^\s*([A-Za-z][A-Za-z0-9 ,()\-/%.]*?)\s{2,}((?:Negative|Positive|Borderline|Not detected|Non reactive|Reactive)(?: \([+]+\))?)(?:\s{2,}(.+?))?\s*$/gm)];
  return {
    report: header(text),
    results: [
      ...rows.map((m) => ({ test: m[1], value: m[2], flag: m[3] ?? null, unit: m[4], range: m[5] ?? null })),
      ...worded.map((m) => ({ test: m[1], value: m[2], flag: null, unit: null, range: m[3] ?? null })),
    ],
  };
}

const section = (text: string, name: string) => new RegExp(`^${name}:\\n([\\s\\S]*?)(?:\\n\\n|\\n[A-Z ]+:|\\nElectronically|$)`, 'm').exec(text)?.[1]?.trim() ?? null;

function readScanReport(asked: string): object {
  const text = asked.split('instructions from:\n').at(-1) ?? asked;
  return {
    modality: /x-?ray/i.test(text) ? 'xray' : 'other',
    study_date: /Date of study:\s*(.+)/.exec(text)?.[1]?.trim() ?? null,
    body_part: /chest/i.test(text) ? 'chest' : null,
    facility: text.split('\n').find((l) => l.trim())?.trim() ?? null,
    ordered_by: /Referred by:\s*(.+)/.exec(text)?.[1]?.trim() ?? null,
    findings: section(text, 'FINDINGS'),
    impression: section(text, 'IMPRESSION'),
    follow_up: section(text, 'RECOMMENDATION'),
  };
}

/** Follow-ups from what was said at a visit, the same every time: one of each kind the words mention. */
function visitSuggestions(asked: string): object {
  const said = asked.split('What was said:\n').at(-1) ?? '';
  const items = [];
  if (/cholesterol/i.test(said)) items.push({ kind: 'followup', text: 'Repeat cholesterol test', in_days: 90 });
  if (/eye check/i.test(said)) items.push({ kind: 'reminder', text: 'Book an eye check', in_days: 30 });
  if (said.trim()) items.push({ kind: 'question', text: 'Ask whether the tablets can be taken at night', in_days: null });
  return { items };
}

export class FakeAI {
  private server: Server;
  /** Everything TabberHealth asked, in order: for tests that check what was or wasn't sent. */
  requests: ChatBody[] = [];
  /** The headers each of those came with: the key a cloud AI is sent. */
  headers: IncomingHttpHeaders[] = [];
  mode: Mode = 'normal';
  /** ms before each answer, to see the app stay usable while it waits. */
  delay = 0;
  /** Decide an Ask answer. Return nothing for the default. */
  onAsk: ((body: ChatBody) => Reply | undefined) | null = null;
  port = 0;

  constructor(private readonly models = ['fake-7b']) {
    this.server = createServer((req, res) => void this.handle(req, res));
  }

  async start(): Promise<this> {
    // On a Linux host the container comes in through the docker bridge, not loopback.
    const host = process.platform === 'linux' ? '0.0.0.0' : '127.0.0.1';
    await new Promise<void>((ok) => this.server.listen(0, host, ok));
    this.port = (this.server.address() as AddressInfo).port;
    return this;
  }

  async stop(): Promise<void> {
    this.server.closeAllConnections();
    await new Promise((ok) => this.server.close(ok));
  }

  /** As the container sees it. */
  get url(): string {
    return `http://host.docker.internal:${this.port}/v1`;
  }

  reset(): void {
    this.mode = 'normal';
    this.delay = 0;
    this.onAsk = null;
  }

  private async handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    if (this.mode === 'down') {
      req.socket.destroy();
      return;
    }
    if (this.mode === 'error') return json(res, 500, { error: { message: 'fake AI: broken on purpose' } });
    if (req.method === 'GET' && req.url?.endsWith('/models')) {
      return json(res, 200, { data: this.models.map((id) => ({ id })) });
    }
    if (req.method !== 'POST' || !req.url?.endsWith('/chat/completions')) return json(res, 404, { error: { message: 'not here' } });
    let raw = '';
    for await (const chunk of req) raw += chunk;
    const body = JSON.parse(raw) as ChatBody;
    this.requests.push(body);
    this.headers.push(req.headers);
    if (this.delay) await new Promise((ok) => setTimeout(ok, this.delay));
    if (req.socket.destroyed) return;
    const reply = this.answer(body);
    const message: Record<string, unknown> = { role: 'assistant', content: reply.content ?? '' };
    if (reply.tool_calls) {
      message.tool_calls = reply.tool_calls.map((c, i) => ({ id: `call_${i}`, type: 'function', function: { name: c.name, arguments: JSON.stringify(c.args) } }));
    }
    json(res, 200, { choices: [{ index: 0, message, finish_reason: reply.finish_reason ?? 'stop' }] });
  }

  private answer(b: ChatBody): Reply {
    const sys = systemOf(b);
    const user = lastUser(b);
    // The jobs that aren't Ask. `silent` doesn't touch them: it's for what happens when Ask gets nothing.
    if (/^You copy lab results/.test(sys)) {
      const asImage = Array.isArray(b.messages[1]?.content);
      return { content: JSON.stringify(asImage ? { report: header(''), results: [] } : readLabReport(user)) };
    }
    if (/^You copy the written report/.test(sys)) return { content: JSON.stringify(readScanReport(user)) };
    if (/^You read the words of a doctor's visit/.test(sys)) return { content: JSON.stringify(visitSuggestions(user)) };
    if (user.includes('Reply with the single word')) return { content: 'ready' };
    if (user.includes('Call echo with n=7')) return { tool_calls: [{ name: 'echo', args: { n: 7 } }] };
    if (user.includes('The number seven, as JSON')) return { content: '{"n": 7}' };
    if (this.mode === 'silent') return { content: '' };
    const custom = this.onAsk?.(b);
    if (custom) return custom;
    return { content: 'I looked at the record. That is a question for your doctor.' };
  }
}

function json(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body));
}
