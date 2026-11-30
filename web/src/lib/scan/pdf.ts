// One PDF from a few JPEGs. The format is simple enough that a page of code is
// all a phone needs, and the JPEG bytes go in as they are, with no re-encoding.

export interface PdfPage {
  jpeg: Uint8Array;
  width: number;
  height: number;
}

/** Pixels per point: the server renders pages at twice their size to read them
 *  (pdf.render_page), so each photo pixel is read as one pixel. */
const PX_PER_PT = 2;

export function jpegsToPdf(pages: PdfPage[]): Uint8Array<ArrayBuffer> {
  const enc = new TextEncoder();
  const parts: Uint8Array[] = [];
  let at = 0;
  const offsets: number[] = [];
  const add = (b: Uint8Array | string) => {
    const bytes = typeof b === 'string' ? enc.encode(b) : b;
    parts.push(bytes);
    at += bytes.length;
  };
  const object = (n: number, body: () => void) => {
    offsets[n] = at;
    add(`${n} 0 obj\n`);
    body();
    add('\nendobj\n');
  };

  // a comment of high bytes marks the file as binary, as the format recommends
  add('%PDF-1.4\n%');
  add(new Uint8Array([0xe2, 0xe3, 0xcf, 0xd3, 0x0a]));

  // 1 catalog, 2 page list, then page, contents and image for each page
  const pageObj = (i: number) => 3 + i * 3;
  object(1, () => add('<< /Type /Catalog /Pages 2 0 R >>'));
  object(2, () => add(`<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((_, i) => `${pageObj(i)} 0 R`).join(' ')}] >>`));
  pages.forEach((p, i) => {
    const n = pageObj(i);
    const w = (p.width / PX_PER_PT).toFixed(2);
    const h = (p.height / PX_PER_PT).toFixed(2);
    object(n, () =>
      add(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Contents ${n + 1} 0 R /Resources << /XObject << /Im0 ${n + 2} 0 R >> >> >>`),
    );
    const draw = `q ${w} 0 0 ${h} 0 0 cm /Im0 Do Q`;
    object(n + 1, () => add(`<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`));
    object(n + 2, () => {
      add(
        `<< /Type /XObject /Subtype /Image /Width ${p.width} /Height ${p.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${p.jpeg.length} >>\nstream\n`,
      );
      add(p.jpeg);
      add('\nendstream');
    });
  });

  const count = 3 + pages.length * 3;
  const xref = at;
  add(`xref\n0 ${count}\n0000000000 65535 f \n`);
  for (let n = 1; n < count; n++) add(`${String(offsets[n]).padStart(10, '0')} 00000 n \n`);
  add(`trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);

  const out = new Uint8Array(at);
  let o = 0;
  for (const p of parts) {
    out.set(p, o);
    o += p.length;
  }
  return out;
}
