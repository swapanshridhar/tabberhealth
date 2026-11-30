import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson } from '@/api/hooks';
import type { FollowUpKind } from '@/api/types';
import { Button, Dialog, Field } from '@/components/ui';
import { fmtNum } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

export const FOLLOWUP_KINDS: { key: FollowUpKind; label: string }[] = [
  { key: 'seen', label: 'A doctor looked at it' },
  { key: 'retested', label: 'It was tested again' },
  { key: 'treated', label: 'It was treated' },
  { key: 'expected', label: 'It was expected, nothing was needed' },
  { key: 'not_done', label: 'It wasn’t followed up' },
  { key: 'unsure', label: 'I don’t know' },
];
const ASKS = (k: FollowUpKind | null) => k === 'not_done' || k === 'unsure';

export interface FollowUpTarget {
  id: string;
  name: string;
  value: number | null;
  unit: string | null;
  on: string;
  current?: { kind: FollowUpKind; note: string | null } | null;
}

/** What became of an urgent result that is no longer new. Not knowing is an answer: it goes on the questions for the next visit. */
export function FollowUpDialog({ target, personId, onClose }: { target: FollowUpTarget | null; personId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date } = useI18n();
  const [kind, setKind] = useState<FollowUpKind | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setKind(target?.current?.kind ?? null);
    setNote(target?.current?.note ?? '');
  }, [target]);

  const save = async (answer: FollowUpKind | null) => {
    if (!target) return;
    setBusy(true);
    try {
      await api.put(`/results/${target.id}/followup`, { kind: answer, note: note.trim() || null });
      invalidatePerson(qc, personId);
      toast.show(ASKS(answer) ? t('Added to your questions for the next visit') : t('Saved'));
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={t('Was it followed up?')}
      description={target ? `${target.name}, ${fmtNum(target.value)} ${target.unit ?? ''}, ${date(target.on)}` : undefined}
      footer={
        <>
          {target?.current && (
            <Button variant="ghost" busy={busy} onClick={() => save(null)}>
              {t('Take back my answer')}
            </Button>
          )}
          <Button onClick={onClose}>{t('Cancel')}</Button>
          <Button variant="primary" busy={busy} disabled={!kind} onClick={() => save(kind)}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <fieldset className="stop-reasons">
        <legend className="label">{t('What happened')}</legend>
        {FOLLOWUP_KINDS.map((k) => (
          <label key={k.key} className="check">
            <input type="radio" name="followup-kind" checked={kind === k.key} onChange={() => setKind(k.key)} />
            {t(k.label)}
          </label>
        ))}
      </fieldset>
      <Field label={t('Anything to remember about it (optional)')}>
        <textarea className="input" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {ASKS(kind) && <p className="small muted">{t('It will go on your questions for the next visit. If you’re worried, call your doctor.')}</p>}
    </Dialog>
  );
}
