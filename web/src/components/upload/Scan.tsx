import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError, errorMessage } from '@/api/client';
import { invalidatePerson, keys } from '@/api/hooks';
import type { Person, ReportsResponse, UploadResponse } from '@/api/types';
import { Button, Icon } from '@/components/ui';
import { isoDay, plural } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import type { Point, Quad } from '@/lib/scan/detect';
import { jpegsToPdf } from '@/lib/scan/pdf';
import { findPage, findPageIn, finishPage, turnPhoto, type Finished } from '@/lib/scan/photo';
import { keepForLater } from '@/lib/share';
import { useToast } from '@/lib/toast';

interface Page {
  id: number;
  photo: Blob;
  quad: Quad | null;
  tilt: number;
  done: (Finished & { url: string }) | null;
}

const FRAME: Quad = [
  { x: 0, y: 0 },
  { x: 1, y: 0 },
  { x: 1, y: 1 },
  { x: 0, y: 1 },
];
const points = (q: Quad) => q.map((p) => `${p.x},${p.y}`).join(' ');

/** A real photo from the camera where the phone offers one: a video frame has far
 *  fewer pixels, and small print needs them. */
async function fullStill(v: HTMLVideoElement): Promise<Blob | null> {
  const Capture = (window as unknown as { ImageCapture?: new (t: MediaStreamTrack) => { takePhoto: () => Promise<Blob> } }).ImageCapture;
  const track = (v.srcObject as MediaStream | null)?.getVideoTracks()[0];
  if (!Capture || !track) return null;
  try {
    const giveUp = new Promise<null>((resolve) => window.setTimeout(() => resolve(null), 4000));
    return await Promise.race([new Capture(track).takePhoto(), giveUp]);
  } catch {
    return null;
  }
}

/**
 * Photographing a paper report, as many pages as it has. The camera stays open
 * between pages, each page is cropped and straightened here on the phone, and
 * "Add" sends one PDF. Nothing asks whose it is: the name on it says, unless
 * someone chose on the upload sheet (`chosen`), which is never overruled.
 *
 * Called "photograph", not "scan": in TabberHealth a scan is an X-ray or an MRI.
 */
export function ScanDialog({ open, onClose, person, chosen = false }: { open: boolean; onClose: () => void; person: Person | null; chosen?: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, tn } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const shots = useRef(0);
  const [camera, setCamera] = useState<'starting' | 'live' | 'none'>('starting');
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [live, setLive] = useState<Quad | null>(null);
  const [flash, setFlash] = useState(false);
  const [pages, setPages] = useState<Page[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pagesRef = useRef(pages);
  pagesRef.current = pages;

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  // the camera runs only while this is open
  useEffect(() => {
    if (!open) return;
    let stream: MediaStream | null = null;
    let stopped = false;
    setCamera('starting');
    setSize(null);
    (async () => {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error('none');
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: 'environment' }, width: { ideal: 3840 }, height: { ideal: 2160 } },
        });
        if (stopped) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        const v = video.current;
        if (!v) return;
        v.srcObject = stream;
        await v.play();
        setSize({ w: v.videoWidth, h: v.videoHeight });
        setCamera('live');
      } catch {
        // no camera access from the page (refused, or not https): the phone's own camera app still works
        if (!stopped) setCamera('none');
      }
    })();
    return () => {
      stopped = true;
      stream?.getTracks().forEach((t) => t.stop());
      if (video.current) video.current.srcObject = null;
      setLive(null);
    };
  }, [open]);

  // outline the page in the viewfinder, so it's clear what will be kept
  useEffect(() => {
    if (camera !== 'live' || editing !== null) return;
    const t = window.setInterval(() => {
      const v = video.current;
      if (v?.videoWidth) setLive(findPageIn(v, v.videoWidth, v.videoHeight, 320).quad);
    }, 450);
    return () => window.clearInterval(t);
  }, [camera, editing]);

  useEffect(() => {
    if (open) return;
    pagesRef.current.forEach((p) => p.done && URL.revokeObjectURL(p.done.url));
    setPages([]);
    setEditing(null);
    setError(null);
    setSending(false);
  }, [open]);

  const finish = useCallback(async (id: number, photo: Blob, quad: Quad | null, tilt: number) => {
    const done = await finishPage(photo, { quad, tilt });
    const url = URL.createObjectURL(done.jpeg);
    setPages((cur) => cur.map((p) => {
      if (p.id !== id) return p;
      if (p.done) URL.revokeObjectURL(p.done.url);
      return { ...p, photo, quad, tilt, done: { ...done, url } };
    }));
  }, []);

  const addPhoto = useCallback(
    async (photo: Blob) => {
      const id = ++shots.current;
      setError(null);
      setPages((cur) => [...cur, { id, photo, quad: null, tilt: 0, done: null }]);
      try {
        const { quad, tilt } = await findPage(photo);
        await finish(id, photo, quad, tilt);
      } catch (e) {
        setPages((cur) => cur.filter((p) => p.id !== id));
        setError(errorMessage(e));
      }
    },
    [finish],
  );

  const shoot = async () => {
    const v = video.current;
    if (!v?.videoWidth) return;
    setFlash(true);
    window.setTimeout(() => setFlash(false), 120);
    const still = await fullStill(v);
    if (still) return void addPhoto(still);
    const c = document.createElement('canvas');
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext('2d')?.drawImage(v, 0, 0);
    c.toBlob((b) => b && void addPhoto(b), 'image/jpeg', 0.92);
  };

  const close = () => {
    if (pages.length && !window.confirm(tn(pages.length, 'Discard 1 page?', 'Discard {n} pages?'))) return;
    onClose();
  };

  const send = async () => {
    const ready = pages.flatMap((p) => (p.done ? [p.done] : []));
    if (!ready.length) return;
    setSending(true);
    setError(null);
    const parts = await Promise.all(ready.map(async (d) => ({ jpeg: new Uint8Array(await d.jpeg.arrayBuffer()), width: d.width, height: d.height })));
    const file = new File([jpegsToPdf(parts)], `Photographed ${isoDay(new Date())} (${plural(parts.length, 'page')}).pdf`, { type: 'application/pdf' });
    const form = new FormData();
    form.append('files', file, file.name);
    try {
      let out: UploadResponse;
      if (chosen && person) {
        out = await api.upload<UploadResponse>(`/people/${person.id}/documents`, form);
        invalidatePerson(qc, person.id);
      } else {
        form.append('source', 'camera');
        if (person) form.append('person_id', person.id);
        const res = await api.upload<ReportsResponse>('/reports', form);
        invalidatePerson(qc, res.person_id);
        out = res;
      }
      qc.invalidateQueries({ queryKey: keys.review });
      toast.show(out.skipped.length ? out.skipped[0].reason : t('Added. It’s being read now.'));
      onClose();
    } catch (e) {
      if (!chosen && e instanceof ApiError && e.status === 0 && (await keepForLater(file))) {
        toast.show(t('TabberHealth can’t be reached from here. Saved on this phone: it will be added when you next open TabberHealth at home.'), { ms: 8000 });
        onClose();
        return;
      }
      setError(errorMessage(e));
      setSending(false);
    }
  };

  const page = pages.find((p) => p.id === editing) ?? null;
  const processing = pages.some((p) => !p.done);

  return (
    <dialog
      ref={dialog}
      className="scan"
      aria-label={t('Photograph a report')}
      onCancel={(e) => {
        e.preventDefault();
        if (editing !== null) setEditing(null);
        else close();
      }}
    >
      {open && (
        <>
          <header className="scan-head">
            <button type="button" className="scan-icon" aria-label={t('Close')} onClick={close}>
              <Icon name="close" />
            </button>
            <span className="scan-title">{pages.length ? tn(pages.length, '1 page so far', '{n} pages so far') : t('Lay the page flat, in good light')}</span>
          </header>

          <div className="scan-stage">
            {camera !== 'none' && (
              <div className={`scan-view ${flash ? 'is-flash' : ''}`} style={size ? { ['--shape' as string]: size.w / size.h } : undefined}>
                <video ref={video} muted playsInline aria-hidden="true" />
                {live && (
                  <svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
                    <polygon points={points(live)} />
                  </svg>
                )}
              </div>
            )}
            {camera === 'none' && (
              <div className="scan-fallback">
                <Icon name="camera" size={36} />
                <p>{pages.length ? t('Photo added. Next page?') : t('Your phone’s camera will open. Take one photo per page.')}</p>
                <button type="button" className="btn btn-primary btn-lg" onClick={() => picker.current?.click()}>
                  {pages.length ? t('Photograph the next page') : t('Open the camera')}
                </button>
              </div>
            )}
            <input
              ref={picker}
              type="file"
              accept="image/*"
              capture="environment"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = '';
                if (f) void addPhoto(f);
              }}
            />
          </div>

          {error && (
            <p className="scan-error" role="alert">
              {error}
            </p>
          )}

          <div className="scan-tray">
            {pages.length > 0 && (
              <ol className="scan-pages" aria-label={t('Pages so far')}>
                {pages.map((p, i) => (
                  <li key={p.id}>
                    <button type="button" className="scan-thumb" aria-label={t('Page {n}: adjust or remove', { n: i + 1 })} disabled={!p.done} onClick={() => setEditing(p.id)}>
                      {p.done ? <img src={p.done.url} alt="" /> : <span className="spinner" aria-hidden="true" />}
                      <span className="scan-num">{i + 1}</span>
                    </button>
                  </li>
                ))}
              </ol>
            )}
            <div className="scan-actions">
              <span className="scan-side is-start">
                {/* The phone's own camera takes a full photo, where a phone gives the page only a video frame, and it's
                    there if the camera on the page never starts. */}
                {camera !== 'none' && (
                  <button type="button" className="btn btn-sm" onClick={() => picker.current?.click()}>
                    {t('Camera app')}
                  </button>
                )}
              </span>
              {camera !== 'none' ? (
                <button type="button" className="scan-shutter" aria-label={t('Photograph page {n}', { n: pages.length + 1 })} disabled={camera !== 'live'} onClick={() => void shoot()} />
              ) : (
                <span />
              )}
              <span className="scan-side">
                {pages.length > 0 && (
                  <Button variant="primary" busy={sending} disabled={processing} onClick={() => void send()}>
                    {tn(pages.length, 'Add 1 page', 'Add {n} pages')}
                  </Button>
                )}
              </span>
            </div>
          </div>

          {page && (
            <PageEditor
              key={page.id}
              page={page}
              number={pages.indexOf(page) + 1}
              onClose={() => setEditing(null)}
              onRemove={() => {
                if (page.done) URL.revokeObjectURL(page.done.url);
                setPages((cur) => cur.filter((p) => p.id !== page.id));
                setEditing(null);
              }}
              onSave={async (photo, quad, tilt) => {
                await finish(page.id, photo, quad, tilt);
                setEditing(null);
              }}
            />
          )}
        </>
      )}
    </dialog>
  );
}

const CORNER_NAMES = ['Top left', 'Top right', 'Bottom right', 'Bottom left'];

/** Nudge the corners, or keep the whole photo. Most pages never come here. */
function PageEditor({
  page,
  number,
  onClose,
  onRemove,
  onSave,
}: {
  page: Page;
  number: number;
  onClose: () => void;
  onRemove: () => void;
  onSave: (photo: Blob, quad: Quad | null, tilt: number) => Promise<void>;
}) {
  const [photo, setPhoto] = useState(page.photo);
  const [quad, setQuad] = useState<Quad>(page.quad ?? FRAME);
  const [url, setUrl] = useState<string | null>(null);
  const [shape, setShape] = useState<{ w: number; h: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const { t } = useI18n();

  useEffect(() => {
    const u = URL.createObjectURL(photo);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [photo]);

  const move = (i: number, p: Point) => {
    setQuad((q) => q.map((c, j) => (j === i ? { x: Math.min(1, Math.max(0, p.x)), y: Math.min(1, Math.max(0, p.y)) } : c)) as Quad);
  };
  const drag = (i: number) => (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (!(e.buttons & 1) || !area.current) return;
    const r = area.current.getBoundingClientRect();
    move(i, { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height });
  };
  const whole = quad.every((c, i) => Math.abs(c.x - FRAME[i].x) < 0.002 && Math.abs(c.y - FRAME[i].y) < 0.002);

  return (
    <div className="scan-editor" role="dialog" aria-label={t('Adjust page {n}', { n: number })}>
      <header className="scan-head">
        <button type="button" className="scan-icon" aria-label={t('Back')} onClick={onClose}>
          <Icon name="close" />
        </button>
        <span className="scan-title">{t('Page {n}: drag the corners to the page’s edges', { n: number })}</span>
      </header>
      <div className="scan-stage">
        <div className="scan-view" ref={area} style={shape ? { ['--shape' as string]: shape.w / shape.h } : undefined}>
          {url && <img src={url} alt={t('Photo of page {n}', { n: number })} onLoad={(e) => setShape({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />}
          <svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
            <polygon points={points(quad)} />
          </svg>
          {quad.map((c, i) => (
            <button
              key={i}
              type="button"
              className="scan-corner"
              aria-label={t('{corner} corner. Arrow keys move it.', { corner: t(CORNER_NAMES[i]) })}
              style={{ left: `${c.x * 100}%`, top: `${c.y * 100}%` }}
              onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
              onPointerMove={drag(i)}
              onKeyDown={(e) => {
                const d = { ArrowLeft: [-0.01, 0], ArrowRight: [0.01, 0], ArrowUp: [0, -0.01], ArrowDown: [0, 0.01] }[e.key];
                if (!d) return;
                e.preventDefault();
                move(i, { x: c.x + d[0], y: c.y + d[1] });
              }}
            />
          ))}
        </div>
      </div>
      <div className="scan-tray">
        <div className="scan-tools">
          <button
            type="button"
            className="scan-tool"
            onClick={() => {
              void turnPhoto(photo, whole ? null : quad).then((t) => {
                setPhoto(t.photo);
                setQuad(t.quad ?? FRAME);
              });
            }}
          >
            <Icon name="turn" /> {t('Turn')}
          </button>
          <button type="button" className="scan-tool" disabled={whole} onClick={() => setQuad(FRAME)}>
            <Icon name="file" /> {t('Whole photo')}
          </button>
          <button type="button" className="scan-tool" onClick={onRemove}>
            <Icon name="trash" /> {t('Remove')}
          </button>
        </div>
        <Button
          variant="primary"
          block
          busy={busy}
          onClick={() => {
            setBusy(true);
            void onSave(photo, whole ? null : quad, 0);
          }}
        >
          {t('Use this')}
        </Button>
      </div>
    </div>
  );
}
