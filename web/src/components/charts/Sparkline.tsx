import { line } from 'd3-shape';
import type { Band, Flag, MiniPoint } from '@/api/types';
import { useElementWidth } from '@/lib/hooks';
import { statusInfo } from '@/lib/status';
import { timeDomain, toDate, valueDomain, xScale, yScale } from './scales';

export interface SparklineProps {
  points: MiniPoint[];
  band?: Pick<Band, 'low' | 'high'> | null;
  status?: Flag | null;
  width?: number;
  height?: number;
  /** a shared time domain so rows line up (labs overview) */
  domain?: [Date, Date];
  label: string;
}

/** A tiny chart on a true time axis with the reference band behind it. */
export function Sparkline({ points, band, status, width = 160, height = 36, domain, label }: SparklineProps) {
  const pad = 4;
  const pts = points.map((p) => ({ d: toDate(p.date), v: p.value, flag: p.flag }));
  const dom = domain ?? timeDomain(pts.map((p) => p.d), 0.02, 30);
  const x = xScale(dom, [pad, width - pad]);
  const vd = valueDomain(
    pts.map((p) => p.v),
    [],
    0.18,
  );
  const y = yScale(vd, [height - pad, pad]);
  const [y0, y1] = y.domain();
  const bandTop = band?.high != null ? y(Math.min(band.high, y1)) : pad;
  const bandBot = band?.low != null ? y(Math.max(band.low, y0)) : height - pad;
  const showBand = band && (band.low != null || band.high != null) && bandBot > bandTop;
  const d = line<{ d: Date; v: number }>()
    .x((p) => x(p.d))
    .y((p) => y(p.v))(pts);
  const last = pts[pts.length - 1];
  const tone = statusInfo(status ?? last?.flag ?? null).tone;
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} className="spark">
      {showBand && <rect x={0} y={bandTop} width={width} height={Math.max(0, bandBot - bandTop)} className="c-band" />}
      {pts.length > 1 && d && <path d={d} className="c-line" />}
      {pts.slice(0, -1).map((p, i) => (
        <circle key={i} cx={x(p.d)} cy={y(p.v)} r={1.6} className="c-dot-faint" />
      ))}
      {last && <circle cx={x(last.d)} cy={y(last.v)} r={3.5} className={`c-last t-${tone}`} />}
    </svg>
  );
}

/** A sparkline that fills its container's width. */
export function FluidSparkline(props: Omit<SparklineProps, 'width'>) {
  const [ref, w] = useElementWidth<HTMLDivElement>(200);
  return (
    <div ref={ref} style={{ width: '100%' }}>
      <Sparkline {...props} width={w} />
    </div>
  );
}
