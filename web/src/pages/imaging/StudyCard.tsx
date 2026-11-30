import { useState } from 'react';
import { api, errorMessage } from '@/api/client';
import type { ImagingStudy } from '@/api/types';
import { Button, Field } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { DetailsList } from './DetailsList';
import { ReportNotes } from './ReportNotes';
import { StudyDialog, type StudyBody } from './StudyDialog';
import { StudyText } from './StudyText';
import './imaging.css';

const FIELD: Record<string, string> = {
  body_part: 'part of the body',
  facility: 'place',
  clinic_address: 'clinic address',
  performed_by: 'name of who did it',
  ordered_by: 'doctor',
  findings: 'findings',
  impression: 'impression',
  follow_up: 'follow-up',
};

type DetailKey = 'test_name' | 'body_part' | 'studied_on' | 'facility' | 'clinic_address' | 'performed_by' | 'ordered_by' | 'ordered_on';
const DETAILS: { key: DetailKey; label: string; date?: boolean }[] = [
  { key: 'test_name', label: 'What test' },
  { key: 'body_part', label: 'Part of the body' },
  { key: 'studied_on', label: 'Date of the scan', date: true },
  { key: 'facility', label: 'Clinic or place' },
  { key: 'clinic_address', label: 'Clinic address' },
  { key: 'performed_by', label: 'Done or read by' },
  { key: 'ordered_by', label: 'Doctor who asked for it' },
  { key: 'ordered_on', label: 'Asked for on', date: true },
];

/** On the report's own page: what was read from it, to check against the page beside it. */
export function StudyCard({
  study,
  personName,
  canEdit,
  fromScan,
  onChange,
}: {
  study: ImagingStudy;
  personName: string;
  canEdit: boolean;
  fromScan: boolean;
  onChange: () => void;
}) {
  const toast = useToast();
  const { t, date } = useI18n();
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const base = `/people/${study.person_id}/imaging/${study.id}`;
  const nothing = !study.findings && !study.impression && !study.report_text && !study.measurements.length;
  const confirmed = study.status === 'confirmed';
  const doubted = study.not_on_page.map((k) => (FIELD[k] ? t(FIELD[k]) : k));

  const saveDetail = async (key: DetailKey, raw: string) => {
    const v = raw.trim() || null;
    if (v === (study[key] ?? null)) return;
    try {
      await api.patch(`${base}/details`, { [key]: v });
      toast.show(t('Saved'));
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const detailsRight = async () => {
    try {
      await api.patch(`${base}/details`, {});
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const confirm = async () => {
    setBusy(true);
    try {
      const out = await api.post<{ reminder: { due_on: string } | null }>(`${base}/confirm`);
      toast.show(out.reminder ? t('Saved. Reminder set for {date}', { date: date(out.reminder.due_on) }) : t('Saved'));
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card card-pad stack" aria-label={t('The scan')}>
      <div className="stack" style={{ gap: 2 }}>
        <h2 className="values-h">
          {t(study.modality_name)}
          {study.body_part ? ` · ${study.body_part}` : ''}
        </h2>
        <span className="small muted">
          {study.studied_on ? date(study.studied_on) : t('No date yet')}
        </span>
      </div>
      {canEdit ? (
        <div className="stack-sm" role="group" aria-label={t('Details')}>
          <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
            <span className="eyebrow">{t('Details')}</span>
            {study.details_to_check && <span className="badge">{t('To check')}</span>}
            <span className="small muted">{t('As read from the report. Change any of them here.')}</span>
          </div>
          <div className="form-grid">
            {DETAILS.map((f) => (
              <Field key={f.key} label={t(f.label)}>
                <input
                  className="input"
                  type={f.date ? 'date' : 'text'}
                  defaultValue={study[f.key] ?? ''}
                  key={`${f.key}:${study[f.key] ?? ''}`}
                  placeholder={f.date ? undefined : t('Not on the report')}
                  onBlur={(e) => void saveDetail(f.key, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                  }}
                />
              </Field>
            ))}
          </div>
          {study.details_to_check && (
            <div className="row-wrap">
              <Button size="sm" variant="ok" icon="check" onClick={detailsRight}>
                {t('These details look right')}
              </Button>
            </div>
          )}
        </div>
      ) : (
        <DetailsList
          details={{ clinic: study.facility, address: study.clinic_address, performedBy: study.performed_by, orderedBy: study.ordered_by, orderedOn: study.ordered_on }}
          toCheck={study.details_to_check}
        />
      )}
      {nothing ? (
        <p className="muted">
          {t('Nothing was read from this file. TabberHealth reads a report’s printed words, and doesn’t look at pictures of scans. Add what you know from the report.')}
        </p>
      ) : (
        <>
          {!confirmed && (
            <p className="small muted">
              {t('Copied from the report. Check it against the page, because it counts only once you confirm it.')}
              {fromScan ? ` ${t('This page is a picture, so letters and small words can be misread.')}` : ''}
            </p>
          )}
          <StudyText study={study} />
          {study.measurements.length > 0 && (
            <div className="stack-sm">
              <span className="eyebrow">{t('Measurements')}</span>
              {!confirmed && study.measurements.some((m) => m.unchecked) && (
                <p className="small muted">{t('Figures marked “check” were read from a photo of the page. Look at them against the page before saving.')}</p>
              )}
              <dl className="report-details">
                {study.measurements.map((m, i) => (
                  <div key={i}>
                    <dt className="small muted">{m.label}</dt>
                    <dd>
                      {m.value} {m.unit}
                      {m.page ? <span className="small muted"> · {t('page {n}', { n: m.page })}</span> : null}
                      {m.unchecked && !confirmed ? <span className="small muted"> · {t('check')}</span> : null}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
          {study.report_text && !study.findings && !study.impression && (
            <details className="disclosure">
              <summary className="small">{t('What the report says, as read')}</summary>
              <p className="small report-text">{study.report_text}</p>
            </details>
          )}
        </>
      )}
      {!confirmed && doubted.length > 0 && (
        <p className="small muted">{t('The AI also gave a {fields} that isn’t on the page, so it wasn’t used.', { fields: doubted.join(', ') })}</p>
      )}
      {canEdit && (
        <div className="row-wrap" style={{ gap: 8 }}>
          {!confirmed && (
            <Button variant="primary" icon="check" busy={busy} onClick={confirm}>
              {t('It matches the report')}
            </Button>
          )}
          <Button variant="ghost" icon="edit" onClick={() => setEditing(true)}>
            {nothing ? t('Add findings') : t('Correct findings')}
          </Button>
        </div>
      )}
      <ReportNotes
        notes={study}
        canEdit={canEdit}
        onSave={async (b) => {
          await api.put(`${base}/notes`, b);
          onChange();
        }}
      />
      <StudyDialog
        open={editing}
        initial={study}
        personName={personName}
        onClose={() => setEditing(false)}
        onSave={async (b: StudyBody) => {
          await api.put(base, b);
          onChange();
        }}
      />
    </section>
  );
}
