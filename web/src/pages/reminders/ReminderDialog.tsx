import { useEffect, useState } from 'react';
import { Button, Dialog, Field, FormError } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

/** Adding or changing a reminder: its words and its date, and nothing else. */
export function ReminderDialog({
  open,
  title,
  description,
  initial,
  saveLabel,
  onClose,
  onSave,
}: {
  open: boolean;
  title: string;
  description?: string;
  initial?: { text: string; due_on: string | null };
  saveLabel: string;
  onClose: () => void;
  onSave: (text: string, dueOn: string) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [text, setText] = useState('');
  const [due, setDue] = useState('');
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!open) return;
    setText(initial?.text ?? '');
    setDue(initial?.due_on ?? '');
    setMissing(false);
    setErr(null);
  }, [open, initial?.text, initial?.due_on]);
  const submit = async () => {
    if (!text.trim() || !due) {
      setMissing(true);
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await onSave(text.trim(), due);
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
      title={title}
      description={description}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {saveLabel}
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
        <Field label={t('What to remember')} error={missing && !text.trim() ? t('Say what this is for') : null}>
          <textarea className="textarea" rows={3} maxLength={300} value={text} placeholder={t('Repeat lipid panel')} onChange={(e) => setText(e.target.value)} />
        </Field>
        <Field label={t('When')} error={missing && !due ? t('Choose a date') : null}>
          <input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
        <FormError error={err} />
      </form>
    </Dialog>
  );
}
