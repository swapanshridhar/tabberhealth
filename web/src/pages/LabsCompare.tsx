import { useMemo } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueries } from '@tanstack/react-query';
import { api } from '@/api/client';
import { keys, useCompare } from '@/api/hooks';
import type { Series, SeriesMed } from '@/api/types';
import { Button, EmptyState, ErrorState, Icon, PageHeader, Skeleton, StatusChip } from '@/components/ui';
import { CHART_MARGIN, MarkerChart } from '@/components/charts/MarkerChart';
import { MedLane } from '@/components/charts/MedLane';
import { timeDomain, toDate } from '@/components/charts/scales';
import { useAskContext } from '@/lib/ask';
import { fmtNum } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useDocumentTitle, useElementWidth } from '@/lib/hooks';
import { usePerson } from '@/lib/person';
import { Correlation } from '@/components/correlation/Correlation';
import { CAUTION, CompareTable } from './labs/CompareTable';
import './LabsCompare.css';

export default function LabsCompare() {
  const { t, date } = useI18n();
  const { person, to } = usePerson();
  const [params, setParams] = useSearchParams();
  const slugs = (params.get('m') ?? '').split(',').filter(Boolean).slice(0, 4);
  const pivot = params.get('pivot');
  const [laneRef, laneW] = useElementWidth<HTMLDivElement>(720);

  const qs = useQueries({
    queries: slugs.map((slug) => ({
      queryKey: keys.series(person.id, slug),
      queryFn: () => api.get<Series>(`/people/${person.id}/labs/${encodeURIComponent(slug)}`),
    })),
  });
  const series = qs.map((q) => q.data).filter((s): s is Series => !!s);
  const loading = qs.some((q) => q.isLoading);
  const error = qs.find((q) => q.error)?.error;
  const names = series.map((s) => s.name);
  useDocumentTitle(names.length ? t('Compare {names}', { names: names.join(', ') }) : t('Compare'));
  useAskContext({
    label: names.length ? names.join(' · ') : t('Compare'),
    context: slugs.length ? `marker:${slugs[0]}` : undefined,
    placeholder: names.length ? t('Ask how {names} moved together…', { names: names.reduce((a, b) => t('{a} and {b}', { a, b })) }) : undefined,
  });

  const meds = useMemo(() => {
    const by = new Map<string, SeriesMed>();
    series.forEach((s) => s.medications.forEach((m) => by.set(m.id, m)));
    return [...by.values()];
  }, [series]);

  const domain = useMemo<[Date, Date]>(() => {
    const ds = series.flatMap((s) => s.points.map((p) => toDate(p.date)));
    if (pivot) ds.push(toDate(pivot));
    return timeDomain(ds);
  }, [series, pivot]);

  const suggested = useMemo(() => {
    const starts = meds.filter((m) => m.started_on).sort((a, b) => (a.started_on! < b.started_on! ? 1 : -1));
    return starts[0] ?? null;
  }, [meds]);

  const cmp = useCompare(person.id, pivot);
  const rows = (cmp.data?.rows ?? []).filter((r) => slugs.includes(r.analyte));
  const pivotMed = meds.find((m) => m.started_on === pivot);

  const setPivot = (v: string | null) => {
    const next = new URLSearchParams(params);
    if (v) next.set('pivot', v);
    else next.delete('pivot');
    setParams(next, { replace: true });
  };

  if (slugs.length < 2) {
    return (
      <div className="main-inner">
        <PageHeader title={t('Compare markers')} back={{ to: to('labs'), label: t('Labs') }} />
        <EmptyState
          title={t('Pick two to four markers')}
          icon="labs"
          action={
            <Link to={to('labs')} className="btn btn-primary">
              {t('Choose in Labs')}
            </Link>
          }
        >
          {t('Tick the boxes beside markers in Labs. They are drawn on one time axis, with medicines underneath, so you can see what moved together.')}
        </EmptyState>
        <Correlation pid={person.id} x={params.get('x') ?? undefined} y={params.get('y') ?? undefined} />
      </div>
    );
  }

  return (
    <div className="main-inner compare-page">
      <PageHeader
        title={loading && !names.length ? t('Compare markers') : names.join(' · ')}
        sub={t('On one time axis, with medicines underneath')}
        back={{ to: to('labs'), label: t('Labs') }}
      />

      <section className="card card-pad stack" aria-label={t('Compare periods')}>
        <div className="spread">
          <div className="stack" style={{ gap: 2 }}>
            <h2 className="cmp-title">{t('Compare periods')}</h2>
            <p className="small muted">{t('Drop a pin on a date, such as when a medicine started, to see the averages before and after.')}</p>
          </div>
          <div className="row-wrap" style={{ gap: 8 }}>
            <label className="row small" style={{ gap: 8 }}>
              <span className="muted">{t('Pin on')}</span>
              <input
                type="date"
                className="input input-sm"
                style={{ width: 'auto' }}
                value={pivot ?? ''}
                onChange={(e) => setPivot(e.target.value || null)}
              />
            </label>
            {pivot ? (
              <Button size="sm" variant="ghost" onClick={() => setPivot(null)}>
                {t('Remove pin')}
              </Button>
            ) : (
              suggested && (
                <Button size="sm" onClick={() => setPivot(suggested.started_on)}>
                  {t('{name} start · {date}', { name: suggested.name, date: date(suggested.started_on) })}
                </Button>
              )
            )}
          </div>
        </div>
        {meds.filter((m) => m.started_on && m.started_on !== pivot).length > 0 && pivot && (
          <div className="row-wrap" role="group" aria-label={t('Pin on a medicine start')}>
            {meds
              .filter((m) => m.started_on)
              .map((m) => (
                <button key={m.id} type="button" className="filter-chip" aria-pressed={pivot === m.started_on} onClick={() => setPivot(m.started_on)}>
                  {m.name}
                  {m.dose ? ` ${m.dose}` : ''} · {date(m.started_on)}
                </button>
              ))}
          </div>
        )}
        {pivot && (
          <>
            {cmp.isLoading ? <Skeleton h={120} /> : <CompareTable rows={rows} />}
            <p className="small muted">{t(CAUTION)}</p>
          </>
        )}
      </section>

      {error != null && <ErrorState error={error} />}

      <div className="multiples">
        {slugs.map((slug, i) => {
          const q = qs[i];
          const s = q.data;
          if (q.isLoading || !s) {
            return (
              <div key={slug} className="card card-pad">
                <Skeleton w="30%" h={18} />
                <Skeleton h={180} style={{ marginTop: 12 }} />
              </div>
            );
          }
          const last = s.points[s.points.length - 1];
          return (
            <section key={slug} className="card card-pad multiple" aria-label={s.name}>
              <div className="spread">
                <Link to={to(`labs/${slug}`)} className="multiple-name">
                  {s.name}
                  <Icon name="chevronRight" size={16} />
                </Link>
                {last ? (
                  <span className="row" style={{ gap: 8 }}>
                    <span className="num strong">
                      {fmtNum(last.value)} <span className="unit">{s.unit}</span>
                    </span>
                    <StatusChip flag={last.flag} value={last.value} band={s.band} />
                  </span>
                ) : (
                  <span className="small muted">{t('No results yet')}</span>
                )}
              </div>
              <MarkerChart
                pid={person.id}
                name={s.name}
                unit={s.unit}
                points={s.points}
                band={s.band}
                target={s.target}
                sharedDomain={domain}
                pivot={pivot}
                pivotLabel={pivotMed ? t('{med} started', { med: pivotMed.name }) : undefined}
                height={200}
                compact
                showLegend={i === 0}
              />
            </section>
          );
        })}
      </div>

      {meds.length > 0 && (
        <section className="card card-pad" aria-label={t('Medicines on the same timeline')} ref={laneRef}>
          <MedLane meds={meds} domain={domain} width={laneW} margin={CHART_MARGIN} axis />
        </section>
      )}

      <Correlation key={slugs.join()} pid={person.id} x={`lab:${slugs[0]}`} y={`lab:${slugs[1]}`} />
    </div>
  );
}
