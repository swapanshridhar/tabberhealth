// Simple mode's part of the optional sections, when the household has them on. Exercise: what was done today in
// two taps, and the week's minutes. Paperwork: look only, so a card can be shown at a desk; adding papers, with
// their kinds and dates, is left to the full app. Neither has a tab: three stay readable at 320px in Hindi.

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage, paperFileUrl } from '@/api/client';
import { keys, useExercise, usePaperwork, useVitals } from '@/api/hooks';
import type { Metric, WorkoutKind } from '@/api/types';
import { Avatar, ErrorState, Skeleton } from '@/components/ui';
import { daysBetween, fmtDate, fmtNum, isoDay, localDateTimeValue, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { readingProblem } from '@/lib/readingContext';
import { useToast } from '@/lib/toast';

const KINDS: [WorkoutKind, string][] = [
  ['walk', 'Walk'],
  ['yoga', 'Yoga'],
  ['cycle', 'Cycle'],
  ['other', 'Other'],
];
const MINUTES = [15, 30, 45, 60];

/** On simple Today: "What did you do today?", then "For how long?". */
export function SimpleExercise() {
  const { person, canEdit } = usePerson();
  const q = useExercise(person.id, null);
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const [kind, setKind] = useState<[WorkoutKind, string] | null>(null);
  const [busy, setBusy] = useState(false);
  const self = person.role === 'self';
  const wk = q.data?.week;
  const today = (q.data?.history ?? []).filter((w) => w.day === isoDay());
  const log = async (minutes: number) => {
    if (!kind) return;
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/exercise`, { kind: kind[0], day: isoDay(), minutes });
      await qc.invalidateQueries({ queryKey: keys.exercise(person.id) });
      toast.show(t('Saved: {what}, {n} minutes', { what: t(kind[1]), n: minutes }));
      setKind(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="simple-card" aria-labelledby="exercise-h">
      <h2 id="exercise-h">{t('Exercise')}</h2>
      {wk && (
        <p className="simple-big">
          {wk.total_minutes ? t('This week: {n} minutes', { n: wk.total_minutes }) : t('Nothing logged this week yet.')}
        </p>
      )}
      {today.length > 0 && (
        <ul className="simple-list">
          {today.map((w) => (
            <li key={w.id}>{t('{what}, {n} minutes', { what: t(w.kind_name), n: w.minutes })}</li>
          ))}
        </ul>
      )}
      {canEdit &&
        (kind ? (
          <div className="simple-stack">
            <h3>{t('For how long?')}</h3>
            <div className="simple-choices">
              {MINUTES.map((m) => (
                <button key={m} type="button" className="dose-btn" disabled={busy} onClick={() => log(m)}>
                  {t('{n} minutes', { n: m })}
                </button>
              ))}
            </div>
            <button type="button" className="dose-undo" onClick={() => setKind(null)}>
              {t('Back')}
            </button>
          </div>
        ) : (
          <div className="simple-stack">
            <h3>{self ? t('What did you do today?') : t('What did {name} do today?', { name: person.name })}</h3>
            <div className="simple-choices">
              {KINDS.map((k) => (
                <button key={k[0]} type="button" className="dose-btn" onClick={() => setKind(k)}>
                  {t(k[1])}
                </button>
              ))}
            </div>
          </div>
        ))}
    </section>
  );
}

/** On simple Today: a weight or a blood pressure, taken now unless they say otherwise. The rest is left to the full app. */
export function SimpleReading() {
  const { person, canEdit } = usePerson();
  const vitals = useVitals(person.id);
  const qc = useQueryClient();
  const toast = useToast();
  const { t, relDay } = useI18n();
  const [metric, setMetric] = useState<Extract<Metric, 'weight' | 'bp'> | null>(null);
  const [value, setValue] = useState('');
  const [value2, setValue2] = useState('');
  const [morning, setMorning] = useState(false);
  const [at, setAt] = useState<string | null>(null); // null is now
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!canEdit) return null;
  const last = (vitals.data?.vitals ?? []).filter((v) => v.metric === metric).slice(-1)[0];
  const label = metric === 'bp' ? 'Blood pressure' : 'Weight';
  const unit = metric === 'bp' ? 'mmHg' : (last?.unit ?? 'kg');
  const start = (m: 'weight' | 'bp') => {
    setMetric(m);
    setValue('');
    setValue2('');
    setMorning(false);
    setAt(null);
    setProblem(null);
  };
  const save = async () => {
    if (!metric) return;
    const when = at ?? localDateTimeValue();
    const bad = readingProblem(metric, value, value2, when, t);
    setProblem(bad);
    if (bad) return;
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/vitals`, {
        metric,
        value: Number(value),
        value2: metric === 'bp' ? Number(value2) : null,
        unit,
        at: new Date(when).toISOString(),
        context: metric === 'weight' && morning ? { morning: true } : null,
      });
      await qc.invalidateQueries({ queryKey: keys.vitals(person.id) });
      qc.invalidateQueries({ queryKey: keys.calculators(person.id) });
      qc.invalidateQueries({ queryKey: ['prep', person.id] });
      toast.show(t('{what} saved', { what: t(label) }));
      setMetric(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="simple-card" aria-labelledby="reading-h">
      <h2 id="reading-h">{t('Add a reading')}</h2>
      {metric ? (
        <form
          className="simple-stack"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <h3>{t(label)}</h3>
          {metric === 'bp' ? (
            <div className="simple-reading-pair">
              <label className="field">
                <span className="label">{t('Systolic (top)')}</span>
                <input className="input simple-number" inputMode="numeric" type="number" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
              </label>
              <label className="field">
                <span className="label">{t('Diastolic (bottom)')}</span>
                <input className="input simple-number" inputMode="numeric" type="number" value={value2} onChange={(e) => setValue2(e.target.value)} />
              </label>
            </div>
          ) : (
            <label className="field">
              <span className="label">{t('Weight in {unit}', { unit })}</span>
              <input className="input simple-number" inputMode="decimal" type="number" step="0.1" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
            </label>
          )}
          {last && (
            <p className="simple-muted">
              {t('Last: {value}, {when}.', { value: `${last.metric === 'bp' ? `${fmtNum(last.value, 0)}/${fmtNum(last.value2, 0)}` : fmtNum(last.value)} ${last.unit}`, when: relDay(last.at.slice(0, 10)) })}
            </p>
          )}
          {metric === 'weight' && (
            <label className="check simple-check">
              <input type="checkbox" checked={morning} onChange={(e) => setMorning(e.target.checked)} />
              {t('First thing in the morning, empty stomach')}
            </label>
          )}
          {at === null ? (
            <div className="simple-when">
              <span className="simple-big">{t('Taken now')}</span>
              <button type="button" className="dose-undo" onClick={() => setAt(localDateTimeValue())}>
                {t('Change the time')}
              </button>
            </div>
          ) : (
            <label className="field">
              <span className="label">{t('When it was taken')}</span>
              <input type="datetime-local" className="input" value={at} max={localDateTimeValue()} onChange={(e) => setAt(e.target.value)} />
            </label>
          )}
          {problem && (
            <p className="error-text" role="alert">
              {problem}
            </p>
          )}
          <button type="submit" className="dose-btn" disabled={busy}>
            {t('Save')}
          </button>
          <button type="button" className="dose-undo" onClick={() => setMetric(null)}>
            {t('Back')}
          </button>
        </form>
      ) : (
        <div className="simple-choices">
          <button type="button" className="dose-btn" onClick={() => start('weight')}>
            {t('Weight')}
          </button>
          <button type="button" className="dose-btn" onClick={() => start('bp')}>
            {t('Blood pressure')}
          </button>
        </div>
      )}
    </section>
  );
}

/** On simple Today: the way to the papers. */
export function PapersLink() {
  const { to } = usePerson();
  const { t } = useI18n();
  return (
    <section className="simple-card" aria-labelledby="papers-h">
      <h2 id="papers-h">{t('Papers')}</h2>
      <p className="simple-muted">{t('Insurance card and other papers')}</p>
      <Link to={to('papers')} className="simple-link">
        {t('See the papers')}
      </Link>
    </section>
  );
}

function Runs({ on }: { on: string }) {
  const { t, longDate } = useI18n();
  const d = parseDate(on);
  const when = longDate(d) ?? fmtDate(on);
  return d && daysBetween(new Date(), d) < 0 ? (
    <span className="chip chip-warn simple-chip">{t('Ran out on {date}', { date: when })}</span>
  ) : (
    <span className="simple-muted">{t('Runs out on {date}', { date: when })}</span>
  );
}

/** Every paper, to look at. The title and notes are shown as typed. */
export function SimplePapers() {
  const { person, to } = usePerson();
  const q = usePaperwork(person.id, 'all', '');
  const { t } = useI18n();
  useDocumentTitle(t('Papers'));
  const self = person.role === 'self';
  const papers = q.data?.papers ?? [];
  return (
    <div className="simple-page">
      <header className="simple-head">
        <Avatar person={person} className="simple-avatar" />
        <div>
          <h1>{self ? t('Your papers') : t('{name}’s papers', { name: person.name })}</h1>
        </div>
      </header>
      <Link to={to('today')} className="simple-link">
        {t('Back')}
      </Link>
      {q.isLoading && <Skeleton h={140} r={18} />}
      {q.error && <ErrorState error={q.error} retry={() => q.refetch()} />}
      {q.data && !papers.length && <p className="simple-card simple-muted">{t('No papers yet. A family member can add them.')}</p>}
      <div className="simple-stack">
        {papers.map((p) => (
          <article key={p.id} className="simple-card">
            <strong className="dose-name">{p.title}</strong>
            <span className="simple-muted">{t(p.kind_name)}</span>
            {p.expires_on && <Runs on={p.expires_on} />}
            {p.files.map((f) => (
              <a key={f.n} href={paperFileUrl(person.id, p.id, f.n)} target="_blank" rel="noreferrer" className="simple-paper">
                <img src={`${paperFileUrl(person.id, p.id, f.n)}/preview.png`} alt={`${p.title}, ${f.filename}`} loading="lazy" />
              </a>
            ))}
            {p.notes && <p>{p.notes}</p>}
          </article>
        ))}
      </div>
    </div>
  );
}
