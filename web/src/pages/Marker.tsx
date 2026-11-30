import { useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useCatalog, useSeries } from '@/api/hooks';
import type { Series } from '@/api/types';
import { Button, Dialog, EmptyState, ErrorState, Field, Icon, PageLoading, Segmented, StatusChip } from '@/components/ui';
import { MarkerChart } from '@/components/charts/MarkerChart';
import { rangeWords } from '@/components/charts/RangeBar';
import { DAY, toDate } from '@/components/charts/scales';
import { useAsk, useAskContext } from '@/lib/ask';
import { fmtDate, fmtMonthLong, fmtNum, isoDay, urgentIsNew } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { FOLLOWUP_KINDS, FollowUpDialog, type FollowUpTarget } from '@/components/results/FollowUpDialog';
import { trustMark } from '@/lib/status';
import { useToast } from '@/lib/toast';
import { CAUTION, CompareTable } from './labs/CompareTable';
import './Marker.css';

type Range = '1y' | '3y' | 'all';

function addMonths(months: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() + months);
  return isoDay(d);
}

/** The most recent medicine start linked to this marker: the default pin. `med` is its name and dose. */
function defaultPivot(s: Series): { date: string; med: string } | null {
  const meds = s.medications.filter((m) => m.started_on).sort((a, b) => (a.started_on! < b.started_on! ? 1 : -1));
  // prefer a start that has results on both sides
  const pts = s.points.map((p) => p.date);
  const both = meds.find((m) => pts.some((d) => d < m.started_on!) && pts.some((d) => d >= m.started_on!));
  const m = both ?? meds[0];
  return m ? { date: m.started_on!, med: `${m.name}${m.dose ? ` ${m.dose}` : ''}` } : null;
}

function TargetDialog({ open, onClose, s, pid }: { open: boolean; onClose: () => void; s: Series; pid: string }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [low, setLow] = useState(s.target?.low?.toString() ?? '');
  const [high, setHigh] = useState(s.target?.high?.toString() ?? '');
  const [note, setNote] = useState(s.target?.note ?? '');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const num = (v: string) => (v.trim() === '' ? null : Number(v));
  const save = async (clear = false) => {
    const lo = clear ? null : num(low);
    const hi = clear ? null : num(high);
    if ((lo != null && Number.isNaN(lo)) || (hi != null && Number.isNaN(hi))) {
      setErr(t('Use numbers only.'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await api.put(`/people/${pid}/targets/${s.analyte}`, { low: lo, high: hi, note: clear ? null : note || null });
      await qc.invalidateQueries({ queryKey: ['series', pid, s.analyte] });
      toast.show(lo == null && hi == null ? t('Target removed') : t('Target saved'));
      onClose();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('Set a personal target')}
      description={t('For example, “my doctor wants {name} under 70”. It shows as a dashed line beside the lab\'s range.', { name: s.name })}
      footer={
        <>
          {s.target && (
            <Button variant="ghost" onClick={() => save(true)} disabled={busy}>
              {t('Remove target')}
            </Button>
          )}
          <Button variant="primary" onClick={() => save()} busy={busy}>
            {t('Save target')}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t('At least ({unit})', { unit: s.unit ?? '' })} hint={t('Leave empty for no lower limit')}>
          <input className="input num" inputMode="decimal" value={low} onChange={(e) => setLow(e.target.value)} />
        </Field>
        <Field label={t('Under ({unit})', { unit: s.unit ?? '' })} hint={t('Leave empty for no upper limit')}>
          <input className="input num" inputMode="decimal" value={high} onChange={(e) => setHigh(e.target.value)} />
        </Field>
      </div>
      <Field label={t('Note')} hint={t('Who set it and why, in your words')}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('Dr Demo, April visit')} />
      </Field>
      {err && (
        <p className="error-text" role="alert">
          {err}
        </p>
      )}
    </Dialog>
  );
}

function RetestDialog({ open, onClose, s, pid }: { open: boolean; onClose: () => void; s: Series; pid: string }) {
  const { t, date } = useI18n();
  const toast = useToast();
  const qc = useQueryClient();
  const [due, setDue] = useState(addMonths(6));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.post(`/people/${pid}/reminders`, { text: `Retest ${s.name}`, due_on: due, analyte: s.analyte });
      qc.invalidateQueries({ queryKey: keys.today(pid) });
      qc.invalidateQueries({ queryKey: keys.reminders(pid) });
      toast.show(t('Reminder set for {date}', { date: date(due) }));
      onClose();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('Remind me to retest {name}', { name: s.name })}
      description={t('It stays on the Reminders page, and shows under Coming up on Today when it’s within 60 days.')}
      footer={
        <Button variant="primary" onClick={save} busy={busy}>
          {t('Set reminder')}
        </Button>
      }
    >
      <div className="row-wrap" role="group" aria-label={t('When')}>
        {[3, 6, 12].map((m) => (
          <button key={m} type="button" className="filter-chip" aria-pressed={due === addMonths(m)} onClick={() => setDue(addMonths(m))}>
            {t('In {n} months', { n: m })}
          </button>
        ))}
      </div>
      <Field label={t('Due on')}>
        <input className="input" type="date" value={due} min={isoDay()} onChange={(e) => setDue(e.target.value)} />
      </Field>
      {err && (
        <p className="error-text" role="alert">
          {err}
        </p>
      )}
    </Dialog>
  );
}

export default function Marker() {
  const { slug = '' } = useParams();
  const { person, to, canEdit, me } = usePerson();
  const [asking, setAsking] = useState<FollowUpTarget | null>(null);
  const [params, setParams] = useSearchParams();
  const range = (params.get('range') as Range) || 'all';
  const pivotParam = params.get('compare');
  const series = useSeries(person.id, slug, pivotParam ?? undefined);
  const catalog = useCatalog();
  const ask = useAsk();
  const toast = useToast();
  const qc = useQueryClient();
  const [zoom, setZoom] = useState<[Date, Date] | null>(null);
  const [targetOpen, setTargetOpen] = useState(false);
  const [retestOpen, setRetestOpen] = useState(false);
  const [qAdded, setQAdded] = useState(false);
  const { t, tn, lang, date, monthYear } = useI18n();
  const s = series.data && series.data.analyte === slug ? series.data : undefined;
  const name = s?.name ?? catalog.data?.analytes.find((a) => a.slug === slug)?.name ?? slug;
  useDocumentTitle(name);
  useAskContext({ label: name, context: `marker:${slug}`, placeholder: t('Ask about {name}, e.g. “did the medicine work?”', { name }) });

  const isSelf = me.people.find((p) => p.id === person.id)?.role === 'self';
  const whose = isSelf ? 'my' : `${person.name}'s`;

  const setParam = (k: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  const domain = useMemo<[Date, Date] | null>(() => {
    if (zoom) return zoom;
    if (!s || range === 'all' || !s.points.length) return null;
    const last = toDate(s.points[s.points.length - 1].date);
    const end = new Date(Math.max(Date.now(), last.getTime()) + 20 * DAY);
    const years = range === '1y' ? 1 : 3;
    return [new Date(end.getTime() - years * 365 * DAY - 20 * DAY), end];
  }, [zoom, s, range]);

  if (series.isLoading && !s) {
    return (
      <div className="main-inner">
        <PageLoading label={t('Loading {name}', { name })} />
      </div>
    );
  }
  if (series.error && !s) {
    return (
      <div className="main-inner">
        <ErrorState error={series.error} retry={() => series.refetch()} />
      </div>
    );
  }
  if (!s || !s.points.length) {
    return (
      <div className="main-inner">
        <Link to={to('labs')} className="back-link">
          <Icon name="chevronLeft" size={16} /> {t('Labs')}
        </Link>
        <h1>{name}</h1>
        <EmptyState
          title={t('No confirmed {name} results yet', { name })}
          icon="labs"
          action={
            <Link to={to('records')} className="btn btn-primary">
              {t('Go to records')}
            </Link>
          }
        >
          {t('Results appear here once a report with this test is confirmed. Values waiting for review are not charted.')}
        </EmptyState>
      </div>
    );
  }

  const latest = s.points[s.points.length - 1];
  const first = s.points[0];
  const systemName = catalog.data?.systems[s.system] ?? t('Labs');
  const tm = trustMark(latest.status);
  const pivotSuggest = defaultPivot(s);
  const compareOn = !!pivotParam;
  const pivotMed = s.medications.find((m) => m.started_on === pivotParam);
  const pivotLabel = pivotMed
    ? t('{med} started', { med: `${pivotMed.name}${pivotMed.dose ? ` ${pivotMed.dose}` : ''}` })
    : pivotParam
      ? t('From {date}', { date: date(pivotParam) })
      : undefined;
  const ranges = new Set(s.points.filter((p) => p.ref_low != null || p.ref_high != null).map((p) => `${p.ref_low ?? ''}|${p.ref_high ?? ''}`));
  const rangeNote = ranges.size > 1;
  const band = s.band;
  const relatedNames = new Map((catalog.data?.analytes ?? []).map((a) => [a.slug, a.name]));
  const rows = [...s.points].reverse();

  const addQuestion = async () => {
    setQAdded(true);
    try {
      await api.post(`/people/${person.id}/questions`, {
        text: `How is ${whose} ${name} doing, and does anything need to change? Latest ${fmtNum(latest.value)} ${s.unit ?? ''} on ${fmtDate(latest.date)}.`,
        source: `marker:${slug}`,
      });
      qc.invalidateQueries({ queryKey: keys.questions(person.id) });
      toast.show(t('Added to visit questions'));
    } catch (e) {
      setQAdded(false);
      toast.error(errorMessage(e));
    }
  };

  return (
    <div className="main-inner marker-page">
      <header className="marker-head">
        <div className="stack" style={{ gap: 4, minWidth: 0 }}>
          <Link to={to('labs')} className="back-link">
            <Icon name="chevronLeft" size={16} /> {t('Labs')} · {systemName}
          </Link>
          <h1>{s.name}</h1>
          <p className="muted">
            {s.common ? `${s.common} · ` : ''}
            {tn(s.points.length, 'measured 1 time since {month}', 'measured {n} times since {month}', {
              month: lang === 'hi' ? monthYear(first.date) : fmtMonthLong(first.date),
            })}
            {s.labs.length ? ` · ${tn(s.labs.length, '1 lab', '{n} labs')}` : ''}
          </p>
        </div>
        <div className="marker-latest">
          <div className="row" style={{ alignItems: 'baseline', gap: 8 }}>
            <span className="value-hero">{fmtNum(latest.value)}</span>
            <span className="unit">{s.unit}</span>
          </div>
          <div className="row-wrap" style={{ gap: 8 }}>
            <StatusChip flag={latest.flag} value={latest.value} band={band} />
            <span className="small muted">{date(latest.date)}</span>
          </div>
          <span className="xs muted" title={t(tm.word)}>
            {tm.sym} {t(tm.word)}
            {latest.lab ? ` · ${latest.lab}` : ''}
          </span>
        </div>
      </header>

      <section className="card card-pad stack" aria-label={t('{name} over time', { name: s.name })}>
        <div className="spread">
          <Segmented<Range>
            label={t('Time range')}
            value={zoom ? ('' as Range) : range}
            onChange={(v) => {
              setZoom(null);
              setParam('range', v === 'all' ? null : v);
            }}
            options={[
              { value: '1y', label: t('1Y') },
              { value: '3y', label: t('3Y') },
              { value: 'all', label: t('All') },
            ]}
          />
          <div className="row-wrap" style={{ gap: 8 }}>
            {canEdit && (
              <Button size="sm" variant="ghost" icon="edit" onClick={() => setTargetOpen(true)}>
                {s.target ? t('Change target') : t('Set target')}
              </Button>
            )}
            <Button
              size="sm"
              aria-pressed={compareOn}
              className={`marker-compare ${compareOn ? 'is-on' : ''}`}
              onClick={() => setParam('compare', compareOn ? null : (pivotSuggest?.date ?? isoDay(toDate(s.points[Math.floor(s.points.length / 2)].date))))}
            >
              {compareOn
                ? t('Stop comparing')
                : pivotSuggest
                  ? t('Compare before / after {med}', { med: pivotSuggest.med })
                  : t('Compare before / after a date')}
            </Button>
          </div>
        </div>

        <MarkerChart
          pid={person.id}
          name={s.name}
          unit={s.unit}
          points={s.points}
          band={band}
          target={s.target}
          meds={s.medications}
          domain={domain}
          pivot={pivotParam}
          pivotLabel={pivotLabel}
          height={320}
          onZoom={(d) => setZoom(d)}
        />
        <p className="xs muted">
          {t('Hover or tap a point for its source. Drag across the chart to zoom; double-click to reset.')}
          {s.target?.note ? ` ${t('Target: {note}.', { note: s.target.note })}` : ''}
        </p>
        {rangeNote && (
          <p className="small range-note">
            <Icon name="info" size={16} />{' '}
            {t("Different labs used different ranges for this test. The shaded band is the latest lab's ({range}); each point is judged against its own lab's range.", {
              range: `${rangeWords(t, band.low, band.high)}${s.unit ? ` ${s.unit}` : ''}`,
            })}
          </p>
        )}
        {band.source === 'typical' && (band.low != null || band.high != null) && (
          <p className="xs muted">{t('No range was printed on the reports, so the band is a typical adult range.')}</p>
        )}
        {band.source === 'none' && (
          <p className="xs muted">
            {t('No range was printed on the latest report. TabberHealth’s typical ranges are for adults, so it doesn’t mark results from before age 18 as high or low. A doctor can say what’s usual at that age.')}
          </p>
        )}
      </section>

      {compareOn && (
        <section className="card card-pad stack fade-up" aria-labelledby="cmp-h">
          <div className="spread">
            <h2 id="cmp-h">{t('Before and after {date}', { date: pivotParam ? date(pivotParam) : '' })}</h2>
            <label className="row small" style={{ gap: 8 }}>
              <span className="muted">{t('Compare from')}</span>
              <input
                type="date"
                className="input input-sm"
                style={{ width: 'auto' }}
                value={pivotParam ?? ''}
                onChange={(e) => e.target.value && setParam('compare', e.target.value)}
              />
            </label>
          </div>
          {s.medications.filter((m) => m.started_on).length > 0 && (
            <div className="row-wrap" role="group" aria-label={t('Medicine starts')}>
              {s.medications
                .filter((m) => m.started_on)
                .map((m) => (
                  <button key={m.id} type="button" className="filter-chip" aria-pressed={pivotParam === m.started_on} onClick={() => setParam('compare', m.started_on)}>
                    {m.name}
                    {m.dose ? ` ${m.dose}` : ''} · {date(m.started_on)}
                  </button>
                ))}
            </div>
          )}
          {series.isFetching && !s.compare ? (
            <p className="muted small">{t('Working out the averages…')}</p>
          ) : (
            <CompareTable rows={s.compare?.rows ?? []} />
          )}
          <p className="small muted">
            {t('Averages of confirmed and auto-checked results.')} {t(CAUTION)}
          </p>
        </section>
      )}

      <div className="marker-cols">
        <section className="card card-pad stack" aria-labelledby="about-h">
          <h2 id="about-h">{t('About this marker')}</h2>
          {s.about ? <p className="about-text">{s.about}</p> : <p className="muted">{t("TabberHealth's library has no explainer for this test yet.")}</p>}
          <p className="xs muted">{t("From TabberHealth's reviewed library, not generated by the AI.")}</p>
          {s.related.length > 0 && (
            <div className="row-wrap" style={{ gap: 8 }}>
              <span className="small muted">{t('Related:')}</span>
              {s.related.map((r) => (
                <Link key={r} to={to(`labs/${r}`)} className="pill-link">
                  {relatedNames.get(r) ?? r}
                </Link>
              ))}
            </div>
          )}
        </section>
        <section className="card card-pad marker-actions" aria-label={t('Actions')}>
          <Button variant="primary" icon="ask" block onClick={() => ask.open(`How has ${whose} ${s.name} changed over time?`)}>
            {t('Ask about this')}
          </Button>
          {canEdit && (
            <Button block icon={qAdded ? 'check' : 'plus'} onClick={addQuestion} disabled={qAdded}>
              {qAdded ? t('In visit questions') : t('Add to visit questions')}
            </Button>
          )}
          {canEdit && (
            <Button block icon="bell" onClick={() => setRetestOpen(true)}>
              {t('Retest reminder')}
            </Button>
          )}
        </section>
      </div>

      <FollowUpDialog target={asking} personId={person.id} onClose={() => setAsking(null)} />
      <section className="card stack" aria-labelledby="all-h" style={{ gap: 0 }}>
        <div className="card-pad" style={{ paddingBottom: 8 }}>
          <h2 id="all-h">{t('All results')}</h2>
        </div>
        <div className="table-wrap">
          <table className="table marker-table">
            <thead>
              <tr>
                <th scope="col">{t('Date')}</th>
                <th scope="col" className="r">
                  {t('Value')}
                </th>
                <th scope="col">{t('Status')}</th>
                <th scope="col">{t('Range')}</th>
                <th scope="col">{t('Lab')}</th>
                <th scope="col">
                  <span className="sr-only">{t('Source')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const mark = trustMark(p.status);
                const converted = p.printed.unit && s.unit && p.printed.unit !== s.unit;
                return (
                  <tr key={p.id}>
                    <td className="nowrap">{date(p.date)}</td>
                    <td className="r num nowrap">
                      <strong>{fmtNum(p.value)}</strong> <span className="unit">{s.unit}</span>
                      {converted && (
                        <div className="xs muted">
                          {t('printed {value} {unit}', { value: fmtNum(p.printed.value), unit: p.printed.unit ?? '' })}
                        </div>
                      )}
                    </td>
                    <td className="nowrap">
                      <StatusChip flag={p.flag} value={p.value} band={{ low: p.ref_low ?? band.low, high: p.ref_high ?? band.high }} />{' '}
                      <span className="xs muted" title={t(mark.word)}>
                        {mark.sym}
                        <span className="sr-only"> {t(mark.word)}</span>
                      </span>
                      {p.flag === 'critical' && !urgentIsNew(p.date) && (
                        <div className="xs">
                          {p.followup && <span className="muted">{t(FOLLOWUP_KINDS.find((k) => k.key === p.followup?.kind)?.label ?? '')}. </span>}
                          {canEdit && (
                            <button
                              type="button"
                              className="btn-link"
                              onClick={() => setAsking({ id: p.id, name, value: p.value, unit: s.unit ?? null, on: p.date, current: p.followup })}
                            >
                              {p.followup ? t('Change') : t('Was it followed up?')}
                            </button>
                          )}
                          {p.followup?.note && <div className="muted">{p.followup.note}</div>}
                        </div>
                      )}
                    </td>
                    <td className="small muted num nowrap">{rangeWords(t, p.ref_low ?? band.low, p.ref_high ?? band.high)}</td>
                    <td className="small">{p.lab ?? '—'}</td>
                    <td className="r">
                      {p.document_id ? (
                        <Link to={to(`review/${p.document_id}?result=${p.id}`)} className="small strong nowrap">
                          {t('Source →')}
                        </Link>
                      ) : (
                        <span className="xs muted">{t('Entered by hand')}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="xs muted card-pad" style={{ paddingTop: 8 }}>
          {t('● confirmed by a person · ◐ auto-checked. Values waiting for review are not shown.')}
        </p>
      </section>

      {targetOpen && <TargetDialog open onClose={() => setTargetOpen(false)} s={s} pid={person.id} />}
      {retestOpen && <RetestDialog open onClose={() => setRetestOpen(false)} s={s} pid={person.id} />}
    </div>
  );
}
