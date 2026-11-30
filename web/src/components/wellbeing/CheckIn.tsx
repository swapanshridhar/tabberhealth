import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import type { CheckIn } from '@/api/types';
import { Button } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { SupportNote } from './Support';
import { useI18n } from '@/lib/i18n';
import './wellbeing.css';

export const FACES = [
  { v: 1, face: '😣', label: 'Bad' },
  { v: 2, face: '🙁', label: 'Not good' },
  { v: 3, face: '😐', label: 'Okay' },
  { v: 4, face: '🙂', label: 'Good' },
  { v: 5, face: '😄', label: 'Great' },
] as const;

const SCALES = {
  energy: ['Exhausted', 'Low', 'Okay', 'Good', 'Full of energy'],
  sleep: ['Very poor', 'Poor', 'Okay', 'Good', 'Very good'],
  mood: ['Very low', 'Low', 'Okay', 'Good', 'Very good'],
} as const;
const PAIN = ['None', 'Mild', 'Moderate', 'Bad', 'Severe'];

export const COMMON = ['tiredness', 'headache', 'dizziness', 'muscle cramps', 'breathlessness', 'low appetite', 'nausea', 'joint pain', 'poor sleep', 'anxiety'];

/**
 * "How are you today?" A face and Save is enough. Picking a face opens energy,
 * sleep, pain, mood, symptoms and a note straight away, all optional, so
 * there's no extra tap to reach them. Simple mode shows the faces alone.
 */
export function CheckInCard({ today, choices, simple, canMood }: { today: CheckIn[]; choices?: string[]; simple?: boolean; canMood: boolean }) {
  const { person, canEdit } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const self = person.role === 'self';
  const [feeling, setFeeling] = useState<number | null>(null);
  const [v, setV] = useState<{ energy?: number; sleep?: number; pain?: number; mood?: number }>({});
  const [symptoms, setSymptoms] = useState<Record<string, number>>({});
  const [custom, setCustom] = useState('');
  const [note, setNote] = useState('');
  const [privateNote, setPrivateNote] = useState(false);
  const [askDoctor, setAskDoctor] = useState(false);
  const [busy, setBusy] = useState(false);
  const [support, setSupport] = useState(false);
  const [again, setAgain] = useState(false);
  const { t } = useI18n();
  if (!canEdit) return null;
  const last = today[0];
  const q = self ? t('How are you today?') : t('How is {name} today?', { name: person.name });

  const reset = () => {
    setFeeling(null);
    setV({});
    setSymptoms({});
    setNote('');
    setAskDoctor(false);
    setPrivateNote(false);
    setAgain(false);
  };
  const save = async (f = feeling) => {
    if (!f) return;
    setBusy(true);
    try {
      const out = await api.post<{ checkin: CheckIn; support: boolean }>(`/people/${person.id}/checkins`, {
        feeling: f,
        ...v,
        symptoms: Object.entries(symptoms).map(([name, severity]) => ({ name, severity })),
        note: note.trim() || null,
        note_private: privateNote,
        ask_doctor: askDoctor && !!note.trim(),
        day: isoDay(),
      });
      setSupport(out.support);
      reset();
      qc.invalidateQueries({ queryKey: ['checkins', person.id] });
      qc.invalidateQueries({ queryKey: ['wellbeing', person.id] });
      qc.invalidateQueries({ queryKey: ['questions', person.id] });
      toast.show(askDoctor && note.trim() ? t('Saved, and added to questions for the doctor') : t('Saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (support) return <SupportNote self={self} name={person.name} onClose={() => setSupport(false)} />;

  if (last && !again) {
    const f = FACES[last.feeling - 1];
    return (
      <section className="card card-pad checkin-done" aria-label={q}>
        <span className="checkin-face" aria-hidden="true">
          {f.face}
        </span>
        <div className="grow stack-sm" style={{ gap: 2 }}>
          <strong>{t('Today: {feeling}', { feeling: t(f.label).toLowerCase() })}</strong>
          <span className="small muted">
            {[last.symptoms.map((s) => t(s.name)).join(', '), last.note && !last.note_private ? `“${last.note}”` : ''].filter(Boolean).join(' · ') ||
              t('Checked in')}
          </span>
        </div>
        <Button size="sm" variant="ghost" onClick={() => setAgain(true)}>
          {t('Add another')}
        </Button>
      </section>
    );
  }

  const faces = (
    <div className="faces" role="radiogroup" aria-label={q}>
      {FACES.map((x) => (
        <button
          key={x.v}
          type="button"
          role="radio"
          aria-checked={feeling === x.v}
          className={`face ${feeling === x.v ? 'is-on' : ''}`}
          onClick={() => (simple ? void save(x.v) : setFeeling(x.v))}
          disabled={busy}
        >
          <span aria-hidden="true">{x.face}</span>
          <span className="face-label">{t(x.label)}</span>
        </button>
      ))}
    </div>
  );

  if (simple) {
    return (
      <section className="simple-card checkin-simple" aria-label={q}>
        <h2>{q}</h2>
        {faces}
      </section>
    );
  }

  return (
    <section className="card card-pad stack checkin" aria-labelledby="checkin-q">
      <div className="spread">
        <h2 id="checkin-q" className="section-title">
          {q}
        </h2>
        <span className="xs muted">{self ? t('A few taps. Only you see it.') : t('A few taps. Only those who look after this record see it.')}</span>
      </div>
      {faces}
      {feeling != null && (
        <div className="stack">
          <div className="row-wrap">
            {/* on a phone the rest runs long, so the face alone can be saved without scrolling past it */}
            <Button className="checkin-quick-save" variant="primary" size="sm" busy={busy} onClick={() => save()}>
              {t('Save')}
            </Button>
            <span className="small muted">{t('Anything else? All of it is optional.')}</span>
          </div>
          <div className="checkin-grid">
            {(['energy', 'sleep', ...(canMood ? (['mood'] as const) : [])] as const).map((k) => (
              <Scale key={k} label={k[0].toUpperCase() + k.slice(1)} words={SCALES[k]} value={v[k]} onChange={(n) => setV({ ...v, [k]: n })} />
            ))}
            <Scale label="Pain" words={PAIN} value={v.pain != null ? v.pain + 1 : undefined} onChange={(n) => setV({ ...v, pain: n - 1 })} />
          </div>
          <div className="stack-sm">
            <span className="label">{t('Symptoms today')}</span>
            <div className="chips-wrap">
              {[...new Set([...(choices ?? COMMON), ...Object.keys(symptoms)])].map((s) => {
                const sev = symptoms[s];
                return (
                  <button
                    key={s}
                    type="button"
                    className={`sym ${sev ? 'is-on' : ''}`}
                    aria-pressed={!!sev}
                    title={sev ? t('Tap again for worse; a fourth tap clears it') : undefined}
                    onClick={() => {
                      const n = sev ? (sev >= 3 ? 0 : sev + 1) : 1;
                      const next = { ...symptoms };
                      if (n) next[s] = n;
                      else delete next[s];
                      setSymptoms(next);
                    }}
                  >
                    {t(s)}
                    {sev ? <span className="sym-sev"> · {t(['mild', 'moderate', 'bad'][sev - 1])}</span> : null}
                  </button>
                );
              })}
              <input
                className="input input-sm sym-add"
                placeholder={t('Something else…')}
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && custom.trim()) {
                    e.preventDefault();
                    setSymptoms({ ...symptoms, [custom.trim().toLowerCase()]: 1 });
                    setCustom('');
                  }
                }}
                aria-label={t('Add another symptom')}
              />
            </div>
          </div>
          <label className="field">
            <span className="label">{t('Note (optional)')}</span>
            <textarea className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('Anything worth remembering')} />
          </label>
          <div className="row-wrap">
            <label className="check small">
              <input type="checkbox" checked={askDoctor} onChange={(e) => setAskDoctor(e.target.checked)} disabled={!note.trim()} />
              {t('Ask the doctor about this at the next visit')}
            </label>
            {canMood && (
              <label className="check small">
                <input type="checkbox" checked={privateNote} onChange={(e) => setPrivateNote(e.target.checked)} />
                {t('Keep the note private')}
              </label>
            )}
          </div>
          <div className="row-wrap">
            <Button variant="primary" busy={busy} onClick={() => save()}>
              {t('Save')}
            </Button>
            <Button variant="ghost" onClick={reset}>
              {t('Cancel')}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}

function Scale({ label, words, value, onChange }: { label: string; words: readonly string[]; value?: number; onChange: (n: number) => void }) {
  const { t } = useI18n();
  return (
    <div className="stack-sm" role="radiogroup" aria-label={t(label)}>
      <span className="label">
        {t(label)}
        {value ? <span className="muted"> · {t(words[value - 1])}</span> : null}
      </span>
      <div className="scale">
        {words.map((w, i) => (
          <button key={w} type="button" role="radio" aria-checked={value === i + 1} title={t(w)} className={value === i + 1 ? 'is-on' : ''} onClick={() => onChange(i + 1)}>

            {i + 1 - (label === 'Pain' ? 1 : 0)}
          </button>
        ))}
      </div>
      <div className="scale-ends" aria-hidden="true">
        <span>{t(words[0])}</span>
        <span>{t(words[words.length - 1])}</span>
      </div>
    </div>
  );
}
