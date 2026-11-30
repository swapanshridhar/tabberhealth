import { useEffect, useRef, useState } from 'react';
import { fileUrl, pageUrl } from '@/api/client';
import type { Doc, Result } from '@/api/types';
import { Icon, Segmented } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

type Zoom = 'fit' | '100' | '150';

function lineCount(text: string | undefined): number {
  if (!text) return 0;
  return text.split('\n').length;
}

/** Where on the page a result's line sits, as fractions of the page height. */
export function bandFor(r: Result | null, pageTexts: string[]): { top: number; height: number; exact?: boolean } | null {
  if (r?.box) return { ...r.box, exact: true };
  if (!r || !r.page || r.line == null) return null;
  const total = lineCount(pageTexts[r.page - 1]);
  if (!total) return null;
  const line = Math.max(0, Math.min(total - 1, r.line > 0 ? r.line - 1 : 0));
  // text lines sit inside the page margins: map them into roughly 6%–94%
  const top = 0.06 + (line / total) * 0.88;
  const height = Math.max(0.018, 0.88 / total);
  return { top, height };
}

export function PagePanel({
  doc,
  page,
  setPage,
  pageTexts,
  results,
  selected,
  onPick,
  expanded,
  setExpanded,
}: {
  doc: Doc;
  page: number;
  setPage: (n: number) => void;
  pageTexts: string[];
  results: Result[];
  selected: Result | null;
  onPick: (id: string) => void;
  expanded: boolean;
  setExpanded: (v: boolean) => void;
}) {
  const [zoom, setZoom] = useState<Zoom>('fit');
  const { t } = useI18n();
  const [natural, setNatural] = useState(0);
  const [failed, setFailed] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const img = useRef<HTMLImageElement>(null);
  const pages = Math.max(1, doc.pages ?? pageTexts.length ?? 1);
  const showable = doc.mime === 'application/pdf' || doc.mime.startsWith('image/');
  const band = selected && selected.page === page ? bandFor(selected, pageTexts) : null;
  // a hospital's note that came as words, not pages: the words are what there is to read
  const words = !showable ? pageTexts.join('\n\n').trim() : '';

  useEffect(() => setFailed(false), [page, doc.id]);

  // keep the highlighted line in view
  useEffect(() => {
    const el = scroller.current;
    const im = img.current;
    if (!el || !im || !band) return;
    const y = im.offsetTop + band.top * im.clientHeight - el.clientHeight / 3;
    el.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }, [band?.top, zoom, expanded, natural]); // eslint-disable-line react-hooks/exhaustive-deps

  const width = zoom === 'fit' || !natural ? '100%' : `${Math.round(natural * (zoom === '150' ? 1.5 : 1) * 0.625)}px`;

  const onPageClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const frac = (e.clientY - r.top) / r.height;
    const hit = results.find((x) => x.page === page && x.box && frac >= x.box.top - 0.004 && frac <= x.box.top + x.box.height + 0.004);
    if (hit) return onPick(hit.id);
    const total = lineCount(pageTexts[page - 1]);
    if (!total) return;
    const line = Math.round(((frac - 0.06) / 0.88) * total) + 1;
    let best: Result | null = null;
    for (const x of results) {
      if (x.page !== page || x.line == null) continue;
      if (!best || Math.abs((x.line ?? 0) - line) < Math.abs((best.line ?? 0) - line)) best = x;
    }
    if (best) onPick(best.id);
  };

  return (
    <section className={`card page-panel ${expanded ? 'is-expanded' : ''}`} aria-label={t('Report page')}>
      <div className="page-toolbar">
        {pages > 1 ? (
          <div className="seg" role="tablist" aria-label={t('Pages')}>
            {Array.from({ length: pages }, (_, i) => (
              <button key={i} type="button" role="tab" aria-selected={page === i + 1} onClick={() => setPage(i + 1)}>
                {t('Page {n}', { n: i + 1 })}
              </button>
            ))}
          </div>
        ) : (
          <span className="small muted">{t('Page 1 of 1')}</span>
        )}
        <div className="row" style={{ gap: 6 }}>
          <span className="zoom-seg">
            <Segmented<Zoom>
              label={t('Zoom')}
              value={zoom}
              onChange={setZoom}
              options={[
                { value: 'fit', label: t('Fit') },
                { value: '100', label: '100%' },
                { value: '150', label: '150%' },
              ]}
            />
          </span>
          <a className="icon-btn" href={fileUrl(doc.id)} target="_blank" rel="noreferrer" aria-label={t('Open the original file')} title={t('Open the original file')}>
            <Icon name="file" />
          </a>
        </div>
      </div>
      <div className="page-scroll" ref={scroller}>
        {words ? (
          <div className="page-words">
            <p>{words}</p>
          </div>
        ) : !showable || failed ? (
          <div className="page-none">
            <p className="muted">{showable ? t('This page couldn’t be drawn.') : t('This document has no pages to show. Its values were read from structured data.')}</p>
            <a href={fileUrl(doc.id)} target="_blank" rel="noreferrer" className="btn btn-sm">
              {t('Open the original')}
            </a>
          </div>
        ) : (
          <div className="page-frame" style={{ width }} onClick={onPageClick} role="presentation">
            <img
              ref={img}
              src={pageUrl(doc.id, page)}
              alt={t('Page {n} of {name}', { n: page, name: doc.filename })}
              onLoad={(e) => setNatural(e.currentTarget.naturalWidth)}
              onError={() => setFailed(true)}
              draggable={false}
            />
            {band && (
              <div className="page-band" style={{ top: `${band.top * 100}%`, height: `${band.height * 100}%` }} aria-hidden="true">
                {!band.exact && <span className="page-band-label">{t('approximate position')}</span>}
              </div>
            )}
          </div>
        )}
      </div>
      <button type="button" className="btn btn-sm page-expand" onClick={() => setExpanded(!expanded)}>
        {expanded ? t('Show less of the page') : t('Show the whole page')}
      </button>
    </section>
  );
}
