// Scan images, fetched one at a time near the one on screen, kept within a memory budget, and drawn with
// brightness and contrast (window and level) applied here, so dragging is instant. The server sends each
// picture as its stored values (backend/tabberhealth/ingest/scan_render.py): 8 bytes of lengths, a JSON
// header padded to a multiple of 8, then the pixels, little-endian. The browser undoes the gzip itself.

export type Kind = 'int16' | 'uint16' | 'uint8' | 'rgb8';

export interface Frame {
  rows: number;
  cols: number;
  kind: Kind;
  slope: number;
  intercept: number;
  /** The windows saved in the file: [centre, width], in real units (for a CT, Hounsfield units). */
  windows: [number, number][];
  /** One that fits this image's values, for files that don't say. */
  auto: [number, number];
  invert: boolean;
  /** Height of a pixel over its width. */
  aspect: number;
  frame_ms: number | null;
  shrunk: boolean;
  data: Int16Array | Uint16Array | Uint8Array;
  bytes: number;
}

type Entry =
  | { state: 'loading'; ctrl: AbortController }
  | { state: 'ok'; frame: Frame; used: number }
  | { state: 'error'; message: string };

export const keyOf = (imageId: string, frame: number) => `${imageId}:${frame}`;

function parse(buf: ArrayBuffer): Frame {
  const head = new DataView(buf, 0, 8).getUint32(0, true);
  const meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, head)));
  const at = 8 + head;
  const n = buf.byteLength - at;
  const data = meta.kind === 'int16' ? new Int16Array(buf, at, n / 2) : meta.kind === 'uint16' ? new Uint16Array(buf, at, n / 2) : new Uint8Array(buf, at, n);
  return { ...meta, data, bytes: buf.byteLength };
}

/**
 * What's on screen and near it. `want` says which keys matter, most wanted first; anything still loading
 * that no longer matters is cancelled, and the least recently used images go when over budget.
 */
export class FrameStore {
  private map = new Map<string, Entry>();
  private queue: string[] = [];
  private active = 0;
  private bytes = 0;
  private tick = 0;
  private listeners = new Set<() => void>();
  /** Goes up whenever something arrives, for React to notice. */
  version = 0;

  constructor(
    private pid: string,
    private maxEdge: number,
    private budget: number,
    private concurrency: number,
  ) {}

  subscribe(fn: () => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  get(key: string): Frame | { error: string } | null {
    const e = this.map.get(key);
    if (!e) return null;
    if (e.state === 'ok') {
      e.used = ++this.tick;
      return e.frame;
    }
    return e.state === 'error' ? { error: e.message } : null;
  }

  want(keys: string[]): void {
    const wanted = new Set(keys);
    for (const [k, e] of this.map) {
      if (e.state === 'loading' && !wanted.has(k)) {
        e.ctrl.abort();
        this.map.delete(k);
      }
    }
    this.queue = keys.filter((k) => !this.map.has(k));
    this.pump();
  }

  dispose(): void {
    for (const e of this.map.values()) if (e.state === 'loading') e.ctrl.abort();
    this.map.clear();
    this.listeners.clear();
  }

  private pump(): void {
    while (this.active < this.concurrency && this.queue.length) {
      const k = this.queue.shift()!;
      if (!this.map.has(k)) void this.load(k);
    }
  }

  private async load(key: string): Promise<void> {
    const ctrl = new AbortController();
    const entry: Entry = { state: 'loading', ctrl };
    this.map.set(key, entry);
    this.active += 1;
    const [id, n] = key.split(':');
    try {
      for (let attempt = 0; ; attempt++) {
        const res = await fetch(`/api/people/${this.pid}/scan-images/${id}/frames/${n}?max=${this.maxEdge}`, { credentials: 'same-origin', signal: ctrl.signal });
        if (res.status === 503 && attempt < 4) {
          await new Promise((ok) => setTimeout(ok, 800 * (attempt + 1)));
          continue; // the server is opening others: wait a moment
        }
        if (!res.ok) {
          let message = 'This image can’t be opened. The other images still can.';
          try {
            const body = await res.json();
            if (typeof body?.detail === 'string') message = body.detail;
          } catch {
            /* the plain words above will do */
          }
          if (this.map.get(key) === entry) this.map.set(key, { state: 'error', message });
          break;
        }
        const frame = parse(await res.arrayBuffer());
        if (this.map.get(key) !== entry) break;
        this.map.set(key, { state: 'ok', frame, used: ++this.tick });
        this.bytes += frame.bytes;
        this.evict(key);
        break;
      }
    } catch (e) {
      if (this.map.get(key) === entry) {
        if ((e as Error).name === 'AbortError') this.map.delete(key);
        else this.map.set(key, { state: 'error', message: 'This image couldn’t be fetched. Check the connection; the others may still open.' });
      }
    } finally {
      this.active -= 1;
      this.version += 1;
      this.listeners.forEach((fn) => fn());
      this.pump();
    }
  }

  private evict(keep: string): void {
    if (this.bytes <= this.budget) return;
    const ok = [...this.map.entries()].filter(([k, e]) => e.state === 'ok' && k !== keep) as [string, Extract<Entry, { state: 'ok' }>][];
    ok.sort((a, b) => a[1].used - b[1].used);
    for (const [k, e] of ok) {
      if (this.bytes <= this.budget) break;
      this.map.delete(k);
      this.bytes -= e.frame.bytes;
    }
  }
}

/** The default window: the file's own first one, else one that fits the values. */
export function defaultWindow(f: Frame): [number, number] {
  return f.windows[0] ?? f.auto;
}

let lut: { key: string; table: Uint8ClampedArray } | null = null;

/** Real value -> grey, by the straight-line window DICOM defines (PS3.3 C.11.2.1.2). */
function table(f: Frame, centre: number, width: number, invert: boolean): Uint8ClampedArray {
  const key = `${f.kind}|${f.slope}|${f.intercept}|${centre}|${width}|${invert}`;
  if (lut?.key === key) return lut.table;
  const size = f.kind === 'int16' || f.kind === 'uint16' ? 65536 : 256;
  const offset = f.kind === 'int16' ? -32768 : 0;
  const slope = f.kind === 'rgb8' ? 1 : f.slope;
  const intercept = f.kind === 'rgb8' ? 0 : f.intercept;
  const w = Math.max(1, width);
  const t = new Uint8ClampedArray(size);
  for (let i = 0; i < size; i++) {
    const v = (i + offset) * slope + intercept;
    const g = ((v - (centre - 0.5)) / (w - 1 || 1) + 0.5) * 255;
    t[i] = invert ? 255 - g : g;
  }
  lut = { key, table: t };
  return t;
}

/** Draw one picture into a canvas the size of its pixels. */
export function draw(canvas: HTMLCanvasElement, f: Frame, centre: number, width: number, invert: boolean): void {
  if (canvas.width !== f.cols) canvas.width = f.cols;
  if (canvas.height !== f.rows) canvas.height = f.rows;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const img = ctx.createImageData(f.cols, f.rows);
  const out = img.data;
  const t = table(f, centre, width, invert !== f.invert);
  const px = f.rows * f.cols;
  const d = f.data;
  if (f.kind === 'rgb8') {
    for (let i = 0, j = 0; i < px; i++, j += 4) {
      out[j] = t[d[i * 3]];
      out[j + 1] = t[d[i * 3 + 1]];
      out[j + 2] = t[d[i * 3 + 2]];
      out[j + 3] = 255;
    }
  } else {
    const offset = f.kind === 'int16' ? 32768 : 0;
    for (let i = 0, j = 0; i < px; i++, j += 4) {
      const g = t[d[i] + offset];
      out[j] = g;
      out[j + 1] = g;
      out[j + 2] = g;
      out[j + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}

/** How big a picture to ask for: about the screen's own pixels, less on a phone. */
export function sizeForScreen(): { maxEdge: number; budget: number; concurrency: number; around: number } {
  const coarse = window.matchMedia?.('(pointer: coarse)').matches ?? false;
  const px = Math.max(window.screen?.width ?? 1024, window.screen?.height ?? 768) * (window.devicePixelRatio || 1);
  const mem = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 4;
  return {
    maxEdge: Math.round(Math.min(coarse ? 1536 : 2048, Math.max(512, px))),
    budget: (mem <= 2 ? 32 : mem <= 4 ? 64 : 160) * 1024 * 1024,
    concurrency: coarse ? 2 : 3,
    around: coarse ? 3 : 6,
  };
}

/** CT windows in plain words. Centre and width in Hounsfield units: the usual starting points, nothing more. */
export const CT_PRESETS: { id: string; label: string; window: [number, number] }[] = [
  { id: 'soft', label: 'Soft tissue', window: [40, 400] },
  { id: 'lung', label: 'Lung', window: [-600, 1500] },
  { id: 'bone', label: 'Bone', window: [400, 1800] },
  { id: 'brain', label: 'Brain', window: [40, 80] },
];
