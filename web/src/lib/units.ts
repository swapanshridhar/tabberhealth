import type { Metric } from '@/api/types';

// How much of the base unit (kg, cm) one of each is, as forms and health record
// files write them. Keep in step with backend/tabberhealth/calc.py.
const KG: Record<string, number> = {
  kg: 1,
  kgs: 1,
  g: 0.001,
  lb: 0.45359237,
  lbs: 0.45359237,
  pound: 0.45359237,
  pounds: 0.45359237,
  '[lb_av]': 0.45359237,
  oz: 0.028349523,
  '[oz_av]': 0.028349523,
};
const CM: Record<string, number> = { cm: 1, mm: 0.1, m: 100, in: 2.54, inch: 2.54, inches: 2.54, '[in_i]': 2.54 };
const UNITS: Partial<Record<Metric, Record<string, number>>> = { weight: KG, height: CM, waist: CM };

/**
 * A reading in another unit, or null when it can't be converted, so a value in
 * a unit nobody recognises is never drawn as if it were the target. Metrics
 * with one usual unit come back as they are.
 */
export function inUnit(metric: Metric, value: number, unit: string | null, target: string | null): number | null {
  const table = UNITS[metric];
  if (!table) return value;
  const have = (unit ?? '').trim().toLowerCase();
  const want = (target ?? '').trim().toLowerCase();
  if (have === want) return value;
  if (!(have in table) || !(want in table)) return null;
  return Math.round((value * table[have] * 100) / table[want]) / 100;
}
