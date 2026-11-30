import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { timeDomain, timeTicks, toDate, xScale } from './scales';

export interface LaneMed {
  id: string;
  name: string;
  dose: string | null;
  started_on: string | null;
  stopped_on: string | null;
  kind?: string;
}

interface Row {
  name: string;
  segs: { id: string; from: Date; to: Date; dose: string | null; open: boolean }[];
}

function rows(meds: LaneMed[], end: Date): Row[] {
  const by = new Map<string, Row>();
  for (const m of meds) {
    if (!m.started_on) continue;
    const key = m.name.toLowerCase();
    const r = by.get(key) ?? { name: m.name, segs: [] };
    r.segs.push({
      id: m.id,
      from: toDate(m.started_on),
      to: m.stopped_on ? toDate(m.stopped_on) : end,
      dose: m.dose,
      open: !m.stopped_on,
    });
    by.set(key, r);
  }
  const out = [...by.values()];
  out.forEach((r) => r.segs.sort((a, b) => a.from.getTime() - b.from.getTime()));
  out.sort((a, b) => a.segs[0].from.getTime() - b.segs[0].from.getTime());
  return out;
}

/**
 * Medicines as bars on the same time axis as a chart above it. Dose changes
 * are separate segments in one row, so cause and effect line up.
 */
export function MedLane({
  meds,
  domain,
  width,
  margin,
  compact,
  axis,
}: {
  meds: LaneMed[];
  domain: [Date, Date];
  width: number;
  margin: { left: number; right: number };
  compact?: boolean;
  axis?: boolean;
}) {
  const { t, date } = useI18n();
  const now = new Date();
  const rs = rows(meds, now);
  if (!rs.length) return null;
  const iw = Math.max(120, width - margin.left - margin.right);
  const x = xScale(domain, [0, iw]);
  const rowH = compact ? 20 : 26;
  const gap = 6;
  const axisH = axis ? 26 : 0;
  const h = rs.length * (rowH + gap) + 4 + axisH;
  const clamp = (v: number) => Math.max(0, Math.min(iw, v));
  const label = rs
    .map((r) =>
      r.segs[r.segs.length - 1].open
        ? t('{name} from {from} to now', { name: r.name, from: date(r.segs[0].from) })
        : t('{name} from {from} to {to}', { name: r.name, from: date(r.segs[0].from), to: date(r.segs[r.segs.length - 1].to) }),
    )
    .join('; ');
  return (
    <div className="med-lane">
      {!compact && <div className="med-lane-title">{t('Medicines and supplements')}</div>}
      <svg width={width} height={h} role="img" aria-label={t('Medicines on the same timeline: {list}', { list: label })}>
        <g transform={`translate(${margin.left},2)`}>
          {rs.map((r, i) => {
            const yy = i * (rowH + gap);
            const lane = (i % 4) + 1;
            return (
              <g key={r.name} transform={`translate(0,${yy})`}>
                {r.segs.map((s, j) => {
                  const x0 = clamp(x(s.from));
                  const x1 = clamp(x(s.to));
                  if (x1 - x0 < 1) return null;
                  const text = `${j === 0 ? r.name : ''}${s.dose ? `${j === 0 ? ' ' : ''}${s.dose}` : ''}`.trim();
                  const fits = text.length * 6.6 + 14 < x1 - x0;
                  return (
                    <g key={s.id}>
                      <rect x={x0} y={0} width={x1 - x0} height={rowH} rx={6} className={`lane lane-${lane} ${s.open ? 'is-open' : ''}`}>
                        <title>
                          {`${r.name}${s.dose ? ` ${s.dose}` : ''}: ${date(s.from)} – ${s.open ? t('now') : date(s.to)}`}
                        </title>
                      </rect>
                      {j > 0 && <line x1={x0} x2={x0} y1={2} y2={rowH - 2} className="lane-split" />}
                      {fits && (
                        <text x={x0 + 8} y={rowH / 2} dy="0.34em" className={`lane-text lane-${lane}-ink`}>
                          {text}
                        </text>
                      )}
                      {!fits && j === 0 && (
                        <text
                          x={x1 + 6 > iw - 80 ? x0 - 6 : x1 + 6}
                          y={rowH / 2}
                          dy="0.34em"
                          textAnchor={x1 + 6 > iw - 80 ? 'end' : 'start'}
                          className="lane-text-out"
                        >
                          {r.name}
                        </text>
                      )}
                    </g>
                  );
                })}
              </g>
            );
          })}
          {axis &&
            timeTicks(domain, iw).map((tick) => (
              <text key={tick.date.getTime()} x={x(tick.date)} y={rs.length * (rowH + gap) + 16} textAnchor="middle" className="c-tick">
                {tick.label}
              </text>
            ))}
        </g>
      </svg>
    </div>
  );
}

/** Standalone swimlane (Medicines history) with its own axis. */
export function MedSwimlane({ meds }: { meds: LaneMed[] }) {
  const [ref, w] = useElementWidth<HTMLDivElement>(720);
  const ds: Date[] = [];
  meds.forEach((m) => {
    if (m.started_on) ds.push(toDate(m.started_on));
    if (m.stopped_on) ds.push(toDate(m.stopped_on));
  });
  ds.push(new Date());
  const dom = timeDomain(ds, 0.03, 120);
  return (
    <div ref={ref}>
      <MedLane meds={meds} domain={dom} width={w} margin={{ left: 8, right: 8 }} axis />
    </div>
  );
}
