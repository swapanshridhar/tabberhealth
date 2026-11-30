import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { Doc } from '@/api/types';
import { Button, IconButton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { askToTell, canAskToTell, readingLabel, readyLabel, reviewPath, useReading } from '@/lib/reading';

type T = ReturnType<typeof useI18n>;

/** The same words as readingLabel and readyLabel, in Hindi; English goes through those, as the phone's notice does. */
function readingHi(docs: Doc[], { t, tn }: T): string {
  const pages = docs.reduce((n, d) => n + (d.pages ?? 0), 0);
  return pages ? tn(pages, 'Reading… 1 page', 'Reading… {n} pages') : t('Reading your report…');
}
function readyHi(docs: Doc[], { tn }: T): string {
  const values = docs.reduce((n, d) => n + (d.counts.pending ?? 0) + (d.counts.auto ?? 0), 0);
  return values ? tn(values, '1 value ready to review', '{n} values ready to review') : tn(docs.length, '1 report ready to review', '{n} reports ready to review');
}

/** On every page, so "Reading… 3 pages" and then "34 values ready to review" follow you around the app. */
export function ReadingBar() {
  const { busy, ready, failed, dismiss } = useReading();
  const [asked, setAsked] = useState(false);
  const i18n = useI18n();
  const { t, lang } = i18n;
  if (busy.length) {
    return (
      <div className="reading-bar" role="status">
        <span className="spinner" aria-hidden="true" />
        <span className="grow">{lang === 'hi' ? readingHi(busy, i18n) : readingLabel(busy)}</span>
        {canAskToTell() && !asked && (
          <Button
            size="sm"
            variant="ghost"
            icon="bell"
            onClick={() => {
              setAsked(true);
              void askToTell();
            }}
          >
            {t('Tell me')}
          </Button>
        )}
      </div>
    );
  }
  if (ready.length) {
    const names = [...new Set(ready.map((d) => d.person_name).filter(Boolean))].join(', ');
    return (
      <div className="reading-bar is-ready" role="status">
        <span className="grow">
          {lang === 'hi' ? readyHi(ready, i18n) : readyLabel(ready)}
          {names && <span className="small muted"> · {names}</span>}
        </span>
        <Link to={reviewPath(ready)} className="btn btn-sm btn-dark" onClick={dismiss}>
          {t('Review')}
        </Link>
        <IconButton icon="close" label={t('Dismiss')} onClick={dismiss} />
      </div>
    );
  }
  if (failed.length) {
    return (
      <div className="reading-bar" role="alert">
        <span className="grow">{failed.length === 1 ? t('TabberHealth couldn’t read a report') : t('TabberHealth couldn’t read {n} reports', { n: failed.length })}</span>
        <Link to={reviewPath(failed)} className="btn btn-sm" onClick={dismiss}>
          {t('See why')}
        </Link>
        <IconButton icon="close" label={t('Dismiss')} onClick={dismiss} />
      </div>
    );
  }
  return null;
}
