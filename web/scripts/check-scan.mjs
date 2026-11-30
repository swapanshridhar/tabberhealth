// Fails if finding a page in a photo, or the PDF made from the pages, goes
// wrong. Uses made-up pictures drawn here, never a real report. The rule that
// matters most: when it isn't sure, it must keep the whole photo (null), since
// a bad crop could cut a value off a report.
import { readFileSync } from 'node:fs';
import { transformWithOxc } from 'vite';

async function load(file) {
  const path = new URL(`../src/lib/scan/${file}`, import.meta.url);
  const { code } = await transformWithOxc(readFileSync(path, 'utf8'), file, { lang: 'ts' });
  return import(`data:text/javascript,${encodeURIComponent(code)}`);
}
const { detectPage, detectTilt } = await load('detect.ts');
const { jpegsToPdf } = await load('pdf.ts');

const W = 500;
const H = 660;
let seed = 7;
const noise = (n) => {
  seed = (seed * 1664525 + 1013904223) >>> 0;
  return (seed / 2 ** 32 - 0.5) * n;
};

// a dim desk with light falling off across it
function desk(w = W, h = H, level = 70) {
  const g = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) g[y * w + x] = level + (20 * x) / w - (15 * y) / h + noise(14);
  return g;
}

const inside = (q, x, y) => {
  let sign = 0;
  for (let i = 0; i < 4; i++) {
    const a = q[i];
    const b = q[(i + 1) % 4];
    const c = (b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x);
    if (c !== 0) {
      if (sign && Math.sign(c) !== sign) return false;
      sign = Math.sign(c);
    }
  }
  return true;
};

// paper with rows of "text" that run along its top edge
function drawPage(g, q, w = W, h = H) {
  const top = { x: q[1].x - q[0].x, y: q[1].y - q[0].y };
  const side = { x: q[3].x - q[0].x, y: q[3].y - q[0].y };
  const det = top.x * side.y - top.y * side.x;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (!inside(q, x, y)) continue;
      const v = ((x - q[0].x) * side.y - (y - q[0].y) * side.x) / det;
      const u = ((y - q[0].y) * top.x - (x - q[0].x) * top.y) / det;
      const text = u > 0.08 && u < 0.92 && v > 0.08 && v < 0.92 && Math.floor(v * 40) % 2 === 0 && Math.floor(u * 28) % 5 !== 0;
      g[y * w + x] = (text ? 60 : 225) + noise(8);
    }
  }
  return g;
}

const problems = [];
function closeTo(name, truth, got, within = 0.02) {
  if (!got) return problems.push(`${name}: found no page`);
  truth.forEach((p, i) => {
    const off = Math.hypot(p.x / (W - 1) - got[i].x, p.y / (H - 1) - got[i].y);
    if (off > within) problems.push(`${name}: corner ${i} is ${(off * 100).toFixed(1)}% off`);
  });
}
const rect = (x0, y0, x1, y1) => [{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }];
function turned(deg) {
  const r = (deg * Math.PI) / 180;
  return rect(-160, -220, 160, 220).map((p) => ({
    x: W / 2 + p.x * Math.cos(r) - p.y * Math.sin(r),
    y: H / 2 + p.x * Math.sin(r) + p.y * Math.cos(r),
  }));
}

for (const [name, q] of [
  ['straight page', rect(70, 80, 430, 580)],
  ['turned page', turned(9)],
  ['turned the other way', turned(-14)],
  ['photographed at an angle', [{ x: 110, y: 90 }, { x: 390, y: 75 }, { x: 460, y: 600 }, { x: 45, y: 585 }]],
]) {
  closeTo(name, q, detectPage(drawPage(desk(), q), W, H));
}

// must keep the whole photo
function unsure(name, g) {
  if (detectPage(g, W, H)) problems.push(`${name}: cropped when it should keep the whole photo`);
}
unsure('empty desk', desk());
unsure('close-up with no edges', drawPage(desk(), rect(-40, -40, W + 40, H + 40)));
unsure('white page on a white table', desk(W, H, 215));
const small = drawPage(desk(), rect(200, 280, 300, 380));
unsure('a small slip of paper', small);
const stuck = drawPage(desk(), rect(70, 80, 430, 580));
drawPage(stuck, rect(0, 300, 70, 360)); // a second sheet touching the first
unsure('something stuck to the page', stuck);

// tilt of a close-up, read from its lines of text
for (const deg of [4, -7]) {
  const r = (deg * Math.PI) / 180;
  const g = new Uint8Array(W * H).fill(230);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const row = (y - H / 2) * Math.cos(r) - (x - W / 2) * Math.sin(r);
      if (((Math.round(row) % 14) + 14) % 14 < 3 && noise(1) > -0.3) g[y * W + x] = 50;
    }
  }
  const got = detectTilt(g, W, H);
  if (Math.abs(got - deg) > 0.6) problems.push(`tilt of ${deg}°: read as ${got}°`);
}
if (detectTilt(desk(W, H, 215), W, H) !== 0) problems.push('tilt read from a page with no text');

// the PDF: a real page tree, and an index that points at every object
const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 0xff, 0xd9]);
const pdf = jpegsToPdf([{ jpeg, width: 1000, height: 1400 }, { jpeg, width: 1400, height: 1000 }, { jpeg, width: 900, height: 900 }]);
const text = Buffer.from(pdf).toString('latin1');
if (!text.startsWith('%PDF-1.4') || !text.endsWith('%%EOF\n')) problems.push('PDF: not a PDF');
if (!text.includes('/Count 3')) problems.push('PDF: wrong page count');
if (!text.includes('/MediaBox [0 0 700.00 500.00]')) problems.push('PDF: page size should follow the photo');
const xref = Number(/startxref\n(\d+)/.exec(text)?.[1]);
if (text.slice(xref, xref + 4) !== 'xref') problems.push('PDF: startxref is wrong');
const entries = text.slice(xref).split('\n').slice(3).filter((l) => / 00000 n /.test(l));
if (entries.length !== 2 + 3 * 3) problems.push(`PDF: ${entries.length} objects in the index`);
entries.forEach((l, i) => {
  if (text.slice(Number(l.slice(0, 10))).split('\n')[0] !== `${i + 1} 0 obj`) problems.push(`PDF: index is wrong for object ${i + 1}`);
});

if (problems.length) {
  console.error('check:scan:\n' + problems.join('\n'));
  process.exit(1);
}
console.log('check:scan: pages found, unclear photos kept whole, PDF well formed');
