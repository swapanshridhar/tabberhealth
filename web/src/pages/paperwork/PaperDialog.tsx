import { useEffect, useState } from 'react';
import type { InsuranceDetails, Paper, PaperKind } from '@/api/types';
import { Button, Dialog, Field, FormError, Icon } from '@/components/ui';
import { FilePicker } from '@/components/upload/Upload';
import { fmtBytes } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

export const PAPER_KINDS: Record<PaperKind, string> = {
  insurance: 'Insurance or medical card',
  letter: 'Letter from a doctor',
  referral: 'Referral',
  bill: 'Bill or receipt',
  prescription: 'Prescription on paper',
  vaccination: 'Vaccination certificate',
  form: 'Form',
  other: 'Other',
};

const EXAMPLES: Record<PaperKind, string> = {
  insurance: 'For example: Health insurance card',
  letter: 'For example: Letter from the cardiologist',
  referral: 'For example: Referral to physiotherapy',
  bill: 'For example: Dentist receipt, for the FSA claim',
  prescription: 'For example: Glasses prescription',
  vaccination: 'For example: Yellow fever certificate',
  form: 'For example: School sports form',
  other: 'What it is, in a few words',
};

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.heic,.heif,.webp,.tif,.tiff,application/pdf,image/*';

export interface PaperBody extends InsuranceDetails {
  kind: PaperKind;
  title: string;
  dated_on: string | null;
  expires_on: string | null;
  notes: string | null;
  remind: boolean;
  on_emergency_card: boolean;
  /** Only when adding: the card this one takes over from, and that card's last day. */
  replaces?: string;
  old_ends_on?: string;
}

const DETAILS: { key: keyof InsuranceDetails; label: string; hint?: string }[] = [
  { key: 'insurer', label: 'Insurer or provider', hint: 'As on the card' },
  { key: 'plan', label: 'Plan' },
  { key: 'member_id', label: 'Member ID' },
  { key: 'group_number', label: 'Group number' },
  { key: 'phone', label: 'Insurer’s phone', hint: 'The one on the back, for a hospital to call' },
];
const NO_DETAILS: InsuranceDetails = { insurer: null, plan: null, member_id: null, group_number: null, phone: null };

/** The day before, as an ISO date. Done on the date alone, so no clock or time zone can move it. */
const dayBefore = (iso: string) => new Date(Date.parse(`${iso}T00:00:00Z`) - 86400_000).toISOString().slice(0, 10);

/**
 * Add a paper (with its files), change what it says about itself, or, with `replacing`, add the card that takes over
 * from another, which stays as it is but for its last day. The files of a saved paper stay as they are.
 */
export function PaperDialog({
  open,
  onClose,
  initial,
  replacing,
  personName,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  initial?: Paper | null;
  replacing?: Paper | null;
  personName: string;
  onSave: (b: PaperBody, files: File[]) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [kind, setKind] = useState<PaperKind>('insurance');
  const [title, setTitle] = useState('');
  const [dated, setDated] = useState('');
  const [expires, setExpires] = useState('');
  const [remind, setRemind] = useState(false);
  const [notes, setNotes] = useState('');
  const [details, setDetails] = useState<Record<keyof InsuranceDetails, string>>({ insurer: '', plan: '', member_id: '', group_number: '', phone: '' });
  const [onCard, setOnCard] = useState(true);
  const [oldEnds, setOldEnds] = useState('');
  const [oldEndsTyped, setOldEndsTyped] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [missing, setMissing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!open) return;
    setKind(initial?.kind ?? 'insurance');
    setTitle(initial?.title ?? '');
    setDated(initial?.dated_on ?? '');
    setExpires(initial?.expires_on ?? '');
    setRemind(!!initial?.reminder);
    setNotes(initial?.notes ?? '');
    setDetails({
      insurer: initial?.insurer ?? '',
      plan: initial?.plan ?? '',
      member_id: initial?.member_id ?? '',
      group_number: initial?.group_number ?? '',
      phone: initial?.phone ?? '',
    });
    // A new card goes on the emergency card unless someone says not; one taking over does whatever the old one did.
    setOnCard((initial ?? replacing)?.on_emergency_card ?? true);
    setOldEnds('');
    setOldEndsTyped(false);
    setFiles([]);
    setMissing(null);
    setErr(null);
  }, [open, initial, replacing]);
  // The old card's last day follows the new one's first, until someone says otherwise. If it had ended earlier, that stands.
  useEffect(() => {
    if (!replacing || oldEndsTyped) return;
    const before = dated ? dayBefore(dated) : '';
    setOldEnds(before && replacing.expires_on && replacing.expires_on < before ? replacing.expires_on : before);
  }, [replacing, dated, oldEndsTyped]);
  const card = kind === 'insurance';
  const submit = async () => {
    if (!initial && !files.length) return setMissing(t('Add a file or a photo of it.'));
    if (!title.trim()) return setMissing(t('Give it a title, so it can be found.'));
    if (card && !dated) return setMissing(t('Say from which date this card applied.'));
    if (card && expires && expires < dated) return setMissing(t('A card can’t end before it starts.'));
    if (replacing && !oldEnds) return setMissing(t('Say when the old card ended.'));
    setMissing(null);
    setBusy(true);
    setErr(null);
    try {
      const insurance = kind === 'insurance';
      const typed = insurance
        ? (Object.fromEntries(DETAILS.map(({ key }) => [key, details[key].trim() || null])) as unknown as InsuranceDetails)
        : NO_DETAILS;
      await onSave(
        {
          kind,
          title: title.trim(),
          dated_on: dated || null,
          expires_on: expires || null,
          notes: notes.trim() || null,
          remind: remind && !!expires,
          ...typed,
          on_emergency_card: insurance && onCard,
          ...(replacing ? { replaces: replacing.id, old_ends_on: oldEnds } : {}),
        },
        files,
      );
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
      title={replacing ? t('Replace with a new card') : initial ? t('Change this paper') : t('Add paperwork')}
      description={
        replacing
          ? t('“{title}” stays in {name}’s history, with its pictures, marked expired once it has ended.', { title: replacing.title, name: personName })
          : initial
            ? undefined
            : t('For {name}. Kept to find quickly. It’s never sent to an AI or read for lab values.', { name: personName })
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {initial ? t('Save') : replacing ? t('Add new card') : t('Add paper')}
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
        {initial?.kind === 'insurance' && (
          <p className="small muted">
            {t('Changed insurer, or got a new card? Cancel, and use “Replace with a new card”, so this one stays in the history as it was.')}
          </p>
        )}
        {!initial && (
          <>
            <FilePicker accept={ACCEPT} onFiles={(fs) => setFiles((cur) => [...cur, ...fs])}>
              {t('A PDF or a photo. For a card, add the front and the back.')}
            </FilePicker>
            {files.length > 0 && (
              <ul className="list file-list" aria-label={t('Files to add')}>
                {files.map((f, i) => (
                  <li key={`${f.name}-${i}`} className="list-row">
                    <Icon name="file" />
                    <span className="grow truncate">{f.name}</span>
                    <span className="small muted num">{fmtBytes(f.size)}</span>
                    <button type="button" className="icon-btn" aria-label={t('Remove {name}', { name: f.name })} onClick={() => setFiles((cur) => cur.filter((_, j) => j !== i))}>
                      <Icon name="close" size={16} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        <div className="form-grid">
          <Field label={t('What it is')}>
            <select className="select" value={kind} disabled={!!replacing} onChange={(e) => setKind(e.target.value as PaperKind)}>
              {Object.entries(PAPER_KINDS).map(([k, v]) => (
                <option key={k} value={k}>
                  {t(v)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('Title')} hint={t(EXAMPLES[kind])}>
            <input className="input" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={card ? t('Card applies from') : t('Date on it')} hint={card ? t('The first day it covered them') : undefined}>
            <input type="date" className="input" value={dated} onChange={(e) => setDated(e.target.value)} />
          </Field>
          <Field
            label={card ? t('Card applies until') : t('Runs out on')}
            hint={card ? t('Its last day. Leave empty if it’s current, with no end date.') : t('If it expires, like a card or a certificate')}
          >
            <input type="date" className="input" value={expires} onChange={(e) => setExpires(e.target.value)} />
          </Field>
          {replacing && (
            <Field label={t('Old card’s last day')} hint={t('When “{title}” stopped applying', { title: replacing.title })}>
              <input
                type="date"
                className="input"
                value={oldEnds}
                onChange={(e) => {
                  setOldEnds(e.target.value);
                  setOldEndsTyped(true);
                }}
              />
            </Field>
          )}
        </div>
        <label className="check">
          <input type="checkbox" checked={remind && !!expires} disabled={!expires} onChange={(e) => setRemind(e.target.checked)} />
          <span>
            {t('Remind me a month before it runs out')}
            <span className="hint" style={{ display: 'block' }}>
              {expires ? t('It goes on the Reminders page.') : t('Choose when it runs out first.')}
            </span>
          </span>
        </label>
        {card && (
          <fieldset className="stack paper-insurance">
            <legend className="section-title">{t('On the card')}</legend>
            <div className="form-grid">
              {DETAILS.map(({ key, label, hint }) => (
                <Field key={key} label={t(label)} hint={hint && t(hint)}>
                  <input
                    className="input"
                    value={details[key]}
                    maxLength={200}
                    inputMode={key === 'phone' ? 'tel' : undefined}
                    autoComplete="off"
                    onChange={(e) => setDetails((d) => ({ ...d, [key]: e.target.value }))}
                  />
                </Field>
              ))}
            </div>
            <label className="check">
              <input type="checkbox" checked={onCard} onChange={(e) => setOnCard(e.target.checked)} />
              <span>
                {t('Show on {name}’s emergency card', { name: personName })}
                <span className="hint" style={{ display: 'block' }}>
                  {t('These details and the card’s pictures, for as long as it applies. Anyone who can see the emergency card sees them, emergency-only access too.')}
                </span>
              </span>
            </label>
          </fieldset>
        )}
        <Field label={t('Notes')}>
          <textarea className="textarea" rows={3} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        {missing && (
          <p className="error-text" role="alert">
            {missing}
          </p>
        )}
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
