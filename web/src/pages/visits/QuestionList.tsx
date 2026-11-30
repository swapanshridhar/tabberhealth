import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { Question } from '@/api/types';
import { Button, IconButton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

const sourceLabel = (q: Question, t: (text: string, vars?: Record<string, string>) => string) => {
  if (!q.source) return null;
  const s = q.source.toLowerCase();
  if (s === 'ask') return t('from Ask');
  if (s.startsWith('marker')) return t('from {source}', { source: q.source.replace(/^marker:?/i, '').trim() || t('a marker') });
  return t('from {source}', { source: q.source });
};

/**
 * "Questions for my doctor": tick, add, delete, all optimistic. Used on the
 * visits list, a visit page and the prep sheet.
 */
export function QuestionList({
  pid,
  items,
  visitId,
  canEdit,
  showDone = true,
  placeholder,
  printLines = 0,
}: {
  pid: string;
  items: Question[];
  visitId?: string | null;
  canEdit: boolean;
  showDone?: boolean;
  placeholder?: string;
  /** empty ruled lines to print under the list */
  printLines?: number;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const [local, setLocal] = useState<Question[]>(items);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  // re-sync only when the server's list really changes, so a parent re-render
  // doesn't undo an optimistic tick
  const sig = items.map((q) => `${q.id}:${q.done ? 1 : 0}:${q.text}`).join('|');
  useEffect(() => setLocal(items), [sig]); // eslint-disable-line react-hooks/exhaustive-deps

  const settle = () => {
    qc.invalidateQueries({ queryKey: keys.questions(pid) });
    qc.invalidateQueries({ queryKey: ['prep', pid] });
    qc.invalidateQueries({ queryKey: keys.visits(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
  };

  const toggle = async (q: Question) => {
    const prev = local;
    setLocal((xs) => xs.map((x) => (x.id === q.id ? { ...x, done: !x.done } : x)));
    try {
      await api.patch(`/people/${pid}/questions/${q.id}`, { done: !q.done });
      qc.invalidateQueries({ queryKey: keys.questions(pid) });
    } catch (e) {
      setLocal(prev);
      toast.error(errorMessage(e));
    }
  };

  const remove = async (q: Question) => {
    const prev = local;
    setLocal((xs) => xs.filter((x) => x.id !== q.id));
    try {
      await api.del(`/people/${pid}/questions/${q.id}`);
      settle();
    } catch (e) {
      setLocal(prev);
      toast.error(errorMessage(e));
    }
  };

  const add = async () => {
    const text = draft.trim();
    if (!text) return;
    setBusy(true);
    const temp: Question = { id: `tmp-${Date.now()}`, visit_id: visitId ?? null, text, source: null, done: false, created_at: new Date().toISOString() };
    setLocal((xs) => [...xs, temp]);
    setDraft('');
    try {
      const q = await api.post<Question>(`/people/${pid}/questions`, { text, visit_id: visitId ?? null });
      setLocal((xs) => xs.map((x) => (x.id === temp.id ? q : x)));
      settle();
    } catch (e) {
      setLocal((xs) => xs.filter((x) => x.id !== temp.id));
      setDraft(text);
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const shown = showDone ? local : local.filter((q) => !q.done);
  const inputId = `newq-${visitId ?? 'any'}`;

  return (
    <div className="qlist">
      {shown.length === 0 && <p className="small muted no-print">{t('No questions yet. Anything in TabberHealth can add one: a marker, an answer in Ask, or you, here.')}</p>}
      <ul className="list">
        {shown.map((q) => (
          <li key={q.id} className={`q-row ${q.done ? 'is-done' : ''}`}>
            <label className="check grow">
              <input type="checkbox" checked={q.done} disabled={!canEdit || q.id.startsWith('tmp-')} onChange={() => toggle(q)} />
              <span className="stack" style={{ gap: 0 }}>
                <span className="q-text">{q.text}</span>
                {sourceLabel(q, t) && <span className="xs muted q-src">{sourceLabel(q, t)}</span>}
              </span>
            </label>
            {canEdit && !q.id.startsWith('tmp-') && <IconButton icon="close" label={t('Delete question: {text}', { text: q.text })} className="no-print" onClick={() => remove(q)} />}
          </li>
        ))}
        {Array.from({ length: printLines }, (_, i) => (
          <li key={`line-${i}`} className="q-line print-only" aria-hidden="true" />
        ))}
      </ul>
      {canEdit && (
        <form
          className="q-add no-print"
          onSubmit={(e) => {
            e.preventDefault();
            void add();
          }}
        >
          <label htmlFor={inputId} className="sr-only">
            {t('New question')}
          </label>
          <input id={inputId} className="input" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={placeholder ?? t('Add a question…')} />
          <Button type="submit" disabled={!draft.trim()} busy={busy}>
            {t('Add')}
          </Button>
        </form>
      )}
    </div>
  );
}
