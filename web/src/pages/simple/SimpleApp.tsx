import { useEffect, useMemo, useState } from 'react';
import { Link, Navigate, NavLink, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useMeds, useQuestions, useToday, useVisits } from '@/api/hooks';
import type { CheckIn, DoseSlot, Me, Person, Today, Visit } from '@/api/types';
import { Avatar, Button, ErrorState, Icon, Skeleton } from '@/components/ui';
import { CheckInCard } from '@/components/wellbeing/CheckIn';
import { fmtDate, fmtNum, fmtTime, fmtWeekdayDM, greeting, isoDay, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { canEditRole, forgetLocalData, lastPerson, PersonContext, personPath, rememberPerson, usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { doseGroups, sendDose, useLogDose } from '../meds/doses';
import { useI18n } from '@/lib/i18n';
import { sectionOn } from '@/lib/sections';
import { PapersLink, SimpleExercise, SimplePapers, SimpleReading } from './SimpleSections';
import './simple.css';

/**
 * Simple mode, for parents: large text, big buttons, three sections only
 * (Today, Medicines, Visits) and no charts.
 */
export default function SimpleApp({ me }: { me: Me }) {
  useEffect(() => {
    const el = document.documentElement;
    el.dataset.simple = 'true';
    return () => {
      delete el.dataset.simple;
    };
  }, []);
  const people = me.people.filter((p) => p.role !== 'emergency');
  const start = people.find((p) => p.id === lastPerson()) ?? people.find((p) => p.role === 'self') ?? people[0];
  // The language comes from App, as for every login.
  return (
    <Routes>
      <Route index element={start ? <Navigate to={personPath(start.id, 'today')} replace /> : <NoOne me={me} />} />
      <Route path="p/:pid/*" element={<SimpleLayout me={me} people={people} />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function useLeaveSimple() {
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const leave = async () => {
    setBusy(true);
    try {
      await api.patch('/me', { simple_mode: false });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      toast.error(errorMessage(e));
      setBusy(false);
    }
  };
  return { leave, busy };
}

function NoOne({ me }: { me: Me }) {
  const { leave, busy } = useLeaveSimple();
  const { t } = useI18n();
  return (
    <div className="simple">
      <main className="simple-main" id="main">
        <h1>{t('Hello, {name}', { name: me.name })}</h1>
        <p className="simple-lead">{t('No health records are shared with you yet. Ask the family member who set up TabberHealth to give you access.')}</p>
        <Button size="lg" onClick={leave} busy={busy}>
          {t('Leave simple mode')}
        </Button>
      </main>
    </div>
  );
}

function SimpleLayout({ me, people }: { me: Me; people: Person[] }) {
  const { pid } = useParams();
  const { t } = useI18n();
  const person = people.find((p) => p.id === pid);
  useEffect(() => {
    if (person) rememberPerson(person.id);
  }, [person]);
  const ctx = useMemo(
    () => (person ? { person, me, canEdit: canEditRole(person.role), to: (sub = '') => personPath(person.id, sub) } : null),
    [person, me],
  );
  if (!person || !ctx) return <Navigate to="/" replace />;
  return (
    <PersonContext.Provider value={ctx}>
      <div className="simple" style={{ ['--person' as string]: person.color }}>
        <a href="#main" className="skip-link">
          Skip to content
        </a>
        <main className="simple-main" id="main" tabIndex={-1}>
          {people.length > 1 && (
            <nav className="simple-people" aria-label="Whose record">
              {people.map((p) => (
                <Link
                  key={p.id}
                  to={personPath(p.id, 'today')}
                  className="simple-person"
                  aria-current={p.id === person.id ? 'true' : undefined}
                  style={{ ['--person' as string]: p.color }}
                >
                  <Avatar person={p} />
                  {p.name}
                </Link>
              ))}
            </nav>
          )}
          <Routes>
            <Route path="today" element={<SimpleToday />} />
            <Route path="medicines" element={<SimpleMedicines />} />
            <Route path="visits" element={<SimpleVisits />} />
            {sectionOn(me, 'paperwork') && <Route path="papers" element={<SimplePapers />} />}
            <Route path="*" element={<Navigate to={personPath(person.id, 'today')} replace />} />
          </Routes>
          <Footer />
        </main>
        <nav className="simple-tabs" aria-label="Sections">
          <NavLink to={personPath(person.id, 'today')}>{t('Today')}</NavLink>
          <NavLink to={personPath(person.id, 'medicines')}>{t('Medicines')}</NavLink>
          <NavLink to={personPath(person.id, 'visits')}>{t('Visits')}</NavLink>
        </nav>
      </div>
    </PersonContext.Provider>
  );
}

function Footer() {
  const { leave, busy } = useLeaveSimple();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { lang, t } = useI18n();
  const toast = useToast();
  const switchLanguage = async () => {
    try {
      await api.patch('/me', { language: lang === 'hi' ? 'en' : 'hi' });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <footer className="simple-footer">
      <Button size="lg" variant="ghost" onClick={switchLanguage}>
        {lang === 'hi' ? 'English' : 'हिन्दी'}
      </Button>
      <Button size="lg" variant="ghost" onClick={leave} busy={busy}>
        {t('Leave simple mode')}
      </Button>
      <Button
        size="lg"
        variant="ghost"
        onClick={async () => {
          await api.post('/logout').catch(() => undefined);
          await forgetLocalData();
          qc.clear();
          nav('/');
          window.location.reload();
        }}
      >
        {t('Sign out')}
      </Button>
    </footer>
  );
}

function Header({ title, sub }: { title: string; sub?: string }) {
  const { person } = usePerson();
  return (
    <header className="simple-head">
      <Avatar person={person} className="simple-avatar" />
      <div>
        <h1>{title}</h1>
        {sub && <p className="simple-sub">{sub}</p>}
      </div>
    </header>
  );
}

// ---------------------------------------------------------------- today

/** Simple mode's check-in: five big faces, one tap. */
function SimpleCheckIn() {
  const { person } = usePerson();
  const q = useQuery({
    queryKey: ['checkins', person.id, 'today'],
    queryFn: () => api.get<{ checkins: CheckIn[]; can_mood: boolean }>(`/people/${person.id}/checkins?days=1`),
  });
  if (!q.data) return null;
  const today = q.data.checkins.filter((c) => c.day === isoDay(new Date()));
  return <CheckInCard simple today={today} canMood={q.data.can_mood} />;
}

function SimpleToday() {
  const { person, canEdit, to, me } = usePerson();
  const today = useToday(person.id);
  const self = person.role === 'self';
  const { t, relDay, longDay } = useI18n();
  useDocumentTitle(t('Today'));
  const title = self ? t('{greeting}, {name}', { greeting: t(greeting()), name: person.name }) : t('{name}’s day', { name: person.name });
  const d = today.data;
  const next = d?.visits[0];
  const doses = d?.meds_today ?? [];
  const reminders = (d?.reminders ?? []).filter((r) => {
    const due = parseDate(r.due_on);
    return due && due.getTime() - Date.now() < 14 * 86_400_000;
  });
  return (
    <div className="simple-page">
      <Header title={title} sub={longDay(new Date()) ?? fmtWeekdayDM(new Date())} />
      {today.isLoading && (
        <div className="simple-stack">
          <Skeleton h={140} r={18} />
          <Skeleton h={140} r={18} />
        </div>
      )}
      {today.error && <ErrorState error={today.error} retry={() => today.refetch()} />}
      {d && (
        <>
          {d.critical.length > 0 && (
            <section className="simple-card simple-urgent" role="alert">
              <h2>{t('Call your doctor today')}</h2>
              {d.critical.map((c) => (
                <p key={c.id}>
                  {t('{name} was {value} on {date}. Labs treat this value as urgent.', { name: c.name, value: `${fmtNum(c.value)} ${c.unit ?? ''}`.trim(), date: fmtDate(c.on) })}
                </p>
              ))}
            </section>
          )}

          <SimpleCheckIn />

          <section className="simple-stack" aria-labelledby="meds-today">
            <h2 id="meds-today">{t(self ? 'Your medicines today' : 'Medicines today')}</h2>
            {doses.length ? (
              doseGroups(doses).map((g) => <DoseTime key={g.slot} slot={g.slot} doses={g.doses} canEdit={canEdit} pid={person.id} />)
            ) : (
              <p className="simple-card simple-muted">{t('No medicine reminders for today.')}</p>
            )}
          </section>

          <SimpleReading />
          {sectionOn(me, 'exercise') && <SimpleExercise />}

          <section className="simple-card" aria-labelledby="next-visit">
            <h2 id="next-visit">{t('Next doctor visit')}</h2>
            {next ? <VisitLine v={next} /> : <p className="simple-muted">{t('None booked.')}</p>}
            {next && (
              <Link to={to('visits')} className="simple-link">
                {t('See the visit')}
              </Link>
            )}
          </section>

          {reminders.length > 0 && (
            <section className="simple-card" aria-labelledby="soon">
              <h2 id="soon">{t('Coming up')}</h2>
              <ul className="simple-list">
                {reminders.map((r) => (
                  <li key={r.id}>
                    <strong>{r.text}</strong> <span className="simple-muted">· {relDay(r.due_on)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {d.refills.length > 0 && (
            <section className="simple-card" aria-labelledby="refills">
              <h2 id="refills">{t('Time to buy more')}</h2>
              <ul className="simple-list">
                {d.refills.map((r) => (
                  <li key={r.medication_id}>
                    <strong>{r.name}</strong>{' '}
                    <span className="simple-muted">· {r.days_left === 0 ? t('runs out today') : r.days_left === 1 ? t('1 day left') : t('{n} days left', { n: r.days_left })}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {sectionOn(me, 'paperwork') && <PapersLink />}

          {d.needs_review.documents > 0 && (
            <section className="simple-card simple-muted-card">
              <p>
                {d.needs_review.documents === 1
                  ? t('A new report is waiting to be checked. A family member can do that, or you can leave simple mode below.')
                  : t('{n} new reports are waiting to be checked. A family member can do that, or you can leave simple mode below.', { n: d.needs_review.documents })}
              </p>
            </section>
          )}
        </>
      )}
    </div>
  );
}

function DoseTime({ slot, doses, canEdit, pid }: { slot: string; doses: DoseSlot[]; canEdit: boolean; pid: string }) {
  const log = useLogDose(pid);
  const { t, slot: slotText } = useI18n();
  const left = doses.filter((s) => !s.status);
  return (
    <div className="simple-stack">
      <h3>{slot === 'any' ? t('If you need it') : slotText(slot)}</h3>
      {canEdit && slot !== 'any' && left.length > 1 && (
        <button type="button" className="dose-btn" onClick={() => left.forEach((s) => log(s, 'taken'))}>
          {t('I took all {n}', { n: left.length })}
        </button>
      )}
      {doses.map((s) => (
        <DoseCard key={`${s.medication_id}-${s.slot}`} slot={s} canEdit={canEdit} pid={pid} />
      ))}
    </div>
  );
}

function DoseCard({ slot, canEdit, pid }: { slot: DoseSlot; canEdit: boolean; pid: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const taken = slot.status === 'taken';
  const { t } = useI18n();
  const note = [slot.food && t(slot.food), slot.instructions].filter(Boolean).join(' · ');
  const set = async (status: 'taken' | 'undo') => {
    const key = keys.today(pid);
    const prev = qc.getQueryData<Today>(key);
    qc.setQueryData<Today>(key, (d) =>
      d
        ? {
            ...d,
            meds_today: d.meds_today.map((x) =>
              x.medication_id === slot.medication_id && x.slot === slot.slot
                ? { ...x, status: status === 'taken' ? 'taken' : null, at: status === 'taken' ? new Date().toISOString() : null }
                : x,
            ),
          }
        : d,
    );
    try {
      await sendDose(pid, slot.medication_id, { slot: slot.slot, status });
    } catch (e) {
      qc.setQueryData(key, prev);
      toast.error(errorMessage(e));
    } finally {
      qc.invalidateQueries({ queryKey: key });
    }
  };
  return (
    <div className={`simple-card dose ${taken ? 'is-taken' : ''}`}>
      <div className="dose-top">
        <strong className="dose-name">
          {slot.name}
          {slot.dose ? ` ${slot.dose}` : ''}
        </strong>
      </div>
      {note && <span className="simple-muted">{note}</span>}
      {canEdit ? (
        taken ? (
          <div className="dose-done">
            <span className="dose-taken" role="status">
              <Icon name="check" size={26} /> {slot.at ? t('Taken at {time}', { time: fmtTime(slot.at) }) : t('Taken')}
            </span>
            <button type="button" className="dose-undo" onClick={() => set('undo')}>
              {t('Undo')}
            </button>
          </div>
        ) : (
          <button type="button" className="dose-btn" onClick={() => set('taken')}>
            {t('I took it')}
          </button>
        )
      ) : (
        <span className="simple-muted">{taken ? `✓ ${slot.at ? t('Taken at {time}', { time: fmtTime(slot.at) }) : t('Taken')}` : t('Not marked yet')}</span>
      )}
    </div>
  );
}

function VisitLine({ v }: { v: Visit }) {
  const d = parseDate(v.at);
  const { t, relDay, longDay } = useI18n();
  return (
    <div className="simple-visit">
      <strong className="simple-big">
        {v.provider}
        {d ? `, ${t('{day} at {time}', { day: longDay(d) ?? new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' }).format(d), time: fmtTime(d) })}` : ''}
      </strong>
      <span className="simple-muted">
        {[v.specialty, v.reason].filter(Boolean).join(' · ')}
        {d ? ` · ${relDay(v.at)}` : ''}
      </span>
    </div>
  );
}

// ---------------------------------------------------------------- medicines

function SimpleMedicines() {
  const { person } = usePerson();
  const meds = useMeds(person.id);
  const { t, relDay, often, slot } = useI18n();
  useDocumentTitle(t('Medicines'));
  const self = person.role === 'self';
  const list = meds.data?.current ?? [];
  return (
    <div className="simple-page">
      <Header title={self ? t('Your medicines') : t('{name}’s medicines', { name: person.name })} />
      {meds.isLoading && <Skeleton h={140} r={18} />}
      {meds.error && <ErrorState error={meds.error} retry={() => meds.refetch()} />}
      {meds.data && !list.length && <p className="simple-card simple-muted">{t('No medicines on the list.')}</p>}
      <div className="simple-stack">
        {list.map((m) => (
          <article key={m.id} className="simple-card">
            <div className="dose-top">
              <strong className="dose-name">
                {m.name}
                {m.dose ? ` ${m.dose}` : ''}
              </strong>
              {m.kind === 'supplement' && <span className="chip chip-outline">{t('Supplement')}</span>}
            </div>
            <span className="simple-big">{[m.schedule && often(m.how_often), ...m.times.map(slot), !m.times.length && t('As needed')].filter(Boolean).join(', ')}</span>
            {m.food_note && <span>{t(m.food_note)}</span>}
            {m.instructions && <span>{m.instructions}</span>}
            {m.next_due && <span className="simple-muted">{t('Next dose {when}', { when: relDay(m.next_due) })}</span>}
            {m.reason && <span className="simple-muted">{t('For {reason}', { reason: m.reason.toLowerCase() })}</span>}
            {m.prescriber && <span className="simple-muted">{t('From {who}', { who: m.prescriber })}</span>}
            {m.refill_days_left != null && m.refill_days_left <= 10 && (
              <span className="chip chip-warn simple-chip">◆ {m.refill_days_left === 1 ? t('1 day left, buy more soon') : t('{n} days left, buy more soon', { n: m.refill_days_left })}</span>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- visits

function SimpleVisits() {
  const { person } = usePerson();
  const visits = useVisits(person.id);
  const questions = useQuestions(person.id);
  const { t } = useI18n();
  useDocumentTitle(t('Visits'));
  const upcoming = visits.data?.upcoming ?? [];
  const past = (visits.data?.past ?? []).slice(0, 3);
  const qs = (questions.data?.questions ?? []).filter((q) => !q.done);
  return (
    <div className="simple-page">
      <Header title={t('Doctor visits')} />
      {visits.isLoading && <Skeleton h={140} r={18} />}
      {visits.error && <ErrorState error={visits.error} retry={() => visits.refetch()} />}
      {visits.data && (
        <>
          <section className="simple-stack" aria-labelledby="up">
            <h2 id="up">{t('Coming up')}</h2>
            {upcoming.length ? (
              upcoming.map((v, i) => {
                const mine = qs.filter((q) => q.visit_id === v.id || (i === 0 && !q.visit_id));
                return (
                  <article key={v.id} className="simple-card">
                    <VisitLine v={v} />
                    {mine.length > 0 && (
                      <div className="simple-qs">
                        <h3>{t('Questions to ask')}</h3>
                        <ul className="simple-list">
                          {mine.map((q) => (
                            <li key={q.id}>{q.text}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </article>
                );
              })
            ) : (
              <p className="simple-card simple-muted">{t('No visits booked.')}</p>
            )}
          </section>
          {past.length > 0 && (
            <section className="simple-stack" aria-labelledby="past">
              <h2 id="past">{t('Recent visits')}</h2>
              {past.map((v) => (
                <article key={v.id} className="simple-card">
                  <strong className="simple-big">{v.provider}</strong>
                  <span className="simple-muted">
                    {fmtDate(v.at)}
                    {v.specialty ? ` · ${v.specialty}` : ''}
                  </span>
                  {v.notes && <p>{v.notes}</p>}
                </article>
              ))}
            </section>
          )}
        </>
      )}
    </div>
  );
}
