import { useEffect, useState } from 'react';
import type { ImagingStudy, Measurement } from '@/api/types';
import { Button, Dialog, Field, FormError, IconButton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

export type StudyBody = Pick<
  ImagingStudy,
  'modality' | 'test_name' | 'body_part' | 'studied_on' | 'facility' | 'clinic_address' | 'performed_by' | 'ordered_by' | 'ordered_on' | 'findings' | 'impression' | 'follow_up' | 'report_text' | 'measurements'
>;

export const MODALITIES: Record<string, string> = {
  xray: 'X-ray',
  mri: 'MRI',
  ct: 'CT scan',
  ultrasound: 'Ultrasound',
  mammogram: 'Mammogram',
  dexa: 'Bone density scan',
  pet: 'PET scan',
  echo: 'Echocardiogram',
  ecg: 'ECG',
  sleep: 'Sleep study',
  hearing: 'Hearing test',
  gait: 'Foot pressure or gait study',
  lung: 'Lung function test',
  other: 'Other test',
};

/** Add a scan or other test by hand, or correct what was read from a report. */
export function StudyDialog({
  open,
  onClose,
  initial,
  personName,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  initial?: ImagingStudy | null;
  personName: string;
  onSave: (b: StudyBody) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [modality, setModality] = useState('xray');
  const [testName, setTestName] = useState('');
  const [bodyPart, setBodyPart] = useState('');
  const [on, setOn] = useState('');
  const [facility, setFacility] = useState('');
  const [address, setAddress] = useState('');
  const [performedBy, setPerformedBy] = useState('');
  const [orderedBy, setOrderedBy] = useState('');
  const [orderedOn, setOrderedOn] = useState('');
  const [findings, setFindings] = useState('');
  const [impression, setImpression] = useState('');
  const [followUp, setFollowUp] = useState('');
  const [reportText, setReportText] = useState('');
  const [measures, setMeasures] = useState<Measurement[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!open) return;
    setModality(initial?.modality ?? 'xray');
    setTestName(initial?.test_name ?? '');
    setBodyPart(initial?.body_part ?? '');
    setOn(initial?.studied_on ?? '');
    setFacility(initial?.facility ?? '');
    setAddress(initial?.clinic_address ?? '');
    setPerformedBy(initial?.performed_by ?? '');
    setOrderedBy(initial?.ordered_by ?? '');
    setOrderedOn(initial?.ordered_on ?? '');
    setFindings(initial?.findings ?? '');
    setImpression(initial?.impression ?? '');
    setFollowUp(initial?.follow_up ?? '');
    setReportText(initial?.report_text ?? '');
    setMeasures(initial?.measurements ?? []);
    setErr(null);
  }, [open, initial]);
  const submit = async () => {
    setBusy(true);
    try {
      await onSave({
        modality,
        test_name: testName.trim() || null,
        body_part: bodyPart.trim() || null,
        studied_on: on || null,
        facility: facility.trim() || null,
        clinic_address: address.trim() || null,
        performed_by: performedBy.trim() || null,
        ordered_by: orderedBy.trim() || null,
        ordered_on: orderedOn || null,
        findings: findings.trim() || null,
        impression: impression.trim() || null,
        follow_up: followUp.trim() || null,
        report_text: reportText.trim() || null,
        measurements: measures
          .map((m) => ({ label: m.label.trim(), value: m.value.trim(), unit: m.unit?.trim() || null, page: m.page ?? null }))
          .filter((m) => m.label && m.value),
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
      title={initial ? t('Edit this test or scan') : t('Add a test or scan')}
      description={initial ? undefined : t("For {name}. Type the report's words as printed, or leave them blank.", { name: personName })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {initial ? t('Save') : t('Add test or scan')}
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
        <div className="form-grid">
          <Field label={t('Type')}>
            <select className="select" value={modality} onChange={(e) => setModality(e.target.value)}>
              {Object.entries(MODALITIES).map(([k, v]) => (
                <option key={k} value={k}>
                  {t(v)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('Name of the test')} hint={t('Optional. As the report calls it')}>
            <input className="input" value={testName} onChange={(e) => setTestName(e.target.value)} />
          </Field>
          <Field label={t('Part of the body')}>
            <input className="input" value={bodyPart} onChange={(e) => setBodyPart(e.target.value)} />
          </Field>
          <Field label={t('Date of the test')}>
            <input type="date" className="input" value={on} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label={t('Clinic or hospital')}>
            <input className="input" value={facility} onChange={(e) => setFacility(e.target.value)} />
          </Field>
          <Field label={t('Done or read by')}>
            <input className="input" value={performedBy} onChange={(e) => setPerformedBy(e.target.value)} />
          </Field>
          <Field label={t('Doctor who asked for it')}>
            <input className="input" value={orderedBy} onChange={(e) => setOrderedBy(e.target.value)} />
          </Field>
          <Field label={t('Asked for on')}>
            <input type="date" className="input" value={orderedOn} onChange={(e) => setOrderedOn(e.target.value)} />
          </Field>
        </div>
        <Field label={t('Clinic address')}>
          <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} />
        </Field>
        <Field label={t('Findings')}>
          <textarea className="textarea" rows={4} value={findings} onChange={(e) => setFindings(e.target.value)} />
        </Field>
        <Field label={t('Impression or conclusion')}>
          <textarea className="textarea" rows={3} value={impression} onChange={(e) => setImpression(e.target.value)} />
        </Field>
        <Field label={t('Follow-up')} hint={t('If it says when to repeat it, a reminder is set when you add it')}>
          <input className="input" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
        </Field>
        <Field label={t('What the report says')} hint={t('The printed words, as read. Correct anything misread')}>
          <textarea className="textarea" rows={5} value={reportText} onChange={(e) => setReportText(e.target.value)} />
        </Field>
        <div className="stack-sm">
          <span className="label">{t('Measurements')}</span>
          {measures.map((m, i) => {
            const set = (patch: Partial<Measurement>) => setMeasures(measures.map((x, j) => (j === i ? { ...x, ...patch } : x)));
            return (
              <div className="measure-row" key={i}>
                <input className="input" aria-label={t('Measurement {n}: what it measures', { n: i + 1 })} placeholder={t('What')} value={m.label} onChange={(e) => set({ label: e.target.value })} />
                <input className="input" aria-label={t('Measurement {n}: value', { n: i + 1 })} placeholder={t('Value')} value={m.value} onChange={(e) => set({ value: e.target.value })} />
                <input className="input" aria-label={t('Measurement {n}: unit', { n: i + 1 })} placeholder={t('Unit')} value={m.unit ?? ''} onChange={(e) => set({ unit: e.target.value })} />
                <IconButton icon="close" label={t('Remove measurement {n}', { n: i + 1 })} onClick={() => setMeasures(measures.filter((_, j) => j !== i))} />
              </div>
            );
          })}
          <div>
            <Button size="sm" variant="ghost" icon="plus" onClick={() => setMeasures([...measures, { label: '', value: '', unit: null }])}>
              {t('Add a measurement')}
            </Button>
          </div>
        </div>
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
