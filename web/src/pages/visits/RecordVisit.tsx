import { useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useRecording } from '@/api/hooks';
import type { Suggestion, SuggestionKind, VisitRecordingState } from '@/api/types';
import { Button, Chip } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

const KIND_WORD: Record<SuggestionKind, string> = { followup: 'Follow-up', reminder: 'Reminder', question: 'Question' };
// The same, inside a sentence.
const KIND_LOWER: Record<SuggestionKind, string> = { followup: 'follow-up', reminder: 'reminder', question: 'question' };

// What the browser can record in, best first: Safari on an iPhone records MP4 with AAC, the others WebM with Opus.
const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm', 'audio/ogg;codecs=opus'];
const pickType = () => TYPES.find((t) => typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(t)) ?? '';

// A chosen file's type, when the browser doesn't say (some don't, for .m4a).
const BY_EXT: Record<string, string> = { m4a: 'audio/mp4', mp4: 'audio/mp4', aac: 'audio/aac', mp3: 'audio/mpeg', wav: 'audio/wav', webm: 'audio/webm', ogg: 'audio/ogg', opus: 'audio/ogg', caf: 'audio/x-caf' };

const clock = (s: number) => {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
};

const canRecordHere = () => typeof window !== 'undefined' && typeof window.MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;

function Recorder({ pid, vid, limits, onSent }: { pid: string; vid: string; limits: VisitRecordingState['limits']; onSent: () => void }) {
  const toast = useToast();
  const { t, rich } = useI18n();
  const [state, setState] = useState<'idle' | 'asking' | 'recording' | 'sending'>('idle');
  const [secs, setSecs] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<number | null>(null);
  const chunks = useRef<Blob[]>([]);
  const cancelled = useRef(false);
  const live = canRecordHere();

  const release = () => {
    if (timer.current != null) window.clearInterval(timer.current);
    timer.current = null;
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
  };
  useEffect(
    () => () => {
      cancelled.current = true;
      if (recorder.current && recorder.current.state !== 'inactive') recorder.current.stop();
      release();
    },
    [],
  );

  const send = async (blob: Blob) => {
    if (blob.size > limits.bytes) {
      setErr(t('A recording can be up to {n} MB. Record up to an hour at a time.', { n: Math.round(limits.bytes / (1024 * 1024)) }));
      setState('idle');
      return;
    }
    if (!blob.size) {
      setErr(t('Nothing was recorded. Try again.'));
      setState('idle');
      return;
    }
    setState('sending');
    try {
      await api.send(`/people/${pid}/visits/${vid}/recordings`, blob);
      toast.show(t('Recording saved. The words appear here once it’s been transcribed.'));
      onSent();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setState('idle');
    }
  };

  const start = async () => {
    setErr(null);
    setState('asking');
    let s: MediaStream;
    try {
      s = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    } catch (e) {
      const denied = e instanceof DOMException && (e.name === 'NotAllowedError' || e.name === 'SecurityError');
      setErr(denied
        ? t('TabberHealth isn’t allowed to use the microphone. Allow it in the browser’s settings, or choose a recording instead.')
        : t('No microphone could be used. Choose a recording instead.'));
      setState('idle');
      return;
    }
    stream.current = s;
    const type = pickType();
    let r: MediaRecorder;
    try {
      r = new MediaRecorder(s, { ...(type ? { mimeType: type } : {}), audioBitsPerSecond: 32000 });
    } catch {
      release();
      setErr(t('This browser can’t record here. Choose a recording instead.'));
      setState('idle');
      return;
    }
    chunks.current = [];
    cancelled.current = false;
    r.ondataavailable = (e) => {
      if (e.data.size) chunks.current.push(e.data);
    };
    r.onstop = () => {
      release();
      if (cancelled.current) {
        setState('idle');
        return;
      }
      void send(new Blob(chunks.current, { type: r.mimeType || type || 'audio/webm' }));
    };
    recorder.current = r;
    r.start(1000);
    const began = Date.now();
    setSecs(0);
    timer.current = window.setInterval(() => {
      const s = (Date.now() - began) / 1000;
      setSecs(s);
      if (s >= limits.minutes * 60 && r.state === 'recording') {
        toast.show(t('Stopped at {n} minutes, the longest one recording can be. Saving it now.', { n: limits.minutes }));
        r.stop();
      }
    }, 500);
    setState('recording');
  };

  const stop = (cancel = false) => {
    cancelled.current = cancel;
    if (recorder.current && recorder.current.state !== 'inactive') recorder.current.stop();
  };

  const chosen = (f: File | undefined) => {
    if (!f) return;
    setErr(null);
    const ext = f.name.split('.').pop()?.toLowerCase() ?? '';
    void send(f.type ? f : new Blob([f], { type: BY_EXT[ext] ?? 'application/octet-stream' }));
  };

  return (
    <div className="stack-sm">
      <div className="banner banner-info" role="note">
        <div className="banner-body">
          <strong>{t('Ask the doctor before you record.')}</strong>
          <div className="small">
            {t('The recording goes to the speech-to-text server on your own network, becomes words on this visit, and is then deleted. Up to {n} minutes at a time.', {
              n: limits.minutes,
            })}
          </div>
        </div>
      </div>
      {state === 'recording' ? (
        <div className="rec-live" role="status" aria-live="polite">
          <span className="rec-dot" aria-hidden="true" />
          <span>{rich('Recording {time}', { time: <span className="rec-time num">{clock(secs)}</span> })}</span>
          <Button variant="primary" onClick={() => stop(false)}>
            {t('Stop and save')}
          </Button>
          <Button variant="ghost" onClick={() => stop(true)}>
            {t('Cancel')}
          </Button>
          <span className="small muted">{t('Keep this page open while you record.')}</span>
        </div>
      ) : (
        <div className="row-wrap">
          {live && (
            <Button variant="primary" busy={state === 'asking'} disabled={state === 'sending'} onClick={start}>
              {t('Record the visit')}
            </Button>
          )}
          <label className={`btn ${live ? '' : 'btn-primary'} ${state === 'sending' ? 'is-disabled' : ''}`}>
            {state === 'sending' ? t('Sending the recording…') : t('Choose a recording')}
            <input
              type="file"
              className="sr-only"
              accept="audio/*,.m4a,.mp3,.wav,.webm,.ogg,.opus,.aac"
              disabled={state !== 'idle'}
              onChange={(e) => {
                chosen(e.target.files?.[0]);
                e.target.value = '';
              }}
            />
          </label>
        </div>
      )}
      {err && (
        <p className="error-text" role="alert">
          {err}
        </p>
      )}
    </div>
  );
}

function Transcript({ pid, vid, text, canEdit, onSaved }: { pid: string; vid: string; text: string; canEdit: boolean; onSaved: () => void }) {
  const toast = useToast();
  const { t } = useI18n();
  const [v, setV] = useState(text);
  const [busy, setBusy] = useState(false);
  useEffect(() => setV(text), [text]);
  const dirty = v.trim() !== text.trim();
  if (!canEdit) {
    return (
      <div className="stack-sm">
        <h3 className="wc-h3">{t('What was said')}</h3>
        <p className="small" style={{ whiteSpace: 'pre-wrap' }}>
          {text}
        </p>
      </div>
    );
  }
  const save = async () => {
    setBusy(true);
    try {
      await api.put(`/people/${pid}/visits/${vid}/transcript`, { text: v });
      toast.show(t('Words saved'));
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack-sm">
      <label htmlFor={`transcript-${vid}`} className="wc-h3">
        {t('What was said')}
      </label>
      <span className="small muted">{t('As the speech-to-text server heard it. Correct anything it got wrong.')}</span>
      <textarea id={`transcript-${vid}`} className="textarea" rows={8} value={v} onChange={(e) => setV(e.target.value)} />
      <div className="row-wrap">
        <Button size="sm" variant={dirty ? 'primary' : 'default'} disabled={!dirty} busy={busy} onClick={save}>
          {dirty ? t('Save the words') : t('Saved')}
        </Button>
      </div>
    </div>
  );
}

interface Pick {
  on: boolean;
  text: string;
  due_on: string;
}

function Suggestions({ pid, vid, s, onChanged }: { pid: string; vid: string; s: NonNullable<VisitRecordingState['suggestions']>; onChanged: (x: VisitRecordingState) => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const { t, tn } = useI18n();
  const fresh = useMemo(() => Object.fromEntries(s.items.map((i) => [i.id, { on: false, text: i.text, due_on: i.due_on ?? '' }])) as Record<string, Pick>, [s.items]);
  const [picks, setPicks] = useState<Record<string, Pick>>(fresh);
  const [busy, setBusy] = useState<'add' | 'again' | null>(null);
  useEffect(() => setPicks(fresh), [fresh]);
  const open = s.items.filter((i) => !i.added);
  const added = s.items.filter((i) => i.added);
  const ticked = open.filter((i) => picks[i.id]?.on);
  const undated = ticked.some((i) => i.kind === 'reminder' && !picks[i.id]?.due_on);
  const set = (id: string, patch: Partial<Pick>) => setPicks((p) => ({ ...p, [id]: { ...p[id], ...patch } }));

  const add = async () => {
    setBusy('add');
    try {
      const out = await api.post<VisitRecordingState>(`/people/${pid}/visits/${vid}/suggestions/add`, {
        items: ticked.map((i) => ({ id: i.id, text: picks[i.id].text, due_on: picks[i.id].due_on || null })),
      });
      for (const k of [keys.visits(pid), keys.reminders(pid), keys.questions(pid), keys.today(pid)]) qc.invalidateQueries({ queryKey: k });
      const a = out.added ?? { followups: 0, reminders: 0, questions: 0 };
      const parts = [
        a.followups && tn(a.followups, '1 follow-up', '{n} follow-ups'),
        a.reminders && tn(a.reminders, '1 reminder', '{n} reminders'),
        a.questions && tn(a.questions, '1 question', '{n} questions'),
      ].filter(Boolean);
      toast.show(parts.length ? t('Added {list}.', { list: parts.join(', ') }) : t('Nothing new to add.'));
      onChanged(out);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const again = async () => {
    setBusy('again');
    try {
      onChanged(await api.post<VisitRecordingState>(`/people/${pid}/visits/${vid}/suggestions`));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="stack-sm" role="group" aria-labelledby={`sg-${vid}`}>
      <h3 id={`sg-${vid}`} className="wc-h3">
        {t('Suggested from what was said')}
      </h3>
      {s.note && <p className="small muted">{s.note}</p>}
      {s.status === 'done' && !s.items.length && <p className="small muted">{t('The AI found nothing to follow up in the words.')}</p>}
      {open.length > 0 && (
        <>
          <p className="small muted">{t('Nothing is added until you tick it. Change the words or the date first if you like.')}</p>
          <ul className="sg-list">
            {open.map((i: Suggestion) => {
              const p = picks[i.id] ?? { on: false, text: i.text, due_on: '' };
              return (
                <li key={i.id} className="sg-row">
                  <label className="check">
                    <input type="checkbox" checked={p.on} onChange={(e) => set(i.id, { on: e.target.checked })} aria-label={t('Add {kind}: {text}', { kind: t(KIND_LOWER[i.kind]), text: i.text })} />
                    <Chip tone="outline">{t(KIND_WORD[i.kind])}</Chip>
                  </label>
                  <input className="input" value={p.text} aria-label={t('Words for this {kind}', { kind: t(KIND_LOWER[i.kind]) })} onChange={(e) => set(i.id, { text: e.target.value })} />
                  {i.kind !== 'question' ? (
                    <input type="date" className="input sg-when" value={p.due_on} aria-label={t('Date for this {kind}', { kind: t(KIND_LOWER[i.kind]) })} onChange={(e) => set(i.id, { due_on: e.target.value })} />
                  ) : (
                    <span className="small muted sg-when">{t('for the next visit')}</span>
                  )}
                </li>
              );
            })}
          </ul>
          {undated && <p className="small error-text">{t('A reminder needs a date. Choose one, or untick it.')}</p>}
        </>
      )}
      {added.length > 0 && (
        <ul className="wc-list">
          {added.map((i) => (
            <li key={i.id}>
              <Chip tone="ok">{t('✓ Added')}</Chip> {t(KIND_WORD[i.kind])}: {i.text}
            </li>
          ))}
        </ul>
      )}
      <div className="row-wrap">
        {open.length > 0 && (
          <Button size="sm" variant="primary" disabled={!ticked.length || undated} busy={busy === 'add'} onClick={add}>
            {ticked.length ? t('Add ticked ({n})', { n: ticked.length }) : t('Add ticked')}
          </Button>
        )}
        {s.status !== 'outside' && s.status !== 'no_ai' && (
          <Button size="sm" busy={busy === 'again'} onClick={again}>
            {t('Suggest again')}
          </Button>
        )}
      </div>
    </div>
  );
}

/** "Record the visit": its recordings, the words they became, and what the household's AI suggests from them. */
export function RecordVisit({ pid, vid }: { pid: string; vid: string }) {
  const q = useRecording(pid, vid);
  const qc = useQueryClient();
  const { t } = useI18n();
  const s = q.data;
  const refresh = () => qc.invalidateQueries({ queryKey: keys.recording(pid, vid) });
  const put = (x: VisitRecordingState) => qc.setQueryData(keys.recording(pid, vid), x);
  if (!s) return null;
  const pending = s.recordings.filter((r) => r.status === 'queued' || r.status === 'working');
  const last = s.recordings[0];
  return (
    <section className="card card-pad stack" aria-labelledby={`vr-${vid}`}>
      <div className="section-head">
        <h2 id={`vr-${vid}`}>{t('Record the visit')}</h2>
        {s.stt.ready && <span className="muted small">{t('turned into words on your own network')}</span>}
      </div>
      {!s.stt.ready ? (
        <p className="small muted">{s.stt.note}</p>
      ) : s.can_record ? (
        <Recorder pid={pid} vid={vid} limits={s.limits} onSent={refresh} />
      ) : null}
      {pending.map((r) => (
        <p key={r.id} className="small" role="status">
          <span className="spinner" aria-hidden="true" /> {r.status === 'working' ? t('Turning the recording into words…') : t('The recording is waiting to be turned into words.')}
          {r.error ? <span className="muted"> {r.error}</span> : null}
        </p>
      ))}
      {last?.status === 'failed' && last.error && (
        <div className="banner banner-warn" role="alert">
          <div className="banner-body small">{last.error}</div>
        </div>
      )}
      {s.transcript ? (
        <Transcript pid={pid} vid={vid} text={s.transcript} canEdit={s.can_record} onSaved={refresh} />
      ) : !pending.length && s.stt.ready && s.can_record ? (
        <p className="small muted">{t('Once a recording is turned into words, they appear here to read and correct.')}</p>
      ) : null}
      {s.transcript && s.suggestions && <Suggestions pid={pid} vid={vid} s={s.suggestions} onChanged={put} />}
    </section>
  );
}
