// Sending scan files: a CD can be gigabytes and thousands of files, so each file goes in pieces, a few files
// at a time, and a piece that fails is sent again from where the server says it got to.
import { api, ApiError } from '@/api/client';

export interface Sent {
  bytes: number;
  total: number;
}

async function putPiece(url: string, body: Blob, signal: AbortSignal): Promise<{ offset: number } | { carryOn: number }> {
  const res = await fetch(url, { method: 'PUT', body, credentials: 'same-origin', signal, headers: { 'Content-Type': 'application/octet-stream' } });
  const data = await res.json().catch(() => null);
  if (res.status === 409 && typeof data?.offset === 'number') return { carryOn: data.offset };
  if (!res.ok) throw new ApiError(res.status, typeof data?.detail === 'string' ? data.detail : 'The files couldn’t be sent. Try again.');
  return data;
}

async function sendOne(base: string, n: number, file: File, chunk: number, signal: AbortSignal, progress: (d: number) => void): Promise<void> {
  let offset = 0;
  let tries = 0;
  while (offset < file.size) {
    const end = Math.min(file.size, offset + chunk);
    try {
      const got = await putPiece(`${base}/files/${n}?offset=${offset}`, file.slice(offset, end), signal);
      const next = 'offset' in got ? got.offset : got.carryOn;
      progress(next - offset);
      offset = next;
      tries = 0;
    } catch (e) {
      if (signal.aborted || (e instanceof ApiError && e.status >= 400 && e.status < 500) || e instanceof ApiError && e.status === 507 || ++tries > 5) throw e;
      await new Promise((ok) => setTimeout(ok, 1000 * tries)); // a phone on the move: wait, then carry on
    }
  }
}

/** Send the files and start reading them. Returns the import's id. */
export async function sendScans(pid: string, files: File[], onProgress: (s: Sent) => void, signal: AbortSignal): Promise<string> {
  const start = await api.post<{ id: string; chunk_bytes: number }>(`/people/${pid}/scan-imports`);
  const base = `/api/people/${pid}/scan-imports/${start.id}`;
  const total = files.reduce((s, f) => s + f.size, 0);
  let bytes = 0;
  const progress = (d: number) => {
    bytes += d;
    onProgress({ bytes, total });
  };
  let next = 0;
  const lane = async () => {
    while (next < files.length) {
      const n = next++;
      await sendOne(base, n, files[n], start.chunk_bytes, signal, progress);
    }
  };
  try {
    await Promise.all(Array.from({ length: Math.min(4, files.length) }, lane));
    await api.post(`/people/${pid}/scan-imports/${start.id}/finish`);
  } catch (e) {
    await api.del(`/people/${pid}/scan-imports/${start.id}`).catch(() => undefined);
    throw e;
  }
  return start.id;
}

/** Every file in what was dropped, folders included: a CD's files sit a few folders down. */
export async function droppedFiles(items: DataTransferItemList | null, fallback: FileList | null): Promise<File[]> {
  const entries = Array.from(items ?? [])
    .map((i) => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null))
    .filter((e): e is FileSystemEntry => !!e);
  if (!entries.length) return Array.from(fallback ?? []);
  const out: File[] = [];
  const walk = async (e: FileSystemEntry): Promise<void> => {
    if (e.isFile) {
      out.push(await new Promise<File>((ok, no) => (e as FileSystemFileEntry).file(ok, no)));
    } else if (e.isDirectory) {
      const reader = (e as FileSystemDirectoryEntry).createReader();
      for (;;) {
        const batch = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no));
        if (!batch.length) break;
        for (const b of batch) await walk(b);
      }
    }
  };
  for (const e of entries) await walk(e);
  return out;
}

/** What a CD has that isn't worth sending: a Mac's hidden files, and empty ones. */
export const worthSending = (f: File) => f.size > 0 && !f.name.startsWith('.') && !/(^|\/)__MACOSX\//.test((f as File & { webkitRelativePath?: string }).webkitRelativePath ?? '');
