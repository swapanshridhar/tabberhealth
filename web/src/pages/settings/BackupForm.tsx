import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { BackupSettings } from '@/api/types';
import { Button, Field, Icon, Segmented } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import './settings.css';

/**
 * Encrypted nightly backups: a passphrase (or an age public key), how many
 * to keep and when to run. Used by the wizard and Settings → Backups.
 */
export function BackupForm({
  current,
  onSaved,
  saveLabel,
  extraActions,
  allowKey = true,
}: {
  current?: BackupSettings | null;
  onSaved?: (s: BackupSettings) => void;
  saveLabel?: string;
  extraActions?: React.ReactNode;
  allowKey?: boolean;
}) {
  const { t, rich } = useI18n();
  const qc = useQueryClient();
  const [mode, setMode] = useState<'passphrase' | 'key'>(current?.mode ?? 'passphrase');
  const [pass, setPass] = useState('');
  const [pass2, setPass2] = useState('');
  const [show, setShow] = useState(false);
  const [recipient, setRecipient] = useState('');
  const [keep, setKeep] = useState(current?.keep ?? 14);
  const [hour, setHour] = useState(current?.hour ?? 3);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (current) {
      setMode(current.mode);
      setKeep(current.keep);
      setHour(current.hour);
    }
  }, [current]);

  const configured = !!current?.configured;
  const passErr =
    mode === 'passphrase' && pass
      ? pass.length < 12
        ? t('Use at least 12 characters.')
        : pass2 && pass !== pass2
          ? t('The two passphrases don’t match.')
          : null
      : null;
  const keyErr = mode === 'key' && recipient && !/^age1[0-9a-z]{20,}$/.test(recipient.trim()) ? t('An age public key starts with “age1”.') : null;
  const secretGiven = mode === 'passphrase' ? pass.length >= 12 && pass === pass2 : !!recipient.trim() && !keyErr;
  const canSave = (secretGiven || (configured && !pass && !recipient)) && !passErr && !keyErr;

  const save = async () => {
    setTouched(true);
    if (!canSave) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api.put<BackupSettings>('/settings/backup', {
        passphrase: mode === 'passphrase' && pass ? pass : null,
        recipient: mode === 'key' && recipient.trim() ? recipient.trim() : null,
        keep,
        hour,
      });
      setPass('');
      setPass2('');
      setRecipient('');
      qc.invalidateQueries({ queryKey: keys.backups });
      qc.invalidateQueries({ queryKey: keys.settings });
      onSaved?.(out);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {allowKey && (
        <Segmented
          label={t('How backups are locked')}
          value={mode}
          onChange={setMode}
          options={[
            { value: 'passphrase', label: t('Passphrase') },
            { value: 'key', label: t('Age public key') },
          ]}
        />
      )}
      {mode === 'passphrase' ? (
        <div className="form-grid">
          <Field
            label={configured ? t('New passphrase') : t('Passphrase')}
            hint={configured ? t('Leave blank to keep the current one') : t('At least 12 characters. A few unrelated words work well.')}
            error={touched || pass2 ? passErr : null}
          >
            <input
              className="input"
              type={show ? 'text' : 'password'}
              value={pass}
              onChange={(e) => setPass(e.target.value)}
              autoComplete="new-password"
              aria-invalid={!!passErr}
            />
          </Field>
          <Field label={t('Type it again')}>
            <input
              className="input"
              type={show ? 'text' : 'password'}
              value={pass2}
              onChange={(e) => setPass2(e.target.value)}
              autoComplete="new-password"
            />
          </Field>
        </div>
      ) : (
        <Field label={t('Age public key')} hint={t('Backups are encrypted to this key; keep the private key somewhere safe')} error={keyErr}>
          <input className="input" value={recipient} placeholder="age1…" onChange={(e) => setRecipient(e.target.value)} autoComplete="off" spellCheck={false} />
        </Field>
      )}
      {mode === 'passphrase' && (
        <label className="check small">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          {t('Show passphrase')}
        </label>
      )}
      <div className="banner banner-warn" role="note">
        <Icon name="lock" />
        <div className="banner-body">
          {mode === 'passphrase'
            ? t(
                'Nobody can recover a lost passphrase, including TabberHealth. Without it the backups can’t be opened. Write it down and keep it with your important papers.',
              )
            : t(
                'Nobody can recover a lost private key, including TabberHealth. Without it the backups can’t be opened. Write it down and keep it with your important papers.',
              )}
        </div>
      </div>
      <div className="form-grid">
        <Field label={t('Keep')} hint={t('Older backups are removed')}>
          <select className="select" value={keep} onChange={(e) => setKeep(Number(e.target.value))}>
            {[7, 14, 30, 60, 90, 180, 365].map((n) => (
              <option key={n} value={n}>
                {t('{n} days', { n })}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('Run every night at')}>
          <select className="select" value={hour} onChange={(e) => setHour(Number(e.target.value))}>
            {Array.from({ length: 24 }, (_, h) => (
              <option key={h} value={h}>
                {String(h).padStart(2, '0')}:00
              </option>
            ))}
          </select>
        </Field>
      </div>
      {current?.folder && (
        <p className="small muted">
          {rich('Saved to {folder} on the server. Copy that folder somewhere else too, such as a NAS or a USB drive.', {
            folder: <code className="path">{current.folder}</code>,
          })}
        </p>
      )}
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div className="row-wrap">
        <Button type="submit" variant="primary" busy={busy} disabled={!canSave}>
          {saveLabel ?? t('Save')}
        </Button>
        {extraActions}
      </div>
    </form>
  );
}
