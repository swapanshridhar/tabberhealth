import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useExercise } from '@/api/hooks';
import type { Workout } from '@/api/types';
import { WeekBars } from '@/components/charts/WeekBars';
import { Button, Dialog, EmptyState, ErrorState, IconButton, PageHeader, PageLoading } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { fmtNum, isoDay, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { WorkoutDialog, type WorkoutBody } from './exercise/WorkoutDialog';
import './exercise/exercise.css';

const shift = (iso: string, days: number) => {
  const d = parseDate(iso) ?? new Date();
  d.setDate(d.getDate() + days);
  return isoDay(d);
};

/** "Walk · 30 min · 2.5 km · easy"; a device's own name for it when it's a sport or something else ("Pilates") */
export function workoutLine(w: Workout, t: (text: string, vars?: Record<string, string | number>) => string): string {
  return [
    w.activity && (w.kind === 'other' || w.kind === 'sport') ? w.activity : t(w.kind_name),
    t('{n} min', { n: w.minutes }),
    w.distance != null ? `${fmtNum(w.distance)} ${w.distance_unit === 'mi' ? 'miles' : 'km'}` : null,
    w.effort ? t(w.effort) : w.effort,
  ]
    .filter(Boolean)
    .join(' · ');
}

/** What the device measured: "Whoop strain 9.1 · average 132 bpm · highest 171 bpm · 410 kcal" */
export function measuredLine(w: Workout, t: (text: string, vars?: Record<string, string | number>) => string): string {
  return [
    w.strain != null ? t('Whoop strain {n}', { n: fmtNum(w.strain) }) : null,
    w.avg_hr != null ? t('average {n} bpm', { n: w.avg_hr }) : null,
    w.max_hr != null ? t('highest {n} bpm', { n: w.max_hr }) : null,
    w.energy != null ? t('{n} kcal', { n: w.energy }) : null,
  ]
    .filter(Boolean)
    .join(' · ');
}

export default function Exercise() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, tn, rich, lang, date } = useI18n();
  useDocumentTitle(`${t('Exercise')} · ${person.name}`);
  useAskContext({ label: t('Exercise'), context: 'exercise', placeholder: t('Ask how much exercise was logged…') });
  const [params, setParams] = useSearchParams();
  const [week, setWeek] = useState<string | null>(null);
  const q = useExercise(pid, week);
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState<Workout | null>(null);
  const [deleting, setDeleting] = useState<Workout | null>(null);
  const adding = params.get('add') === '1';

  if (q.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (q.error || !q.data) return <div className="main-inner"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const { week: wk, history, first_day } = q.data;
  const thisWeek = wk.start <= isoDay() && isoDay() <= wk.end;
  const canGoBack = !!first_day && first_day < wk.start;

  const changed = () => {
    qc.invalidateQueries({ queryKey: keys.exercise(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
  };
  const closeAdd = () => {
    const p = new URLSearchParams(params);
    p.delete('add');
    setParams(p, { replace: true });
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Exercise')}
        sub={t("{name}'s walks, runs, swims and the rest, a week at a time", { name: person.name })}
        actions={
          canEdit && (
            <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
              {t('Log exercise')}
            </Button>
          )
        }
      />

      <section className="card card-pad stack" aria-labelledby="week-h">
        <div className="spread">
          <h2 id="week-h" className="section-title">
            {thisWeek ? t('This week') : t('Week of {date}', { date: date(wk.start) })}
          </h2>
          <div className="row" style={{ gap: 2 }}>
            <IconButton icon="chevronLeft" label={t('Earlier week')} onClick={() => setWeek(shift(wk.start, -7))} disabled={!canGoBack} />
            <IconButton icon="chevronRight" label={t('Later week')} onClick={() => setWeek(shift(wk.start, 7))} disabled={thisWeek} />
          </div>
        </div>
        <p className="week-total">
          <span className="value-lg">{wk.total_minutes}</span> <span className="unit">{t('minutes')}</span>
          <span className="muted small">
            {' '}
            · {tn(wk.count, '1 workout', '{n} workouts')} · {t('{from} to {to}', { from: date(wk.start), to: date(wk.end) })}
          </span>
        </p>
        <WeekBars week={wk} />
      </section>
      <p className="small muted">
        {rich('Weight, blood pressure and other measurements are under {body}.', { body: <Link to={to('body')}>{t('Body')}</Link> })}
      </p>

      <section className="stack" aria-labelledby="hist-h">
        <h2 id="hist-h" className="section-title">
          {t('Everything logged')}
        </h2>
        {history.length ? (
          <ul className="card list" aria-label={t('Workouts')}>
            {history.map((w) => (
              <li key={w.id} className="list-row workout-row">
                <span className="grow stack" style={{ gap: 2, minWidth: 0 }}>
                  <span className="strong">{workoutLine(w, t)}</span>
                  <span className="small muted">
                    {date(w.day)}
                    {w.source !== 'manual' ? ` · ${t('from {source}', { source: `${w.source.charAt(0).toUpperCase()}${w.source.slice(1)}` })}` : ''}
                  </span>
                  {measuredLine(w, t) && <span className="small">{measuredLine(w, t)}</span>}
                  {w.zone_minutes && w.zone_minutes.some((m) => m > 0) && (
                    <span className="small muted">
                      {t('Minutes in heart-rate zones 1 to 5: {list}', { list: w.zone_minutes.join(', ') })}
                    </span>
                  )}
                  {w.notes && <span className="small workout-notes">{w.notes}</span>}
                </span>
                {canEdit && (
                  <span className="row" style={{ gap: 2 }}>
                    <IconButton
                      icon="edit"
                      label={t('Change {what} on {date}', { what: lang === 'en' ? w.kind_name.toLowerCase() : t(w.kind_name), date: date(w.day) })}
                      onClick={() => setEditing(w)}
                    />
                    <IconButton
                      icon="trash"
                      label={t('Delete {what} on {date}', { what: lang === 'en' ? w.kind_name.toLowerCase() : t(w.kind_name), date: date(w.day) })}
                      onClick={() => setDeleting(w)}
                    />
                  </span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            title={t('Nothing logged yet')}
            icon="activity"
            action={
              canEdit ? (
                <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
                  {t('Log exercise')}
                </Button>
              ) : undefined
            }
          >
            {t('A walk, a swim, a yoga class: what it was, the day and how long.')}
          </EmptyState>
        )}
      </section>

      <WorkoutDialog
        open={canEdit && adding}
        personName={person.name}
        onClose={closeAdd}
        onSave={async (b: WorkoutBody) => {
          await api.post(`/people/${pid}/exercise`, b);
          changed();
          toast.show(t('Logged'));
        }}
      />
      <WorkoutDialog
        open={!!editing}
        initial={editing}
        personName={person.name}
        onClose={() => setEditing(null)}
        onSave={async (b) => {
          await api.put(`/people/${pid}/exercise/${editing?.id}`, b);
          changed();
          toast.show(t('Saved'));
        }}
      />
      <Dialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title={t('Delete this workout?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              {t('Keep it')}
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api.del(`/people/${pid}/exercise/${deleting?.id}`);
                  changed();
                  toast.show(t('Deleted'));
                } catch (e) {
                  toast.error(errorMessage(e));
                }
                setDeleting(null);
              }}
            >
              {t('Delete')}
            </Button>
          </>
        }
      >
        <p className="muted">{deleting && t('{what} on {date}. This can’t be undone.', { what: workoutLine(deleting, t), date: date(deleting.day) })}</p>
      </Dialog>
    </div>
  );
}
