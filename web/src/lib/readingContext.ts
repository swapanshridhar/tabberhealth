import type { Metric, Vital, VitalContext } from '@/api/types';

type Translate = (text: string, vars?: Record<string, string | number>) => string;

interface Choice {
  value: string;
  label: string;
}

/** One thing to note about a reading. The backend's calc.VITAL_CONTEXT is the list of what's allowed. */
export type ContextField =
  | { key: string; kind: 'flag'; label: string; short: string }
  | { key: string; kind: 'choice'; label: string; choices: Choice[]; onlyIf?: [string, string]; remember?: boolean }
  | { key: string; kind: 'number'; label: string; unit: string };

interface ContextDef {
  /** always on the form */
  shown: ContextField[];
  /** behind "More details", so a reading still takes seconds */
  more?: ContextField[];
  /** the field that splits readings into kinds to chart apart, and what its tick box is called there */
  compare: string;
  compareLabel?: string;
}

const MORNING_EMPTY: ContextField = { key: 'morning', kind: 'flag', label: 'First thing in the morning, empty stomach', short: 'Morning, empty stomach' };

export const CONTEXT: Partial<Record<Metric, ContextDef>> = {
  weight: {
    shown: [MORNING_EMPTY],
    more: [
      {
        key: 'clothing',
        kind: 'choice',
        label: 'Clothing',
        choices: [
          { value: 'none', label: 'No clothes' },
          { value: 'light', label: 'Light clothes' },
          { value: 'full', label: 'Fully dressed' },
        ],
      },
    ],
    compare: 'morning',
    compareLabel: 'Morning only',
  },
  body_fat: { shown: [MORNING_EMPTY], compare: 'morning', compareLabel: 'Morning only' },
  heart_rate: {
    shown: [{ key: 'morning', kind: 'flag', label: 'First thing in the morning, before getting up', short: 'Morning' }],
    compare: 'morning',
    compareLabel: 'Morning only',
  },
  bp: {
    shown: [{ key: 'pulse', kind: 'number', label: 'Pulse', unit: 'bpm' }],
    more: [
      {
        key: 'position',
        kind: 'choice',
        label: 'Position',
        remember: true,
        choices: [
          { value: 'sitting', label: 'Sitting' },
          { value: 'standing', label: 'Standing' },
          { value: 'lying', label: 'Lying down' },
        ],
      },
      {
        key: 'arm',
        kind: 'choice',
        label: 'Arm',
        remember: true,
        choices: [
          { value: 'left', label: 'Left arm' },
          { value: 'right', label: 'Right arm' },
        ],
      },
      {
        key: 'medicine',
        kind: 'choice',
        label: 'Blood pressure medicine',
        choices: [
          { value: 'before', label: 'Before medicine' },
          { value: 'after', label: 'After medicine' },
        ],
      },
      { key: 'rested', kind: 'flag', label: 'Rested 5 minutes first', short: 'Rested first' },
    ],
    compare: 'position',
  },
  glucose_home: {
    shown: [
      {
        key: 'timing',
        kind: 'choice',
        label: 'Timing',
        choices: [
          { value: 'fasting', label: 'Fasting' },
          { value: 'before_meal', label: 'Before a meal' },
          { value: 'after_meal', label: 'After a meal' },
          { value: 'bedtime', label: 'At bedtime' },
        ],
      },
      {
        key: 'after_meal',
        kind: 'choice',
        label: 'How long after',
        onlyIf: ['timing', 'after_meal'],
        choices: [
          { value: 'under_1h', label: 'Under 1 hour' },
          { value: '1h', label: '1 hour' },
          { value: '2h', label: '2 hours' },
          { value: '3h_plus', label: '3 hours or more' },
        ],
      },
    ],
    compare: 'timing',
  },
  temperature: {
    shown: [
      {
        key: 'site',
        kind: 'choice',
        label: 'Where it was taken',
        choices: [
          { value: 'mouth', label: 'Mouth' },
          { value: 'ear', label: 'Ear' },
          { value: 'forehead', label: 'Forehead' },
          { value: 'armpit', label: 'Armpit' },
          { value: 'rectum', label: 'Rectum' },
        ],
      },
      { key: 'fever_medicine', kind: 'flag', label: 'Fever medicine in the last 4 hours', short: 'After fever medicine' },
    ],
    compare: 'site',
  },
  spo2: {
    shown: [
      {
        key: 'activity',
        kind: 'choice',
        label: 'Activity',
        choices: [
          { value: 'rest', label: 'At rest' },
          { value: 'after_activity', label: 'After activity' },
        ],
      },
      { key: 'on_oxygen', kind: 'flag', label: 'On extra oxygen', short: 'On extra oxygen' },
    ],
    compare: 'activity',
  },
};

const fieldsOf = (metric: Metric): ContextField[] => [...(CONTEXT[metric]?.shown ?? []), ...(CONTEXT[metric]?.more ?? [])];

/** Whether a field applies, given what's been chosen so far. */
export const fieldApplies = (f: ContextField, form: VitalContext) => f.kind !== 'choice' || !f.onlyIf || form[f.onlyIf[0]] === f.onlyIf[1];

/** A reading's context in the words a person would use, for the list of readings. */
export function contextWords(v: Vital, t: Translate): string[] {
  const ctx = v.context;
  if (!ctx) return [];
  return fieldsOf(v.metric).flatMap((f) => {
    const value = ctx[f.key];
    if (value == null || value === false) return [];
    if (f.kind === 'flag') return [t(f.short)];
    if (f.kind === 'number') return [t('{what} {n}', { what: t(f.label), n: value as number })];
    const choice = f.choices.find((c) => c.value === value);
    return choice ? [t(choice.label)] : [];
  });
}

/** Habits that carry over from the last reading that noted them. Shown on the form, so nothing is claimed unseen. */
export function rememberedContext(metric: Metric, series: Vital[]): VitalContext {
  const out: VitalContext = {};
  for (const f of fieldsOf(metric)) {
    if (f.kind !== 'choice' || !f.remember) continue;
    const value = [...series].reverse().find((v) => v.source === 'manual' && v.context?.[f.key] != null)?.context?.[f.key];
    if (value != null) out[f.key] = value;
  }
  return out;
}

/** What goes to the server: only what applies and was actually filled in. Throws, in words, on a pulse that isn't a number. */
export function contextToSave(metric: Metric, form: VitalContext, t: Translate): VitalContext | null {
  const out: VitalContext = {};
  for (const f of fieldsOf(metric)) {
    const value = form[f.key];
    if (value == null || value === '' || value === false || !fieldApplies(f, form)) continue;
    if (f.kind === 'number') {
      const n = Number(value);
      if (Number.isNaN(n) || n < 15 || n > 350) throw new Error(t('{what} should be a number, for example 72.', { what: t(f.label) }));
      out[f.key] = n;
    } else {
      out[f.key] = value;
    }
  }
  return Object.keys(out).length ? out : null;
}

/** The kinds a metric's readings can be charted by, or nothing when they're all one kind. */
export function compareOptions(metric: Metric, series: Vital[]): { value: string; label: string }[] {
  const def = CONTEXT[metric];
  const field = fieldsOf(metric).find((f) => f.key === def?.compare);
  if (!def || !field) return [];
  const seen = new Set(series.map((v) => v.context?.[def.compare]));
  const kinds =
    field.kind === 'choice'
      ? field.choices.filter((c) => seen.has(c.value))
      : seen.has(true)
        ? [{ value: 'true', label: def.compareLabel ?? field.label }]
        : [];
  return kinds.length + (seen.has(undefined) ? 1 : 0) > 1 ? kinds : [];
}

export function matchesKind(metric: Metric, v: Vital, kind: string): boolean {
  return String(v.context?.[CONTEXT[metric]?.compare ?? '']) === kind;
}

/** Whether the value and time can be saved. A sentence to show, or null. */
export function readingProblem(metric: Metric, value: string, value2: string, at: string, t: Translate): string | null {
  const v = Number(value);
  const v2 = value2 ? Number(value2) : null;
  if (!value || Number.isNaN(v)) return t('Enter a number.');
  if (metric === 'bp' && (v2 == null || Number.isNaN(v2))) return t('Enter both numbers, for example 128 and 82.');
  if (metric === 'bp' && v2 != null && v2 >= v) return t('The first number (systolic) is usually the larger one. Check the order.');
  const when = new Date(at).getTime();
  if (!at || Number.isNaN(when)) return t('Choose when it was taken.');
  if (when > Date.now() + 60_000) return t('That time is in the future. Choose when it was taken.');
  return null;
}
