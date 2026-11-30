import { useContext, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { usePrep } from '@/api/hooks';
import type { VisitPrep as Prep } from '@/api/types';
import { Button, EmptyState, ErrorState, Icon, IconButton, PageLoading, Segmented, StatusChip } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { fmtLong, fmtNum, parseDate, rangeText } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { LanguageContext, useI18n, type Lang } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { QuestionList } from './visits/QuestionList';
import { WhatChanged } from './visits/WhatChanged';
import './visits/visits.css';
import './VisitPrep.css';

type Words = ReturnType<typeof useI18n>['t'];

function trend(before: number | null, now: number, t: Words) {
  if (before == null || !before) return { text: t('first result'), aria: t('first result') };
  const pct = ((now - before) / Math.abs(before)) * 100;
  if (Math.abs(pct) < 3) return { text: t('→ steady'), aria: t('about the same') };
  const r = Math.round(Math.abs(pct));
  return pct > 0 ? { text: `↑ ${r}%`, aria: t('up {n} percent', { n: r }) } : { text: `↓ ${r}%`, aria: t('down {n} percent', { n: r }) };
}

const slotWord = (time: string, t: Words) => {
  const h = Number(time.split(':')[0]);
  if (Number.isNaN(h)) return time;
  return h < 12 ? t('morning') : h < 17 ? t('afternoon') : h < 21 ? t('evening') : t('night');
};

/** A reference range in words, as `rangeText` says it, in the screen's language. */
function rangeWords(low: number | null | undefined, high: number | null | undefined, t: Words): string {
  const lo = low ?? null;
  const hi = high ?? null;
  if (lo !== null && hi !== null) return rangeText(lo, hi);
  if (hi !== null) return t('under {n}', { n: fmtNum(hi) });
  if (lo !== null) return t('over {n}', { n: fmtNum(lo) });
  return t('no range');
}

function useLocalNote(key: string) {
  const [v, setV] = useState('');
  useEffect(() => {
    try {
      setV(localStorage.getItem(key) ?? '');
    } catch {
      setV('');
    }
  }, [key]);
  const set = (x: string) => {
    setV(x);
    try {
      if (x) localStorage.setItem(key, x);
      else localStorage.removeItem(key);
    } catch {
      /* storage may be blocked */
    }
  };
  return [v, set] as const;
}

function Results({ p, hidden, onHide }: { p: Prep; hidden: Set<string>; onHide: (slug: string) => void }) {
  const { lang, t, date, dateShort } = useI18n();
  const rows = p.results.filter((r) => !hidden.has(r.analyte));
  if (!p.results.length) return <p className="small muted">{t('No new results since {date}.', { date: date(p.since) })}</p>;
  return (
    <div className="table-wrap">
      <table className="table prep-table">
        <thead>
          <tr>
            <th scope="col">{t('Test')}</th>
            <th scope="col" className="r">
              {t('Before')}
            </th>
            <th scope="col" className="r">
              {t('Now')}
            </th>
            <th scope="col">{t('Range')}</th>
            {/* not t('Change'): that is the button, “बदलें”, and this is the change in a result */}
            <th scope="col">{lang === 'hi' ? 'बदलाव' : 'Change'}</th>
            <th scope="col" className="no-print">
              <span className="sr-only">{t('Hide')}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const tr = trend(r.before, r.now, t);
            return (
              <tr key={r.analyte}>
                <th scope="row" className="prep-test">
                  {r.name}
                </th>
                <td className="r num">
                  {r.before != null ? (
                    <>
                      {fmtNum(r.before)}
                      <span className="prep-date">{dateShort(r.before_on)}</span>
                    </>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td className="r num">
                  <strong>{fmtNum(r.now)}</strong> <span className="unit">{r.unit}</span>
                  <span className="prep-date">{dateShort(r.now_on)}</span>
                </td>
                <td className="num small">{rangeWords(r.ref_low, r.ref_high, t)}</td>
                <td>
                  <span className="row-wrap" style={{ gap: 6 }}>
                    <StatusChip flag={r.flag} value={r.now} band={{ low: r.ref_low, high: r.ref_high }} />
                    <span className="small num" aria-label={tr.aria}>
                      {tr.text}
                    </span>
                  </span>
                </td>
                <td className="no-print">
                  <IconButton icon="close" label={t('Leave {name} off the sheet', { name: r.name })} onClick={() => onHide(r.analyte)} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The sheet goes to the doctor, so for someone who reads Hindi it starts in English, as the emergency card is, with a
 * switch to see it in Hindi while preparing.
 */
export default function VisitPrep() {
  const lang = useContext(LanguageContext);
  const [sheet, setSheet] = useState<Lang>('en');
  return (
    <LanguageContext.Provider value={lang === 'hi' ? sheet : lang}>
      <PrepPage choose={lang === 'hi' ? { value: sheet, set: setSheet } : null} />
    </LanguageContext.Provider>
  );
}

function PrepPage({ choose }: { choose: { value: Lang; set: (l: Lang) => void } | null }) {
  const { vid = '' } = useParams();
  const { person, me, canEdit, to } = usePerson();
  const prep = usePrep(person.id, vid);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [note, setNote] = useLocalNote(`tabberhealth.prepnote.${vid}`);
  const p = prep.data;
  const { t, tn, rich, date, dateShort, monthYear, time, often, longDate } = useI18n();
  useDocumentTitle(p ? t('Prep · {name}', { name: p.visit.provider }) : t('Visit prep'));
  useAskContext(
    p
      ? {
          label: t('Visit with {name}', { name: p.visit.provider }),
          context: `visit:${vid}`,
          placeholder: t('Ask what to raise with {name}…', { name: p.visit.provider }),
        }
      : null,
  );

  if (prep.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (prep.error || !p) {
    return (
      <div className="main-inner">
        {prep.error ? (
          <ErrorState error={prep.error} retry={() => prep.refetch()} />
        ) : (
          <EmptyState title={t('No prep sheet')} action={<Link to={to('visits')} className="btn">{t('All visits')}</Link>} />
        )}
      </div>
    );
  }

  const v = p.visit;
  const qs = p.questions;
  const lastVisit = p.previous_visit;
  const hasJournal = p.journal.length > 0 || p.body.weight || p.body.bp;
  // since the last visit, or since a month
  const sinceWhen = lastVisit ? t('the last visit') : monthYear(p.since);

  return (
    <div className="main-inner prep-page">
      <div className="prep-toolbar no-print">
        <div className="stack" style={{ gap: 4 }}>
          <Link to={to(`visits/${vid}`)} className="back-link">
            <Icon name="chevronLeft" size={16} /> {t('Visit with {name}', { name: v.provider })}
          </Link>
          <p className="muted small prep-intro">
            {t('Built from everything since {when}. Tick or add questions, leave rows off, add a note; it prints on one page.', {
              when: lastVisit ? t('the last visit with {name}', { name: lastVisit.provider }) : date(p.since),
            })}
          </p>
        </div>
        <div className="row-wrap">
          {choose && (
            <Segmented
              size="sm"
              label="Sheet language / शीट की भाषा"
              value={choose.value}
              onChange={choose.set}
              options={[
                { value: 'en', label: 'English (for the doctor)' },
                { value: 'hi', label: 'हिन्दी' },
              ]}
            />
          )}
          <Button icon="file" onClick={() => window.print()} title={t('Choose “Save as PDF” as the printer')}>
            {t('Save PDF')}
          </Button>
          <Button variant="primary" icon="print" onClick={() => window.print()}>
            {t('Print')}
          </Button>
        </div>
      </div>

      <article className="prep-sheet" aria-label={t('Visit preparation sheet')}>
        <header className="prep-head">
          <div>
            <div className="prep-eyebrow">{t('Visit preparation')}</div>
            <h1 className="prep-name">{p.person.name}</h1>
            <div className="small ink2">
              {p.person.birth_date ? t('Born {date}', { date: date(p.person.birth_date) }) : t('Birth date not recorded')}
              {p.person.blood_group ? ` · ${t('blood group {group}', { group: p.person.blood_group })}` : ''}
            </div>
          </div>
          <div className="prep-visit">
            <div className="strong">
              {v.provider}
              {v.specialty ? ` · ${v.specialty}` : ''}
            </div>
            <div className="small">
              {longDate(parseDate(v.at)) ?? fmtLong(v.at)}, {time(v.at)}
            </div>
            <div className="small muted">{lastVisit ? t('Last visit {date}', { date: date(lastVisit.at) }) : t('Changes since {date}', { date: date(p.since) })}</div>
            {v.reason && <div className="small muted">{t('Reason: {reason}', { reason: v.reason })}</div>}
          </div>
        </header>
        {p.coverage && (p.coverage.insurance.length > 0 || p.coverage.primary_care || p.coverage.pharmacy) && (
          <section className="prep-sec prep-coverage" aria-label={t('Insurance and care')}>
            {p.coverage.insurance.map((c) => (
              <div key={c.id} className="small">
                <span className="strong">{c.insurer ?? c.title}</span>
                {[c.plan, c.member_id ? t('member ID {id}', { id: c.member_id }) : null, c.group_number ? t('group {group}', { group: c.group_number }) : null].filter(Boolean).map((x) => ` · ${x}`).join('')}
              </div>
            ))}
            {p.coverage.primary_care && (
              <div className="small">
                {rich('Primary care: {name}', { name: <span className="strong">{p.coverage.primary_care.name}</span> })}
                {[p.coverage.primary_care.practice, p.coverage.primary_care.phone].filter(Boolean).map((x) => ` · ${x}`).join('')}
              </div>
            )}
            {p.coverage.pharmacy && (
              <div className="small">
                {rich('Pharmacy: {name}', { name: <span className="strong">{p.coverage.pharmacy.name}</span> })}
                {[p.coverage.pharmacy.phone, p.coverage.pharmacy.address].filter(Boolean).map((x) => ` · ${x}`).join('')}
              </div>
            )}
          </section>
        )}

        {(note || canEdit) && (
          <section className="prep-sec prep-note-sec" aria-labelledby="pn">
            <h2 id="pn" className={note ? '' : 'no-print'}>
              {t('Note for the doctor')}
            </h2>
            {canEdit ? (
              <>
                <label htmlFor="prep-note" className="sr-only">
                  {t('Note for the doctor')}
                </label>
                <textarea
                  id="prep-note"
                  className="textarea prep-note no-print"
                  rows={2}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder={t('Optional. Anything the doctor should know first. Kept on this device only.')}
                />
              </>
            ) : null}
            {note && <p className="print-only prep-note-print">{note}</p>}
          </section>
        )}

        <section className="prep-sec prep-questions" aria-labelledby="pq">
          <h2 id="pq">{t('Questions')}</h2>
          <QuestionList pid={person.id} items={qs} visitId={vid} canEdit={canEdit} printLines={qs.length < 4 ? 2 : 0} />
        </section>

        <section className="prep-sec prep-results" aria-labelledby="pr">
          <h2 id="pr">{t('Results since {when}', { when: sinceWhen })}</h2>
          <Results p={p} hidden={hidden} onHide={(s) => setHidden((h) => new Set([...h, s]))} />
          {hidden.size > 0 && (
            <button type="button" className="btn-link no-print" onClick={() => setHidden(new Set())}>
              {tn(hidden.size, 'Show 1 hidden row', 'Show {n} hidden rows')}
            </button>
          )}
        </section>

        <WhatChanged pid={person.id} vid={vid} className="prep-changes prep-facts" />

        <div className="prep-two prep-facts">
          <section className="prep-sec" aria-labelledby="pm">
            <h2 id="pm">{t('Current medicines')}</h2>
            {p.medications.length ? (
              <ul className="prep-list">
                {p.medications.map((m, i) => (
                  <li key={i}>
                    <strong>
                      {m.name}
                      {m.dose ? ` ${m.dose}` : ''}
                    </strong>
                    {m.how_often ? ` · ${often(m.how_often)}` : ''}
                    {m.times.length ? ` · ${m.times.map((x) => slotWord(x, t)).join(', ')}` : ''}
                    {m.food ? ` · ${t(m.food)}` : ''}
                    {m.kind === 'supplement' ? ` · ${t('supplement')}` : ''}
                    {m.new ? (
                      <span className="prep-new"> {t('new, {date}', { date: monthYear(m.started_on) })}</span>
                    ) : m.started_on ? (
                      <span className="muted"> · {t('since {date}', { date: monthYear(m.started_on) })}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted">{t('None recorded.')}</p>
            )}
            {p.stopped.length > 0 && (
              <>
                <h3 className="prep-h3">{t('Stopped')}</h3>
                <ul className="prep-list">
                  {p.stopped.map((m, i) => (
                    <li key={i}>
                      <strong>{m.name}</strong> · {date(m.stopped_on)}
                      {m.reason ? ` · ${m.reason}` : ''}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>

          {p.wellbeing && p.wellbeing.checkins > 0 && (
            <section className="prep-sec" aria-labelledby="pw">
              <h2 id="pw">{t('How {name} has felt since {when}', { name: p.person.name.split(' ')[0], when: sinceWhen })}</h2>
              <ul className="prep-list">
                <li>
                  <strong>
                    {t('Feeling {feeling}/5 on average over {n} check-ins', { feeling: p.wellbeing.feeling ?? '', n: p.wellbeing.checkins })}
                  </strong>
                  <span className="muted">
                    {' '}
                    · {p.wellbeing.trend === 'steady' ? t('about the same throughout') : t('{trend} lately', { trend: t(String(p.wellbeing.trend)) })}
                  </span>
                </li>
                {(p.wellbeing.symptoms ?? []).map((s) => {
                  const said = t(s.name); // the check-in's own symptoms have Hindi; anything typed stays as typed
                  return (
                    <li key={s.name}>
                      <strong>{said !== s.name ? said : s.name[0].toUpperCase() + s.name.slice(1)}</strong>
                      <span className="muted"> · {tn(s.days, '1 day', '{n} days')}</span>
                    </li>
                  );
                })}
                {p.wellbeing.patterns.map((n) => (
                  <li key={n.kind + n.text}>{n.text}</li>
                ))}
              </ul>
            </section>
          )}

          <section className="prep-sec" aria-labelledby="pj">
            <h2 id="pj">{t('From the journal')}</h2>
            {hasJournal ? (
              <ul className="prep-list">
                {p.journal.slice(0, 6).map((e, i) => (
                  <li key={i}>
                    <strong>{e.text.length > 90 ? `${e.text.slice(0, 88)}…` : e.text}</strong>
                    <span className="muted"> · {dateShort(e.at.slice(0, 10))}</span>
                  </li>
                ))}
                {p.journal.length > 6 && <li className="muted">{t('and {n} more notes', { n: p.journal.length - 6 })}</li>}
                {p.body.weight && (
                  <li>
                    <strong>{t('Weight')}</strong>{' '}
                    <span className="num">
                      {p.body.weight.before != null ? `${fmtNum(p.body.weight.before)} → ` : ''}
                      {fmtNum(p.body.weight.now)} {p.body.weight.unit}
                    </span>
                    {p.body.weight.before != null ? ` ${t('since {date}', { date: sinceWhen })}` : ''}
                  </li>
                )}
                {p.body.bp && (
                  <li>
                    <strong>{t('Home BP')}</strong> {t('average')}{' '}
                    <span className="num">
                      {p.body.bp.avg_sys}/{p.body.bp.avg_dia}
                    </span>{' '}
                    · {t('{n} readings', { n: p.body.bp.count })}
                  </li>
                )}
              </ul>
            ) : (
              <p className="small muted">{t('Nothing noted since {date}.', { date: date(p.since) })}</p>
            )}
          </section>
        </div>

        <section className="prep-sec prep-profile prep-facts" aria-label={t('Allergies, conditions and family history')}>
          <div>
            <h2>{t('Allergies')}</h2>
            <div>{p.allergies.length ? p.allergies.map((a) => `${a.name}${a.detail ? ` (${a.detail})` : ''}`).join(' · ') : t('None known')}</div>
          </div>
          <div>
            <h2>{t('Conditions')}</h2>
            <div>
              {p.conditions.length
                ? p.conditions.map((c) => `${c.name}${c.date_from ? ` (${c.date_from.slice(0, 4)})` : ''}${c.date_to ? `, ${t('resolved')}` : ''}`).join(' · ')
                : t('None recorded')}
            </div>
          </div>
          <div>
            <h2>{t('Family history')}</h2>
            <div>{p.family.length ? p.family.map((f) => `${f.name}${f.detail ? `: ${f.detail}` : ''}`).join(' · ') : t('None recorded')}</div>
          </div>
        </section>

        <section className="prep-sec prep-notes" aria-labelledby="pnv">
          <h2 id="pnv">{t('Notes from the visit')}</h2>
          <div className="prep-lines" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <p className="small muted no-print">
            {rich('After the visit, add notes and follow-ups on the {link}. Retests become reminders.', {
              link: <Link to={to(`visits/${vid}`)}>{t('visit page')}</Link>,
            })}
          </p>
        </section>

        <footer className="prep-foot">
          {t('Prepared by {name} with TabberHealth on {date} from confirmed results. For discussion with your doctor; not a diagnosis.', {
            name: me.name,
            date: date(new Date()),
          })}
        </footer>
      </article>
    </div>
  );
}
