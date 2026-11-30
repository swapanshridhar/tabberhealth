import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { Person } from '@/api/types';
import { Button, Dialog, Field } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { ReportNames, cleanNames } from '@/components/people/ReportNames';

const BLOOD = ['A+', 'A−', 'B+', 'B−', 'AB+', 'AB−', 'O+', 'O−'];

/** Add someone whose health is tracked. They don't need to log in. */
export function AddPersonDialog({
  open,
  onClose,
  onAdded,
  defaultRole = 'caregiver',
}: {
  open: boolean;
  onClose: () => void;
  onAdded?: (p: Person) => void;
  defaultRole?: 'caregiver' | 'self' | 'viewer';
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [name, setName] = useState('');
  const [fullName, setFullName] = useState('');
  const [otherNames, setOtherNames] = useState<string[]>([]);
  const [birth, setBirth] = useState('');
  const [sex, setSex] = useState('');
  const [blood, setBlood] = useState('');
  const [role, setRole] = useState<'caregiver' | 'self' | 'viewer'>(defaultRole);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tried, setTried] = useState(false);

  const reset = () => {
    setName('');
    setFullName('');
    setOtherNames([]);
    setBirth('');
    setSex('');
    setBlood('');
    setRole(defaultRole);
    setError(null);
    setTried(false);
  };

  const cancel = () => {
    reset();
    onClose();
  };

  const submit = async () => {
    setTried(true);
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const p = await api.post<Person>('/people', {
        name: name.trim(),
        full_name: fullName.trim() || null,
        other_names: cleanNames(otherNames),
        birth_date: birth || null,
        sex: sex === 'female' || sex === 'male' ? sex : null,
        blood_group: blood ? blood.replace('−', '-') : null,
        my_role: role,
      });
      await qc.invalidateQueries({ queryKey: keys.me });
      reset();
      onAdded?.(p);
      onClose();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={cancel}
      title={t('Add a person')}
      description={t('Someone whose health you keep: yourself, a partner, a child or a parent. They don’t need to sign in.')}
      footer={
        <>
          <Button variant="ghost" onClick={cancel}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {name.trim() ? t('Add {name}', { name: name.trim() }) : t('Add person')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="form-grid">
          <Field label={t('Name')} hint={t('As you call them, e.g. Mom')} error={tried && !name.trim() ? t('Enter a name.') : null}>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" autoFocus />
          </Field>
          <ReportNames fullName={fullName} onFullName={setFullName} others={otherNames} onOthers={setOtherNames} hint={t('Used to check each report is theirs')} />
          <Field label={t('Birth date')} hint={t('Used to match reports')}>
            <input className="input" type="date" max={isoDay()} value={birth} onChange={(e) => setBirth(e.target.value)} />
          </Field>
          <Field label={t('Sex')} hint={t('Picks the right reference ranges')}>
            <select className="select" value={sex} onChange={(e) => setSex(e.target.value)}>
              <option value="">{t('Not set')}</option>
              <option value="female">{t('Female')}</option>
              <option value="male">{t('Male')}</option>
            </select>
          </Field>
          <Field label={t('Blood group')}>
            <select className="select" value={blood} onChange={(e) => setBlood(e.target.value)}>
              <option value="">{t('Not known')}</option>
              {BLOOD.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('You are their')} hint={t('You can grant others access later')}>
            <select className="select" value={role} onChange={(e) => setRole(e.target.value as typeof role)}>
              <option value="caregiver">{t('Caregiver (view and edit)')}</option>
              <option value="self">{t('Own record (this is me)')}</option>
              <option value="viewer">{t('Viewer (read only)')}</option>
            </select>
          </Field>
        </div>
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
