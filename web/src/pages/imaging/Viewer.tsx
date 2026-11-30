import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useScanSeries, useScanStudy } from '@/api/hooks';
import { Button, ErrorState, Icon, PageLoading, Segmented } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { CT_PRESETS, FrameStore, defaultWindow, draw, keyOf, sizeForScreen, type Frame } from './frames';
import './viewer.css';

type Tool = 'page' | 'brightness' | 'move';
const isFrame = (f: Frame | { error: string } | null): f is Frame => !!f && !('error' in f);

/**
 * Looking at a scan's images: a series at a time, paged with the wheel, the slider, the arrow keys or a swipe,
 * with brightness and contrast by dragging or from a preset. Nothing here reads, measures or marks anything.
 */
export default function Viewer() {
  const { studyId = '' } = useParams();
  const { person, to } = usePerson();
  const nav = useNavigate();
  const { t, date } = useI18n();
  const study = useScanStudy(person.id, studyId);
  const [seriesId, setSeriesId] = useState<string | null>(null);
  useEffect(() => {
    if (!seriesId && study.data?.series.length) {
      const most = [...study.data.series].sort((a, b) => b.frames - a.frames)[0];
      setSeriesId(most.id);
    }
  }, [study.data, seriesId]);
  const images = useScanSeries(person.id, studyId, seriesId);
  const title = study.data ? [study.data.modality_name ? t(study.data.modality_name) : null, study.data.body_part].filter(Boolean).join(' · ') : t('Scan');
  useDocumentTitle(`${title} · ${person.name}`);

  const close = () => nav(to('imaging'));
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && !document.querySelector('dialog[open]') && nav(to('imaging'));
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [nav, to]);

  return (
    <section className="viewer" aria-label={t('Scan viewer')}>
      <header className="viewer-top">
        <Link to={to('imaging')} className="btn btn-sm viewer-back" aria-label={t('Back to Tests and scans')}>
          <Icon name="chevronLeft" size={18} /> {t('Back')}
        </Link>
        <div className="viewer-title">
          <strong className="truncate">{title}</strong>
          <span className="small viewer-dim truncate">{[person.name, study.data?.studied_on ? date(study.data.studied_on) : null].filter(Boolean).join(' · ')}</span>
        </div>
        {study.data && study.data.series.length > 0 && (
          <label className="viewer-series">
            <span className="sr-only">{t('Series')}</span>
            <select className="select" value={seriesId ?? ''} onChange={(e) => setSeriesId(e.target.value)} aria-label={t('Series')}>
              {study.data.series.map((s, i) => (
                <option key={s.id} value={s.id}>
                  {[t('Series {n}', { n: s.number ?? i + 1 }), s.description, s.frames === 1 ? t('1 image') : t('{n} images', { n: s.frames })].filter(Boolean).join(' · ')}
                </option>
              ))}
            </select>
          </label>
        )}
      </header>
      <p className="viewer-note small" role="note">
        {t('For looking at with your doctor. It isn’t for making a diagnosis: images can look different here than on a hospital’s screen.')}
      </p>
      {study.isLoading || (seriesId && images.isLoading) ? (
        <div className="viewer-stage viewer-center">
          <PageLoading label={t('Opening the scan')} />
        </div>
      ) : study.error ? (
        <div className="viewer-stage viewer-center">
          <ErrorState error={study.error} />
          <Button onClick={close}>{t('Back to Scans')}</Button>
        </div>
      ) : images.data ? (
        <Stack key={seriesId} pid={person.id} ct={!!study.data?.ct} label={title} images={images.data.images} />
      ) : null}
    </section>
  );
}

function Stack({ pid, ct, label, images }: { pid: string; ct: boolean; label: string; images: { id: string; frames: number }[] }) {
  const { t } = useI18n();
  const screen = useMemo(sizeForScreen, []);
  const keys = useMemo(() => images.flatMap((im) => Array.from({ length: im.frames }, (_, n) => keyOf(im.id, n))), [images]);
  const store = useMemo(() => new FrameStore(pid, screen.maxEdge, screen.budget, screen.concurrency), [pid, screen]);
  const detail = useMemo(() => new FrameStore(pid, 8192, screen.budget, 1), [pid, screen]);
  useEffect(() => () => (store.dispose(), detail.dispose()), [store, detail]);
  const version = useSyncExternalStore(
    useCallback((fn) => {
      const a = store.subscribe(fn);
      const b = detail.subscribe(fn);
      return () => (a(), b());
    }, [store, detail]),
    () => store.version + detail.version,
  );

  const [index, setIndex] = useState(0);
  const [dir, setDir] = useState(1);
  const coarse = screen.concurrency === 2;
  const [tool, setTool] = useState<Tool>(coarse ? 'page' : 'brightness');
  const [win, setWin] = useState<[number, number] | null>(null); // null: each image's own
  const [preset, setPreset] = useState('file');
  const [invert, setInvert] = useState(false);
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });
  const [playing, setPlaying] = useState(false);
  const [wantDetail, setWantDetail] = useState(false);
  const n = keys.length;
  const key = keys[Math.min(index, n - 1)];

  // Fetch the one on screen first, then those near it, more of them in the direction of travel.
  useEffect(() => {
    const near: string[] = [key];
    for (let d = 1; d <= screen.around; d++) {
      for (const k of [index + d * dir, index - d * dir]) if (k >= 0 && k < n) near.push(keys[k]);
    }
    store.want(near);
    detail.want(wantDetail ? [key] : []);
  }, [store, detail, keys, key, index, dir, n, screen.around, wantDetail]);

  const low = store.get(key);
  const high = wantDetail ? detail.get(key) : null;
  const shown = isFrame(high) ? high : low;
  const [last, setLast] = useState<Frame | null>(null); // until the next one arrives, keep the last on screen
  useEffect(() => {
    if (isFrame(shown)) setLast(shown);
  }, [shown]);
  const frame = isFrame(shown) ? shown : last;
  const broken = shown && 'error' in shown ? shown.error : null;
  void version;

  const window_ = win ?? (frame ? defaultWindow(frame) : [0, 1]);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (canvas.current && frame) draw(canvas.current, frame, window_[0], window_[1], invert);
  }, [frame, window_[0], window_[1], invert]);

  useEffect(() => {
    if (view.zoom >= 2 && isFrame(low) && low.shrunk) setWantDetail(true);
  }, [view.zoom, low]);

  const go = useCallback(
    (i: number) => {
      const next = Math.max(0, Math.min(n - 1, i));
      setDir(next >= index ? 1 : -1);
      setIndex(next);
    },
    [index, n],
  );

  // A clip plays within the file it's in, waiting for each frame to arrive.
  const [imageId, frameNo] = key.split(':');
  const clip = images.find((im) => im.id === imageId);
  const multi = (clip?.frames ?? 1) > 1;
  useEffect(() => {
    if (!playing || !clip) return;
    const timer = setTimeout(() => {
      const nextFrame = (Number(frameNo) + 1) % clip.frames;
      const next = keys.indexOf(keyOf(clip.id, nextFrame));
      if (isFrame(store.get(keys[next]))) setIndex(next);
      else setIndex((i) => i); // try again on the next tick
    }, frame?.frame_ms ?? 66);
    return () => clearTimeout(timer);
  }, [playing, clip, frameNo, keys, store, frame, version, index]);

  // ---------------------------------------------------------------- pointers, wheel, keys
  const stage = useRef<HTMLDivElement>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ dist: number; mid: { x: number; y: number }; zoom: number; vx: number; vy: number; page: number; acc: number } | null>(null);

  const onDown = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    try {
      (e.currentTarget as Element).setPointerCapture(e.pointerId); // keep following a drag that leaves the image
    } catch {
      /* a pointer the browser no longer knows: nothing to follow */
    }
    startGesture();
  };
  const startGesture = () => {
    const ps = [...pointers.current.values()];
    const mid = ps.length > 1 ? { x: (ps[0].x + ps[1].x) / 2, y: (ps[0].y + ps[1].y) / 2 } : ps[0];
    const dist = ps.length > 1 ? Math.hypot(ps[0].x - ps[1].x, ps[0].y - ps[1].y) : 0;
    gesture.current = { dist, mid, zoom: view.zoom, vx: view.x, vy: view.y, page: index, acc: 0 };
  };
  const onMove = (e: React.PointerEvent) => {
    const before = pointers.current.get(e.pointerId);
    if (!before || !gesture.current) return;
    const dx = e.clientX - before.x;
    const dy = e.clientY - before.y;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const ps = [...pointers.current.values()];
    const g = gesture.current;
    if (ps.length > 1) {
      const mid = { x: (ps[0].x + ps[1].x) / 2, y: (ps[0].y + ps[1].y) / 2 };
      const dist = Math.hypot(ps[0].x - ps[1].x, ps[0].y - ps[1].y);
      const zoom = clampZoom(g.zoom * (g.dist ? dist / g.dist : 1));
      setView({ zoom, x: g.vx + mid.x - g.mid.x, y: g.vy + mid.y - g.mid.y });
      return;
    }
    if (tool === 'move') setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
    else if (tool === 'brightness' && frame) {
      const [c, w] = window_;
      const step = Math.max(Math.abs(w), 1) / 250;
      setWin([c + dy * step, Math.max(1, w + dx * step)]);
      setPreset('custom');
    } else if (tool === 'page') {
      g.acc += dy;
      const steps = Math.trunc(g.acc / 14);
      if (steps) {
        g.acc -= steps * 14;
        go(index - steps);
      }
    }
  };
  const onUp = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size) startGesture();
    else gesture.current = null;
  };

  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    let acc = 0;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey) {
        setView((v) => ({ ...v, zoom: clampZoom(v.zoom * Math.exp(-e.deltaY / 200)) })); // a trackpad's pinch
        return;
      }
      acc += e.deltaY;
      const step = e.deltaMode === 1 ? 1 : 40;
      const steps = Math.trunc(acc / step);
      if (steps) {
        acc -= steps * step;
        go(index + steps);
      }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, [go, index]);

  const onKey = (e: React.KeyboardEvent) => {
    const k = e.key;
    if (k === 'ArrowDown' || k === 'ArrowRight' || k === 'PageDown') go(index + 1);
    else if (k === 'ArrowUp' || k === 'ArrowLeft' || k === 'PageUp') go(index - 1);
    else if (k === 'Home') go(0);
    else if (k === 'End') go(n - 1);
    else if (k === '+' || k === '=') setView((v) => ({ ...v, zoom: clampZoom(v.zoom * 1.25) }));
    else if (k === '-') setView((v) => ({ ...v, zoom: clampZoom(v.zoom / 1.25) }));
    else if (k === 'i') setInvert((v) => !v);
    else return;
    e.preventDefault();
  };

  // ---------------------------------------------------------------- size on screen
  const [box, setBox] = useState({ w: 300, h: 300 });
  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setBox({ w: entry.contentRect.width, h: entry.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const natural = frame ? { w: frame.cols, h: frame.rows * frame.aspect } : { w: 1, h: 1 };
  const fit = Math.min(box.w / natural.w, box.h / natural.h);

  const choosePreset = (id: string) => {
    setPreset(id);
    if (id === 'file') setWin(null);
    else if (id === 'auto' && frame) setWin(frame.auto);
    else {
      const p = CT_PRESETS.find((x) => x.id === id);
      if (p) setWin(p.window);
    }
  };
  const reset = () => {
    setWin(null);
    setPreset('file');
    setInvert(false);
    setView({ zoom: 1, x: 0, y: 0 });
  };

  const place = images.length === 1 && multi ? t('Frame {i} of {n}', { i: index + 1, n }) : t('Image {i} of {n}', { i: index + 1, n });
  return (
    <>
      <div
        ref={stage}
        className={`viewer-stage tool-${tool}`}
        tabIndex={0}
        aria-label={t('{label}. {place}. Use the arrow keys to move through the images.', { label, place })}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onKeyDown={onKey}
      >
        <div className="viewer-picture" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}>
          <canvas
            ref={canvas}
            role="img"
            aria-label={`${label}, ${place.toLowerCase()}`}
            style={{ width: natural.w * fit, height: natural.h * fit, visibility: frame ? 'visible' : 'hidden' }}
          />
        </div>
        {broken ? (
          <p className="viewer-message" role="status">
            {broken}
          </p>
        ) : !isFrame(shown) ? (
          <span className="viewer-loading" aria-hidden="true">
            <span className="spinner" />
          </span>
        ) : null}
        <span className="viewer-count small" aria-live="polite">
          {place}
          {multi && images.length > 1 ? ` · ${t('frame {i} of {n}', { i: Number(frameNo) + 1, n: clip!.frames })}` : ''}
        </span>
      </div>

      <div className="viewer-controls">
        <div className="viewer-paging">
          <Button size="sm" icon="chevronLeft" aria-label={t('Previous image')} onClick={() => go(index - 1)} disabled={index === 0} />
          <input
            className="viewer-slider"
            type="range"
            min={0}
            max={Math.max(0, n - 1)}
            value={index}
            aria-label={t('Image')}
            aria-valuetext={place}
            onChange={(e) => go(Number(e.target.value))}
          />
          <Button size="sm" icon="chevronRight" aria-label={t('Next image')} onClick={() => go(index + 1)} disabled={index >= n - 1} />
          {multi && (
            <Button size="sm" onClick={() => setPlaying((p) => !p)} aria-pressed={playing}>
              {playing ? t('Pause') : t('Play')}
            </Button>
          )}
        </div>
        <div className="viewer-tools">
          <Segmented
            size="sm"
            label={t('Dragging the image')}
            value={tool}
            onChange={setTool}
            options={[
              { value: 'page', label: t('Move through') },
              { value: 'brightness', label: t('Brightness') },
              { value: 'move', label: t('Move') },
            ]}
          />
          <label className="viewer-preset">
            <span className="sr-only">{t('Brightness and contrast')}</span>
            <select className="select" aria-label={t('Brightness and contrast')} value={preset} onChange={(e) => choosePreset(e.target.value)}>
              <option value="file">{frame?.windows.length ? t('As saved in the file') : t('Fitted to the image')}</option>
              {!!frame?.windows.length && <option value="auto">{t('Fitted to this image')}</option>}
              {ct &&
                CT_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {t(p.label)}
                  </option>
                ))}
              {preset === 'custom' && <option value="custom">{t('Your own')}</option>}
            </select>
          </label>
          <Button size="sm" aria-pressed={invert} onClick={() => setInvert((v) => !v)}>
            {t('Invert')}
          </Button>
          <Button size="sm" aria-label={t('Zoom in')} onClick={() => setView((v) => ({ ...v, zoom: clampZoom(v.zoom * 1.25) }))}>
            +
          </Button>
          <Button size="sm" aria-label={t('Zoom out')} onClick={() => setView((v) => ({ ...v, zoom: clampZoom(v.zoom / 1.25) }))}>
            −
          </Button>
          <Button size="sm" variant="ghost" onClick={reset}>
            {t('Reset')}
          </Button>
        </div>
        <p className="small viewer-dim viewer-hint">
          {tool === 'brightness'
            ? t('Drag up or down for brightness, left or right for contrast.')
            : tool === 'move'
              ? t('Drag to move the image. Pinch or use + and − to zoom.')
              : t('Swipe up or down, or scroll, to move through the images. Pinch to zoom.')}
          {frame?.shrunk && !wantDetail ? ` ${t('Shown smaller to be quick; zoom in for full detail.')}` : ''}
        </p>
      </div>
    </>
  );
}

const clampZoom = (z: number) => Math.min(8, Math.max(0.5, z));

