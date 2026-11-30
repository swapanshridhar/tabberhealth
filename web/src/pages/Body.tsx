import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useJournal, useVitals } from '@/api/hooks';
import type { JournalEntry, Metric, Vital, VitalContext } from '@/api/types';
import { BarsChart, BPChart, TrendChart } from '@/components/charts/VitalCharts';
import { Button, Chip, Dialog, EmptyState, ErrorState, Field, FormError, IconButton, PageHeader, PageLoading, Segmented, Switch } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { ageFrom, fmtNum, localDateTimeValue } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { CONTEXT, compareOptions, contextToSave, contextWords, fieldApplies, matchesKind, readingProblem, rememberedContext, type ContextField } from '@/lib/readingContext';
import { inUnit } from '@/lib/units';
import { CycleCard } from '@/components/wellbeing/Cycle';
import { HowYouveBeen } from '@/components/wellbeing/HowYouveBeen';
import './Body.css';

interface MetricDef {
  label: string;
  unit: string;
  chart: 'trend' | 'bp' | 'bars';
  window?: number;
  baseline?: boolean;
  step?: string;
  hint?: string;
  /** a second sentence, kept apart so each is translated on its own */
  hint2?: string;
  /** only ever comes from a device's file, so isn't offered when adding a reading */
  imported?: boolean;
}

const OWN_SCORE_HINT = 'This is Whoop’s own score, worked out in a way Whoop doesn’t publish. It isn’t a medical measurement and has no normal range, so TabberHealth doesn’t judge it.';
const STAGES_HINT = 'As the band worked it out from movement and heart rate. Bands are rougher at telling sleep stages apart than at telling sleep from waking, so the trend says more than one night.';
const SCALE_HINT = 'The scale estimates this from a small current through the feet, with the height, age and sex set in its app. It moves with how much someone has drunk and when, so compare weigh-ins made at the same time of day.';
const USUAL_RANGE_HINT = 'The shaded band is where most of your readings fell in the 30 days before each point, so “unusual for you” stands out. It appears once there are 14 readings in that time. Usual for you isn’t always the same as healthy.';

/** The least the CDC recommends for any adult age group: cdc.gov/sleep/about */
const ADULT_SLEEP_HOURS = 7;

const METRICS: Record<Metric, MetricDef> = {
  weight: { label: 'Weight', unit: 'kg', chart: 'trend', window: 7, step: '0.1', hint: 'Daily points are faint; the line is the 7-day average. The trend matters, not daily noise.' },
  bp: { label: 'Blood pressure', unit: 'mmHg', chart: 'bp' },
  heart_rate: { label: 'Resting heart rate', unit: 'bpm', chart: 'trend', window: 30, baseline: true, hint2: USUAL_RANGE_HINT },
  hrv: { label: 'Heart rate variability', unit: 'ms', chart: 'trend', window: 30, baseline: true, hint2: USUAL_RANGE_HINT },
  hrv_rmssd: {
    label: 'Heart rate variability (beat to beat)',
    unit: 'ms',
    chart: 'trend',
    window: 30,
    baseline: true,
    imported: true,
    hint: 'Android and Whoop measure this from the gap between one beat and the next. Apple Watch measures it another way, so its numbers are shown on their own.',
    hint2: USUAL_RANGE_HINT,
  },
  sleep: { label: 'Sleep', unit: 'h', chart: 'bars', step: '0.1' },
  sleep_deep: { label: 'Deep sleep', unit: 'h', chart: 'bars', imported: true, hint: STAGES_HINT },
  sleep_rem: { label: 'REM sleep', unit: 'h', chart: 'bars', imported: true, hint: STAGES_HINT },
  sleep_light: { label: 'Light sleep', unit: 'h', chart: 'bars', imported: true, hint: STAGES_HINT },
  sleep_awake: { label: 'Awake in bed', unit: 'h', chart: 'bars', imported: true, hint: 'Time awake between first falling asleep and getting up, as the band worked it out.' },
  sleep_disturbances: { label: 'Wake-ups in the night', unit: '', chart: 'trend', window: 30, imported: true, hint: 'How many times the band saw sleep broken, however briefly.' },
  sleep_need: {
    label: 'Whoop sleep need',
    unit: 'h',
    chart: 'trend',
    window: 30,
    imported: true,
    hint: OWN_SCORE_HINT,
    hint2: 'Whoop’s estimate of the sleep that night called for: the usual need, plus sleep owed and the day’s strain, less any naps.',
  },
  sleep_consistency: { label: 'Whoop sleep consistency', unit: '%', chart: 'trend', window: 30, imported: true, hint: OWN_SCORE_HINT, hint2: 'How close the times of going to sleep and waking were to the days before.' },
  steps: { label: 'Steps', unit: 'steps', chart: 'bars', step: '1' },
  energy: { label: 'Energy burned', unit: 'kcal', chart: 'bars', imported: true, hint: 'The whole day’s, resting included, as the band estimated it from heart rate. An estimate like this can be off by a fair margin.' },
  waist: { label: 'Waist', unit: 'cm', chart: 'trend', window: 30, step: '0.5' },
  height: { label: 'Height', unit: 'cm', chart: 'trend', window: 365, step: '0.5' },
  body_fat: { label: 'Body fat', unit: '%', chart: 'trend', window: 30, step: '0.1', hint: 'Scales estimate this, and two scales can differ by several points. The trend on one scale matters more than the number.' },
  muscle_mass: { label: 'Muscle mass', unit: 'kg', chart: 'trend', window: 30, imported: true, hint: SCALE_HINT },
  body_water: { label: 'Body water', unit: '%', chart: 'trend', window: 30, imported: true, hint: SCALE_HINT },
  bone_mass: { label: 'Bone mass', unit: 'kg', chart: 'trend', window: 30, imported: true, hint: SCALE_HINT, hint2: 'This isn’t bone density: it can’t show thinning bones.' },
  protein: { label: 'Protein', unit: '%', chart: 'trend', window: 30, imported: true, hint: SCALE_HINT },
  visceral_fat: { label: 'Visceral fat', unit: '', chart: 'trend', window: 30, imported: true, hint: SCALE_HINT, hint2: 'The scale’s own rating of fat around the organs, not a measurement.' },
  bmr: { label: 'BMR', unit: 'kcal', chart: 'trend', window: 30, imported: true, hint: 'Energy the body uses a day at rest, worked out by the scale from weight, height, age and its body fat estimate.' },
  metabolic_age: { label: 'Metabolic age', unit: 'years', chart: 'trend', window: 90, imported: true, hint: 'The scale’s own score, comparing its BMR estimate with others of each age. It isn’t a medical measure.' },
  glucose_home: { label: 'Home glucose', unit: 'mg/dL', chart: 'trend', window: 7, step: '1' },
  temperature: { label: 'Temperature', unit: '°C', chart: 'trend', window: 3, step: '0.1' },
  spo2: { label: 'Oxygen (SpO₂)', unit: '%', chart: 'trend', window: 7, step: '1' },
  respiratory_rate: { label: 'Breathing rate', unit: 'breaths/min', chart: 'trend', window: 30, step: '0.1', hint: 'Breaths a minute, as a watch or band measured them while asleep.' },
  skin_temp: { label: 'Skin temperature', unit: '°C', chart: 'trend', window: 30, imported: true, hint: 'From a band on the wrist. Skin is cooler than the inside of the body, so this can’t show a fever.' },
  sleep_efficiency: { label: 'Sleep efficiency', unit: '%', chart: 'trend', window: 30, imported: true, hint: 'Of the time in bed, how much was asleep, as the device worked it out.' },
  sleep_performance: { label: 'Whoop sleep performance', unit: '%', chart: 'trend', window: 30, imported: true, hint: OWN_SCORE_HINT },
  whoop_recovery: { label: 'Whoop recovery', unit: '%', chart: 'trend', window: 30, imported: true, hint: OWN_SCORE_HINT },
  whoop_strain: { label: 'Whoop strain', unit: '', chart: 'trend', window: 30, imported: true, hint: OWN_SCORE_HINT, hint2: 'It runs from 0 to 21.' },
  max_heart_rate: { label: 'Max heart rate', unit: 'bpm', chart: 'trend', window: 365, imported: true, hint: 'Whoop’s estimate of the highest your heart can beat. Its heart-rate zones are counted from it.' },
};
const ORDER = Object.keys(METRICS) as Metric[];
const ADDABLE = ORDER.filter((m) => !METRICS[m].imported);

/** Where a reading came from, in words. */
const SOURCES: Record<string, string> = {
  smart: 'Hospital record',
  apple: 'Apple Health',
  health_connect: 'Health Connect',
  whoop: 'Whoop',
  wyze: 'Wyze',
  abha: 'ABHA record',
  record: 'health record',
  zip: 'health record',
  folder: 'health record',
};

type Range = '30' | '90' | '365' | 'all';

/** Where one reading came from, as a person would say it: the connection by name, the export, or who typed it in. */
function readingFrom(v: Vital, t: (s: string, vars?: Record<string, string>) => string): string {
  if (!v.source || v.source === 'manual') return v.origin ? t('Typed in by {name}', { name: v.origin }) : t('Typed in');
  const kind = SOURCES[v.source] ? t(SOURCES[v.source]) : v.source;
  if (!v.origin || v.origin === SOURCES[v.source]) return kind; // an ABHA record is named for its kind
  // A connection's name says it all ("Example Health", "Wyze scale"); a file says which kind of export it was.
  return ['smart', 'whoop', 'wyze'].includes(v.source) ? v.origin : `${kind} · ${v.origin}`;
}

const showValue = (v: Vital) => (v.metric === 'bp' ? `${fmtNum(v.value, 0)}/${fmtNum(v.value2, 0)}` : fmtNum(v.value));

type NewVital = { metric: Metric; value: number; value2: number | null; unit: string; at: string; context: VitalContext | null };

/** One optional note about a reading. Choices toggle: pressing the chosen one again takes it back. */
function ContextInput({ field, form, set }: { field: ContextField; form: VitalContext; set: (key: string, value: string | boolean) => void }) {
  const { t } = useI18n();
  if (!fieldApplies(field, form)) return null;
  if (field.kind === 'flag') {
    return (
      <label className="check">
        <input type="checkbox" checked={!!form[field.key]} onChange={(e) => set(field.key, e.target.checked)} />
        {t(field.label)}
      </label>
    );
  }
  if (field.kind === 'number') {
    return (
      <div className="row" style={{ alignItems: 'flex-end', gap: 8 }}>
        <Field label={t(field.label)} className="grow">
          <input className="input" inputMode="numeric" type="number" value={String(form[field.key] ?? '')} onChange={(e) => set(field.key, e.target.value)} />
        </Field>
        <span className="unit" style={{ paddingBottom: 12 }}>
          {field.unit}
        </span>
      </div>
    );
  }
  return (
    <div className="stack" style={{ gap: 6 }} role="group" aria-label={t(field.label)}>
      <span className="label">{t(field.label)}</span>
      <div className="row-wrap" style={{ gap: 6 }}>
        {field.choices.map((c) => (
          <button key={c.value} type="button" className="filter-chip" aria-pressed={form[field.key] === c.value} onClick={() => set(field.key, form[field.key] === c.value ? '' : c.value)}>
            {t(c.label)}
          </button>
        ))}
      </div>
    </div>
  );
}

function AddVitalDialog({
  open,
  onClose,
  metric,
  setMetric,
  last,
  remembered,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  metric: Metric;
  setMetric: (m: Metric) => void;
  last: Vital | undefined;
  remembered: VitalContext;
  onSave: (body: NewVital) => Promise<unknown>;
}) {
  const def = METRICS[metric];
  const [value, setValue] = useState('');
  const [value2, setValue2] = useState('');
  const [unit, setUnit] = useState(def.unit);
  const [at, setAt] = useState(localDateTimeValue());
  const [form, setForm] = useState<VitalContext>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t, lang, relDay } = useI18n();
  const context = CONTEXT[metric];
  useEffect(() => {
    if (!open) return;
    setValue(last ? String(last.value) : '');
    setValue2(last?.value2 != null ? String(last.value2) : '');
    setUnit(last?.unit ?? def.unit);
    setAt(localDateTimeValue());
    setForm(remembered);
    setErr(null);
  }, [open, metric, last, def.unit, remembered]);
  const setField = (key: string, val: string | boolean) => setForm((f) => ({ ...f, [key]: val }));
  const submit = async () => {
    const problem = readingProblem(metric, value, value2, at, t);
    if (problem) return setErr(new Error(problem));
    setBusy(true);
    try {
      await onSave({
        metric,
        value: Number(value),
        value2: metric === 'bp' ? Number(value2) : null,
        unit,
        at: new Date(at).toISOString(),
        context: contextToSave(metric, form, t),
      });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('Add {what}', { what: lang === 'en' ? def.label.toLowerCase() : t(def.label) })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <Field label={t('What')}>
          <select className="select" value={metric} onChange={(e) => setMetric(e.target.value as Metric)}>
            {ADDABLE.map((m) => (
              <option key={m} value={m}>
                {t(METRICS[m].label)}
              </option>
            ))}
          </select>
        </Field>
        {metric === 'bp' ? (
          <div className="bp-inputs">
            <Field label={t('Systolic (top)')}>
              <input className="input big-num" inputMode="numeric" type="number" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
            </Field>
            <span className="bp-slash" aria-hidden="true">
              /
            </span>
            <Field label={t('Diastolic (bottom)')}>
              <input className="input big-num" inputMode="numeric" type="number" value={value2} onChange={(e) => setValue2(e.target.value)} />
            </Field>
            <span className="unit">mmHg</span>
          </div>
        ) : (
          <div className="row" style={{ alignItems: 'flex-end', gap: 8 }}>
            <Field label={t(def.label)} className="grow">
              <input
                className="input big-num"
                inputMode="decimal"
                type="number"
                step={def.step ?? 'any'}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                autoFocus
              />
            </Field>
            {metric === 'weight' ? (
              <select className="select" style={{ width: 90 }} value={unit} onChange={(e) => setUnit(e.target.value)} aria-label={t('Unit')}>
                <option value="kg">kg</option>
                <option value="lb">lb</option>
              </select>
            ) : (
              <span className="unit" style={{ paddingBottom: 12 }}>
                {unit}
              </span>
            )}
          </div>
        )}
        {last && <p className="hint">{t('Last: {value}, {when}.', { value: `${showValue(last)} ${last.unit}`, when: relDay(last.at.slice(0, 10)) })}</p>}
        <Field label={t('When it was taken')}>
          <input type="datetime-local" className="input" value={at} max={localDateTimeValue()} onChange={(e) => setAt(e.target.value)} />
        </Field>
        {context?.shown.map((f) => <ContextInput key={f.key} field={f} form={form} set={setField} />)}
        {context?.more && (
          <details key={metric} className="disclosure" open={Object.keys(remembered).length > 0}>
            <summary>{t('More details')}</summary>
            <div className="stack" style={{ marginTop: 12 }}>
              {context.more.map((f) => <ContextInput key={f.key} field={f} form={form} set={setField} />)}
            </div>
          </details>
        )}
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

function JournalDialog({ open, onClose, onSave }: { open: boolean; onClose: () => void; onSave: (b: Partial<JournalEntry> & { text: string }) => Promise<unknown> }) {
  const [text, setText] = useState('');
  const [severity, setSeverity] = useState('');
  const [tags, setTags] = useState('');
  const [sensitive, setSensitive] = useState(false);
  const [at, setAt] = useState(localDateTimeValue());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t } = useI18n();
  useEffect(() => {
    if (open) {
      setText('');
      setSeverity('');
      setTags('');
      setSensitive(false);
      setAt(localDateTimeValue());
      setErr(null);
    }
  }, [open]);
  const submit = async () => {
    if (!text.trim()) return setErr(new Error(t('Write a few words about it.')));
    setBusy(true);
    try {
      await onSave({
        text: text.trim(),
        severity: severity ? Number(severity) : null,
        tags: tags.split(',').map((t) => t.trim()).filter(Boolean),
        sensitive,
        at: new Date(at).toISOString(),
      });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('Note a symptom')}
      description={t('Notes show up on the visit prep sheet, so the doctor hears about them.')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Save note')}
          </Button>
        </>
      }
    >
      <Field label={t('What happened')}>
        <textarea className="textarea" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Headache since lunch, took paracetamol')} autoFocus />
      </Field>
      <div className="form-grid">
        <Field label={t('How bad, 1 to 10')} hint={t('Optional')}>
          <select className="select" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">{t('Not rated')}</option>
            {Array.from({ length: 10 }, (_, i) => (
              <option key={i + 1} value={i + 1}>
                {i + 1}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('When')}>
          <input type="datetime-local" className="input" value={at} onChange={(e) => setAt(e.target.value)} />
        </Field>
      </div>
      <Field label={t('Tags')} hint={t('Separate with commas, for example headache, sleep')}>
        <input className="input" value={tags} onChange={(e) => setTags(e.target.value)} />
      </Field>
      <Switch
        checked={sensitive}
        onChange={setSensitive}
        label={t('Private')}
        hint={t('Hidden from caregivers and viewers unless the record’s owner shares sensitive notes.')}
      />
      <FormError error={err} />
    </Dialog>
  );
}

export default function Body() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, tn, lang, dateShort, dateTime } = useI18n();
  useDocumentTitle(`${t('Body')} · ${person.name}`);
  const vitals = useVitals(pid);
  const journal = useJournal(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [range, setRange] = useState<Range>('90');
  const all = vitals.data?.vitals ?? [];
  const byMetric = useMemo(() => {
    const m = new Map<Metric, Vital[]>();
    for (const v of all) m.set(v.metric, [...(m.get(v.metric) ?? []), v]);
    return m;
  }, [all]);
  const present = ORDER.filter((m) => byMetric.has(m));
  const [metric, setMetric] = useState<Metric | null>(null);
  const [kindOf, setKindOf] = useState<Partial<Record<Metric, string>>>({});
  const [fromOf, setFromOf] = useState<Partial<Record<Metric, string>>>({});
  const current: Metric = metric && present.includes(metric) ? metric : (present[0] ?? 'weight');
  const def = METRICS[current];
  useAskContext({
    label: t(def.label),
    context: `vitals:${current}`,
    placeholder: t("Ask about {name}'s {what}…", { name: person.name, what: lang === 'en' ? def.label.toLowerCase() : t(def.label) }),
  });

  const add = params.get('add');
  const [addMetric, setAddMetric] = useState<Metric>('weight');
  useEffect(() => {
    if (add === 'weight' || add === 'bp') setAddMetric(add);
  }, [add]);
  const openAdd = (m: Metric) => {
    setAddMetric(m);
    setParams({ add: m === 'bp' ? 'bp' : m === 'weight' ? 'weight' : 'vital' }, { replace: true });
  };
  const closeAdd = () => {
    const p = new URLSearchParams(params);
    p.delete('add');
    setParams(p, { replace: true });
  };

  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.vitals(pid) });
    qc.invalidateQueries({ queryKey: keys.calculators(pid) });
    qc.invalidateQueries({ queryKey: ['prep', pid] });
  };
  const remembered = useMemo(() => rememberedContext(addMetric, byMetric.get(addMetric) ?? []), [addMetric, byMetric]);
  const saveVital = async (b: NewVital) => {
    await api.post(`/people/${pid}/vitals`, b);
    refresh();
    setMetric(b.metric);
    toast.show(t('{what} saved', { what: t(METRICS[b.metric].label) }));
  };
  const delVital = async (v: Vital) => {
    const prev = qc.getQueryData<{ vitals: Vital[] }>(keys.vitals(pid));
    qc.setQueryData<{ vitals: Vital[] }>(keys.vitals(pid), (d) => (d ? { vitals: d.vitals.filter((x) => x.id !== v.id) } : d));
    try {
      await api.del(`/people/${pid}/vitals/${v.id}`);
      refresh();
      toast.show(t('Reading removed'));
    } catch (e) {
      qc.setQueryData(keys.vitals(pid), prev);
      toast.error(errorMessage(e));
    }
  };
  const saveJournal = async (b: Partial<JournalEntry> & { text: string }) => {
    await api.post(`/people/${pid}/journal`, b);
    qc.invalidateQueries({ queryKey: keys.journal(pid) });
    qc.invalidateQueries({ queryKey: keys.timeline(pid) });
    toast.show(t('Note saved'));
  };
  const delJournal = async (e: JournalEntry) => {
    const prev = qc.getQueryData<{ entries: JournalEntry[] }>(keys.journal(pid));
    qc.setQueryData<{ entries: JournalEntry[] }>(keys.journal(pid), (d) => (d ? { entries: d.entries.filter((x) => x.id !== e.id) } : d));
    try {
      await api.del(`/people/${pid}/journal/${e.id}`);
      qc.invalidateQueries({ queryKey: keys.timeline(pid) });
    } catch (err) {
      qc.setQueryData(keys.journal(pid), prev);
      toast.error(errorMessage(err));
    }
  };

  if (vitals.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (vitals.error) return <div className="main-inner"><ErrorState error={vitals.error} retry={() => vitals.refetch()} /></div>;

  const everyReading = byMetric.get(current) ?? [];
  const kinds = compareOptions(current, everyReading);
  const kind = kinds.some((k) => k.value === kindOf[current]) ? kindOf[current]! : 'all';
  const ofKind = kind === 'all' ? everyReading : everyReading.filter((v) => matchesKind(current, v, kind));
  const fromCounts = new Map<string, number>();
  for (const v of ofKind) fromCounts.set(readingFrom(v, t), (fromCounts.get(readingFrom(v, t)) ?? 0) + 1);
  const froms = [...fromCounts.entries()].sort((a, b) => b[1] - a[1]);
  const from = froms.some(([f]) => f === fromOf[current]) ? fromOf[current]! : 'all';
  const series = from === 'all' ? ofKind : ofKind.filter((v) => readingFrom(v, t) === from);
  const days = range === 'all' ? undefined : Number(range);
  const inRange = days ? series.filter((v) => new Date(v.at).getTime() >= Date.now() - days * 86_400_000) : series;
  const recent = [...series].reverse().slice(0, 8);
  const entries = journal.data?.entries ?? [];
  const chartUnit = everyReading[everyReading.length - 1]?.unit ?? def.unit;
  const cantDraw = def.chart === 'trend' ? inRange.filter((v) => inUnit(v.metric, v.value, v.unit, chartUnit) == null).length : 0;
  const wholeBp = inRange.filter((v) => v.value2 != null); // both numbers, as on the chart
  const sleepLine = current === 'sleep' && (ageFrom(person.birth_date) ?? 0) >= 18;

  return (
    <div className="main-inner body-page">
      <PageHeader
        title={t('Body')}
        sub={t("{name}'s weight, blood pressure and other readings", { name: person.name })}
        actions={
          <>
            {canEdit && (
              <>
              <Button icon="scale" onClick={() => openAdd('weight')}>
                {t('Weight')}
              </Button>
              <Button icon="heart" onClick={() => openAdd('bp')}>
                {t('Blood pressure')}
              </Button>
              <Button variant="primary" icon="plus" onClick={() => openAdd(METRICS[current].imported ? 'weight' : current)}>
                {t('Add reading')}
              </Button>
              </>
            )}
            <Link to={to(`labs/compare?x=vital:${current}`)} className="btn btn-ghost">
              {t('Compare two readings')}
            </Link>
          </>
        }
      />

      <HowYouveBeen />

      <CycleCard />
      {present.length === 0 ? (
        <EmptyState
          title={t('No readings yet')}
          icon="scale"
          action={
            canEdit ? (
              <Button variant="primary" icon="plus" onClick={() => openAdd('weight')}>
                {t('Add today’s weight')}
              </Button>
            ) : undefined
          }
        >
          {t('Weight and home blood pressure take three taps to add. The charts show the trend, not daily noise, and the visit prep sheet includes them.')}
        </EmptyState>
      ) : (
        <>
          <div className="vital-cards" role="group" aria-label={t('Choose a reading to chart')}>
            {present.map((m) => {
              const vs = byMetric.get(m)!;
              const last = vs[vs.length - 1];
              const d = METRICS[m];
              return (
                <button
                  key={m}
                  type="button"
                  aria-pressed={m === current}
                  className="vital-card"
                  onClick={() => setMetric(m)}
                >
                  <span className="small muted">{t(d.label)}</span>
                  <span className="vital-value num">
                    {showValue(last)} <span className="unit">{last.unit}</span>
                  </span>
                  <span className="xs muted">
                    {dateShort(last.at.slice(0, 10))} · {tn(vs.length, '1 reading', '{n} readings')}
                  </span>
                </button>
              );
            })}
          </div>

          <section className="card card-pad stack" aria-labelledby="vchart">
            <div className="spread">
              <h2 id="vchart">{t(def.label)}</h2>
              <Segmented<Range>
                label={t('Time range')}
                value={range}
                onChange={setRange}
                options={[
                  { value: '30', label: t('30d') },
                  { value: '90', label: t('90d') },
                  { value: '365', label: t('1Y') },
                  { value: 'all', label: t('All') },
                ]}
              />
            </div>
            {kinds.length > 0 && (
              <div className="row-wrap" style={{ gap: 6 }} role="group" aria-label={t('Show which readings')}>
                {[{ value: 'all', label: 'All readings' }, ...kinds].map((k) => (
                  <button key={k.value} type="button" className="filter-chip" aria-pressed={kind === k.value} onClick={() => setKindOf((s) => ({ ...s, [current]: k.value }))}>
                    {t(k.label)}
                  </button>
                ))}
              </div>
            )}
            {froms.length > 1 && (
              <div className="row-wrap" style={{ gap: 6 }} role="group" aria-label={t('Where they came from')}>
                <span className="small muted">{t('Came from')}</span>
                {[['all', ofKind.length] as [string, number], ...froms].map(([f, n]) => (
                  <button key={f} type="button" className="filter-chip" aria-pressed={from === f} onClick={() => setFromOf((s) => ({ ...s, [current]: f }))}>
                    {f === 'all' ? t('Everywhere') : f} <span className="muted num">{n}</span>
                  </button>
                ))}
              </div>
            )}
            {inRange.length === 0 ? (
              <p className="muted">
                {t('No {what} readings in this period.', { what: lang === 'en' ? def.label.toLowerCase() : t(def.label) })}{' '}
                <button type="button" className="btn-link" onClick={() => setRange('all')}>
                  {t('Show all')}
                </button>
              </p>
            ) : def.chart === 'bp' ? (
              <BPChart vitals={inRange} />
            ) : def.chart === 'bars' ? (
              <BarsChart vitals={inRange} unit={def.unit} label={def.label} target={sleepLine ? ADULT_SLEEP_HOURS : undefined} />
            ) : (
              <TrendChart vitals={series} days={days} unit={chartUnit} label={def.label} window={def.window} baseline={def.baseline} />
            )}
            {(def.hint || def.hint2) && (
              <p className="small muted">
                {[def.hint, def.hint2]
                  .filter((h): h is string => !!h)
                  .map((h) => t(h))
                  .join(' ')}
              </p>
            )}
            {sleepLine && <p className="small muted">{t('The line marks {n} hours, the least the CDC recommends for adults.', { n: ADULT_SLEEP_HOURS })}</p>}
            {cantDraw > 0 && (
              <p className="small muted">
                {tn(
                  cantDraw,
                  '1 reading in a unit TabberHealth can’t convert to {unit} isn’t on this chart.',
                  '{n} readings in a unit TabberHealth can’t convert to {unit} aren’t on this chart.',
                  { unit: chartUnit },
                )}
              </p>
            )}
            {current === 'bp' && wholeBp.length > 0 && (
              <p className="small muted num">
                {tn(wholeBp.length, 'Average of 1 reading: {avg} mmHg', 'Average of {n} readings: {avg} mmHg', {
                  avg: `${Math.round(wholeBp.reduce((s, v) => s + v.value, 0) / wholeBp.length)}/${Math.round(wholeBp.reduce((s, v) => s + (v.value2 as number), 0) / wholeBp.length)}`,
                })}
              </p>
            )}
          </section>

          <section className="card card-pad stack" aria-labelledby="recent">
            <h2 id="recent">{t('Recent readings')}</h2>
            <ul className="list">
              {recent.map((v) => (
                <li key={v.id} className="reading-row">
                  <span className="strong num">
                    {showValue(v)} <span className="unit">{v.unit}</span>
                  </span>
                  <span className="grow small muted">
                    {dateTime(v.at)} · {readingFrom(v, t)}
                    {contextWords(v, t).map((w) => ` · ${w}`)}
                  </span>
                  {canEdit && <IconButton icon="trash" label={t('Remove reading from {date}', { date: dateTime(v.at) })} onClick={() => delVital(v)} />}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="stack" aria-labelledby="journal">
        <div className="section-head">
          <h2 id="journal">{t('Journal')}</h2>
          {canEdit && (
            <Button size="sm" icon="edit" onClick={() => setParams({ add: 'journal' }, { replace: true })}>
              {t('Note a symptom')}
            </Button>
          )}
        </div>
        {journal.isLoading ? null : entries.length === 0 ? (
          <EmptyState
            title={t('Nothing noted yet')}
            icon="edit"
            action={
              canEdit ? (
                <Button onClick={() => setParams({ add: 'journal' }, { replace: true })} icon="plus">
                  {t('Note a symptom')}
                </Button>
              ) : undefined
            }
          >
            {t('Jot down symptoms as they happen: “night leg cramps”, “dizzy after standing”. They’re summarised on the next visit’s prep sheet.')}
          </EmptyState>
        ) : (
          <ul className="card list journal-list">
            {entries.slice(0, 30).map((e) => (
              <li key={e.id} className="journal-row">
                <div className="grow stack" style={{ gap: 4 }}>
                  <span>{e.text}</span>
                  <span className="row-wrap" style={{ gap: 6 }}>
                    <span className="xs muted">{dateTime(e.at)}</span>
                    {e.severity != null && <Chip tone="outline">{e.severity}/10</Chip>}
                    {e.tags.map((t) => (
                      <Chip key={t}>{t}</Chip>
                    ))}
                    {e.sensitive && <Chip tone="accent">{t('Private')}</Chip>}
                  </span>
                </div>
                {canEdit && <IconButton icon="trash" label={t('Delete note')} onClick={() => delJournal(e)} />}

              </li>
            ))}
          </ul>
        )}
      </section>

      <AddVitalDialog
        open={canEdit && (add === 'weight' || add === 'bp' || add === 'vital')}
        onClose={closeAdd}
        metric={addMetric}
        setMetric={setAddMetric}
        last={byMetric.get(addMetric)?.slice(-1)[0]}
        remembered={remembered}
        onSave={saveVital}
      />
      <JournalDialog open={canEdit && add === 'journal'} onClose={closeAdd} onSave={saveJournal} />
    </div>
  );
}
