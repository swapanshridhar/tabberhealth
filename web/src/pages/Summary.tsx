import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useSummary } from '@/api/hooks';
import type { Summary as SummaryT } from '@/api/types';
import { Button, Chip, EmptyState, ErrorState, Icon, PageHeader, PageLoading, StatusChip } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { fmtNum, rangeText } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import './Summary.css';

type Words = ReturnType<typeof useI18n>['t'];

/** A reference range in words, as `rangeText` says it, in the screen's language. */
function rangeWords(low: number | null | undefined, high: number | null | undefined, t: Words): string {
  const lo = low ?? null;
  const hi = high ?? null;
  if (lo !== null && hi !== null) return rangeText(lo, hi);
  if (hi !== null) return t('under {n}', { n: fmtNum(hi) });
  if (lo !== null) return t('over {n}', { n: fmtNum(lo) });
  return t('no range');
}

/**
 * Where a person's health stands, on one page: what needs a look, what to raise with the doctor, what's ongoing,
 * what's moving the right way, and what's newest. Today is what to do today; this is the state of things.
 * Everything comes from the record's own pages and links back to them. Nothing here says a medicine caused a change.
 */
export default function Summary() {
  const { person, to, canEdit } = usePerson();
  const q = useSummary(person.id);
  const { t, rich } = useI18n();
  useDocumentTitle(t('Summary'));
  useAskContext({ label: t('Summary'), context: 'summary', placeholder: t("Ask about where {name}'s health stands…", { name: person.name }) });
  if (q.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (q.error || !q.data) return <div className="main-inner"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const s = q.data;
  const empty = !s.glance.last_test && !s.ongoing.medicines.length && !s.ongoing.conditions.length && !s.discuss.questions.length && !s.glance.primary_care && !s.glance.insurance.length;

  return (
    <div className="main-inner wide summary-page">
      <PageHeader
        title={t('Summary')}
        sub={
          person.role === 'self'
            ? t('Where your health stands, from everything in the record')
            : t("Where {name}'s health stands, from everything in the record", { name: person.name })
        }
        actions={
          <Button icon="print" onClick={() => window.print()}>
            {t('Print')}
          </Button>
        }
      />
      {empty ? (
        <EmptyState title={t('Nothing to sum up yet')} icon="heart">
          {t('Add a report, a medicine or a condition, and this page gathers where things stand.')}
        </EmptyState>
      ) : (
        <>
          <Glance s={s} />
          <div className="summary-grid">
            <div className="stack">
              <Attention s={s} />
              <Discuss s={s} pid={person.id} canEdit={canEdit} />
            </div>
            <div className="stack">
              <Ongoing s={s} />
              <Better s={s} />
              <Latest s={s} />
            </div>
          </div>
        </>
      )}
      <p className="small muted no-print">
        {rich('Gathered from Labs, Medicines, Profile, Visits and check-ins. Dates are put side by side; what they mean is for the doctor to say. {link}', {
          link: <Link to={to('timeline')}>{t('Everything in date order')}</Link>,
        })}
      </p>
    </div>
  );
}

function Glance({ s }: { s: SummaryT }) {
  const { to } = usePerson();
  const { t, tn, date, time, relDay } = useI18n();
  const g = s.glance;
  const tiles: [string, string, string | null, string][] = [
    [t('Needs a look'), g.to_look_at ? tn(g.to_look_at, '1 thing', '{n} things') : t('Nothing'), null, '#attention'],
    [t('Latest tests'), g.last_test ? date(g.last_test) : t('None yet'), g.last_test ? relDay(g.last_test) : null, to('labs')],
    [t('Last visit'), g.last_visit ? g.last_visit.provider : t('None yet'), g.last_visit ? date(g.last_visit.at) : null, g.last_visit ? to(`visits/${g.last_visit.id}`) : to('visits')],
    [
      t('Next visit'),
      g.next_visit ? g.next_visit.provider : t('None booked'),
      g.next_visit ? `${date(g.next_visit.at)} · ${time(g.next_visit.at)}` : null,
      g.next_visit ? to(`visits/${g.next_visit.id}`) : to('visits'),
    ],
    [
      t('Primary care'),
      g.primary_care ? g.primary_care.name : t('Not added'),
      g.primary_care ? [g.primary_care.practice, g.primary_care.phone].filter(Boolean).join(' · ') || null : null,
      to('profile'),
    ],
    [
      t('Insurance'),
      g.insurance.length ? g.insurance.map((c) => c.insurer ?? c.title).join(', ') : t('No card in force'),
      g.insurance[0]?.member_id ? t('Member ID {id}', { id: g.insurance[0].member_id }) : null,
      to('profile'),
    ],
  ];
  return (
    <section className="summary-glance" aria-label={t('At a glance')}>
      {tiles.map(([label, big, small, href]) =>
        href.startsWith('#') ? (
          <a key={label} href={href} className="card card-pad glance-tile">
            <span className="eyebrow">{label}</span>
            <span className="strong">{big}</span>
          </a>
        ) : (
          <Link key={label} to={href} className="card card-pad glance-tile">
            <span className="eyebrow">{label}</span>
            <span className="strong">{big}</span>
            {small && <span className="small muted">{small}</span>}
          </Link>
        ),
      )}
    </section>
  );
}

function Attention({ s }: { s: SummaryT }) {
  const { to } = usePerson();
  const { t, tn, date } = useI18n();
  const a = s.attention;
  const none = !a.results.length && !a.worded.length && !a.overdue.length && !a.reports_to_check;
  return (
    <section className="card card-pad stack" id="attention" aria-labelledby="sum-att">
      <h2 id="sum-att">{t('Needs a look')}</h2>
      {none && <p className="muted">{t('Nothing. Every latest result is in its range and nothing is overdue.')}</p>}
      <ul className="summary-list">
        {a.results.map((r) => (
          <li key={r.analyte}>
            <Link to={to(`labs/${r.analyte}`)} className="strong">
              {r.name}
            </Link>
            <span className="num">
              {fmtNum(r.value)} {r.unit}
            </span>
            <StatusChip flag={r.status} value={r.value} band={r.band} />
            <span className="small muted">
              {date(r.on)} · {t('range {range}', { range: rangeWords(r.band.low, r.band.high, t) })}
            </span>
          </li>
        ))}
        {a.worded.map((r) => (
          <li key={r.name}>
            <Link to={to('labs')} className="strong">
              {r.name}
            </Link>
            <span>{r.value != null ? `${fmtNum(r.value)} ${r.unit ?? ''}` : r.value_text}</span>
            <StatusChip flag={r.status} worded={r.value == null} />
            {r.on && <span className="small muted">{date(r.on)}</span>}
          </li>
        ))}
        {a.overdue.map((r) => (
          <li key={r.id}>
            <Link to={to('reminders')} className="strong">
              {r.text}
            </Link>
            <Chip tone="warn">{t('Overdue since {date}', { date: date(r.due_on) })}</Chip>
          </li>
        ))}
        {a.reports_to_check > 0 && (
          <li>
            <Link to={to('records')} className="strong">
              {tn(a.reports_to_check, '1 report waiting to be checked', '{n} reports waiting to be checked')}
            </Link>
            <span className="small muted">{t('Their values aren’t on the charts until they are.')}</span>
          </li>
        )}
      </ul>
    </section>
  );
}

function Discuss({ s, pid, canEdit }: { s: SummaryT; pid: string; canEdit: boolean }) {
  const { to } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const d = s.discuss;
  const add = async (text: string) => {
    setBusy(text);
    try {
      await api.post(`/people/${pid}/questions`, { text, visit_id: d.next_visit?.id ?? null });
      toast.show(d.next_visit ? t('Added for the visit with {name}', { name: d.next_visit.provider }) : t('Added to questions for the doctor'));
      qc.invalidateQueries({ queryKey: keys.summary(pid) });
      qc.invalidateQueries({ queryKey: keys.questions(pid) });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <section className="card card-pad stack" aria-labelledby="sum-dis">
      <div className="section-head">
        <h2 id="sum-dis">{t('To discuss with the doctor')}</h2>
        {d.next_visit && (
          <Link to={to(`visits/${d.next_visit.id}/prep`)} className="small">
            {t('Prep sheet for {date}', { date: date(d.next_visit.at) })}
          </Link>
        )}
      </div>
      {!d.questions.length && !d.suggested.length && <p className="muted">{t('No questions yet. Anything you add on a visit or here shows up.')}</p>}
      {d.questions.length > 0 && (
        <ul className="summary-list">
          {d.questions.map((x) => (
            <li key={x.id}>
              <Icon name="question" size={16} />
              <span>{x.text}</span>
            </li>
          ))}
        </ul>
      )}
      {d.suggested.length > 0 && (
        <div className="stack-sm">
          <span className="eyebrow">{t('The record suggests')}</span>
          <ul className="summary-list">
            {d.suggested.map((x) => (
              <li key={x.question} className="suggested">
                <span className="stack" style={{ gap: 2 }}>
                  <span>{x.question}</span>
                  <span className="small muted">{x.why}</span>
                </span>
                {canEdit && (
                  <Button size="sm" variant="ghost" icon="plus" busy={busy === x.question} onClick={() => void add(x.question)}>
                    {t('Ask it')}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Ongoing({ s }: { s: SummaryT }) {
  const { to } = usePerson();
  const { t, date } = useI18n();
  const o = s.ongoing;
  return (
    <section className="card card-pad stack" aria-labelledby="sum-on">
      <h2 id="sum-on">{t('Ongoing')}</h2>
      <div className="stack-sm">
        <span className="eyebrow">
          <Link to={to('medicines')}>{t('Medicines')}</Link>
        </span>
        {o.medicines.length ? (
          <ul className="summary-list">
            {o.medicines.map((m) => (
              <li key={m.id}>
                <span className="strong">
                  {m.name}
                  {m.dose ? ` ${m.dose}` : ''}
                </span>
                <span className="small muted">
                  {[m.reason, m.started_on ? t('since {date}', { date: date(m.started_on) }) : null, m.stopped_on ? t('stops {date}', { date: date(m.stopped_on) }) : null, m.prescriber]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">{t('None.')}</p>
        )}
      </div>
      <div className="stack-sm">
        <span className="eyebrow">
          <Link to={to('profile')}>{t('Conditions')}</Link>
        </span>
        {o.conditions.length ? (
          <ul className="summary-list">
            {o.conditions.map((c) => (
              <li key={c.id}>
                <span className="strong">{c.name}</span>
                <span className="small muted">
                  {[c.detail, c.date_from ? t('since {date}', { date: date(c.date_from) }) : null, c.diagnosed_by ? t('diagnosed by {name}', { name: c.diagnosed_by }) : null]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">{t('None recorded.')}</p>
        )}
      </div>
      {o.allergies.length > 0 && (
        <div className="stack-sm">
          <span className="eyebrow">{t('Allergies')}</span>
          <p>{o.allergies.map((a) => a.name).join(', ')}</p>
        </div>
      )}
    </section>
  );
}

function Better({ s }: { s: SummaryT }) {
  const { to } = usePerson();
  const { t, tn, date } = useI18n();
  const b = s.better;
  if (!b.moving.length && !b.in_range.length) return null;
  return (
    <section className="card card-pad stack" aria-labelledby="sum-good">
      <h2 id="sum-good">{t('Moving the right way, and steady')}</h2>
      {b.moving.length > 0 && (
        <ul className="summary-list">
          {b.moving.map((m) => (
            <li key={m.analyte}>
              <Link to={to(`labs/${m.analyte}`)} className="strong">
                {m.name}
              </Link>
              <span className="num">
                {fmtNum(m.previous)} → {fmtNum(m.value)} {m.unit}
              </span>
              <span className="small muted">
                {m.back_in_range ? t('back in range') : t('closer to the range')} · {t('since {date}', { date: date(m.previous_on) })}
              </span>
            </li>
          ))}
        </ul>
      )}
      {b.in_range.length > 0 && (
        <p className="small">
          <span className="strong">{tn(b.in_range.length, '1 test in range at the latest result:', '{n} tests in range at the latest result:')}</span> <span className="muted">{b.in_range.join(', ')}</span>
        </p>
      )}
    </section>
  );
}

function Latest({ s }: { s: SummaryT }) {
  const { to } = usePerson();
  const { t, tn, date } = useI18n();
  const l = s.latest;
  const f = l.feeling;
  if (!l.changed.items.length && !l.reports.length && !f.checkins) return null;
  return (
    <section className="card card-pad stack" aria-labelledby="sum-new">
      <h2 id="sum-new">{t('Latest')}</h2>
      {l.changed.items.length > 0 && (
        <div className="stack-sm">
          <span className="eyebrow">{t('What changed on {date}', { date: date(l.changed.on) })}</span>
          <ul className="summary-list">
            {l.changed.items.map((c) => (
              <li key={c.analyte}>
                <Link to={to(`labs/${c.analyte}`)} className="strong">
                  {c.name}
                </Link>
                <span className="small muted">{c.sentence}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {l.reports.length > 0 && (
        <div className="stack-sm">
          <span className="eyebrow">{t('Newest reports')}</span>
          <ul className="summary-list">
            {l.reports.map((r) => (
              <li key={r.id}>
                <Link to={to(`review/${r.id}`)}>{r.name}</Link>
                <span className="small muted">
                  {date(r.on)}
                  {r.status === 'review' ? ` · ${t('to check')}` : ''}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {f.checkins > 0 && (
        <p className="small">
          <span className="strong">{t('Check-ins, last 30 days:')}</span>{' '}
          <span className="muted">
            {tn(f.checkins, '1 check-in, feeling {trend}', '{n} check-ins, feeling {trend}', { trend: t(f.trend ?? 'steady') })}
            {f.symptoms?.length
              ? ` · ${t('most often {list}', { list: f.symptoms.slice(0, 3).map((x) => `${t(x.name)} (${x.days})`).join(', ') })}`
              : ''}
          </span>
        </p>
      )}
    </section>
  );
}
