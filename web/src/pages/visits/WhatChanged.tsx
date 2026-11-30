import { useVisitChanges } from '@/api/hooks';
import type { ChangedItem, VisitChanges } from '@/api/types';
import { StatusChip } from '@/components/ui';
import { fmtNum } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

/** Since when, in words: the visit before this one, or the last 12 months when there's none. */
function since(c: VisitChanges, { t, date }: ReturnType<typeof useI18n>): string {
  if (c.previous_visit) {
    const vars = { name: c.previous_visit.provider, date: date(c.previous_visit.at) };
    return c.upcoming ? t('Since the visit with {name} on {date}, up to today.', vars) : t('Since the visit with {name} on {date}.', vars);
  }
  const vars = { date: date(c.since) };
  return c.upcoming
    ? t('No earlier visit is recorded, so this is the last 12 months: since {date}, up to today.', vars)
    : t('No earlier visit is recorded, so this is the last 12 months: since {date}.', vars);
}

const isEmpty = (c: VisitChanges) =>
  !c.labs.length &&
  !c.medicines.started.length &&
  !c.medicines.changed.length &&
  !c.medicines.stopped.length &&
  !c.body.bp &&
  !c.body.weight &&
  !c.conditions.new.length &&
  !c.conditions.resolved.length &&
  !c.allergies.new.length &&
  !c.allergies.resolved.length &&
  !c.scans.length;

function Profile({ title, group }: { title: string; group: { new: ChangedItem[]; resolved: ChangedItem[] } }) {
  const { t, dateShort } = useI18n();
  if (!group.new.length && !group.resolved.length) return null;
  const line = (i: ChangedItem) => `${i.name}${i.detail ? ` (${i.detail})` : ''}${i.on ? ` · ${dateShort(i.on)}` : ''}`;
  return (
    <div className="wc-group">
      <h3 className="wc-h3">{title}</h3>
      <ul className="wc-list">
        {group.new.map((i) => (
          <li key={`n${i.id}`}>
            <strong>{t('New:')}</strong> {line(i)}
          </li>
        ))}
        {group.resolved.map((i) => (
          <li key={`r${i.id}`}>
            <strong>{t('Resolved:')}</strong> {line(i)}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * What changed between the previous visit and this one (or today, for one still to come): plain facts, flagged
 * only as the rest of the app flags them. On the prep sheet it prints with it.
 */
export function WhatChanged({ pid, vid, className = '' }: { pid: string; vid: string; className?: string }) {
  const q = useVisitChanges(pid, vid);
  const i18n = useI18n();
  const { t, tn, dateShort } = i18n;
  const c = q.data;
  return (
    <section className={`prep-sec wc ${className}`} aria-labelledby={`wc-${vid}`}>
      <h2 id={`wc-${vid}`}>{t('What changed since the last visit')}</h2>
      {q.isLoading ? (
        <p className="small muted">{t('Looking through the record…')}</p>
      ) : q.error || !c ? (
        <p className="small muted">{t('This couldn’t be put together just now.')}</p>
      ) : (
        <>
          <p className="small muted">{since(c, i18n)}</p>
          {isEmpty(c) ? (
            <p className="small">{t('Nothing new was recorded in that time.')}</p>
          ) : (
            <div className="wc-grid">
              {c.labs.length > 0 && (
                <div className="wc-group">
                  <h3 className="wc-h3">{t('New lab results')}</h3>
                  <ul className="wc-list">
                    {c.labs.map((r) => (
                      <li key={r.analyte}>
                        <strong>{r.name}</strong>{' '}
                        <span className="num">
                          {fmtNum(r.value)} {r.unit ?? ''}
                        </span>{' '}
                        {r.flag && r.flag !== 'ok' && <StatusChip flag={r.flag} value={r.value} band={{ low: r.ref_low, high: r.ref_high }} />}
                        <span className="muted">
                          {' '}
                          · {dateShort(r.on)}
                          {r.results > 1 ? ` · ${t('newest of {n}', { n: r.results })}` : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {(c.medicines.started.length > 0 || c.medicines.changed.length > 0 || c.medicines.stopped.length > 0) && (
                <div className="wc-group">
                  <h3 className="wc-h3">{t('Medicines')}</h3>
                  <ul className="wc-list">
                    {c.medicines.started.map((m, i) => (
                      <li key={`s${i}`}>
                        <strong>{t('Started')}</strong> {m.name}
                        {m.dose ? ` ${m.dose}` : ''} {m.on && <span className="muted">· {dateShort(m.on)}</span>}
                      </li>
                    ))}
                    {c.medicines.changed.map((m, i) => (
                      <li key={`c${i}`}>
                        <strong>{t('Dose changed')}</strong> {m.name}
                        {m.from || m.to ? `, ${t('{from} to {to}', { from: m.from ?? '?', to: m.to ?? '?' })}` : ''} <span className="muted">· {dateShort(m.on)}</span>
                      </li>
                    ))}
                    {c.medicines.stopped.map((m, i) => (
                      <li key={`x${i}`}>
                        <strong>{t('Stopped')}</strong> {m.name}
                        {m.dose ? ` ${m.dose}` : ''}{' '}
                        <span className="muted">
                          · {dateShort(m.on)}
                          {m.reason && m.reason !== 'Stopped' ? ` · ${m.reason}` : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {(c.body.bp || c.body.weight) && (
                <div className="wc-group">
                  <h3 className="wc-h3">{t('Body readings')}</h3>
                  <ul className="wc-list">
                    {c.body.bp && (
                      <li>
                        <strong>{t('Blood pressure')}</strong>{' '}
                        {c.body.bp.high_count
                          ? tn(c.body.bp.readings, '{high} of 1 reading at or above {limit}', '{high} of {n} readings at or above {limit}', {
                              high: c.body.bp.high_count,
                              limit: c.body.bp.limit,
                            })
                          : tn(c.body.bp.readings, '1 reading, none at or above {limit}', '{n} readings, none at or above {limit}', { limit: c.body.bp.limit })}
                        {c.body.bp.high.length > 0 && (
                          <span className="muted num">
                            {': '}
                            {c.body.bp.high.map((b) => `${b.sys}/${b.dia} (${dateShort(b.at.slice(0, 10))})`).join(', ')}
                          </span>
                        )}
                      </li>
                    )}
                    {c.body.weight && (
                      <li>
                        <strong>{t('Weight')}</strong>{' '}
                        <span className="num">
                          {fmtNum(c.body.weight.before)} → {fmtNum(c.body.weight.now)} {c.body.weight.unit}
                        </span>
                        <span className="muted">
                          {' '}
                          · {t('{from} to {to}', { from: dateShort(c.body.weight.before_on), to: dateShort(c.body.weight.now_on) })}
                        </span>
                      </li>
                    )}
                  </ul>
                </div>
              )}
              <Profile title={t('Conditions')} group={c.conditions} />
              <Profile title={t('Allergies')} group={c.allergies} />
              {c.scans.length > 0 && (
                <div className="wc-group">
                  <h3 className="wc-h3">{t('Scans')}</h3>
                  <ul className="wc-list">
                    {c.scans.map((s) => (
                      <li key={s.id}>
                        <strong>{s.name}</strong>
                        {s.body_part ? ` · ${s.body_part}` : ''} <span className="muted">· {dateShort(s.on)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
