// A small fetch wrapper: same-origin cookie session, JSON in and out, and an
// error type that carries the server's plain-language message.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Listener = () => void;
const unauthorized = new Set<Listener>();

/** Called when any request comes back 401 (session ended). */
export function onUnauthorized(fn: Listener): () => void {
  unauthorized.add(fn);
  return () => unauthorized.delete(fn);
}

/** No answer at all: the server is down, or this device isn't on its network. */
export const cantReach = () => new ApiError(0, "Can't reach TabberHealth. Check that the server is running.");

function messageFrom(status: number, body: unknown): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === 'string') return d;
    if (Array.isArray(d) && d.length) {
      const first = d[0] as { msg?: string; loc?: unknown[] };
      const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : '';
      const msg = (first.msg ?? 'Check this field').replace(/^Value error, /, '');
      return field && field !== 'body' ? `${field.replace(/_/g, ' ')}: ${msg}` : msg;
    }
  }
  if (status === 0) return cantReach().message;
  if (status >= 500) return 'Something went wrong on the server. Try again in a moment.';
  if (status === 404) return "That isn't here any more.";
  if (status === 403) return "You don't have access to that.";
  return 'That didn’t work. Try again.';
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body instanceof Blob) {
    init.body = body; // sent as it is, as the raw request body
    (init.headers as Record<string, string>)['Content-Type'] = body.type || 'application/octet-stream';
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
  }
  let res: Response;
  try {
    res = await fetch(path.startsWith('/api') ? path : `/api${path}`, init);
  } catch {
    throw new ApiError(0, messageFrom(0, null));
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    if (res.status === 401 && !path.endsWith('/login')) unauthorized.forEach((fn) => fn());
    throw new ApiError(res.status, messageFrom(res.status, data));
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body ?? {}),
  del: <T>(path: string) => request<T>('DELETE', path),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, form),
  /** A file or recording as the raw request body, with its own type. */
  send: <T>(path: string, blob: Blob) => request<T>('POST', path, blob),
};

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return 'That didn’t work. Try again.';
}

export const pageUrl = (docId: string, page: number) => `/api/documents/${docId}/pages/${page}.png`;
export const fileUrl = (docId: string) => `/api/documents/${docId}/file`;
export const paperFileUrl = (pid: string, paperId: string, n: number) => `/api/people/${pid}/paperwork/${paperId}/files/${n}`;
/** A picture of an insurance card that's on the emergency card, which emergency-only access can see too. */
export const cardInsuranceUrl = (pid: string, paperId: string, n: number) => `/api/people/${pid}/emergency/insurance/${paperId}/${n}.png`;
