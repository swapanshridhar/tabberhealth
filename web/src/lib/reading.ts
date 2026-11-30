import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invalidatePerson, useReviewQueue } from '@/api/hooks';
import type { Doc } from '@/api/types';
import { plural } from '@/lib/format';
import { personPath } from '@/lib/person';

const isBusy = (d: Doc) => d.status === 'queued' || d.status === 'processing';
const valuesIn = (d: Doc) => (d.counts.pending ?? 0) + (d.counts.auto ?? 0);

export function readingLabel(docs: Doc[]): string {
  const pages = docs.reduce((n, d) => n + (d.pages ?? 0), 0);
  return pages ? `Reading… ${plural(pages, 'page')}` : 'Reading your report…';
}

export function readyLabel(docs: Doc[]): string {
  const values = docs.reduce((n, d) => n + valuesIn(d), 0);
  return values ? `${plural(values, 'value')} ready to review` : `${plural(docs.length, 'report')} ready to review`;
}

/** The review page of one report, or the queue for several. */
export const reviewPath = (docs: Doc[]) =>
  docs.length === 1 && docs[0].person_id ? personPath(docs[0].person_id, `review/${docs[0].id}`) : '/review';

// ---------------------------------------------------------------- telling the phone

/** Asking only makes sense once, when someone has just added something. */
export const canAskToTell = () =>
  'Notification' in window && 'serviceWorker' in navigator && Notification.permission === 'default';

export async function askToTell(): Promise<boolean> {
  return (await Notification.requestPermission()) === 'granted';
}

/** On the lock screen, so a count and nothing about whose or what. */
async function tell(text: string, url: string) {
  if (!('Notification' in window) || Notification.permission !== 'granted' || !('serviceWorker' in navigator)) return;
  try {
    const reg = await navigator.serviceWorker.ready;
    await reg.showNotification('TabberHealth', { body: text, icon: '/icon-192.png', tag: 'tabberhealth-ready', data: { url } });
  } catch {
    /* the app still shows it */
  }
}

function setBadge(n: number) {
  const nav = navigator as Navigator & { setAppBadge?: (n: number) => Promise<void>; clearAppBadge?: () => Promise<void> };
  (n ? nav.setAppBadge?.(n) : nav.clearAppBadge?.())?.catch(() => undefined);
}

/**
 * What's being read now, and what finished while this page was open. Keeps the
 * app icon's badge at the number of reports to review, and, if the app isn't
 * on screen, notifies when a report it saw being read is ready.
 */
export function useReading() {
  const queue = useReviewQueue();
  const qc = useQueryClient();
  const docs = queue.data?.documents;
  const seen = useRef(new Set<string>());
  const reading = useRef(new Map<string, string | null>());
  const told = useRef(new Set<string>());
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());

  const busy = (docs ?? []).filter(isBusy);
  busy.forEach((d) => seen.current.add(d.id));
  const finished = (docs ?? []).filter((d) => !isBusy(d) && seen.current.has(d.id) && !dismissed.has(d.id));
  const ready = finished.filter((d) => d.status === 'review');
  const failed = finished.filter((d) => d.status === 'failed');
  const toReview = (docs ?? []).filter((d) => d.status === 'review').length;

  useEffect(() => {
    if (docs) setBadge(toReview);
  }, [docs, toReview]);

  // One finished, with or without values to check, or a file inside a ZIP: what it filed shows on Labs and Body
  // without a reload, wherever the person has gone since.
  useEffect(() => {
    const now = new Map(busy.map((d) => [d.id, d.person_id]));
    const finishedFor = new Set([...reading.current].filter(([id]) => !now.has(id)).map(([, pid]) => pid));
    reading.current = now;
    finishedFor.forEach((pid) => pid && invalidatePerson(qc, pid));
  });

  useEffect(() => {
    const fresh = ready.filter((d) => !told.current.has(d.id));
    if (!fresh.length || busy.length) return; // a batch is one notification, when the last is read
    fresh.forEach((d) => told.current.add(d.id));
    if (document.visibilityState !== 'visible') void tell(readyLabel(ready), reviewPath(ready));
  });

  const dismiss = useCallback(() => {
    setDismissed((cur) => new Set([...cur, ...finished.map((d) => d.id)]));
  }, [finished]);

  return { loaded: !!docs, docs: docs ?? [], busy, ready, failed, dismiss };
}
