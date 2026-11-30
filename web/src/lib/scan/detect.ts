// Finding a page in a photo, on the phone, with nothing to install. The bright
// sheet on a darker surface is found by its outline, and the corners from that.
//
// A wrong crop could cut a value off a report, so this only answers when it's
// sure; otherwise it returns null and the whole photo is kept.

export interface Point {
  x: number;
  y: number;
}
/** Top left, top right, bottom right, bottom left, as fractions of the photo. */
export type Quad = [Point, Point, Point, Point];

export function toGray(rgba: ArrayLike<number>, w: number, h: number): Uint8Array {
  const out = new Uint8Array(w * h);
  for (let i = 0, p = 0; i < out.length; i++, p += 4) {
    out[i] = (rgba[p] * 77 + rgba[p + 1] * 150 + rgba[p + 2] * 29) >> 8;
  }
  return out;
}

function blur(src: Uint8Array, w: number, h: number): Uint8Array {
  const a = new Uint8Array(src.length);
  const b = new Uint8Array(src.length);
  const R = 2;
  for (let y = 0; y < h; y++) {
    let sum = 0;
    for (let x = -R; x <= R; x++) sum += src[y * w + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) {
      a[y * w + x] = sum / (2 * R + 1);
      sum += src[y * w + Math.min(w - 1, x + R + 1)] - src[y * w + Math.max(0, x - R)];
    }
  }
  for (let x = 0; x < w; x++) {
    let sum = 0;
    for (let y = -R; y <= R; y++) sum += a[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) {
      b[y * w + x] = sum / (2 * R + 1);
      sum += a[Math.min(h - 1, y + R + 1) * w + x] - a[Math.max(0, y - R) * w + x];
    }
  }
  return b;
}

/** The brightness that best splits the picture in two (Otsu's method). */
function splitPoint(gray: Uint8Array): { t: number; gap: number } {
  const hist = new Array<number>(256).fill(0);
  for (const v of gray) hist[v]++;
  const total = gray.length;
  let all = 0;
  for (let i = 0; i < 256; i++) all += i * hist[i];
  let best = 0;
  let t = 128;
  let gap = 0;
  let darkN = 0;
  let darkSum = 0;
  for (let i = 0; i < 256; i++) {
    darkN += hist[i];
    if (!darkN) continue;
    const brightN = total - darkN;
    if (!brightN) break;
    darkSum += i * hist[i];
    const darkMean = darkSum / darkN;
    const brightMean = (all - darkSum) / brightN;
    const score = darkN * brightN * (darkMean - brightMean) ** 2;
    if (score > best) {
      best = score;
      t = i;
      gap = brightMean - darkMean;
    }
  }
  return { t, gap };
}

/** The largest connected bright area, as a 0/1 mask. */
function largestArea(gray: Uint8Array, t: number, w: number): { mask: Uint8Array; size: number } {
  const label = new Int32Array(gray.length);
  const stack = new Int32Array(gray.length);
  let bestLabel = 0;
  let bestSize = 0;
  let next = 0;
  for (let start = 0; start < gray.length; start++) {
    if (gray[start] <= t || label[start]) continue;
    next++;
    let size = 0;
    let top = 0;
    stack[top++] = start;
    label[start] = next;
    while (top) {
      const i = stack[--top];
      size++;
      const x = i % w;
      if (x > 0 && gray[i - 1] > t && !label[i - 1]) (label[i - 1] = next), (stack[top++] = i - 1);
      if (x < w - 1 && gray[i + 1] > t && !label[i + 1]) (label[i + 1] = next), (stack[top++] = i + 1);
      if (i >= w && gray[i - w] > t && !label[i - w]) (label[i - w] = next), (stack[top++] = i - w);
      if (i < gray.length - w && gray[i + w] > t && !label[i + w]) (label[i + w] = next), (stack[top++] = i + w);
    }
    if (size > bestSize) {
      bestSize = size;
      bestLabel = next;
    }
  }
  const mask = new Uint8Array(gray.length);
  for (let i = 0; i < gray.length; i++) if (label[i] === bestLabel) mask[i] = 1;
  return { mask, size: bestSize };
}

function cross(o: Point, a: Point, b: Point) {
  return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
}

function hull(points: Point[]): Point[] {
  const pts = [...points].sort((a, b) => a.x - b.x || a.y - b.y);
  const half = (list: Point[]) => {
    const out: Point[] = [];
    for (const p of list) {
      while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], p) <= 0) out.pop();
      out.push(p);
    }
    out.pop();
    return out;
  };
  return [...half(pts), ...half(pts.reverse())];
}

const dist2 = (a: Point, b: Point) => (a.x - b.x) ** 2 + (a.y - b.y) ** 2;

function area(q: Point[]): number {
  let s = 0;
  for (let i = 0; i < q.length; i++) {
    const a = q[i];
    const b = q[(i + 1) % q.length];
    s += a.x * b.y - b.x * a.y;
  }
  return Math.abs(s) / 2;
}

/** Four corners of a roughly four-sided outline: the two furthest apart, then
 *  the furthest from the line between them, on each side of it. */
function corners(h: Point[]): Point[] | null {
  if (h.length < 4) return null;
  let a = h[0];
  let c = h[1];
  let far = -1;
  for (let i = 0; i < h.length; i++) {
    for (let j = i + 1; j < h.length; j++) {
      const d = dist2(h[i], h[j]);
      if (d > far) {
        far = d;
        a = h[i];
        c = h[j];
      }
    }
  }
  let b: Point | null = null;
  let d: Point | null = null;
  let bestB = 1;
  let bestD = -1;
  for (const p of h) {
    const side = cross(a, c, p);
    if (side > bestB) {
      bestB = side;
      b = p;
    }
    if (side < bestD) {
      bestD = side;
      d = p;
    }
  }
  return b && d ? [a, b, c, d] : null;
}

function inOrder(q: Point[]): Quad {
  const cx = q.reduce((s, p) => s + p.x, 0) / 4;
  const cy = q.reduce((s, p) => s + p.y, 0) / 4;
  const round = [...q].sort((p, r) => Math.atan2(p.y - cy, p.x - cx) - Math.atan2(r.y - cy, r.x - cx)); // clockwise on screen
  let first = 0;
  round.forEach((p, i) => {
    if (p.x + p.y < round[first].x + round[first].y) first = i;
  });
  return [0, 1, 2, 3].map((i) => round[(first + i) % 4]) as Quad;
}

function inQuad(q: Quad, x: number, y: number): boolean {
  for (let i = 0; i < 4; i++) {
    if (cross(q[i], q[(i + 1) % 4], { x, y }) < 0) return false;
  }
  return true;
}

function angleAt(a: Point, b: Point, c: Point): number {
  const v1 = { x: a.x - b.x, y: a.y - b.y };
  const v2 = { x: c.x - b.x, y: c.y - b.y };
  const cos = (v1.x * v2.x + v1.y * v2.y) / Math.sqrt((v1.x ** 2 + v1.y ** 2) * (v2.x ** 2 + v2.y ** 2));
  return (Math.acos(Math.max(-1, Math.min(1, cos))) * 180) / Math.PI;
}

/** The page in a small grayscale photo (about 500 pixels across is plenty), or
 *  null if it isn't clear. */
export function detectPage(gray: Uint8Array, w: number, h: number): Quad | null {
  const soft = blur(gray, w, h);
  const { t, gap } = splitPoint(soft);
  if (gap < 40) return null; // no clear sheet against a surface

  const { mask, size } = largestArea(soft, t, w);
  if (size < w * h * 0.2) return null;

  // bright right across three or four sides means it's the surface, or a close-up with no edges to find
  const across = (n: number, at: (i: number) => number) => {
    let hits = 0;
    for (let i = 0; i < n; i++) hits += mask[at(i)];
    return hits / n > 0.5;
  };
  const sides = [
    across(w, (i) => i),
    across(w, (i) => (h - 1) * w + i),
    across(h, (i) => i * w),
    across(h, (i) => i * w + w - 1),
  ].filter(Boolean).length;
  if (sides >= 3) return null;

  // each row's two ends give the outline
  const edge: Point[] = [];
  const spans: [number, number, number][] = [];
  for (let y = 0; y < h; y++) {
    let lo = -1;
    let hi = -1;
    for (let x = 0; x < w; x++) {
      if (mask[y * w + x]) {
        if (lo < 0) lo = x;
        hi = x;
      }
    }
    if (lo >= 0) {
      edge.push({ x: lo, y }, { x: hi, y });
      spans.push([y, lo, hi]);
    }
  }
  const four = corners(hull(edge));
  if (!four) return null;
  const q = inOrder(four);
  const quadArea = area(q);
  if (quadArea < w * h * 0.2) return null;
  // the outline has to really be four-sided: a second sheet touching this one isn't, and
  // the corners found would cut part of the page off. Text counts as paper here. Blur
  // softens the edge by a pixel or so all the way round, whatever the size of the picture.
  let filled = 0;
  let outside = 0;
  for (const [y, lo, hi] of spans) {
    filled += hi - lo + 1;
    for (let x = lo; x <= hi; x++) if (!inQuad(q, x, y)) outside++;
  }
  let around = 0;
  for (let i = 0; i < 4; i++) around += Math.sqrt(dist2(q[i], q[(i + 1) % 4]));
  if (outside > filled * 0.005 + around * 1.5 || (quadArea - (filled - outside)) / quadArea > 0.08) return null;
  for (let i = 0; i < 4; i++) {
    const angle = angleAt(q[(i + 3) % 4], q[i], q[(i + 1) % 4]);
    if (angle < 50 || angle > 130) return null;
  }
  return q.map((p) => ({ x: p.x / (w - 1), y: p.y / (h - 1) })) as Quad;
}

/**
 * How many degrees a close-up with no page edges is tilted, from its lines of
 * text: rows of ink line up best at the right angle. 0 if there's no clear answer.
 */
export function detectTilt(gray: Uint8Array, w: number, h: number): number {
  const soft = blur(gray, w, h);
  const { t, gap } = splitPoint(gray);
  if (gap < 25) return 0;
  const ink: Point[] = [];
  const step = Math.max(1, Math.floor((w * h) / 40000));
  for (let i = 0; i < gray.length; i += step) {
    // darker than its surroundings, so a shadow across the page doesn't count as text
    if (gray[i] <= t && soft[i] - gray[i] > 12) ink.push({ x: i % w, y: Math.floor(i / w) });
  }
  if (ink.length < 200) return 0;
  const score = (deg: number) => {
    const rad = (deg * Math.PI) / 180;
    const sin = Math.sin(rad);
    const cos = Math.cos(rad);
    const rows = new Float64Array(h * 2 + w);
    for (const p of ink) rows[Math.round(p.y * cos - p.x * sin + w)]++;
    let s = 0;
    for (const r of rows) s += r * r;
    return s;
  };
  let best = 0;
  let bestScore = score(0);
  const flat = bestScore;
  for (let deg = -12; deg <= 12; deg += 0.5) {
    const s = score(deg);
    if (s > bestScore) {
      bestScore = s;
      best = deg;
    }
  }
  for (const deg of [best - 0.25, best + 0.25]) {
    const s = score(deg);
    if (s > bestScore) {
      bestScore = s;
      best = deg;
    }
  }
  return bestScore > flat * 1.08 ? best : 0;
}
