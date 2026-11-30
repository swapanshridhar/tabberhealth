import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { QuickItem, QuickRead } from '@/api/types';
import { Button, Chip } from '@/components/ui';
import { localDateTimeValue } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { sendDose } from '@/pages/meds/doses';
import './QuickEntry.css';

const METRIC: Record<string, string> = {
  weight: 'Weight',
  bp: 'Blood pressure',
  heart_rate: 'Pulse',
  glucose_home: 'Home glucose',
  temperature: 'Temperature',
  spo2: 'Oxygen (SpO₂)',
  body_fat: 'Body fat',
  waist: 'Waist',
  height: 'Height',
  sleep: 'Sleep',
  steps: 'Steps',
};

type Pick = QuickItem & { on: boolean; when: string; words: string; amount: string; amount2: string };

const asPick = (i: QuickItem): Pick => ({
  ...i,
  on: true,
  when: localDateTimeValue(new Date(i.at)),
  words: i.kind === 'note' ? i.text : '',
  amount: i.kind === 'reading' ? String(i.value) : '',
  amount2: i.kind === 'reading' && i.value2 != null ? String(i.value2) : '',
});

/**
 * Type a line ("BP 128/82 this morning", "headache since lunch, took paracetamol") and see it read into a reading, a
 * note or a dose taken. Nothing is added until it's ticked; each ticked one goes in the way its own form would add it.
 */
export function QuickEntry({ pid }: { pid: string }) {
  const { t, slot } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState('');
  const [read, setRead] = useState<QuickRead | null>(null);
  const [picks, setPicks] = useState<Pick[]>([]);
  const [busy, setBusy] = useState<'read' | 'add' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const set = (id: string, change: Partial<Pick>) => setPicks((ps) => ps.map((p) => (p.id === id ? ({ ...p, ...change } as Pick) : p)));

  const readIt = async () => {
    if (!text.trim()) return;
    setBusy('read');
    setError(null);
    try {
      const r = await api.post<QuickRead>(`/people/${pid}/quick`, { text });
      setRead(r);
      setPicks(r.items.map(asPick));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  const startAgain = () => {
    setRead(null);
    setPicks([]);
    setError(null);
  };

  const add = async () => {
    const ticked = picks.filter((p) => p.on);
    if (!ticked.length) return;
    setBusy('add');
    setError(null);
    let added = 0;
    try {
      for (const p of ticked) {
        const at = new Date(p.when).toISOString();
        if (p.kind === 'reading') {
          await api.post(`/people/${pid}/vitals`, {
            metric: p.metric,
            value: Number(p.amount),
            value2: p.metric === 'bp' ? Number(p.amount2) : null,
            unit: p.unit,
            at,
            context: p.context,
          });
        } else if (p.kind === 'note') {
          await api.post(`/people/${pid}/journal`, { text: p.words.trim(), at, severity: p.severity });
        } else {
          await sendDose(pid, p.medication_id, { slot: p.slot, status: 'taken', day: p.when.slice(0, 10) });
        }
        added += 1;
        setPicks((ps) => ps.filter((x) => x.id !== p.id));
      }
      toast.show(added === 1 ? t('1 entry added') : t('{n} entries added', { n: added }));
      setText('');
      setRead(null);
    } catch (e) {
      setError(added ? t('{n} added; the rest weren’t: {error}', { n: added, error: errorMessage(e) }) : errorMessage(e));
    } finally {
      setBusy(null);
      for (const k of [keys.today(pid), keys.vitals(pid), keys.journal(pid), keys.meds(pid)]) qc.invalidateQueries({ queryKey: k });
    }
  };

  const describe = (p: Pick) => {
    if (p.kind === 'reading') return t(METRIC[p.metric] ?? p.metric);
    if (p.kind === 'dose') return p.slot === 'any' ? t('{name} taken', { name: p.name }) : t('{name} taken ({slot})', { name: p.name, slot: slot(p.slot) });
    return t('Note');
  };

  return (
    <div className="card card-pad stack-sm quick-entry">
      <label className="field">
        <span className="label">{t('Type what happened')}</span>
        <textarea
          className="input"
          rows={2}
          maxLength={500}
          value={text}
          placeholder={t('“BP 128/82 this morning” or “headache since lunch, took paracetamol”')}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              readIt();
            }
          }}
        />
      </label>
      {!read && (
        <div className="row-wrap">
          <Button size="sm" variant="primary" onClick={readIt} busy={busy === 'read'} disabled={!text.trim()}>
            {t('Read it')}
          </Button>
          <span className="xs muted">{t('Nothing is added until you tick it.')}</span>
        </div>
      )}
      {read && (
        <div className="stack-sm">
          {read.note && <p className="small muted">{t(read.note)}</p>}
          {picks.length > 0 && (
            <ul className="qe-list" aria-label={t('What it was read as')}>
              {picks.map((p) => (
                <li key={p.id} className="qe-row">
                  <label className="check">
                    <input type="checkbox" checked={p.on} onChange={(e) => set(p.id, { on: e.target.checked })} aria-label={t('Add: {what}', { what: describe(p) })} />
                    <Chip tone="outline">{describe(p)}</Chip>
                  </label>
                  <div className="qe-what">
                    {p.kind === 'reading' && (
                      <span className="row-wrap qe-amount">
                        <input className="input" inputMode="decimal" value={p.amount} aria-label={t('{what}: value', { what: describe(p) })} onChange={(e) => set(p.id, { amount: e.target.value })} />
                        {p.metric === 'bp' && (
                          <>
                            <span aria-hidden>/</span>
                            <input className="input" inputMode="decimal" value={p.amount2} aria-label={t('{what}: lower value', { what: describe(p) })} onChange={(e) => set(p.id, { amount2: e.target.value })} />
                          </>
                        )}
                        <span className="small muted">{p.unit}</span>
                      </span>
                    )}
                    {p.kind === 'note' && (
                      <input className="input" value={p.words} aria-label={t('Words for this note')} onChange={(e) => set(p.id, { words: e.target.value })} />
                    )}
                  </div>
                  <input type="datetime-local" className="input qe-when" value={p.when} aria-label={t('When: {what}', { what: describe(p) })} onChange={(e) => set(p.id, { when: e.target.value })} />
                </li>
              ))}
            </ul>
          )}
          <div className="row-wrap">
            {picks.length > 0 && (
              <Button size="sm" variant="primary" onClick={add} busy={busy === 'add'} disabled={!picks.some((p) => p.on)}>
                {t('Add ticked')}
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={startAgain}>
              {t('Start again')}
            </Button>
            {read.source === 'rules' && picks.length > 0 && <span className="xs muted">{t('Picked out without the AI. Check each one.')}</span>}
          </div>
        </div>
      )}
      {error && (
        <p className="small error-text" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
