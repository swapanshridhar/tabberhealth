import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useAccess, useAccountDirectory, useAudit } from '@/api/hooks';
import type { AccessList, AccessRow, Me, Person, Role } from '@/api/types';
import { Avatar, Button, Chip, Dialog, Field, Icon, Skeleton } from '@/components/ui';
import { HandoverPanel } from '@/components/people/Handover';
import { ageFrom, isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { canEditRole } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { AddPersonDialog } from './AddPersonDialog';

// The words in these maps stay English here; they're translated where they're shown.
export const ROLE_LABEL: Record<Role, string> = {
  self: 'Own record',
  caregiver: 'Caregiver',
  viewer: 'Viewer',
  emergency: 'Emergency only',
};

const ROLE_HINT: Record<Role, string> = {
  self: 'Everything, and decides who else sees it',
  caregiver: 'Views and edits everything',
  viewer: 'Reads only',
  emergency: 'Profile and emergency card only',
};

const ROLES: Role[] = ['self', 'caregiver', 'viewer', 'emergency'];

export function PeopleTab({ me }: { me: Me }) {
  const { t } = useI18n();
  const [adding, setAdding] = useState(false);
  return (
    <div className="settings-section">
      <header>
        <div className="spread">
          <h2>{t('People and access')}</h2>
          <Button icon="plus" variant="primary" onClick={() => setAdding(true)}>
            {t('Add a person')}
          </Button>
        </div>
        <p>
          {t(
            'People are whose health is kept; accounts are who signs in. Access is granted per person, per account. Mental health, sexual and reproductive health and the journal stay hidden from caregivers and viewers unless the record’s owner shares them.',
          )}
        </p>
      </header>
      {me.is_admin && (
        <div className="banner banner-info">
          <Icon name="info" />
          <div className="banner-body">
            <strong>{t('Being household admin is not the same as seeing health data.')}</strong>{' '}
            {t('You see a record only when you have been given access to it. This is enforced by the app, not by encryption: whoever runs the server can read its database.')}
          </div>
        </div>
      )}
      {!me.people.length && <p className="muted">{t('No records are shared with you yet.')}</p>}
      {me.people.map((p) => (
        <PersonCard key={p.id} me={me} person={p} />
      ))}
      <AddPersonDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}

function PersonCard({ me, person }: { me: Me; person: Person }) {
  const { t, date } = useI18n();
  const editable = canEditRole(person.role);
  const [editing, setEditing] = useState(false);
  const [activity, setActivity] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const age = ageFrom(person.birth_date);
  const canDelete = person.role === 'self' || me.is_admin || person.is_demo;
  return (
    <section className="card card-pad person-card" aria-labelledby={`p-${person.id}`}>
      <div className="person-card-head">
        <Avatar person={person} size="lg" />
        <div className="grow stack-sm" style={{ gap: 2 }}>
          <h3 id={`p-${person.id}`}>
            {person.name}
            {person.is_demo && (
              <Chip tone="outline" className="demo-chip">
                {t('Demo')}
              </Chip>
            )}
          </h3>
          <span className="small muted">
            {[
              person.full_name !== person.name ? person.full_name : null,
              person.birth_date ? `${t('born {date}', { date: date(person.birth_date) })}${age != null ? ` (${age})` : ''}` : null,
              person.blood_group,
            ]
              .filter(Boolean)
              .join(' · ') || t('No details yet')}
          </span>
        </div>
        {person.role && <Chip tone="accent">{t('You: {role}', { role: t(ROLE_LABEL[person.role]) })}</Chip>}
        {editable && (
          <Button size="sm" icon="edit" onClick={() => setEditing(true)}>
            {t('Edit')}
          </Button>
        )}
      </div>
      <AccessPanel me={me} person={person} editable={editable} />
      {editable && (
        <div className="row-wrap danger-zone">
          <Button size="sm" variant="ghost" icon="history" onClick={() => setActivity(true)}>
            {t('Activity')}
          </Button>
          {canDelete && (
            <Button size="sm" variant="danger" icon="trash" onClick={() => setDeleting(true)}>
              {t('Delete record')}
            </Button>
          )}
        </div>
      )}
      {editing && <EditPersonDialog person={person} onClose={() => setEditing(false)} />}
      {activity && <ActivityDialog person={person} onClose={() => setActivity(false)} />}
      {deleting && <DeletePersonDialog person={person} onClose={() => setDeleting(false)} />}
    </section>
  );
}

function AccessPanel({ me, person, editable }: { me: Me; person: Person; editable: boolean }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const access = useAccess(person.id);
  const accounts = useAccountDirectory(editable);
  const [acct, setAcct] = useState('');
  const [role, setRole] = useState<Role>('viewer');
  const [sens, setSens] = useState(false);
  const [busy, setBusy] = useState(false);

  const rows = access.data?.access ?? [];
  const manage = editable && !!access.data?.can_manage;
  const granted = new Set(rows.map((r) => r.account_id));
  const candidates = (accounts.data?.accounts ?? []).filter((a) => !granted.has(a.id));
  const hasSelf = rows.some((r) => r.role === 'self');

  const put = async (account_id: string, r: Role, share_sensitive: boolean) => {
    // optimistic
    qc.setQueryData<AccessList>(keys.access(person.id), (d) =>
      d ? { ...d, access: d.access.map((x) => (x.account_id === account_id ? { ...x, role: r, share_sensitive } : x)) } : d,
    );
    try {
      await api.put(`/people/${person.id}/access`, { account_id, role: r, share_sensitive });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      qc.invalidateQueries({ queryKey: keys.access(person.id) });
      if (account_id === me.id) qc.invalidateQueries({ queryKey: keys.me });
    }
  };

  // "Their phone may get my reminders": nothing is sent until they ask for them too, in their own settings.
  const allowReminders = async (account_id: string, allowed: boolean) => {
    qc.setQueryData<AccessList>(keys.access(person.id), (d) =>
      d ? { ...d, access: d.access.map((x) => (x.account_id === account_id ? { ...x, reminders_allowed: allowed } : x)) } : d,
    );
    try {
      await api.put(`/people/${person.id}/access/${account_id}/reminders`, { allowed });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      qc.invalidateQueries({ queryKey: keys.access(person.id) });
      if (account_id === me.id) qc.invalidateQueries({ queryKey: keys.myReminders });
    }
  };
  const ownerIsMe = rows.some((r) => r.role === 'self' && r.account_id === me.id);
  const mineToo = (my: string, theirs: string, vars: Record<string, string> = {}) => (ownerIsMe ? t(my, vars) : t(theirs, { ...vars, name: person.name }));

  const remove = async (row: AccessRow) => {
    if (!window.confirm(t("Remove {who}'s access to {name}'s record?", { who: row.name, name: person.name }))) return;
    try {
      await api.del(`/people/${person.id}/access/${row.account_id}`);
      toast.show(t("{who} no longer sees {name}'s record", { who: row.name, name: person.name }));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      qc.invalidateQueries({ queryKey: keys.access(person.id) });
      if (row.account_id === me.id) qc.invalidateQueries({ queryKey: keys.me });
    }
  };

  const grant = async () => {
    if (!acct) return;
    setBusy(true);
    try {
      await api.put(`/people/${person.id}/access`, { account_id: acct, role, share_sensitive: sens });
      const name = candidates.find((a) => a.id === acct)?.name ?? t('They');
      toast.show(t("{who} can now see {name}'s record as {role}", { who: name, name: person.name, role: t(ROLE_LABEL[role]).toLowerCase() }));
      setAcct('');
      setSens(false);
      setRole('viewer');
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
      qc.invalidateQueries({ queryKey: keys.access(person.id) });
    }
  };

  return (
    <div className="stack-sm">
      <span className="label">{t("Who can see {name}'s record", { name: person.name })}</span>
      {access.isLoading ? (
        <Skeleton h={52} />
      ) : (
        <ul className="list access-list">
          {rows.map((r) => (
            <li key={r.account_id} className="list-row">
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="strong">
                  {r.name}
                  {r.account_id === me.id ? ` ${t('(you)')}` : ''}
                </span>
                <span className="small muted truncate">{r.email}</span>
              </span>
              {manage && r.role !== 'self' ? (
                <>
                  <label className="sr-only" htmlFor={`role-${person.id}-${r.account_id}`}>
                    {t('Role for {name}', { name: r.name })}
                  </label>
                  <select
                    id={`role-${person.id}-${r.account_id}`}
                    className="select input-sm"
                    style={{ width: 170 }}
                    value={r.role}
                    onChange={(e) => put(r.account_id, e.target.value as Role, r.share_sensitive)}
                  >
                    {ROLES.filter((x) => x !== 'self' || !hasSelf).map((x) => (
                      <option key={x} value={x}>
                        {t(ROLE_LABEL[x])}
                      </option>
                    ))}
                  </select>
                  {r.role !== 'emergency' && (
                    <label className="check small" title={t('Mental health, sexual and reproductive health, and the journal')}>
                      <input type="checkbox" checked={r.share_sensitive} onChange={(e) => put(r.account_id, r.role, e.target.checked)} />
                      {t('Sensitive')}
                    </label>
                  )}
                  {r.role !== 'emergency' && (
                    <label
                      className="check small"
                      title={mineToo(
                        'Their phone may get my reminders, if they ask for them in their own settings',
                        'Their phone may get {name}’s reminders, if they ask for them in their own settings',
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={r.reminders_allowed}
                        onChange={(e) => void allowReminders(r.account_id, e.target.checked)}
                        aria-label={mineToo('{who}’s phone may get my reminders', '{who}’s phone may get {name}’s reminders', { who: r.name })}
                      />
                      {t('Reminders')}
                    </label>
                  )}
                  <button type="button" className="icon-btn" aria-label={t("Remove {name}'s access", { name: r.name })} onClick={() => remove(r)}>
                    <Icon name="close" size={16} />
                  </button>
                </>
              ) : (
                <span className="row" style={{ gap: 6 }}>
                  <Chip tone="outline">{t(ROLE_LABEL[r.role])}</Chip>
                  {r.share_sensitive && r.role !== 'self' && <Chip tone="outline">{t('Sees sensitive')}</Chip>}
                  {r.reminders_allowed && r.role !== 'self' && r.role !== 'emergency' && <Chip tone="outline">{t('May get reminders')}</Chip>}
                </span>
              )}
            </li>
          ))}
          {!rows.length && <li className="list-row muted">{t('No one yet.')}</li>}
        </ul>
      )}
      {manage && rows.some((r) => r.role !== 'self' && r.role !== 'emergency') && (
        <p className="hint">
          {mineToo(
            'Reminders: their phone may get my medicine and check-in reminders, and a note when reports are ready, on the ntfy topic they set in their own settings, once they ask for them there too. They say whose they are. Emergency-only access never gets them.',
            'Reminders: their phone may get {name}’s medicine and check-in reminders, and a note when reports are ready, on the ntfy topic they set in their own settings, once they ask for them there too. They say whose they are. Emergency-only access never gets them.',
          )}
        </p>
      )}
      {manage && !hasSelf && access.data && (
        <HandoverPanel person={person} adult={access.data.adult} offered={access.data.handover} accounts={accounts.data?.accounts ?? []} me={me} />
      )}
      {manage && me.is_admin && candidates.length > 0 && (
        <div className="grant-form">
          <Field label={t('Give access to')}>
            <select className="select" value={acct} onChange={(e) => setAcct(e.target.value)}>
              <option value="">{t('Choose an account')}</option>
              {candidates.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} · {a.email}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('As')}>
            <select className="select" value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {ROLES.filter((x) => x !== 'self' || !hasSelf).map((x) => (
                <option key={x} value={x}>
                  {t(ROLE_LABEL[x])}
                </option>
              ))}
            </select>
          </Field>
          <label className="check small" title={t('Mental health, sexual and reproductive health, and the journal')}>
            <input type="checkbox" checked={sens} onChange={(e) => setSens(e.target.checked)} disabled={role === 'self' || role === 'emergency'} />
            {t('Share sensitive')}
          </label>
          <Button onClick={grant} busy={busy} disabled={!acct}>
            {t('Give access')}
          </Button>
        </div>
      )}
      {editable && (
        <p className="hint">
          {ROLES.map((r) => `${t(ROLE_LABEL[r])}: ${t(ROLE_HINT[r]).toLowerCase()}`).join(' · ')}.
          {!me.is_admin && ` ${t('To give a new account access, ask your household admin.')}`}
        </p>
      )}
    </div>
  );
}

function EditPersonDialog({ person, onClose }: { person: Person; onClose: () => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [name, setName] = useState(person.name);
  const [fullName, setFullName] = useState(person.full_name ?? '');
  const [birth, setBirth] = useState(person.birth_date ?? '');
  const [sex, setSex] = useState(person.sex ?? '');
  const [blood, setBlood] = useState(person.blood_group ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    if (!name.trim()) {
      setError(t('Enter a name.'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/people/${person.id}`, {
        name: name.trim(),
        full_name: fullName.trim() || null,
        birth_date: birth || null,
        sex: sex || null,
        blood_group: blood.trim() || null,
      });
      await qc.invalidateQueries({ queryKey: keys.me });
      onClose();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={t('Edit {name}', { name: person.name })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={save}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t('Name')}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t('Full name as printed on reports')}>
          <input className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </Field>
        <Field label={t('Birth date')}>
          <input className="input" type="date" max={isoDay()} value={birth} onChange={(e) => setBirth(e.target.value)} />
        </Field>
        <Field label={t('Sex')}>
          <select className="select" value={sex} onChange={(e) => setSex(e.target.value)}>
            <option value="">{t('Not set')}</option>
            <option value="female">{t('Female')}</option>
            <option value="male">{t('Male')}</option>
          </select>
        </Field>
        <Field label={t('Blood group')}>
          <input className="input" value={blood} onChange={(e) => setBlood(e.target.value)} placeholder={t('e.g. B+')} />
        </Field>
      </div>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

const ACTION_TEXT: Record<string, string> = {
  'person.create': 'Created the record',
  'person.update': 'Changed personal details',
  'person.photo': 'Changed the photo',
  'paperwork.replace': 'Replaced an insurance or medical card with a new one',
  'access.set': 'Changed who can see the record',
  'access.remove': 'Removed someone’s access',
  'access.reminders': 'Changed whose phone may get reminders',
  'documents.upload': 'Uploaded documents',
  'document.update': 'Changed a document’s details',
  'document.confirm': 'Confirmed a report',
  'document.delete': 'Deleted a document',
  'result.edit': 'Corrected a value',
  'medication.add': 'Added a medicine',
  'medication.change': 'Changed a dose',
  'account.create': 'Created an account',
  'record.view': 'Looked at the record',
  'emergency.view': 'Opened the emergency card',
  'emergency.kept': 'Kept a copy of the emergency card on a device',
  'mcp.read': 'Read it through another AI tool (MCP)',
  'ai.sent': 'Sent a question to an AI outside the network',
  'ai.report_sent': 'Sent a report’s text to an AI outside the network',
};

function ActivityDialog({ person, onClose }: { person: Person; onClose: () => void }) {
  const { t, dateTime } = useI18n();
  const audit = useAudit(person.id);
  const events = audit.data?.events ?? [];
  return (
    <Dialog
      open
      onClose={onClose}
      title={t("Activity on {name}'s record", { name: person.name })}
      description={t('Who viewed or changed what, and when. The latest 200 entries.')}
      wide
    >
      {audit.isLoading ? (
        <Skeleton h={200} />
      ) : audit.error ? (
        <p className="error-text">{errorMessage(audit.error)}</p>
      ) : events.length ? (
        <ul className="list audit-list">
          {events.map((e, i) => {
            const detail = e.detail
              ? Object.entries(e.detail)
                  .filter(([k]) => !['document', 'result', 'account'].includes(k))
                  .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${String(v)}`)
                  .join(' · ')
              : '';
            return (
              <li key={i} className="list-row">
                <span className="num muted" style={{ minWidth: 150 }}>
                  {dateTime(e.at)}
                </span>
                <span className="grow">
                  <strong>{e.who}</strong> · {ACTION_TEXT[e.action] ? t(ACTION_TEXT[e.action]) : e.action}
                  {detail && <span className="muted"> · {detail}</span>}
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">{t('Nothing recorded yet.')}</p>
      )}
    </Dialog>
  );
}

function DeletePersonDialog({ person, onClose }: { person: Person; onClose: () => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const match = typed.trim().toLowerCase() === person.name.trim().toLowerCase();
  const del = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.del(`/people/${person.id}`);
      await qc.invalidateQueries({ queryKey: keys.me });
      toast.show(t("{name}'s record was deleted", { name: person.name }));
      onClose();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={t("Delete {name}'s record", { name: person.name })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Keep it')}
          </Button>
          <Button variant="danger" busy={busy} disabled={!match} onClick={del}>
            {t('Delete for good')}
          </Button>
        </>
      }
    >
      <p>
        {t("This removes every report, value, medicine, visit and note in {name}'s record. It can’t be undone, except by restoring a backup.", { name: person.name })}
      </p>
      <Field label={t('Type “{name}” to confirm', { name: person.name })}>
        <input className="input" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
      </Field>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}
