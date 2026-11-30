import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useCalculators, useLabs } from '@/api/hooks';
import type { OtherResult, OverviewMarker } from '@/api/types';
import { Button, Chip, EmptyState, ErrorState, Icon, PageHeader, PageLoading, Segmented, StatusChip } from '@/components/ui';
import { Heatmap } from '@/components/charts/Heatmap';
import { Sparkline } from '@/components/charts/Sparkline';
import { timeDomain, toDate } from '@/components/charts/scales';
import { useUpload } from '@/components/upload/Upload';
import { useAskContext } from '@/lib/ask';
import { fmtMonthLong, fmtNum } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import './Labs.css';

type Filter = 'all' | 'out' | 'changed' | 'last';

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'out', label: 'Out of range' },
  { value: 'changed', label: 'Changed' },
  { value: 'last', label: 'Last report' },
];

function isChanged(m: OverviewMarker): boolean {
  if (!m.previous) return false;
  if (m.change_pct != null && Math.abs(m.change_pct) >= 10) return true;
  if (m.status == null) return false;
  const prev = m.previous.flag ?? 'ok';
  return prev !== m.status;
}

function Change({ m }: { m: OverviewMarker }) {
  const { t, date } = useI18n();
  if (m.change_pct == null || !m.previous) return <span className="muted small">{t('First result')}</span>;
  const r = Math.round(m.change_pct);
  const arrow = r > 0 ? '↑' : r < 0 ? '↓' : '→';
  return (
    <span className="small num" title={t('Previous {value} {unit} on {date}', { value: fmtNum(m.previous.value), unit: m.unit ?? '', date: date(m.previous.date) })}>
      <span aria-hidden="true">{arrow} </span>
      {r === 0 ? t('No change') : `${Math.abs(r)}%`}
      <span className="sr-only">
        {' '}
        {r > 0 ? t('up since the previous result') : r < 0 ? t('down since the previous result') : t('since the previous result')}
      </span>
    </span>
  );
}

function Calculators({ pid }: { pid: string }) {
  const { t, dateShort } = useI18n();
  const q = useCalculators(pid);
  const items = q.data?.calculators ?? [];
  const note = q.data?.note;
  if (!items.length && !note) return null;
  return (
    <section aria-labelledby="calc-h" className="stack">
      <div className="section-head">
        <h2 id="calc-h">{t('Calculated from your results')}</h2>
        <span className="muted small">{t('Worked out by TabberHealth with standard formulas')}</span>
      </div>
      {note && <p className="small muted">{note}</p>}
      <div className="grid-auto">
        {items.map((c) => (
          <div key={c.key} className="card card-pad calc-card">
            <div className="spread">
              <span className="strong">{c.name}</span>
              <span className="xs muted">{dateShort(c.on)}</span>
            </div>
            <div className="row" style={{ gap: 6, alignItems: 'baseline' }}>
              <span className="value-lg">{fmtNum(c.value)}</span>
              {c.unit && <span className="unit">{c.unit}</span>}
            </div>
            <p className="small ink2">{c.band}</p>
            {c.about && (
              <details className="disclosure">
                <summary className="small">{t('About this')}</summary>
                <p className="small muted">{c.about}</p>
              </details>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

const OTHER_FLAG: Record<string, { label: string; tone: 'ok' | 'warn' | 'out' }> = {
  ok: { label: 'Normal', tone: 'ok' },
  abnormal: { label: 'Abnormal', tone: 'out' },
  low: { label: 'Low', tone: 'warn' },
  high: { label: 'High', tone: 'warn' },
  border: { label: 'Borderline', tone: 'warn' },
  critical: { label: 'Urgent', tone: 'out' },
};

/** Results from a record that TabberHealth has no chart for yet, so they're still somewhere to be found. */
function OtherResults({ rows }: { rows: OtherResult[] }) {
  const { t, dateShort } = useI18n();
  if (!rows.length) return null;
  return (
    <section className="card card-pad stack" aria-labelledby="other-results">
      <h3 id="other-results">{t('Other results')}</h3>
      <p className="small muted">{t('Tests that aren’t on TabberHealth’s own list, kept as your records named them: the latest of each, and the one before.')}</p>
      <ul className="other-results">
        {rows.map((r) => {
          const flag = r.flag && (r.flag !== 'ok' || r.value == null) ? OTHER_FLAG[r.flag] : undefined; // "Normal" for a worded answer; a number in range needs no word
          const b = r.before;
          return (
            <li key={r.name}>
              <span className="stack-sm" style={{ gap: 2, minWidth: 0 }}>
                <strong>{r.name}</strong>
                {r.on && <span className="xs muted">{dateShort(r.on)}</span>}
                {b && (
                  <span className="xs muted">
                    {t('Before: {value} {unit}', { value: (b.value != null ? fmtNum(b.value) : b.value_text) ?? '', unit: b.unit ?? '' })}
                    {b.on ? `, ${dateShort(b.on)}` : ''}
                  </span>
                )}
              </span>
              <span className="other-value">
                <span>
                  {r.value != null ? fmtNum(r.value) : r.value_text} {r.unit}
                </span>
                {flag && <Chip tone={flag.tone}>{t(flag.label)}</Chip>}
                {(r.ref_text || r.ref_low != null || r.ref_high != null) && (
                  <span className="xs muted">{r.ref_text ?? `${r.ref_low ?? ''} – ${r.ref_high ?? ''}`}</span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function Labs() {
  const { person, to, canEdit } = usePerson();
  const labs = useLabs(person.id);
  const upload = useUpload();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'heat' ? 'heat' : 'list';
  const filter = (params.get('f') as Filter) || 'all';
  const [query, setQuery] = useState('');
  const [lab, setLab] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const { t, tn, rich, lang, dateShort, monthYear } = useI18n();
  useDocumentTitle(t('Labs'));
  useAskContext({ label: t('Labs'), context: 'labs', placeholder: t("Ask about {name}'s lab results…", { name: person.name }) });

  const setParam = (k: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  const data = labs.data;
  const lastDate = data?.dates[data.dates.length - 1];
  const domain = useMemo(() => timeDomain((data?.dates ?? []).map(toDate), 0.02, 30), [data?.dates]);

  const groups = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    return data.groups
      .map((g) => ({
        ...g,
        markers: g.markers.filter((m) => {
          if (q && !`${m.name} ${m.common ?? ''} ${m.analyte}`.toLowerCase().includes(q)) return false;
          if (lab && m.latest.lab !== lab) return false;
          if (filter === 'out' && (m.status === 'ok' || m.status == null)) return false;
          if (filter === 'changed' && !isChanged(m)) return false;
          if (filter === 'last' && m.latest.date !== lastDate) return false;
          return true;
        }),
      }))
      .filter((g) => g.markers.length);
  }, [data, query, lab, filter, lastDate]);

  const shownSlugs = useMemo(() => new Set(groups.flatMap((g) => g.markers.map((m) => m.analyte))), [groups]);
  const total = data?.groups.reduce((s, g) => s + g.markers.length, 0) ?? 0;

  const toggle = (slug: string) =>
    setSelected((cur) => (cur.includes(slug) ? cur.filter((s) => s !== slug) : cur.length >= 4 ? cur : [...cur, slug]));

  if (labs.isLoading) {
    return (
      <div className="main-inner">
        <PageLoading label={t('Loading labs')} />
      </div>
    );
  }
  if (labs.error) {
    return (
      <div className="main-inner">
        <ErrorState error={labs.error} retry={() => labs.refetch()} />
      </div>
    );
  }

  if (!data || !total) {
    const others = data?.others ?? [];
    if (others.length) {
      // results with no chart, such as an ANA profile's "Negative": still somewhere to be found
      return (
        <div className="main-inner">
          <PageHeader title={t('Labs')} sub={t("{name}'s results, grouped by body system", { name: person.name })} />
          <OtherResults rows={others} />
        </div>
      );
    }
    return (
      <div className="main-inner">
        <PageHeader title={t('Labs')} sub={t("{name}'s results, grouped by body system", { name: person.name })} />
        <EmptyState
          title={t('No lab results yet')}
          icon="labs"
          action={
            canEdit ? (
              <Button variant="primary" icon="upload" onClick={() => upload.open(undefined, person.id)}>
                {t('Upload a report')}
              </Button>
            ) : undefined
          }
        >
          {t('Add a lab report and TabberHealth reads every value, puts each on a true time axis, and groups them by body system. Nothing joins the charts until a person confirms it.')}
        </EmptyState>
      </div>
    );
  }

  const names = new Map(data.groups.flatMap((g) => g.markers.map((m) => [m.analyte, m.name] as const)));

  return (
    <div className="main-inner wide labs-page">
      <PageHeader
        title={t('Labs')}
        sub={`${tn(total, '1 marker', '{n} markers')} · ${tn(data.dates.length, '1 test date since {month}', '{n} test dates since {month}', {
          month: lang === 'hi' ? monthYear(data.dates[0]) : fmtMonthLong(data.dates[0]),
        })} · ${tn(data.labs.length, '1 lab', '{n} labs')}`}
        actions={
          <Segmented
            label={t('View')}
            value={view}
            onChange={(v) => setParam('view', v === 'heat' ? 'heat' : null)}
            options={[
              { value: 'list', label: t('Trends') },
              { value: 'heat', label: t('All results') },
            ]}
          />
        }
      />

      <div className="labs-toolbar">
        <div className="row-wrap" role="group" aria-label={t('Filter markers')}>
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              className="filter-chip"
              aria-pressed={filter === f.value}
              onClick={() => setParam('f', f.value === 'all' ? null : f.value)}
            >
              {t(f.label)}
            </button>
          ))}
        </div>
        <div className="row-wrap labs-search">
          {data.labs.length > 1 && (
            <select className="select input-sm" value={lab} onChange={(e) => setLab(e.target.value)} aria-label={t('Lab')}>
              <option value="">{t('All labs')}</option>
              {data.labs.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          )}
          <label className="labs-find">
            <Icon name="search" size={16} />
            <span className="sr-only">{t('Find a marker')}</span>
            <input type="search" placeholder={t('Find a marker')} value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
        </div>
      </div>

      {!groups.length && (
        <EmptyState
          title={t('Nothing matches')}
          action={
            <Button
              onClick={() => {
                setQuery('');
                setLab('');
                setParam('f', null);
              }}
            >
              {t('Show all markers')}
            </Button>
          }
        >
          {filter === 'out' ? t('Every latest result for {name} is inside its range.', { name: person.name }) : t('Try a different filter or search.')}
        </EmptyState>
      )}

      {view === 'heat' && groups.length > 0 && (
        <section aria-label={t('All results by date')} className="stack">
          <div className="chart-legend">
            <span>
              <span className="heat-key heat-ok">●</span> {t('in range')}
            </span>
            <span>
              <span className="heat-key heat-warn">◆</span> {t('borderline')}
            </span>
            <span>
              <span className="heat-key heat-out">▲▼</span> {t('high or low')}
            </span>
            <span>{t('blank = not tested')}</span>
          </div>
          <Heatmap overview={data} pid={person.id} slugs={shownSlugs} />
        </section>
      )}

      {view === 'list' &&
        groups.map((g) => {
          const isOpen = !collapsed.has(g.system);
          const outN = g.markers.filter((m) => m.status !== 'ok' && m.status != null).length;
          return (
            <section key={g.system} className="card lab-group" aria-labelledby={`g-${g.system}`}>
              <h2 className="lab-group-h" id={`g-${g.system}`}>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-controls={`gl-${g.system}`}
                  onClick={() =>
                    setCollapsed((cur) => {
                      const n = new Set(cur);
                      if (n.has(g.system)) n.delete(g.system);
                      else n.add(g.system);
                      return n;
                    })
                  }
                >
                  <Icon name={isOpen ? 'chevronDown' : 'chevronRight'} size={16} />
                  <span className="grow">{g.name}</span>
                  <span className="small muted lab-group-count">
                    {tn(g.markers.length, '1 marker', '{n} markers')}
                    {outN ? ` · ${t('{n} outside range', { n: outN })}` : ''}
                  </span>
                </button>
              </h2>
              {isOpen && (
                <ul className="list lab-rows" id={`gl-${g.system}`}>
                  {g.markers.map((m) => {
                    const checked = selected.includes(m.analyte);
                    return (
                      <li key={m.analyte} className={`lab-row ${checked ? 'is-sel' : ''}`}>
                        <label className="lab-check" title={t('Compare {name}', { name: m.name })}>
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={!checked && selected.length >= 4}
                            onChange={() => toggle(m.analyte)}
                          />
                          <span className="sr-only">{t('Compare {name}', { name: m.name })}</span>
                        </label>
                        <Link to={to(`labs/${m.analyte}`)} className="lab-link">
                          <span className="lab-name">
                            <span className="strong truncate">{m.name}</span>
                            {m.common && <span className="small muted truncate">{m.common}</span>}
                          </span>
                          <span className="lab-value num">
                            <span className="lab-num">{fmtNum(m.latest.value)}</span> <span className="unit">{m.unit}</span>
                          </span>
                          <span className="lab-chip">
                            <StatusChip flag={m.status} value={m.latest.value} band={m.band} />
                          </span>
                          <span className="lab-spark">
                            <Sparkline
                              points={m.points}
                              band={m.band}
                              status={m.status}
                              domain={domain}
                              width={180}
                              height={36}
                              label={t('{name}: {n} results, latest {value} {unit}', { name: m.name, n: m.count, value: fmtNum(m.latest.value), unit: m.unit ?? '' })}
                            />
                          </span>
                          <span className="lab-change">
                            <Change m={m} />
                            <span className="xs muted">{dateShort(m.latest.date)}</span>
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          );
        })}

      <OtherResults rows={data?.others ?? []} />

      <Calculators pid={person.id} />

      {selected.length > 0 && (
        <div className="compare-bar" role="region" aria-label={t('Compare markers')}>
          <span className="grow small">
            {selected.length === 1
              ? rich('{name} selected. Pick up to 3 more to compare on one time axis.', { name: <strong>{names.get(selected[0])}</strong> })
              : rich('Compare {names}', { names: <strong>{selected.map((s) => names.get(s)).join(', ')}</strong> })}
          </span>
          <Button variant="ghost" size="sm" onClick={() => setSelected([])}>
            {t('Clear')}
          </Button>
          <Button variant="primary" size="sm" disabled={selected.length < 2} onClick={() => nav(to(`labs/compare?m=${selected.join(',')}`))}>
            {t('Compare')}
          </Button>
        </div>
      )}
    </div>
  );
}
