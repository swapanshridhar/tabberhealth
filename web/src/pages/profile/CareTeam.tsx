import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useCare } from '@/api/hooks';
import type { CareProvider, CareRole, PersonContact } from '@/api/types';
import { Button, Chip, Dialog, Field, FormError, IconButton } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

const ROLES: Record<CareRole, string> = {
  primary_care: 'Primary care doctor',
  dentist: 'Dentist',
  eye: 'Eye doctor',
  obgyn: 'OB-GYN',
  pediatrician: 'Pediatrician',
  specialist: 'Specialist',
  therapist: 'Therapist or counsellor',
  other: 'Other',
};

export type NewProvider = Partial<Pick<CareProvider, 'role' | 'name' | 'practice' | 'specialty' | 'phone' | 'address'>>;

const invalidate = (qc: ReturnType<typeof useQueryClient>, pid: string) => {
  for (const k of [keys.care(pid), keys.emergency(pid), keys.summary(pid), ['prep', pid]]) qc.invalidateQueries({ queryKey: k });
};

/**
 * Who a person sees regularly, starting with their primary care doctor, as a history: a new primary care doctor ends
 * the last one, and both stay. Then how to reach the person and their pharmacy, each changed where it's shown.
 */
export function CareTeam({ pid, personName, canEdit }: { pid: string; personName: string; canEdit: boolean }) {
  const q = useCare(pid);
  const { t } = useI18n();
  const [adding, setAdding] = useState<NewProvider | null>(null);
  const [editing, setEditing] = useState<CareProvider | null>(null);
  const all = q.data?.providers ?? [];
  const now = all.filter((c) => c.current);
  const past = all.filter((c) => !c.current);
  const pcp = now.find((c) => c.role === 'primary_care');
  return (
    <>
      <section className="card card-pad stack" aria-labelledby="care-team">
        <div className="spread">
          <h2 id="care-team" className="profile-h2">
            {t('Care team')}
          </h2>
          {canEdit && (
            <Button size="sm" variant="ghost" icon="plus" onClick={() => setAdding({ role: pcp ? 'specialist' : 'primary_care' })}>
              {t('Add')}
            </Button>
          )}
        </div>
        {!pcp && !q.isLoading && (
          <div className="spread care-empty">
            <span className="small muted">{t('No primary care doctor yet.')}</span>
            {canEdit && (
              <Button size="sm" onClick={() => setAdding({ role: 'primary_care' })}>
                {t('Add primary care doctor')}
              </Button>
            )}
          </div>
        )}
        {now.length > 0 && (
          <ul className="list">
            {now.map((c) => (
              <ProviderRow key={c.id} c={c} canEdit={canEdit} onEdit={() => setEditing(c)} onChange={pcp && c.id === pcp.id ? () => setAdding({ role: 'primary_care' }) : undefined} />
            ))}
          </ul>
        )}
        {past.length > 0 && (
          <details className="disclosure">
            <summary className="small">{t('Past ({n})', { n: past.length })}</summary>
            <ul className="list" style={{ marginTop: 8 }}>
              {past.map((c) => (
                <ProviderRow key={c.id} c={c} canEdit={canEdit} onEdit={() => setEditing(c)} />
              ))}
            </ul>
          </details>
        )}
      </section>
      {q.data && <ContactCard pid={pid} personName={personName} contact={q.data.contact} canEdit={canEdit} />}
      <ProviderDialog pid={pid} preset={adding} editing={editing} hasPcp={!!pcp} onClose={() => (setAdding(null), setEditing(null))} />
    </>
  );
}

function ProviderRow({ c, canEdit, onEdit, onChange }: { c: CareProvider; canEdit: boolean; onEdit: () => void; onChange?: () => void }) {
  const { t, date } = useI18n();
  const when = c.until ? t('{from} to {to}', { from: c.since ? date(c.since) : '…', to: date(c.until) }) : c.since ? t('Since {date}', { date: date(c.since) }) : null;
  return (
    <li className="profile-row">
      <div className="grow stack" style={{ gap: 0, minWidth: 0 }}>
        <span className="strong">
          {c.name} {c.role === 'primary_care' && c.current && <Chip tone="accent">{t('Primary care')}</Chip>}
        </span>
        <span className="small muted">
          {[c.role !== 'primary_care' ? c.specialty || c.role_name : null, c.practice, when].filter(Boolean).join(' · ')}
        </span>
        {(c.phone || c.address) && (
          <span className="small">
            {c.phone && <a href={`tel:${c.phone.replace(/[^\d+]/g, '')}`} className="num">{c.phone}</a>}
            {c.phone && c.address ? ' · ' : ''}
            {c.address}
          </span>
        )}
      </div>
      {canEdit && (
        <div className="row-wrap" style={{ gap: 4 }}>
          {onChange && (
            <Button size="sm" variant="ghost" onClick={onChange}>
              {t('Change')}
            </Button>
          )}
          <IconButton icon="edit" label={t('Edit {name}', { name: c.name })} onClick={onEdit} />
        </div>
      )}
    </li>
  );
}

function ProviderDialog({
  pid,
  preset,
  editing,
  hasPcp,
  onClose,
}: {
  pid: string;
  preset: NewProvider | null;
  editing: CareProvider | null;
  hasPcp: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const open = !!preset || !!editing;
  const blank = { role: 'primary_care' as CareRole, name: '', practice: '', specialty: '', phone: '', address: '', since: '', until: '' };
  const [v, setV] = useState(blank);
  const [seen, setSeen] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const source = editing ?? preset;
  if (source !== seen) {
    setSeen(source);
    setError(null);
    setV({
      ...blank,
      ...Object.fromEntries(Object.entries(source ?? {}).filter(([, x]) => typeof x === 'string')),
      since: editing?.since ?? (preset?.role === 'primary_care' && hasPcp ? isoDay(new Date()) : ''),
      until: editing?.until ?? '',
    } as typeof blank);
  }
  const set = (k: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value });
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = { ...v, ...Object.fromEntries((['practice', 'specialty', 'phone', 'address', 'since', 'until'] as const).map((k) => [k, v[k] || null])) };
    try {
      if (editing) {
        await api.patch(`/people/${pid}/care/${editing.id}`, body);
        toast.show(t('Saved'));
      } else {
        const out = await api.post<{ ended: CareProvider | null }>(`/people/${pid}/care`, body);
        toast.show(out.ended ? t('{name} added. {old} moved to past.', { name: v.name, old: out.ended.name }) : t('{name} added', { name: v.name }));
      }
      invalidate(qc, pid);
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!editing) return;
    try {
      await api.del(`/people/${pid}/care/${editing.id}`);
      invalidate(qc, pid);
      toast.show(t('{name} removed', { name: editing.name }));
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const replacing = !editing && v.role === 'primary_care' && hasPcp;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={editing ? t('Edit {name}', { name: editing.name }) : v.role === 'primary_care' ? (hasPcp ? t('New primary care doctor') : t('Add primary care doctor')) : t('Add to the care team')}
      description={replacing ? t('The current one stays in the history, ending the day before this one starts.') : undefined}
      footer={
        <>
          {editing && (
            <Button variant="ghost" onClick={remove}>
              {t('Remove')}
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} disabled={!v.name.trim()} onClick={save}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (v.name.trim()) void save();
        }}
      >
        <div className="form-grid">
          <Field label={t('Role')}>
            <select className="input" value={v.role} onChange={set('role')}>
              {Object.entries(ROLES).map(([k, n]) => (
                <option key={k} value={k}>
                  {t(n)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('Name')}>
            <input className="input" value={v.name} onChange={set('name')} placeholder={t('For example Dr Morgan Demo')} autoFocus />
          </Field>
          <Field label={t('Practice or clinic')}>
            <input className="input" value={v.practice} onChange={set('practice')} />
          </Field>
          {v.role !== 'primary_care' && (
            <Field label={t('Specialty')}>
              <input className="input" value={v.specialty} onChange={set('specialty')} placeholder={t('For example cardiology')} />
            </Field>
          )}
          <Field label={t('Phone')}>
            <input className="input num" value={v.phone} onChange={set('phone')} inputMode="tel" />
          </Field>
          <Field label={t('Address')}>
            <input className="input" value={v.address} onChange={set('address')} />
          </Field>
          <Field label={t('Seeing them since')} hint={t('Optional')}>
            <input type="date" className="input" value={v.since} onChange={set('since')} />
          </Field>
          {editing && (
            <Field label={t('Last seen as theirs')} hint={t('Set it when they stop, to keep them in the history')}>
              <input type="date" className="input" value={v.until} onChange={set('until')} />
            </Field>
          )}
        </div>
        <FormError error={error} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

const CONTACT: { key: keyof PersonContact; label: string; type?: string }[] = [
  { key: 'home_address', label: 'Home address' },
  { key: 'phone', label: 'Phone', type: 'tel' },
  { key: 'email', label: 'Email', type: 'email' },
  { key: 'pharmacy_name', label: 'Pharmacy' },
  { key: 'pharmacy_phone', label: 'Pharmacy phone', type: 'tel' },
  { key: 'pharmacy_address', label: 'Pharmacy address' },
];

function ContactCard({ pid, personName, contact, canEdit }: { pid: string; personName: string; contact: PersonContact; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const save = async (key: keyof PersonContact, raw: string) => {
    const v = raw.trim();
    if (v === (contact[key] ?? '')) return;
    try {
      await api.put(`/people/${pid}/care/contact`, { [key]: v || null });
      invalidate(qc, pid);
      toast.show(t('Saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const shown = CONTACT.filter((f) => contact[f.key]);
  return (
    <section className="card card-pad stack" aria-labelledby="care-contact">
      <h2 id="care-contact" className="profile-h2">
        {t('Contact and pharmacy')}
      </h2>
      {canEdit ? (
        <div className="form-grid">
          {CONTACT.map((f) => (
            <Field key={f.key} label={t(f.label)}>
              <input
                className="input"
                type={f.type ?? 'text'}
                defaultValue={contact[f.key] ?? ''}
                key={`${f.key}:${contact[f.key] ?? ''}`}
                placeholder={t('Not added')}
                onBlur={(e) => void save(f.key, e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                }}
              />
            </Field>
          ))}
        </div>
      ) : shown.length ? (
        <dl className="report-details">
          {shown.map((f) => (
            <div key={f.key}>
              <dt className="small muted">{t(f.label)}</dt>
              <dd>{contact[f.key]}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="small muted">{t('Nothing added for {name} yet.', { name: personName })}</p>
      )}
    </section>
  );
}
