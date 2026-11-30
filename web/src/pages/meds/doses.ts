import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { DoseSlot, Today } from '@/api/types';
import { useToast } from '@/lib/toast';

type DoseStatus = 'taken' | 'skipped' | 'undo';

const sending = new Map<string, Promise<unknown>>();

/**
 * Send one medicine's dose changes one at a time, in the order they were tapped. Sent together, an undo and a quick
 * tap after it could be handled the other way round, and the dose would end up not taken.
 */
export function sendDose(pid: string, mid: string, body: { slot: string; status: DoseStatus; day?: string }): Promise<unknown> {
  const key = `${mid} ${body.slot}`;
  const sent = (sending.get(key) ?? Promise.resolve())
    .catch(() => undefined) // the one before failing has said so already
    .then(() => api.post(`/people/${pid}/medications/${mid}/dose`, body));
  sending.set(key, sent);
  sent.then(
    () => sending.get(key) === sent && sending.delete(key),
    () => sending.get(key) === sent && sending.delete(key),
  );
  return sent;
}

/** Food timing and notes, as one line. The food words are the app's, so they're translated; the notes are as typed. */
export const doseNote = (s: DoseSlot, t: (text: string) => string = (x) => x) => [s.food && t(s.food), s.instructions].filter(Boolean).join(' · ');

/** Doses due at the same time together, soonest first, then the as-needed ones. */
export function doseGroups(doses: DoseSlot[]): { slot: string; doses: DoseSlot[] }[] {
  const groups = new Map<string, DoseSlot[]>();
  for (const d of doses) groups.set(d.slot, [...(groups.get(d.slot) ?? []), d]);
  return [...groups].map(([slot, ds]) => ({ slot, doses: ds }));
}

/** Log a dose with an optimistic update to Today's schedule. */
export function useLogDose(pid: string) {
  const qc = useQueryClient();
  const toast = useToast();
  return async (s: DoseSlot, status: DoseStatus) => {
    const key = keys.today(pid);
    const prev = qc.getQueryData<Today>(key);
    qc.setQueryData<Today>(key, (t) =>
      t
        ? {
            ...t,
            meds_today: t.meds_today.map((x) =>
              x.medication_id === s.medication_id && x.slot === s.slot
                ? { ...x, status: status === 'undo' ? null : status, at: status === 'undo' ? null : new Date().toISOString() }
                : x,
            ),
          }
        : t,
    );
    try {
      await sendDose(pid, s.medication_id, { slot: s.slot, status });
      qc.invalidateQueries({ queryKey: ['adherence', pid] });
    } catch (e) {
      qc.setQueryData(key, prev);
      toast.error(errorMessage(e));
    }
  };
}

