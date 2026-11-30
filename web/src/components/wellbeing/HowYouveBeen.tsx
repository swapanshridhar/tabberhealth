import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { useWellbeing } from '@/api/hooks';
import type { Pattern } from '@/api/types';
import { Button, Segmented, Skeleton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { SupportNote } from './Support';
import { SERIES, WellbeingChart, type Series } from './WellbeingChart';
import './wellbeing.css';

const RANGES = [
  { value: '30', label: '30 days' },
  { value: '90', label: '3 months' },
  { value: '180', label: '6 months' },
  { value: '365', label: 'A year' },
] as const;

/** "How you've been": the graph, the pattern notes with questions for the doctor, and a day-by-day list. */
export function HowYouveBeen() {
  const { person, canEdit } = usePerson();
  const self = person.role === 'self';
  const [days, setDays] = useState<'30' | '90' | '180' | '365'>('90');
  const [shown, setShown] = useState<Series[]>(['feeling', 'energy', 'sleep']);
  const [wearable, setWearable] = useState<'none' | 'steps' | 'sleep'>('none');
  const q = useWellbeing(person.id, Number(days));
  const w = q.data;
  const { t, date } = useI18n();
  const toggle = (k: Series) => setShown(shown.includes(k) ? shown.filter((x) => x !== k) : [...shown, k]);
  const trend = { better: 'better', worse: 'worse', steady: 'about the same' } as const;
  return (
    <section className="card card-pad stack" aria-labelledby="hyb">
      <div className="spread">
        <h2 id="hyb">{self ? t('How you’ve been') : t('How {name} has been', { name: person.name })}</h2>
        <Segmented size="sm" label={t('Time range')} value={days} onChange={setDays} options={RANGES.map((r) => ({ value: r.value, label: t(r.label) }))} />
      </div>
      {!w ? (
        <Skeleton h={260} />
      ) : (
        <>
          {w.support && <SupportNote self={self} name={person.name} />}
          <div className="row-wrap wb-legend" role="group" aria-label={t('Lines to show')}>
            {SERIES.filter((s) => s.key !== 'mood' || w.can_mood).map((s) => (
              <button key={s.key} type="button" className={`wb-key ${shown.includes(s.key) ? 'is-on' : ''}`} aria-pressed={shown.includes(s.key)} onClick={() => toggle(s.key)}>
                <span className="wb-swatch" style={{ background: s.color }} aria-hidden="true" />
                {t(s.label)}
              </button>
            ))}
            {(w.wearables.steps.length > 0 || w.wearables.sleep.length > 0) && (
              <select className="select input-sm" value={wearable} onChange={(e) => setWearable(e.target.value as typeof wearable)} aria-label={t('From a phone or watch')}>
                <option value="none">{t('Phone or watch: off')}</option>
                {w.wearables.steps.length > 0 && <option value="steps">{t('Steps')}</option>}
                {w.wearables.sleep.length > 0 && <option value="sleep">{t('Hours of sleep')}</option>}
              </select>
            )}
          </div>
          <WellbeingChart w={w} shown={shown} wearable={wearable} />
          <p className="xs muted">
            {t(
              'Scores are 1 (bad) to 5 (good). Lines are 7-day averages and faint dots single days. In the symptoms lane, a dot is a day with symptoms or pain; triangles are lab tests; bars below are medicines.',
            )}
          </p>
          {w.summary.checkins > 0 && (
            <p className="small">
              {t('Last 30 days: {n} check-ins, feeling {feeling}/5 on average, {trend} over the month', {
                n: w.summary.checkins,
                feeling: w.summary.feeling ?? '—',
                trend: w.summary.trend ? t(trend[w.summary.trend]) : '',
              })}
              {w.summary.symptoms?.length
                ? `. ${t('Most often: {list}', { list: w.summary.symptoms.map((s) => t('{name} ({n} days)', { name: t(s.name), n: s.days })).join(', ') })}`
                : ''}
              .
            </p>
          )}
          {w.patterns.length > 0 && <Patterns patterns={w.patterns} canEdit={canEdit} />}
          {w.series.length > 0 && (
            <details className="disclosure">
              <summary>{t('Day by day')}</summary>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">{t('Day')}</th>
                      <th scope="col" className="num">
                        {t('Feeling')}
                      </th>
                      <th scope="col" className="num">
                        {t('Energy')}
                      </th>
                      <th scope="col" className="num">
                        {t('Sleep')}
                      </th>
                      {w.can_mood && (
                        <th scope="col" className="num">
                          {t('Mood')}
                        </th>
                      )}
                      <th scope="col" className="num">
                        {t('Pain')}
                      </th>
                      <th scope="col">{t('Symptoms')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...w.series].reverse().map((d) => (
                      <tr key={d.day}>
                        <th scope="row">{date(d.day)}</th>
                        <td className="num">{d.feeling ?? '—'}</td>
                        <td className="num">{d.energy ?? '—'}</td>
                        <td className="num">{d.sleep ?? '—'}</td>
                        {w.can_mood && <td className="num">{d.mood ?? '—'}</td>}
                        <td className="num">{d.pain ?? '—'}</td>
                        <td>{d.symptoms.map((s) => t(s)).join(', ') || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}
    </section>
  );
}

/** Observations from the check-ins, each with a question to take to the doctor. Never a diagnosis. */
export function Patterns({ patterns, canEdit }: { patterns: Pattern[]; canEdit: boolean }) {
  const { person } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const [added, setAdded] = useState<string[]>([]);
  const { t } = useI18n();
  const add = async (p: Pattern) => {
    try {
      await api.post(`/people/${person.id}/questions`, { text: p.question, source: 'Patterns' });
      setAdded([...added, p.kind + p.text]);
      qc.invalidateQueries({ queryKey: ['questions', person.id] });
      toast.show(t('Added to questions for the doctor'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <div className="stack-sm">
      <span className="label">{t('Worth asking about')}</span>
      <ul className="pattern-list">
        {patterns.map((p) => (
          <li key={p.kind + p.text}>
            <span>{p.text}</span>
            {canEdit && (
              <Button size="sm" variant="ghost" icon={added.includes(p.kind + p.text) ? 'check' : 'plus'} disabled={added.includes(p.kind + p.text)} onClick={() => add(p)}>
                {added.includes(p.kind + p.text) ? t('In questions') : t('Add to questions for the doctor')}
              </Button>
            )}
          </li>
        ))}
      </ul>
      <p className="xs muted">{t('These are things the check-ins show happening together. Patterns can be coincidence; a doctor can tell what matters.')}</p>

    </div>
  );
}
