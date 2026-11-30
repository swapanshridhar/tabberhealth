import { api, errorMessage } from '@/api/client';
import type { Doc } from '@/api/types';
import { Button, Field } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { DetailsList } from './DetailsList';
import { ReportNotes } from './ReportNotes';

type Key = 'lab_name' | 'clinic_address' | 'performed_by' | 'ordering_doctor' | 'ordered_on';
const FIELDS: { key: Key; label: string; date?: boolean }[] = [
  { key: 'lab_name', label: 'Clinic or lab' },
  { key: 'clinic_address', label: 'Clinic address' },
  { key: 'performed_by', label: 'Done or read by' },
  { key: 'ordering_doctor', label: 'Doctor who asked for it' },
  { key: 'ordered_on', label: 'Asked for on', date: true },
];

/** "DR. SELF", as Indian labs print a test someone booked for themselves: no doctor asked for it. */
export const bookedThemselves = (doctor: string | null | undefined) => !!doctor && /^\s*(?:dr\.?\s*)?self\s*$/i.test(doctor);

/** On a report that isn't a scan: who and where, each changed right where it's shown, and the person's own notes. */
export function DocumentDetails({ doc, canEdit, onChange }: { doc: Doc; canEdit: boolean; onChange: () => void }) {
  const toast = useToast();
  const { t } = useI18n();
  const save = async (key: Key, raw: string) => {
    const v = raw.trim() || null;
    if (v === (doc[key] ?? null)) return;
    try {
      await api.patch(`/documents/${doc.id}`, { [key]: v });
      toast.show(t('Saved'));
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const checked = async () => {
    try {
      await api.post(`/documents/${doc.id}/details-checked`);
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <section className="card card-pad stack" aria-label={t('About this report')}>
      {canEdit ? (
        <div className="stack-sm">
          <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
            <span className="eyebrow">{t('Details')}</span>
            {doc.details_to_check && <span className="badge">{t('To check')}</span>}
            <span className="small muted">{t('As read from the report. Change any of them here.')}</span>
          </div>
          <div className="form-grid">
            {FIELDS.map((f) => (
              <Field
                key={f.key}
                label={t(f.label)}
                hint={f.key === 'ordering_doctor' && bookedThemselves(doc.ordering_doctor) ? t('Booked by the person themselves, so no doctor') : undefined}
              >
                <input
                  className="input"
                  type={f.date ? 'date' : 'text'}
                  defaultValue={doc[f.key] ?? ''}
                  key={`${f.key}:${doc[f.key] ?? ''}`}
                  placeholder={f.date ? undefined : t('Not on the report')}
                  onBlur={(e) => void save(f.key, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                  }}
                />
              </Field>
            ))}
          </div>
          {doc.details_to_check && (
            <div className="row-wrap">
              <Button size="sm" variant="ok" icon="check" onClick={checked}>
                {t('These details look right')}
              </Button>
            </div>
          )}
        </div>
      ) : (
        <DetailsList
          details={{ clinic: doc.lab_name, address: doc.clinic_address, performedBy: doc.performed_by, orderedBy: doc.ordering_doctor, orderedOn: doc.ordered_on }}
          toCheck={doc.details_to_check}
        />
      )}
      <ReportNotes
        notes={{ my_understanding: doc.my_understanding ?? null, doctor_said: doc.doctor_said ?? null }}
        canEdit={canEdit}
        onSave={async (b) => {
          await api.put(`/documents/${doc.id}/notes`, b);
          onChange();
        }}
      />
    </section>
  );
}
