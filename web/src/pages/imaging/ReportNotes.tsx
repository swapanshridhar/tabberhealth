import { useEffect, useState } from 'react';
import { Button, Field, FormError } from '@/components/ui';
import { errorMessage } from '@/api/client';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import './imaging.css';

export interface Notes {
  my_understanding: string | null;
  doctor_said: string | null;
}

/** The person's own words about a report, in a block of their own so they're never taken for what the report says. */
export function ReportNotes({ notes, canEdit, onSave }: { notes: Notes; canEdit: boolean; onSave: (b: Notes) => Promise<unknown> }) {
  const toast = useToast();
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [mine, setMine] = useState('');
  const [doctor, setDoctor] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    setMine(notes.my_understanding ?? '');
    setDoctor(notes.doctor_said ?? '');
  }, [notes.my_understanding, notes.doctor_said]);
  const empty = !notes.my_understanding && !notes.doctor_said;
  if (empty && !canEdit) return null;

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onSave({ my_understanding: mine.trim() || null, doctor_said: doctor.trim() || null });
      setEditing(false);
      toast.show(t('Notes saved'));
    } catch (e) {
      setErr(e);
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="report-notes stack-sm" aria-label={t('Your notes')}>
      <span className="eyebrow">{t('Your notes, not from the report')}</span>
      {editing ? (
        <form
          className="stack-sm"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <Field label={t('What I understood')}>
            <textarea className="textarea" rows={3} value={mine} onChange={(e) => setMine(e.target.value)} />
          </Field>
          <Field label={t('What the doctor said')}>
            <textarea className="textarea" rows={3} value={doctor} onChange={(e) => setDoctor(e.target.value)} />
          </Field>
          <FormError error={err} />
          <div className="row-wrap" style={{ gap: 8 }}>
            <Button type="submit" size="sm" variant="primary" busy={busy}>
              {t('Save notes')}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              {t('Cancel')}
            </Button>
          </div>
        </form>
      ) : (
        <>
          {notes.my_understanding && (
            <div className="stack" style={{ gap: 2 }}>
              <span className="small strong">{t('What I understood')}</span>
              <p className="study-words">{notes.my_understanding}</p>
            </div>
          )}
          {notes.doctor_said && (
            <div className="stack" style={{ gap: 2 }}>
              <span className="small strong">{t('What the doctor said')}</span>
              <p className="study-words">{notes.doctor_said}</p>
            </div>
          )}
          {canEdit && (
            <div>
              <Button size="sm" variant="ghost" icon="edit" onClick={() => setEditing(true)}>
                {empty ? t('Add your notes') : t('Change your notes')}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
