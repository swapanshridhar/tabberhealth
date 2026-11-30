import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useExercise, useToday, useWellbeing } from '@/api/hooks';
import type { ChangeItem, CheckIn, DoseSlot, Reminder, Today as TodayData } from '@/api/types';
import { Conversation } from '@/components/ask/Conversation';
import { FollowUpDialog } from '@/components/results/FollowUpDialog';
import { CheckInCard } from '@/components/wellbeing/CheckIn';
import { QuickEntry } from '@/components/quick/QuickEntry';
import { FluidSparkline } from '@/components/charts/Sparkline';
import { Button, ErrorState, Icon, SkeletonCard, StatusChip, type IconName } from '@/components/ui';
import { useUpload } from '@/components/upload/Upload';
import { useAsk, useAskDocked } from '@/lib/ask';
import { fmtNum, isoDay, parseDate } from '@/lib/format';
import { modKey, useDocumentTitle, useMediaQuery } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { doseGroups, doseNote, sendDose } from './meds/doses';
import { useCommandBar } from '@/lib/commandbar';
import { usePerson } from '@/lib/person';
import { sectionOn } from '@/lib/sections';
import { useToast } from '@/lib/toast';
import './Today.css';

/** Today's docked Ask rail: questions asked from this page land here. */
function DockedConversation() {
  useAskDocked();
  const ask = useAsk();
  const [q, setQ] = useState<string | null>(null);
  useEffect(() => {
    if (ask.pending) setQ(ask.takePending());
  }, [ask.pending, ask]);
  return <Conversation compact inputId="q-docked" initialQuestion={q} />;
}

export default function Today() {
  const { person, me, canEdit, to } = usePerson();
  const today = useToday(person.id);
  const upload = useUpload();
  const ask = useAsk();
  const wide = useMediaQuery('(min-width: 1180px)');
  const { t, greeting, weekdayDM } = useI18n();
  useDocumentTitle(t('Today'));

  const isSelf = person.role === 'self';
  const name = isSelf ? person.name : me.name.split(' ')[0];
  const d = today.data;

  // docked: the question goes to the rail on this page; otherwise the shell's rail opens
  const askAbout = (q: string) => ask.open(q);
  const openCmdk = useCommandBar().open;

  const empty =
    d &&
    !d.what_changed.items.length &&
    !d.needs_review.documents &&
    !d.needs_review.processing &&
    !d.visits.length &&
    !d.meds_today.length &&
    !d.reminders.length &&
    !d.reminders_later &&
    !d.what_changed.on;

  return (
    <div className={`today-layout ${wide ? 'is-docked' : ''}`}>
      <div className="main-inner today-main">
        <header className="page-head">
          <div className="stack" style={{ gap: 2 }}>
            <p className="muted small">
              {!isSelf && <span className="today-whose">{t("{name}'s record", { name: person.name })} · </span>}
              {weekdayDM(new Date())}
            </p>
            <h1 className="today-h1">{t('{greeting}, {name}', { greeting: greeting(), name })}</h1>
          </div>
          <div className="row-wrap">
            <button type="button" className="search-trigger" onClick={openCmdk}>
              <Icon name="search" size={16} />
              <span className="grow">{t('Search or ask…')}</span>
              <kbd>{modKey}K</kbd>
            </button>
            {canEdit && (
              <Button variant="primary" icon="plus" onClick={() => upload.open(undefined, person.id)}>
                {t('Add')}
              </Button>
            )}
          </div>
        </header>

        {today.isLoading && (
          <div className="stack-lg" aria-busy="true" aria-label={t('Loading today')}>
            <SkeletonCard lines={2} />
            <div className="grid-auto">
              <SkeletonCard height={180} />
              <SkeletonCard height={180} />
              <SkeletonCard height={180} />
            </div>
            <SkeletonCard lines={3} />
          </div>
        )}
        {today.error && <ErrorState error={today.error} retry={() => today.refetch()} />}

        {d && (
          <>
            <Critical d={d} />
            <TodayCheckIn />
            <NeedsYou d={d} />
            <FollowUps d={d} />
            {empty ? (
              <FirstRun canEdit={canEdit} onUpload={() => upload.open(undefined, person.id)} medsTo={to('medicines?add=1')} />
            ) : (
              <>
                <WhatChanged d={d} onAsk={askAbout} />
                <ComingUp d={d} />
                <MedsToday d={d} />
              </>
            )}
            {sectionOn(me, 'exercise') && <ExerciseWeek />}
            {canEdit && (
              <section aria-labelledby="quick" className="stack-sm">
                <h2 id="quick" className="section-title">
                  {t('Quick add')}
                </h2>
                <QuickEntry pid={person.id} />
                {!empty && (
                <div className="quick-row">
                  <QuickBtn icon="camera" label={t('Report')} onClick={() => upload.open(undefined, person.id)} />
                  <QuickLink icon="scale" label={t('Weight')} to={to('body?add=weight')} />
                  <QuickLink icon="heart" label={t('Blood pressure')} to={to('body?add=bp')} />
                  <QuickLink icon="edit" label={t('Symptom')} to={to('body?add=journal')} />
                  {sectionOn(me, 'exercise') && <QuickLink icon="activity" label={t('Exercise')} to={to('exercise?add=1')} />}
                  {sectionOn(me, 'paperwork') && <QuickLink icon="folder" label={t('Paperwork')} to={to('paperwork?add=1')} />}
                </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
      {wide && (
        <aside className="today-rail card" aria-label={t('Ask about {name}', { name: person.name })}>
          <div className="today-rail-head">
            <h2>
              <Icon name="ask" /> {t('Ask TabberHealth')}
            </h2>
          </div>
          <DockedConversation />
        </aside>
      )}
    </div>
  );
}

function QuickBtn({ icon, label, onClick }: { icon: IconName; label: string; onClick: () => void }) {
  return (
    <button type="button" className="btn quick-btn" onClick={onClick}>
      <Icon name={icon} size={18} />
      {label}
    </button>
  );
}

function QuickLink({ icon, label, to }: { icon: IconName; label: string; to: string }) {
  return (
    <Link className="btn quick-btn" to={to}>
      <Icon name={icon} size={18} />
      {label}
    </Link>
  );
}

function Critical({ d }: { d: TodayData }) {
  const { to } = usePerson();
  const { t, date } = useI18n();
  if (!d.critical.length) return null;
  return (
    <div className="banner banner-out" role="alert">
      <Icon name="warn" />
      <div className="banner-body stack-sm">
        <strong>{t('Labs treat this value as urgent. Contact your doctor today.')}</strong>
        <ul className="crit-list">
          {d.critical.map((c) => (
            <li key={c.id}>
              {c.analyte ? <Link to={to(`labs/${c.analyte}`)}>{c.name}</Link> : c.name}{' '}
              <span className="num strong">
                {fmtNum(c.value)} {c.unit ?? ''}
              </span>{' '}
              · {date(c.on)}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** Urgent results from long enough ago that the question isn't "call today" but "what became of it?". */
function FollowUps({ d }: { d: TodayData }) {
  const { person, to, canEdit } = usePerson();
  const { t, date } = useI18n();
  const [asking, setAsking] = useState<TodayData['followups'][number] | null>(null);
  if (!canEdit || !d.followups.length) return null;
  return (
    <section className="card card-pad stack" aria-labelledby="followups-h">
      <div className="stack-sm">
        <h2 id="followups-h">{t('Older urgent results')}</h2>
        <p className="small muted">{t('Labs treated these as urgent when they were taken. Saying what happened keeps the record complete.')}</p>
      </div>
      {d.followups.map((f) => (
        <div key={f.id} className="spread needs-line">
          <span className="ink2">
            {f.analyte ? <Link to={to(`labs/${f.analyte}`)}>{f.name}</Link> : f.name}{' '}
            <span className="num strong">
              {fmtNum(f.value)} {f.unit ?? ''}
            </span>{' '}
            · {date(f.on)}
          </span>
          <Button size="sm" onClick={() => setAsking(f)}>
            {t('Was it followed up?')}
          </Button>
        </div>
      ))}
      <FollowUpDialog target={asking} personId={person.id} onClose={() => setAsking(null)} />
    </section>
  );
}

/** "How are you today?", with today's check-ins and the choices of symptoms this person uses. */
function TodayCheckIn() {
  const { person } = usePerson();
  const q = useQuery({
    queryKey: ['checkins', person.id, 'today'],
    queryFn: () => api.get<{ checkins: CheckIn[]; can_mood: boolean }>(`/people/${person.id}/checkins?days=1`),
  });
  const w = useWellbeing(person.id, 30);
  if (!q.data) return null;
  const today = q.data.checkins.filter((c) => c.day === isoDay(new Date()));
  return <CheckInCard today={today} choices={w.data?.symptom_choices} canMood={q.data.can_mood} />;
}

/** What's wrong with a connection, in a line: broken ones plainly, a quiet device as a question. */
function connectionLine(c: TodayData['connections'][number], t: ReturnType<typeof useI18n>['t'], date: (d: string) => string): string {
  const since = (c.kind === 'device' ? c.last_reading_at : c.last_ok_at)?.slice(0, 10);
  switch (c.why) {
    case 'sign_in':
      return t('{name} signed TabberHealth out, so nothing new comes in until someone signs in again.', { name: c.name });
    case 'whose':
      return t('{name} is waiting for you to say whose account it is.', { name: c.name });
    case 'failing':
      return since
        ? t('{name} couldn’t bring in anything new since {date}.', { name: c.name, date: date(since) })
        : t('{name} couldn’t bring in anything new.', { name: c.name });
    case 'ending':
      return t('{name} access ends on {date}. Sign in again before then to keep records coming in.', { name: c.name, date: date(c.access_until ?? '') });
    case 'quiet':
      return since
        ? t('No new {name} readings since {date}. Is it being worn and synced?', { name: c.name, date: date(since) })
        : t('No {name} readings have come in yet. Is it being worn and synced?', { name: c.name });
  }
}

function NeedsYou({ d }: { d: TodayData }) {
  const { to, canEdit, me } = usePerson();
  const { t, tn, rich, date } = useI18n();
  const nr = d.needs_review;
  const problems = me.is_admin ? me.problems : 0;
  const conns = d.connections ?? [];
  if (!nr.documents && !nr.processing && !nr.whose.length && !nr.scans_whose?.length && !problems && !conns.length) return null;
  const first = nr.latest[0];
  const labs = [...new Set(nr.latest.map((l) => l.lab_name).filter(Boolean))].join(', ');
  return (
    <section className="card card-pad stack needs" aria-labelledby="needs">
      <h2 id="needs" className="section-title">
        {t('Needs you')}
      </h2>
      {nr.documents > 0 && (
        <div className="spread">
          <div className="stack" style={{ gap: 2 }}>
            <strong className="needs-title">
              {tn(nr.documents, '1 report to review', '{n} reports to review')} · {tn(nr.values, '1 value', '{n} values')}
            </strong>
            <span className="muted small">
              {labs || first?.filename}
              {first?.collected_on ? ` · ${t('collected {date}', { date: date(first.collected_on) })}` : ''}
            </span>
          </div>
          {canEdit && first && (
            <Link to={to(`review/${first.id}`)} className="btn btn-dark">
              {t('Review now')}
            </Link>
          )}
        </div>
      )}
      {conns.map((c) => (
        <div key={c.id} className="spread needs-line">
          <span className="ink2">{connectionLine(c, t, date)}</span>
          <Link to={`/settings/connections#conn-${c.id}`} className="strong">
            {c.why === 'sign_in' || c.why === 'ending' ? t('Sign in again') : c.why === 'whose' ? t('Choose') : t('Check it')}
          </Link>
        </div>
      ))}
      {problems > 0 && (
        <div className="spread needs-line">
          <span className="ink2">
            {rich('{what} in TabberHealth itself, such as a backup or the AI.', {
              what: <strong>{tn(problems, 'Something needs fixing', '{n} things need fixing')}</strong>,
            })}
          </span>
          <Link to="/settings/health" className="strong">
            {t('See what')}
          </Link>
        </div>
      )}
      {nr.whose.map((m) => (
        <div key={m.id} className="spread needs-line">
          <span className="ink2">
            {m.printed_name
              ? rich('A report for {name} needs you to say whose it is.', { name: <strong>{m.printed_name}</strong> })
              : t('A report with no name on it needs you to say whose it is.')}
          </span>
          <Link to={to(`review/${m.id}`)} className="strong">
            {t('Choose')}
          </Link>
        </div>
      ))}
      {(nr.scans_whose ?? []).map((m) => (
        <div key={m.id} className="spread needs-line">
          <span className="ink2">
            {m.printed_name
              ? rich('Scan images for {name} need you to say whose they are.', { name: <strong>{m.printed_name}</strong> })
              : t('Scan images with no name in them need you to say whose they are.')}
          </span>
          <Link to={to('imaging')} className="strong">
            {t('Choose')}
          </Link>
        </div>
      ))}
      {nr.processing > 0 && (
        <div className="row needs-line muted small">
          <span className="spinner" aria-hidden="true" /> {tn(nr.processing, 'Reading 1 report in the background.', 'Reading {n} reports in the background.')}
        </div>
      )}
    </section>
  );
}

function ChangeCard({ it, onAsk }: { it: ChangeItem; onAsk: (q: string) => void }) {
  const { to } = usePerson();
  const { t } = useI18n();
  return (
    <article className="card change-card fade-up">
      <Link to={to(`labs/${it.analyte}`)} className="change-link">
        <div className="spread" style={{ flexWrap: 'nowrap' }}>
          <span className="strong truncate">{it.name}</span>
          <StatusChip flag={it.status} value={it.value} band={it.band} />
        </div>
        <div className="row" style={{ gap: 6, alignItems: 'baseline' }}>
          <span className="value-lg">{fmtNum(it.value)}</span>
          <span className="unit">{it.unit}</span>
        </div>
        <FluidSparkline
          points={it.points}
          band={it.band}
          status={it.status}
          height={44}
          label={t('{name} from {from} to {to} {unit}', { name: it.name, from: fmtNum(it.previous), to: fmtNum(it.value), unit: it.unit ?? '' }).trim()}
        />
        <p className="small ink2">{it.sentence}</p>
      </Link>
      <button type="button" className="btn-link change-ask" onClick={() => onAsk(`Tell me about the change in my ${it.name}.`)}>
        <Icon name="ask" size={14} /> {t('Ask about this')}
      </button>
    </article>
  );
}

function WhatChanged({ d, onAsk }: { d: TodayData; onAsk: (q: string) => void }) {
  const wc = d.what_changed;
  const { t, date } = useI18n();
  if (!wc.items.length) return null;
  return (
    <section aria-labelledby="changed" className="stack">
      <div className="section-head">
        <h2 id="changed">{t('What changed')}</h2>
        <span className="muted small">
          {wc.on ? t('report of {date}', { date: date(wc.on) }) : ''}
          {wc.since ? ` · ${t('since {date}', { date: date(wc.since) })}` : ''} · {t('confirmed values only')}
        </span>
      </div>
      <div className="grid-auto">
        {wc.items.map((it) => (
          <ChangeCard key={it.analyte} it={it} onAsk={onAsk} />
        ))}
      </div>
    </section>
  );
}

function ComingUp({ d }: { d: TodayData }) {
  const { person, to, canEdit } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const { t, tn, rich, relDay, time, dow } = useI18n();
  const onlyLater = !d.visits.length && !d.reminders.length && !d.refills.length;
  if (onlyLater && !d.reminders_later) return null;

  const done = async (r: Reminder) => {
    const key = keys.today(person.id);
    const prev = qc.getQueryData<TodayData>(key);
    qc.setQueryData<TodayData>(key, (t) => (t ? { ...t, reminders: t.reminders.filter((x) => x.id !== r.id) } : t));
    try {
      await api.post(`/people/${person.id}/reminders/${r.id}/done`);
      qc.invalidateQueries({ queryKey: keys.reminders(person.id) });
      qc.invalidateQueries({ queryKey: keys.imaging(person.id) });
      toast.show(t('Marked done'));
    } catch (e) {
      qc.setQueryData(key, prev);
      toast.error(errorMessage(e));
    }
  };

  return (
    <section aria-labelledby="coming" className="stack">
      <div className="section-head">
        <h2 id="coming">{t('Coming up')}</h2>
        <span className="muted small">
          <Link to={to('reminders')}>{t('All reminders')}</Link>
        </span>
      </div>
      <div className="card card-pad">
        {onlyLater && (
          <p className="muted small">
            {tn(d.reminders_later, 'Nothing in the next 60 days. 1 reminder after that.', 'Nothing in the next 60 days. {n} reminders after that.')}
          </p>
        )}
        {d.visits.map((v) => {
          const at = parseDate(v.at);
          return (
            <div key={v.id} className="card-row">
              <div className="row" style={{ minWidth: 0 }}>
                <div className="date-tile" aria-hidden="true">
                  <span className="dow">{at ? dow(at) : ''}</span>
                  <span className="day">{at?.getDate()}</span>
                </div>
                <div className="stack" style={{ gap: 0, minWidth: 0 }}>
                  <Link to={to(`visits/${v.id}`)} className="strong coming-title">
                    {v.provider}
                    {v.specialty ? ` · ${v.specialty}` : ''}
                  </Link>
                  <span className="muted small">
                    {relDay(v.at)} · {time(v.at)}
                    {v.open_questions ? ` · ${tn(v.open_questions, '1 open question', '{n} open questions')}` : ''}
                    {v.reason ? ` · ${v.reason}` : ''}
                  </span>
                </div>
              </div>
              <Link to={to(`visits/${v.id}/prep`)} className="btn btn-primary">
                {t('Prepare')}
              </Link>
            </div>
          );
        })}
        {d.refills.map((r) => (
          <div key={r.medication_id} className="card-row">
            <span>{rich('Refill {name}', { name: <strong>{r.name}</strong> })}</span>
            <span className={`small ${r.days_left <= 3 ? 'chip chip-warn' : 'muted'}`}>
              {r.days_left === 0 ? t('runs out today') : tn(r.days_left, '1 day left', '{n} days left')}
            </span>
          </div>
        ))}
        {d.reminders.map((r) => (
          <div key={r.id} className="card-row">
            <span className="grow">
              {r.analyte || r.paper_id ? (
                <Link to={to(r.analyte ? `labs/${r.analyte}` : `paperwork?paper=${r.paper_id}`)} className="ink2 rem-link">
                  {r.text}
                </Link>
              ) : (
                r.text
              )}
            </span>
            <span className="row" style={{ gap: 8 }}>
              <span className="muted small">{r.due_on ? t('due {when}', { when: relDay(r.due_on) }) : ''}</span>
              {canEdit && (
                <Button size="sm" variant="ghost" icon="check" onClick={() => done(r)} aria-label={t('Mark “{text}” done', { text: r.text })}>
                  {t('Done')}
                </Button>
              )}
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

/** This week's minutes, once anything has been logged. Only a sum: no target. */
function ExerciseWeek() {
  const { person, to } = usePerson();
  const q = useExercise(person.id, null);
  const { t, tn, dow } = useI18n();
  const wk = q.data?.week;
  if (!wk || !q.data?.first_day) return null;
  return (
    <section aria-labelledby="ex-week" className="stack">
      <div className="section-head">
        <h2 id="ex-week">{t('Exercise this week')}</h2>
        <span className="muted small">
          <Link to={to('exercise')}>{t('All exercise')}</Link>
        </span>
      </div>
      <div className="card card-pad">
        <span className="value-lg">{wk.total_minutes}</span> <span className="unit">{t('minutes')}</span>
        <span className="muted small"> · {tn(wk.count, '1 workout since {day}', '{n} workouts since {day}', { day: dow(parseDate(wk.start) ?? new Date()) })}</span>
      </div>
    </section>
  );
}

function MedsToday({ d }: { d: TodayData }) {
  const { person, canEdit, to } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const { t, slot, time } = useI18n();
  if (!d.meds_today.length) return null;

  const toggle = async (m: DoseSlot) => {
    const key = keys.today(person.id);
    const prev = qc.getQueryData<TodayData>(key);
    const next = m.status === 'taken' ? null : 'taken';
    qc.setQueryData<TodayData>(key, (t) =>
      t
        ? {
            ...t,
            meds_today: t.meds_today.map((x) =>
              x.medication_id === m.medication_id && x.slot === m.slot ? { ...x, status: next, at: next ? new Date().toISOString() : null } : x,
            ),
          }
        : t,
    );
    try {
      await sendDose(person.id, m.medication_id, { slot: m.slot, status: next ? 'taken' : 'undo' });
      qc.invalidateQueries({ queryKey: ['adherence', person.id] });
    } catch (e) {
      qc.setQueryData(key, prev);
      toast.error(errorMessage(e));
    }
  };

  const scheduled = d.meds_today.filter((m) => !m.as_needed);
  const taken = scheduled.filter((m) => m.status === 'taken').length;
  const markAll = (ms: DoseSlot[]) => ms.forEach((m) => void toggle(m));
  return (
    <section aria-labelledby="meds" className="stack">
      <div className="section-head">
        <h2 id="meds">{t('Medicines today')}</h2>
        <span className="muted small">
          {t('{taken} of {n} taken', { taken, n: scheduled.length })} · <Link to={to('medicines')}>{t('All medicines')}</Link>
        </span>
      </div>
      <div className="card card-pad">
        {doseGroups(d.meds_today).flatMap((g) => {
          const left = g.doses.filter((m) => !m.status);
          return [
            <div key={g.slot} className="spread" style={{ paddingTop: 6 }}>
              <span className="small strong">{g.slot === 'any' ? t('If you need it') : slot(g.slot)}</span>
              {canEdit && g.slot !== 'any' && left.length > 1 && (
                <button type="button" className="btn btn-sm" onClick={() => markAll(left)}>
                  {t('Mark all {n} taken', { n: left.length })}
                </button>
              )}
            </div>,
            ...g.doses.map((m) => {
          const on = m.status === 'taken';
          return (
            <div key={`${m.medication_id}-${m.slot}`} className="card-row">
              <div className="stack" style={{ gap: 0 }}>
                <strong>
                  {m.name}
                  {m.dose ? ` ${m.dose}` : ''}
                </strong>
                <span className="muted small">{[doseNote(m, t), m.kind === 'supplement' && t('supplement')].filter(Boolean).join(' · ')}</span>
              </div>
              {canEdit ? (
                <button
                  type="button"
                  className={`btn ${on ? 'btn-ok' : ''} taken-btn`}
                  aria-pressed={on}
                  aria-label={on ? t('{name} taken, undo', { name: m.name }) : t('Mark {name} taken', { name: m.name })}
                  onClick={() => toggle(m)}
                >
                  {on ? (
                    <>
                      <Icon name="check" size={18} /> {t('Taken')} {m.at ? <span className="small">{time(m.at)}</span> : null}
                    </>
                  ) : (
                    t('Taken?')
                  )}
                </button>
              ) : (
                <span className={`chip ${on ? 'chip-ok' : 'chip-outline'}`}>{on ? t('✓ Taken') : t('Not yet')}</span>
              )}
            </div>
          );
            }),
          ];
        })}
      </div>
    </section>
  );
}

function FirstRun({ canEdit, onUpload, medsTo }: { canEdit: boolean; onUpload: () => void; medsTo: string }) {
  const { t, rich } = useI18n();
  return (
    <section aria-labelledby="start" className="stack">
      <div className="section-head">
        <h2 id="start">{t('Get started')}</h2>
      </div>
      <div className="grid-auto first-run">
        <div className="card card-pad stack">
          <span className="first-icon" aria-hidden="true">
            <Icon name="upload" />
          </span>
          <h3>{t('Upload your first report')}</h3>
          <p className="muted small">{t('A lab PDF, a photo of a paper report, or a ZIP of years of them. TabberHealth reads the values; you check them.')}</p>
          {canEdit && (
            <Button variant="primary" onClick={onUpload}>
              {t('Upload a report')}
            </Button>
          )}
        </div>
        <div className="card card-pad stack">
          <span className="first-icon" aria-hidden="true">
            <Icon name="meds" />
          </span>
          <h3>{t('Add your medicines')}</h3>
          <p className="muted small">{t('Prescriptions and supplements, with reminders if you want them. They show up under your lab charts.')}</p>
          {canEdit && (
            <Link to={medsTo} className="btn">
              {t('Add a medicine')}
            </Link>
          )}
        </div>
        <div className="card card-pad stack">
          <span className="first-icon" aria-hidden="true">
            <Icon name="sparkle" />
          </span>
          <h3>{t('Try demo data')}</h3>
          <p className="muted small">
            {rich('Run {command} to add a made-up demo family.', {
              command: <code>docker compose exec tabberhealth tabberhealth demo --account-email you@example.com</code>,
            })}
          </p>

        </div>
      </div>
    </section>
  );
}
