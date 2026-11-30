import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useCycle } from '@/api/hooks';
import type { Period, PeriodFlow } from '@/api/types';
import { Button, Dialog, Field, FormError, IconButton } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';

const FLOW: Record<PeriodFlow, string> = { light: 'Light', medium: 'Medium', heavy: 'Heavy' };

function PeriodDialog({
  open,
  period,
  onClose,
  onSave,
}: {
  open: boolean;
  period: Period | null;
  onClose: () => void;
  onSave: (v: { started_on: string; ended_on: string | null; flow: PeriodFlow | null; note: string | null }) => Promise<unknown>;
}) {
  const [started, setStarted] = useState(isoDay());
  const [ended, setEnded] = useState('');
  const [flow, setFlow] = useState<PeriodFlow | ''>('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t } = useI18n();
  useEffect(() => {
    if (open) {
      setStarted(period?.started_on ?? isoDay());
      setEnded(period?.ended_on ?? '');
      setFlow(period?.flow ?? '');
      setNote(period?.note ?? '');
      setErr(null);
    }
  }, [open, period]);
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onSave({ started_on: started, ended_on: ended || null, flow: flow || null, note: note.trim() || null });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={period ? t('Edit this period') : t('Add a period')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t('Started')}>
          <input type="date" className="input" max={isoDay()} value={started} onChange={(e) => setStarted(e.target.value)} />
        </Field>
        <Field label={t('Ended')} hint={t("Leave empty if it hasn't yet.")}>
          <input type="date" className="input" min={started} value={ended} onChange={(e) => setEnded(e.target.value)} />
        </Field>
      </div>
      <Field label={t('Flow')}>
        <select className="select" value={flow} onChange={(e) => setFlow(e.target.value as PeriodFlow | '')}>
          <option value="">{t('Not noted')}</option>
          <option value="light">{t('Light')}</option>
          <option value="medium">{t('Medium')}</option>
          <option value="heavy">{t('Heavy')}</option>
        </select>
      </Field>
      <Field label={t('Note')}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <FormError error={err} />
    </Dialog>
  );
}

/** Periods someone has logged. Private by default: nothing shows without access to private entries. */
export function CycleCard() {
  const { person, canEdit } = usePerson();
  const cycle = useCycle(person.id);
  const qc = useQueryClient();
  const toast = useToast();
  const [dialog, setDialog] = useState<{ period: Period | null } | null>(null);
  const { t, rich, date, dateShort, lang } = useI18n();
  const data = cycle.data;
  if (!data || !data.allowed) return null;
  if (person.sex === 'male' && !data.periods.length) return null;
  const base = `/people/${person.id}/cycle`;
  const refresh = () => qc.invalidateQueries({ queryKey: keys.cycle(person.id) });
  const body = (p: Period, changes: Partial<Period>) => ({ started_on: p.started_on, ended_on: p.ended_on, flow: p.flow, note: p.note, ...changes });
  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const s = data.summary;
  const latest = data.periods[0];
  return (
    <section className="card card-pad stack" aria-labelledby="cycle">
      <div className="section-head">
        {/* "Cycle" is a key already, for the bicycle in Exercise */}
        <h2 id="cycle">{lang === 'hi' ? t('Menstrual cycle') : 'Cycle'}</h2>
        {canEdit && (
          <div className="row-wrap" style={{ gap: 6 }}>
            {s.ongoing && latest ? (
              <Button size="sm" onClick={() => act(() => api.put(`${base}/${latest.id}`, body(latest, { ended_on: isoDay() })))}>
                {t('It ended today')}
              </Button>
            ) : (
              <Button size="sm" onClick={() => act(() => api.post(base, { started_on: isoDay() }))}>
                {t('It started today')}
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => setDialog({ period: null })}>
              {t('Add an earlier one')}
            </Button>
          </div>
        )}
      </div>
      {s.usual != null ? (
        <p>
          {rich('Usually about {days}{range}, from your last {n} cycles.', {
            days: <strong>{t('{n} days', { n: s.usual })}</strong>,
            range: s.shortest !== s.longest ? ` ${t('({from} to {to})', { from: s.shortest ?? '', to: s.longest ?? '' })}` : '',
            n: s.cycles,
          })}
          {s.next_from && s.next_to && !s.ongoing
            ? ` ${t('The next one could start between {from} and {to}.', { from: dateShort(s.next_from), to: dateShort(s.next_to) })}`
            : ''}
        </p>
      ) : (
        <p className="muted small">{t('After three periods, this shows how long your cycles usually are.')}</p>
      )}
      {data.periods.length > 0 && (
        <ul className="list">
          {data.periods.slice(0, 6).map((p) => (
            <li key={p.id} className="spread" style={{ padding: '6px 0' }}>
              <span>
                {p.ended_on ? t('{from} to {to}', { from: date(p.started_on), to: date(p.ended_on) }) : date(p.started_on)}
                <span className="small muted">{[p.flow && t(FLOW[p.flow]), p.note].filter(Boolean).map((x) => ` · ${x}`).join('')}</span>
              </span>
              {canEdit && (
                <span className="row" style={{ gap: 4 }}>
                  <IconButton icon="edit" label={t('Edit the period from {date}', { date: date(p.started_on) })} onClick={() => setDialog({ period: p })} />
                  <IconButton
                    icon="trash"
                    label={t('Remove the period from {date}', { date: date(p.started_on) })}
                    onClick={() => act(() => api.del(`${base}/${p.id}`))}
                  />
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="xs muted">
        {person.role === 'self'
          ? t('Only you and people given access to private entries can see this, and it never goes to an AI outside your home.')
          : t('Only {name} and people given access to private entries can see this, and it never goes to an AI outside your home.', { name: person.name })}{' '}
        {t('These dates are an average of what’s logged. They can’t tell you when you can or can’t get pregnant, so don’t use them for contraception.')}
      </p>

      <PeriodDialog
        open={!!dialog}
        period={dialog?.period ?? null}
        onClose={() => setDialog(null)}
        onSave={async (v) => {
          if (dialog?.period) await api.put(`${base}/${dialog.period.id}`, v);
          else await api.post(base, v);
          await refresh();
        }}
      />
    </section>
  );
}
