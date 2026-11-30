import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useAdherence, useFromHospitals, useMeds, useToday } from '@/api/hooks';
import type { DoseSlot, FromHospitals, MedIn, Medication } from '@/api/types';
import { MedSwimlane } from '@/components/charts/MedLane';
import { Button, Chip, EmptyState, ErrorState, Icon, PageHeader, PageLoading, SkeletonCard } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { isoDay } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { doseGroups, doseNote, useLogDose } from './meds/doses';
import { ChangeDoseDialog, ConfirmDialog, KIND_LABEL, MedDialog, StopDialog } from './meds/MedDialogs';
import './Medicines.css';

type DoseStatus = 'taken' | 'skipped' | 'undo';

function DoseRow({ s, canEdit, onLog }: { s: DoseSlot; canEdit: boolean; onLog: (s: DoseSlot, st: DoseStatus) => void }) {
  const taken = s.status === 'taken';
  const skipped = s.status === 'skipped';
  const { t } = useI18n();
  return (
    <li className="dose-row">
      <div className="grow">
        <div className="strong">
          {s.name}
          {s.dose ? ` ${s.dose}` : ''}
        </div>
        {(doseNote(s) || skipped) && <div className="small muted">{[doseNote(s, t), skipped && t('skipped')].filter(Boolean).join(' · ')}</div>}
      </div>
      {canEdit && (
        <div className="row" style={{ gap: 6 }}>
          {!taken && !skipped && (
            <Button size="sm" variant="ghost" onClick={() => onLog(s, 'skipped')}>
              {t('Skip')}
            </Button>
          )}
          <Button
            size="sm"
            variant={taken ? 'ok' : 'default'}
            aria-pressed={taken}
            onClick={() => onLog(s, taken || skipped ? 'undo' : 'taken')}
            aria-label={
              taken ? t('{name} taken, undo', { name: s.name }) : skipped ? t('Undo skip for {name}', { name: s.name }) : t('Mark {name} taken', { name: s.name })
            }
          >
            {taken ? t('✓ Taken') : skipped ? t('Undo') : t('Taken?')}
          </Button>
        </div>
      )}
    </li>
  );
}

/** A hospital's medicine list, one at a time: nothing from it is in Medicines until someone says the person takes it. */
function HospitalMedicines({ pid, items, canEdit, onAdded }: { pid: string; items: FromHospitals['medicines']; canEdit: boolean; onAdded: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const answer = async (m: FromHospitals['medicines'][number], a: 'add' | 'no') => {
    setBusy(m.ref);
    try {
      await api.post(`/people/${pid}/from-hospitals/medicines`, { ref: m.ref, answer: a });
      qc.invalidateQueries({ queryKey: keys.fromHospitals(pid) });
      if (a === 'add') onAdded();
      toast.show(a === 'add' ? t('{name} added', { name: m.name }) : t('Left out: {name}', { name: m.name }));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <section className="card card-pad stack" aria-labelledby="from-hospitals">
      <div className="section-head">
        <h2 id="from-hospitals">{t('On the hospital’s list')}</h2>
        <span className="muted small">{t('Not in Medicines until you say they take it')}</span>
      </div>
      <ul className="list">
        {items.map((m) => (
          <li key={m.ref} className="dose-row" aria-label={m.name}>
            <div className="grow stack" style={{ gap: 2, minWidth: 0 }}>
              <span className="strong">
                {m.name}
                {m.have ? <> <Chip tone="outline">{t('Already in Medicines')}</Chip></> : null}
              </span>
              <span className="small muted">
                {[m.dose, m.instructions, m.prescriber && t('by {name}', { name: m.prescriber }), m.started_on && t('since {date}', { date: date(m.started_on) }), m.from && t('from {name}', { name: m.from })]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
            {canEdit && (
              <div className="row-wrap" style={{ gap: 6 }}>
                <Button size="sm" variant="ghost" disabled={busy === m.ref} onClick={() => void answer(m, 'no')} aria-label={t('{name}: not taking it', { name: m.name })}>
                  {t('Not taking it')}
                </Button>
                <Button size="sm" variant="primary" busy={busy === m.ref} onClick={() => void answer(m, 'add')} aria-label={t('Add {name} to Medicines', { name: m.name })}>
                  {t('Add to Medicines')}
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function MedCard({
  m,
  canEdit,
  to,
  onChange,
  onStop,
  onEdit,
  onDelete,
}: {
  m: Medication;
  canEdit: boolean;
  to: (s: string) => string;
  onChange: () => void;
  onStop: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const upcoming = !!m.started_on && m.started_on > isoDay();
  const { t, tn, often, slot, date, monthYear, relDay } = useI18n();
  return (
    <article className="card card-pad med-card" aria-label={m.name}>
      <div className="spread" style={{ alignItems: 'flex-start' }}>
        <div className="stack" style={{ gap: 2, minWidth: 0 }}>
          <h3 className="med-name">
            {m.name} {m.dose && <span className="med-dose num">{m.dose}</span>}
          </h3>
          <span className="small muted">
            {[m.times.length ? null : t('As needed'), m.schedule && often(m.how_often), ...m.times.map(slot), m.food_note && t(m.food_note), m.instructions]
              .filter(Boolean)
              .join(' · ')}
          </span>
        </div>
        <div className="row-wrap" style={{ gap: 6 }}>
          <Chip tone={m.kind === 'supplement' ? 'accent' : 'outline'}>{t(KIND_LABEL[m.kind])}</Chip>
          {upcoming && <Chip tone="warn">{t('Starts {date}', { date: date(m.started_on) })}</Chip>}
          {m.stopped_on && <Chip tone="outline">{t('Stops {date}', { date: date(m.stopped_on) })}</Chip>}
        </div>
      </div>
      <dl className="med-facts">
        {m.started_on && (
          <div>
            <dt>{t('Since')}</dt>
            <dd>{monthYear(m.started_on)}</dd>
          </div>
        )}
        {m.next_due && (
          <div>
            <dt>{t('Next dose')}</dt>
            <dd>{relDay(m.next_due)}</dd>
          </div>
        )}
        {m.reason && (
          <div>
            <dt>{t('Why')}</dt>
            <dd>{m.reason}</dd>
          </div>
        )}
        {m.prescriber && (
          <div>
            <dt>{t('Prescribed by')}</dt>
            <dd>{m.prescriber}</dd>
          </div>
        )}
        {m.refill_days_left != null && (
          <div>
            <dt>{t('Refill')}</dt>
            <dd className={m.refill_days_left <= 7 ? 'refill-soon' : undefined}>
              {m.refill_days_left === 0 ? t('Pack used up') : tn(m.refill_days_left, '1 day left', '{n} days left')}
            </dd>
          </div>
        )}
      </dl>
      {m.related_analytes.length > 0 && (
        <div className="row-wrap" style={{ gap: 6 }}>
          <span className="xs muted">{t('Shown on the charts of')}</span>
          {m.related_analytes.map((a) => (
            <Link key={a} to={to(`labs/${a}`)} className="pill-link">
              {a.replace(/_/g, ' ')}
            </Link>
          ))}
        </div>
      )}
      {canEdit && (
        <div className="row-wrap med-actions">
          <Button size="sm" onClick={onChange}>
            {t('Change dose')}
          </Button>
          <Button size="sm" onClick={onStop}>
            {t('Stop')}
          </Button>
          <Button size="sm" variant="ghost" icon="edit" onClick={onEdit}>
            {t('Edit')}
          </Button>
          <Button size="sm" variant="ghost" icon="trash" onClick={onDelete} aria-label={t('Delete {name}', { name: m.name })}>
            {t('Delete')}
          </Button>
        </div>
      )}
    </article>
  );
}

function Adherence({ pid }: { pid: string }) {
  const a = useAdherence(pid, 30);
  const { t } = useI18n();
  const rows = a.data?.medications ?? [];
  if (a.isLoading) return <SkeletonCard lines={3} />;
  if (!rows.length) return null;
  const anyLogged = rows.some((r) => r.taken > 0);
  return (
    <section className="card card-pad stack" aria-labelledby="adh">
      <div className="section-head">
        <h2 id="adh">{t('Doses logged')}</h2>
        <span className="muted small">{t('last 30 days · logging is optional')}</span>
      </div>
      {!anyLogged && <p className="small muted">{t('Nothing logged yet. Tap Taken on today’s doses if you’d like a record; it’s fine not to.')}</p>}
      <ul className="list adh-list">
        {rows.map((r) => {
          const pct = r.expected ? Math.min(100, Math.round((r.taken / r.expected) * 100)) : 0;
          return (
            <li key={r.medication_id} className="adh-row">
              <span className="adh-name truncate">{r.name}</span>
              <span className="adh-bar" role="img" aria-label={t('{taken} of {n} doses logged', { taken: r.taken, n: r.expected })}>
                <span style={{ width: `${pct}%` }} />
              </span>
              <span className="small num adh-text">{t('{taken} of {n} doses logged', { taken: r.taken, n: r.expected })}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function Medicines() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, tn, slot, date, relDay } = useI18n();
  useDocumentTitle(`${t('Medicines')} · ${person.name}`);
  useAskContext({ label: t('Medicines'), context: 'medicines', placeholder: t("Ask about {name}'s medicines…", { name: person.name }) });
  const meds = useMeds(pid);
  const sent = useFromHospitals(pid);
  const today = useToday(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const logDose = useLogDose(pid);
  const [params, setParams] = useSearchParams();
  const [edit, setEdit] = useState<Medication | null>(null);
  const [change, setChange] = useState<Medication | null>(null);
  const [stop, setStop] = useState<Medication | null>(null);
  const [del, setDel] = useState<Medication | null>(null);
  const adding = params.get('add') === '1';
  const closeAdd = () => {
    const p = new URLSearchParams(params);
    p.delete('add');
    setParams(p, { replace: true });
  };

  const refresh = () => {
    for (const k of [keys.meds(pid), keys.today(pid), keys.timeline(pid), ['series', pid], ['adherence', pid], ['prep', pid]]) {
      // A first load still on its way was asked before this change, and invalidating would reuse it: drop it and ask again.
      void qc.cancelQueries({ queryKey: k }).then(() => qc.invalidateQueries({ queryKey: k }));
    }
  };
  const base = `/people/${pid}/medications`;
  const save = async (v: MedIn) => {
    if (edit) await api.patch(`${base}/${edit.id}`, v);
    else await api.post(base, v);
    refresh();
    toast.show(edit ? t('Saved') : t('{name} added', { name: v.name }));
  };

  if (meds.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (meds.error) return <div className="main-inner"><ErrorState error={meds.error} retry={() => meds.refetch()} /></div>;
  const current = meds.data?.current ?? [];
  const past = meds.data?.past ?? [];
  const doses = today.data?.meds_today ?? [];
  const scheduled = doses.filter((d) => !d.as_needed);
  const takenCount = scheduled.filter((d) => d.status === 'taken').length;

  return (
    <div className="main-inner meds-page">
      <PageHeader
        title={t('Medicines')}
        sub={t("{name}'s medicines and supplements", { name: person.name })}
        actions={
          canEdit && (
            <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
              {t('Add medicine')}
            </Button>
          )
        }
      />

      {doses.length > 0 && (
        <section className="card card-pad stack" aria-labelledby="doses">
          <div className="section-head">
            <h2 id="doses">{t('Today')}</h2>
            <span className="muted small num">{t('{taken} of {n} taken', { taken: takenCount, n: scheduled.length })}</span>
          </div>
          {doseGroups(doses).map((g) => {
            const left = g.doses.filter((s) => !s.status);
            return (
              <div key={g.slot} className="stack-sm" style={{ marginTop: 8 }}>
                <div className="spread">
                  <h3 className="small strong">{g.slot === 'any' ? t('If you need it') : slot(g.slot)}</h3>
                  {canEdit && g.slot !== 'any' && left.length > 1 && (
                    <Button size="sm" onClick={() => left.forEach((s) => logDose(s, 'taken'))}>
                      {t('Mark all {n} taken', { n: left.length })}
                    </Button>
                  )}
                </div>
                <ul className="list dose-list">
                  {g.doses.map((s) => (
                    <DoseRow key={`${s.medication_id}-${s.slot}`} s={s} canEdit={canEdit} onLog={logDose} />
                  ))}
                </ul>
              </div>
            );
          })}
        </section>
      )}

      {!!sent.data?.medicines.length && <HospitalMedicines pid={pid} items={sent.data.medicines} canEdit={canEdit} onAdded={refresh} />}

      <section className="stack" aria-labelledby="current">
        <div className="section-head">
          <h2 id="current">{t('Current')}</h2>
          {current.length > 0 && <span className="muted small">{tn(current.length, '1 medicine', '{n} medicines')}</span>}
        </div>
        {current.length ? (
          <div className="med-grid">
            {current.map((m) => (
              <MedCard
                key={m.id}
                m={m}
                canEdit={canEdit}
                to={to}
                onChange={() => setChange(m)}
                onStop={() => setStop(m)}
                onEdit={() => setEdit(m)}
                onDelete={() => setDel(m)}
              />
            ))}
          </div>
        ) : (
          <EmptyState
            title={t('No medicines yet')}
            icon="meds"
            action={
              canEdit ? (
                <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
                  {t('Add the first one')}
                </Button>
              ) : undefined
            }
          >
            {t(
              'Add prescriptions and supplements. TabberHealth draws them under the lab charts, so you can see what changed after a medicine started, and reminds you of doses and refills.',
            )}
          </EmptyState>
        )}
      </section>

      <Adherence pid={pid} />

      {(current.length > 0 || past.length > 0) && (
        <section className="card card-pad stack" aria-labelledby="hist">
          <div className="section-head">
            <h2 id="hist">{t('History')}</h2>
            <span className="muted small">{t('each bar runs from start to stop; dose changes are segments')}</span>
          </div>
          <MedSwimlane meds={[...current, ...past]} />
        </section>
      )}

      {past.length > 0 && (
        <section className="card card-pad stack" aria-labelledby="past">
          <h2 id="past">{t('Past')}</h2>
          <ul className="list">
            {past.map((m) => (
              <li key={m.id} className="past-row">
                <div className="grow">
                  <span className="strong">
                    {m.name}
                    {m.dose ? ` ${m.dose}` : ''}
                  </span>
                  <div className="small muted">
                    {m.started_on ? date(m.started_on) : t('Unknown start')} – {date(m.stopped_on)}
                    {m.stop_reason ? ` · ${m.stop_reason}` : ''}
                  </div>
                </div>
                <span className="small muted">{relDay(m.stopped_on)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <p className="small muted interaction-note">
        <Icon name="info" size={16} /> {t('TabberHealth doesn’t check drug interactions. Ask your doctor or pharmacist about combinations.')}
      </p>

      <MedDialog open={canEdit && (adding || !!edit)} initial={edit} personName={person.name} onClose={() => (edit ? setEdit(null) : closeAdd())} onSave={save} />
      <ChangeDoseDialog
        med={change}
        onClose={() => setChange(null)}
        onSave={async (v) => {
          await api.post(`${base}/${change!.id}/change`, v);
          refresh();
          toast.show(t('Dose changed. The old dose is kept in the history.'));
        }}
      />
      <StopDialog
        med={stop}
        onClose={() => setStop(null)}
        onSave={async (v) => {
          await api.post(`${base}/${stop!.id}/stop`, v);
          refresh();
          toast.show(t('{name} stopped', { name: stop!.name }));
        }}
      />
      <ConfirmDialog
        open={!!del}
        title={del ? t('Delete {name}?', { name: del.name }) : t('Delete')}
        body={t('This removes it from the record and its history. If it was stopped, use Stop instead so the history stays.')}
        confirm={t('Delete')}
        onClose={() => setDel(null)}
        onConfirm={async () => {
          await api.del(`${base}/${del!.id}`);
          refresh();
          toast.show(t('Deleted'));

        }}
      />
    </div>
  );
}
