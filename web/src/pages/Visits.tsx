import { useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useFromHospitals, useQuestions, useVisits } from '@/api/hooks';
import type { FromHospitals, Visit } from '@/api/types';
import { Button, EmptyState, ErrorState, Icon, PageHeader, PageLoading } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { isoDay } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { DateTile } from './visits/DateTile';
import { QuestionList } from './visits/QuestionList';
import { VisitDialog, type VisitBody } from './visits/VisitDialog';
import './visits/visits.css';

function VisitRow({ v, past, to, questions }: { v: Visit; past?: boolean; to: (s: string) => string; questions: number }) {
  const { t, tn, date, time, relDay } = useI18n();
  const when = relDay(v.at.slice(0, 10));
  return (
    <li>
      <div className="visit-row">
        <DateTile at={v.at} past={past} />
        <Link to={to(`visits/${v.id}`)} className="grow stack" style={{ gap: 2, color: 'inherit', textDecoration: 'none', minWidth: 0 }}>
          <span className="strong">
            {v.provider}
            {v.specialty ? <span className="muted"> · {v.specialty}</span> : null}
          </span>
          <span className="small muted">
            {date(v.at)} · {time(v.at)}
            {!past && when ? ` · ${when}` : ''}
            {v.reason ? ` · ${v.reason}` : ''}
            {!past && questions > 0 ? ` · ${tn(questions, '1 open question', '{n} open questions')}` : ''}
          </span>
        </Link>
        {!past ? (
          <Link to={to(`visits/${v.id}/prep`)} className="btn btn-sm btn-dark">
            {t('Prepare')}
          </Link>
        ) : (
          <Link to={to(`visits/${v.id}`)} className="icon-btn" aria-label={t('Open visit with {name}', { name: v.provider })}>
            <Icon name="chevronRight" size={18} />
          </Link>
        )}
      </div>
    </li>
  );
}

/** Appointments a hospital has booked, to add to Visits, where each gets a prep sheet; they come in with each check. */
function HospitalAppointments({ pid, items, canEdit }: { pid: string; items: FromHospitals['appointments']; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date, time } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const answer = async (a: FromHospitals['appointments'][number], add: boolean) => {
    setBusy(a.ref);
    try {
      await api.post(`/people/${pid}/from-hospitals/appointments`, { ref: a.ref, answer: add ? 'add' : 'no' });
      qc.invalidateQueries({ queryKey: keys.fromHospitals(pid) });
      if (add) {
        qc.invalidateQueries({ queryKey: keys.visits(pid) });
        qc.invalidateQueries({ queryKey: keys.today(pid) });
        toast.show(t('Added to visits'));
      }
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <section className="stack" aria-labelledby="booked">
      <div className="section-head">
        <h2 id="booked">{t('Booked at the hospital')}</h2>
        <span className="muted small">{t('add one to get its prep sheet; if the hospital moves it, the visit moves too')}</span>
      </div>
      <ul className="card list visits-list">
        {items.map((a) => (
          <li key={a.ref}>
            <div className="visit-row">
              <DateTile at={a.at} />
              <div className="grow stack" style={{ gap: 2, minWidth: 0 }}>
                <span className="strong">
                  {a.doctor || a.place || a.what}
                  {a.doctor || a.place ? <span className="muted"> · {a.what}</span> : null}
                </span>
                <span className="small muted">
                  {date(a.at)} · {time(a.at)}
                  {a.doctor && a.place ? ` · ${a.place}` : ''}
                  {a.reason ? ` · ${a.reason}` : ''}
                  {a.from ? ` · ${t('from {source}', { source: a.from })}` : ''}
                </span>
                {a.instructions && <span className="small muted">{a.instructions}</span>}
              </div>
              {canEdit && (
                <div className="row-wrap" style={{ gap: 6 }}>
                  <Button size="sm" variant="primary" busy={busy === a.ref} disabled={!!busy} onClick={() => void answer(a, true)}>
                    {t('Add to visits')}
                  </Button>
                  <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => void answer(a, false)}>
                    {t('Not now')}
                  </Button>
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function Visits() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, date } = useI18n();
  useDocumentTitle(`${t('Visits')} · ${person.name}`);
  useAskContext({ label: t('Visits'), context: 'visits', placeholder: t("Ask what to raise at {name}'s next visit…", { name: person.name }) });
  const visits = useVisits(pid);
  const sent = useFromHospitals(pid);
  const questions = useQuestions(pid);
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const adding = params.get('add') === '1';
  const opening = useRef<string | null>(null);

  if (visits.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (visits.error) return <div className="main-inner"><ErrorState error={visits.error} retry={() => visits.refetch()} /></div>;
  const upcoming = visits.data?.upcoming ?? [];
  const past = visits.data?.past ?? [];
  const qs = questions.data?.questions ?? [];
  // every open question, whether or not it is tied to a visit yet
  const general = qs.filter((q) => !q.done);
  const openFor = (vid: string) => qs.filter((q) => !q.done && (q.visit_id === vid || !q.visit_id)).length;

  const save = async (b: VisitBody, diagnosis: string) => {
    const v = await api.post<Visit>(`/people/${pid}/visits`, b);
    const happened = new Date(v.at).getTime() <= Date.now();
    if (happened && diagnosis) {
      await api.post(`/people/${pid}/profile`, {
        kind: 'condition',
        name: diagnosis,
        date_from: isoDay(new Date(v.at)),
        diagnosed_by: v.provider,
        visit_id: v.id,
      });
      qc.invalidateQueries({ queryKey: keys.profile(pid) });
    }
    qc.invalidateQueries({ queryKey: keys.visits(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
    qc.invalidateQueries({ queryKey: keys.timeline(pid) });
    if (happened) {
      // a visit that already happened: go straight to what came of it, where medicines are added
      toast.show(t('Visit with {name} added', { name: v.provider }));
      opening.current = to(`visits/${v.id}#after`);
      return;
    }
    toast.show(t('Visit with {name} added', { name: v.provider }), { action: { label: t('Prepare'), run: () => nav(to(`visits/${v.id}/prep`)) } });
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Visits')}
        sub={t("{name}'s appointments, prep sheets and follow-ups", { name: person.name })}
        actions={
          canEdit && (
            <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
              {t('Add visit')}
            </Button>
          )
        }
      />

      <section className="stack" aria-labelledby="up">
        <h2 id="up">{t('Coming up')}</h2>
        {upcoming.length ? (
          <ul className="card list visits-list">
            {upcoming.map((v) => (
              <VisitRow key={v.id} v={v} to={to} questions={openFor(v.id)} />
            ))}
          </ul>
        ) : (
          <EmptyState
            title={t('No visits coming up')}
            icon="visits"
            action={
              canEdit ? (
                <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
                  {t('Add a visit')}
                </Button>
              ) : undefined
            }
          >
            {t('Add the next appointment and TabberHealth prepares a one-page sheet for it: what changed since the last visit, current medicines, and your questions.')}
          </EmptyState>
        )}
      </section>

      {!!sent.data?.appointments?.length && <HospitalAppointments pid={pid} items={sent.data.appointments} canEdit={canEdit} />}

      <section className="card card-pad stack" aria-labelledby="qs">
        <div className="section-head">
          <h2 id="qs">{t('Questions for my doctor')}</h2>
          <span className="muted small">{t('open questions appear on the prep sheet for the next visit')}</span>
        </div>
        {questions.isLoading ? null : <QuestionList pid={pid} items={general} canEdit={canEdit} showDone={false} />}
      </section>

      {!!sent.data?.referrals.length && (
        <section className="stack" aria-labelledby="refs">
          <h2 id="refs">{t('Referrals')}</h2>
          <ul className="card list visits-list">
            {sent.data.referrals.map((r) => {
              const whom = [...r.did, r.org].filter(Boolean).join(', ') || r.to || r.what;
              const by = r.ordered.join(', ');
              const on = r.on ? date(r.on) : '';
              return (
                <li key={r.ref}>
                  <div className="visit-row stack" style={{ gap: 2, alignItems: 'flex-start' }}>
                    <span className="strong">
                      {r.ordered.length
                        ? r.on
                          ? t('Referred to {whom} by {by} on {date}', { whom, by, date: on })
                          : t('Referred to {whom} by {by}', { whom, by })
                        : r.on
                          ? t('Referred to {whom} on {date}', { whom, date: on })
                          : t('Referred to {whom}', { whom })}
                    </span>
                    <span className="small muted">
                      {r.what}
                      {r.from ? ` · ${t('from {source}', { source: r.from })}` : ''}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {past.length > 0 && (
        <section className="stack" aria-labelledby="past">
          <h2 id="past">{t('Past visits')}</h2>
          <ul className="card list visits-list">
            {past.map((v) => (
              <VisitRow key={v.id} v={v} past to={to} questions={0} />
            ))}
          </ul>
        </section>
      )}

      <VisitDialog
        open={canEdit && adding}
        personName={person.name}
        onClose={() => {
          if (opening.current) {
            const at = opening.current;
            opening.current = null;
            return nav(at, { replace: true });
          }
          const p = new URLSearchParams(params);
          p.delete('add');
          setParams(p, { replace: true });
        }}
        onSave={save}
      />
    </div>
  );
}
