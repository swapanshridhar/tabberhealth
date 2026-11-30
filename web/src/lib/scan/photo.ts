// From a photo to a straight, cropped page, on the phone.

import { detectPage, detectTilt, toGray, type Point, type Quad } from './detect';

const MAX_SOURCE = 3200; // longest side kept from the camera, to stay within a phone's memory
const MAX_PAGE = 2400; // longest side of a finished page: plenty for reading small print
const FIND_SIZE = 500; // longest side of the copy used to find the page
const QUALITY = 0.85;

export interface Finished {
  jpeg: Blob;
  width: number;
  height: number;
}

export interface Found {
  quad: Quad | null;
  tilt: number;
}

function canvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('This browser can’t process photos.');
  return [c, ctx];
}

function fitted(w: number, h: number, longest: number): [number, number] {
  const k = Math.min(1, longest / Math.max(w, h));
  return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))];
}

/** Looks at a video frame or photo already on screen. */
export function findPageIn(src: CanvasImageSource, w: number, h: number, longest = FIND_SIZE): Found {
  const [sw, sh] = fitted(w, h, longest);
  const [, ctx] = canvas(sw, sh);
  ctx.drawImage(src, 0, 0, sw, sh);
  const gray = toGray(ctx.getImageData(0, 0, sw, sh).data, sw, sh);
  const quad = detectPage(gray, sw, sh);
  return { quad, tilt: quad ? 0 : detectTilt(gray, sw, sh) };
}

async function open(photo: Blob): Promise<ImageBitmap> {
  try {
    return await createImageBitmap(photo); // turned the right way up by the photo's own orientation tag
  } catch {
    throw new Error('TabberHealth couldn’t open that photo. Try taking it again.');
  }
}

export async function findPage(photo: Blob): Promise<Found> {
  const bmp = await open(photo);
  try {
    return findPageIn(bmp, bmp.width, bmp.height);
  } finally {
    bmp.close();
  }
}

/** Where (u, v) on the finished page (0 to 1) comes from on the photo. */
function pageToPhoto([p0, p1, p2, p3]: Quad) {
  const dx1 = p1.x - p2.x;
  const dx2 = p3.x - p2.x;
  const sx = p0.x - p1.x + p2.x - p3.x;
  const dy1 = p1.y - p2.y;
  const dy2 = p3.y - p2.y;
  const sy = p0.y - p1.y + p2.y - p3.y;
  const det = dx1 * dy2 - dx2 * dy1;
  const g = (sx * dy2 - dx2 * sy) / det;
  const h = (dx1 * sy - sx * dy1) / det;
  const a = p1.x - p0.x + g * p1.x;
  const b = p3.x - p0.x + h * p3.x;
  const d = p1.y - p0.y + g * p1.y;
  const e = p3.y - p0.y + h * p3.y;
  return (u: number, v: number): Point => {
    const k = g * u + h * v + 1;
    return { x: (a * u + b * v + p0.x) / k, y: (d * u + e * v + p0.y) / k };
  };
}

function straighten(src: ImageData, quad: Quad): ImageData {
  const px = quad.map((p) => ({ x: p.x * (src.width - 1), y: p.y * (src.height - 1) })) as Quad;
  const len = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
  const [w, h] = fitted(Math.max(len(px[0], px[1]), len(px[3], px[2])), Math.max(len(px[0], px[3]), len(px[1], px[2])), MAX_PAGE);
  const out = new ImageData(w, h);
  const map = pageToPhoto(px);
  const from = src.data;
  const to = out.data;
  const sw = src.width;
  const sh = src.height;
  for (let y = 0, o = 0; y < h; y++) {
    for (let x = 0; x < w; x++, o += 4) {
      const p = map(x / (w - 1), y / (h - 1));
      const x0 = Math.min(sw - 2, Math.max(0, Math.floor(p.x)));
      const y0 = Math.min(sh - 2, Math.max(0, Math.floor(p.y)));
      const fx = p.x - x0;
      const fy = p.y - y0;
      const i = (y0 * sw + x0) * 4;
      for (let c = 0; c < 3; c++) {
        const top = from[i + c] * (1 - fx) + from[i + 4 + c] * fx;
        const bottom = from[i + sw * 4 + c] * (1 - fx) + from[i + sw * 4 + 4 + c] * fx;
        to[o + c] = top * (1 - fy) + bottom * fy;
      }
      to[o + 3] = 255;
    }
  }
  return out;
}

function toJpeg(c: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    c.toBlob((b) => (b ? resolve(b) : reject(new Error('This browser can’t process photos.'))), 'image/jpeg', QUALITY);
  });
}

/** The finished page: cropped and straightened if the page was found, levelled
 *  if only its lines of text were, and otherwise the photo as it is. */
export async function finishPage(photo: Blob, { quad, tilt }: Found): Promise<Finished> {
  const bmp = await open(photo);
  try {
    if (quad) {
      const [sw, sh] = fitted(bmp.width, bmp.height, MAX_SOURCE);
      const [, ctx] = canvas(sw, sh);
      ctx.drawImage(bmp, 0, 0, sw, sh);
      const page = straighten(ctx.getImageData(0, 0, sw, sh), quad);
      const [out, octx] = canvas(page.width, page.height);
      octx.putImageData(page, 0, 0);
      return { jpeg: await toJpeg(out), width: page.width, height: page.height };
    }
    const [w, h] = fitted(bmp.width, bmp.height, MAX_PAGE);
    const rad = (tilt * Math.PI) / 180;
    const cw = Math.round(w * Math.abs(Math.cos(rad)) + h * Math.abs(Math.sin(rad)));
    const ch = Math.round(w * Math.abs(Math.sin(rad)) + h * Math.abs(Math.cos(rad)));
    const [out, ctx] = canvas(cw, ch);
    // white in the corners a turn leaves empty, like the paper
    ctx.fillStyle = 'white';
    ctx.fillRect(0, 0, cw, ch);
    ctx.translate(cw / 2, ch / 2);
    ctx.rotate(-rad);
    ctx.drawImage(bmp, -w / 2, -h / 2, w, h);
    return { jpeg: await toJpeg(out), width: cw, height: ch };
  } finally {
    bmp.close();
  }
}

/** The photo a quarter-turn clockwise, and the corners with it. */
export async function turnPhoto(photo: Blob, quad: Quad | null): Promise<{ photo: Blob; quad: Quad | null }> {
  const bmp = await open(photo);
  try {
    const [c, ctx] = canvas(bmp.height, bmp.width);
    ctx.translate(bmp.height, 0);
    ctx.rotate(Math.PI / 2);
    ctx.drawImage(bmp, 0, 0);
    const turned = await new Promise<Blob>((resolve, reject) => {
      c.toBlob((b) => (b ? resolve(b) : reject(new Error('This browser can’t process photos.'))), 'image/jpeg', 0.92);
    });
    const spin = (p: Point): Point => ({ x: 1 - p.y, y: p.x });
    return { photo: turned, quad: quad ? ([spin(quad[3]), spin(quad[0]), spin(quad[1]), spin(quad[2])] as Quad) : null };
  } finally {
    bmp.close();
  }
}
