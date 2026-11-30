import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useProfile } from '@/api/hooks';
import type { Person, ProfileItem, ProfileKind } from '@/api/types';
import { ReportNames, cleanNames } from '@/components/people/ReportNames';
import { Avatar, Button, Chip, Dialog, ErrorState, Field, FormError, Icon, IconButton, PageHeader, PageLoading, Switch } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { ageFrom } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { CareTeam } from './profile/CareTeam';
import { CoverageCards } from './profile/Coverage';
import './Profile.css';

interface KindDef {
  title: string;
  one: string;
  name: string;
  namePh: string;
  detail: string;
  detailPh: string;
  from?: string;
  to?: string;
  empty: string;
}

const KINDS: Record<ProfileKind, KindDef> = {
  condition: {
    title: 'Conditions',
    one: 'condition',
    name: 'Condition',
    namePh: 'High cholesterol',
    detail: 'Notes',
    detailPh: 'Found on a routine blood test',
    from: 'Since',
    to: 'Resolved on',
    empty: 'Long-term conditions go on the emergency card and the prep sheet.',
  },
  allergy: {
    title: 'Allergies',
    one: 'allergy',
    name: 'Allergic to',
    namePh: 'Penicillin',
    detail: 'Reaction and severity',
    detailPh: 'Rash, moderate',
    from: 'First noticed',
    empty: 'No allergies recorded. If there are none, that is worth knowing too.',
  },
  vaccination: {
    title: 'Vaccinations',
    one: 'vaccination',
    name: 'Vaccine',
    namePh: 'Tetanus booster',
    detail: 'Dose or batch',
    detailPh: 'Dose 2',
    from: 'Given on',
    to: 'Next due',
    empty: 'Add vaccinations with a next-due date and they show here when they’re coming up.',
  },
  procedure: {
    title: 'Surgeries and procedures',
    one: 'procedure',
    name: 'Procedure',
    namePh: 'Appendectomy',
    detail: 'Where, notes',
    detailPh: 'City Hospital',
    from: 'Date',
    empty: 'Past operations and procedures a new doctor would ask about.',
  },
  family: {
    title: 'Family history',
    one: 'family history item',
    name: 'Relative',
    namePh: 'Father',
    detail: 'Condition, age',
    detailPh: 'Heart attack at 58; type 2 diabetes',
    empty: 'Conditions in parents and siblings change what doctors look for.',
  },
  smoking: {
    title: 'Smoking',
    one: 'smoking status',
    name: 'Status',
    namePh: 'Never smoked',
    detail: 'Notes',
    detailPh: 'Quit in 2015',
    from: 'As of',
    empty: 'Whether they smoke, or used to. Doctors ask at most visits.',
  },
  care_plan: {
    title: 'Care plans',
    one: 'care plan',
    name: 'Plan',
    namePh: 'Diabetes care plan',
    detail: 'What it covers',
    detailPh: 'Diet, exercise and a check every 3 months',
    from: 'From',
    to: 'Until',
    empty: 'A plan agreed with a doctor for a long-term condition.',
  },
  goal: {
    title: 'Goals',
    one: 'goal',
    name: 'Goal',
    namePh: 'Walk 30 minutes a day',
    detail: 'Target and progress',
    detailPh: 'HbA1c below 7%',
    from: 'Started',
    to: 'By',
    empty: 'Goals set with a doctor, and how they are going.',
  },
  implant: {
    title: 'Implants',
    one: 'implant',
    name: 'Implant',
    namePh: 'Coronary stent',
    detail: 'Make and model',
    detailPh: 'Medtronic, Resolute Onyx',
    empty: 'Stents, pacemakers, joint replacements. They go on the emergency card.',
  },
  contact: {
    title: 'Emergency contacts',
    one: 'contact',
    name: 'Name',
    namePh: 'Jamie Example',
    detail: 'Phone and relation',
    detailPh: '555 0100 · partner',
    empty: 'Who to call. They are printed on the emergency card.',
  },
};
const ORDER: ProfileKind[] = ['condition', 'allergy', 'vaccination', 'procedure', 'implant', 'family', 'smoking', 'care_plan', 'goal', 'contact'];
const BLOOD = ['A+', 'A−', 'B+', 'B−', 'AB+', 'AB−', 'O+', 'O−'];

/** Add, replace or remove their photo. Each happens at once, not with the Save beside it. */
function PhotoControl({ person }: { person: Person }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const change = async (send: () => Promise<unknown>, said: string) => {
    setBusy(true);
    setErr(null);
    try {
      await send();
      await qc.invalidateQueries({ queryKey: keys.me });
      toast.show(said);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const chosen = (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append('photo', file, file.name);
    void change(() => api.upload(`/people/${person.id}/photo`, form), person.photo_url ? t('Photo replaced') : t('Photo added'));
  };
  return (
    <div className="profile-photo">
      <Avatar person={person} size="xl" />
      <div className="stack-sm">
        <div className="row-wrap" style={{ gap: 8 }}>
          <Button size="sm" icon="camera" busy={busy} onClick={() => input.current?.click()}>
            {person.photo_url ? t('Replace photo') : t('Add a photo')}
          </Button>
          {person.photo_url && (
            <Button size="sm" variant="ghost" icon="trash" disabled={busy} onClick={() => void change(() => api.del(`/people/${person.id}/photo`), t('Photo removed'))}>
              {t('Remove photo')}
            </Button>
          )}
        </div>
        <span className="hint">{t('Shown instead of {name}’s initial, only to people who can already see this record.', { name: person.name })}</span>
      </div>
      <input
        ref={input}
        type="file"
        accept="image/*,.heic,.heif"
        hidden
        aria-label={t('Choose a photo')}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ''; // so the same photo can be chosen again
          chosen(file);
        }}
      />
      <FormError error={err} />
    </div>
  );
}

function PersonDialog({ open, onClose, person }: { open: boolean; onClose: () => void; person: Person }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const [v, setV] = useState({ name: '', full_name: '', other_names: [] as string[], birth_date: '', sex: '', blood_group: '' });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (open) {
      setV({
        name: person.name,
        full_name: person.full_name ?? '',
        other_names: person.other_names ?? [],
        birth_date: person.birth_date ?? '',
        sex: person.sex ?? '',
        blood_group: person.blood_group ?? '',
      });
      setErr(null);
    }
    // not on `person`: a new photo while this is open must not undo what's been typed
  }, [open, person.id]);
  const submit = async () => {
    if (!v.name.trim()) return setErr(new Error(t('A short name is needed.')));
    setBusy(true);
    try {
      await api.patch(`/people/${person.id}`, {
        name: v.name.trim(),
        full_name: v.full_name.trim() || v.name.trim(),
        other_names: cleanNames(v.other_names),
        birth_date: v.birth_date || null,
        sex: v.sex || null,
        blood_group: v.blood_group || null,
      });
      await qc.invalidateQueries({ queryKey: keys.me });
      qc.invalidateQueries({ queryKey: keys.emergency(person.id) });
      toast.show(t('Saved'));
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
      title={t('Edit details')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <PhotoControl person={person} />
      <div className="form-grid">
        <Field label={t('Name')} hint={t('What the family calls them')}>
          <input className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} />
        </Field>
        <ReportNames
          fullName={v.full_name}
          onFullName={(x) => setV({ ...v, full_name: x })}
          others={v.other_names}
          onOthers={(x) => setV({ ...v, other_names: x })}
          hint={t('Used to check each report is for the right person')}
        />
        <Field label={t('Birth date')} hint={t('Also checked against reports')}>
          <input type="date" className="input" value={v.birth_date} onChange={(e) => setV({ ...v, birth_date: e.target.value })} />
        </Field>
        <Field label={t('Sex')} hint={t('Some lab ranges depend on it')}>
          <select className="select" value={v.sex} onChange={(e) => setV({ ...v, sex: e.target.value })}>
            <option value="">{t('Not set')}</option>
            <option value="female">{t('Female')}</option>
            <option value="male">{t('Male')}</option>
          </select>
        </Field>
        <Field label={t('Blood group')}>
          <select className="select" value={v.blood_group} onChange={(e) => setV({ ...v, blood_group: e.target.value })}>
            <option value="">{t('Not known')}</option>
            {BLOOD.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <FormError error={err} />
    </Dialog>
  );
}

function AddItemDialog({ kind, onClose, pid }: { kind: ProfileKind | null; onClose: () => void; pid: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const d = kind ? KINDS[kind] : null;
  const [v, setV] = useState({ name: '', detail: '', date_from: '', date_to: '', sensitive: false, diagnosed_by: '' });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (kind) {
      setV({ name: '', detail: '', date_from: '', date_to: '', sensitive: false, diagnosed_by: '' });
      setErr(null);
    }
  }, [kind]);
  const submit = async () => {
    if (!kind || !d) return;
    if (!v.name.trim()) return setErr(new Error(t('Fill in “{field}”.', { field: t(d.name) })));
    setBusy(true);
    try {
      await api.post(`/people/${pid}/profile`, {
        kind,
        name: v.name.trim(),
        detail: v.detail.trim() || null,
        date_from: v.date_from || null,
        date_to: v.date_to || null,
        sensitive: v.sensitive,
        diagnosed_by: ((kind === 'condition' || kind === 'procedure') && v.diagnosed_by.trim()) || null,
      });
      for (const k of [keys.doctors(pid), keys.profile(pid), keys.emergency(pid), keys.timeline(pid), ['prep', pid]]) qc.invalidateQueries({ queryKey: k });
      toast.show(t('{name} added', { name: v.name.trim() }));
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={!!kind}
      onClose={onClose}
      title={d ? t('Add {what}', { what: t(d.one) }) : t('Add')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Add')}
          </Button>
        </>
      }
    >
      {d && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <Field label={t(d.name)}>
            <input className="input" value={v.name} placeholder={t(d.namePh)} onChange={(e) => setV({ ...v, name: e.target.value })} autoFocus />
          </Field>
          <Field label={t(d.detail)} hint={t('Optional')}>
            <input className="input" value={v.detail} placeholder={t(d.detailPh)} onChange={(e) => setV({ ...v, detail: e.target.value })} />
          </Field>
          {kind === 'procedure' && (
            <Field label={t('Done by')} hint={t('Optional')}>
              <input className="input" value={v.diagnosed_by} onChange={(e) => setV({ ...v, diagnosed_by: e.target.value })} />
            </Field>
          )}
          {kind === 'condition' && (
            <Field label={t('Diagnosed by')} hint={t('Optional. It connects this to the doctor on the Doctors page')}>
              <input className="input" value={v.diagnosed_by} onChange={(e) => setV({ ...v, diagnosed_by: e.target.value })} />
            </Field>
          )}
          {(d.from || d.to) && (
            <div className="form-grid">
              {d.from && (
                <Field label={t(d.from)}>
                  <input type="date" className="input" value={v.date_from} onChange={(e) => setV({ ...v, date_from: e.target.value })} />
                </Field>
              )}
              {d.to && (
                <Field label={t(d.to)}>
                  <input type="date" className="input" value={v.date_to} onChange={(e) => setV({ ...v, date_to: e.target.value })} />
                </Field>
              )}
            </div>
          )}
          <Switch
            checked={v.sensitive}
            onChange={(b) => setV({ ...v, sensitive: b })}
            label={t('Sensitive')}
            hint={t('Mental, sexual or reproductive health. Hidden from caregivers and viewers unless the owner shares it, and never printed on the emergency card.')}
          />
          <FormError error={err} />
          <button type="submit" hidden />
        </form>
      )}
    </Dialog>
  );
}

function itemMeta(kind: ProfileKind, i: ProfileItem, { t, date, relDay }: ReturnType<typeof useI18n>): string {
  const parts: string[] = [];
  if (i.detail) parts.push(i.detail);
  if (kind === 'vaccination') {
    if (i.date_from) parts.push(t('given {date}', { date: date(i.date_from) }));
    if (i.date_to) parts.push(t('next due {date} ({when})', { date: date(i.date_to), when: relDay(i.date_to) }));
  } else if (kind === 'condition') {
    if (i.diagnosed_by) parts.push(t('diagnosed by {name}', { name: i.diagnosed_by }));
    if (i.date_from) parts.push(t('since {date}', { date: i.date_from.slice(0, 4) }));
    if (i.date_to) parts.push(t('resolved {date}', { date: date(i.date_to) }));
  } else if (kind === 'procedure') {
    if (i.diagnosed_by) parts.push(t('by {name}', { name: i.diagnosed_by }));
    if (i.date_from) parts.push(date(i.date_from));
  } else if (i.date_from) {
    parts.push(date(i.date_from));
  }
  return parts.join(' · ');
}

export default function Profile() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const i18n = useI18n();
  const { t, date } = i18n;
  useDocumentTitle(`${t('Profile')} · ${person.name}`);
  useAskContext({ label: t('Profile'), context: 'profile' });
  const profile = useProfile(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState<ProfileKind | null>(null);
  const items = profile.data?.items ?? [];
  const age = ageFrom(person.birth_date);

  const remove = async (i: ProfileItem) => {
    const prev = qc.getQueryData<{ items: ProfileItem[] }>(keys.profile(pid));
    qc.setQueryData<{ items: ProfileItem[] }>(keys.profile(pid), (d) => (d ? { items: d.items.filter((x) => x.id !== i.id) } : d));
    try {
      await api.del(`/people/${pid}/profile/${i.id}`);
      for (const k of [keys.emergency(pid), keys.timeline(pid), ['prep', pid]]) qc.invalidateQueries({ queryKey: k });
      toast.show(t('{name} removed', { name: i.name }));
    } catch (e) {
      qc.setQueryData(keys.profile(pid), prev);
      toast.error(errorMessage(e));
    }
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Profile')}
        sub={t("{name}'s health background, for any new doctor", { name: person.name })}
        actions={
          <div className="row-wrap" style={{ gap: 8 }}>
            <Link to={to('doctors')} className="btn">
              <Icon name="doctors" size={18} /> {t('Doctors')}
            </Link>
            <Link to={to('emergency')} className="btn">
              <Icon name="emergency" size={18} /> {t('Emergency card')}
            </Link>
          </div>
        }
      />

      <section className="card card-pad profile-head" aria-label={t('Details')}>
        <Avatar person={person} size="xl" />
        <dl className="profile-facts">
          <div>
            <dt>{t('Name')}</dt>
            <dd>{person.name}</dd>
          </div>
          <div>
            <dt>{t('Full name on reports')}</dt>
            <dd>{person.full_name || <span className="muted">{t('Not set')}</span>}</dd>
          </div>
          {person.other_names?.length > 0 && (
            <div>
              <dt>{t('Also printed as')}</dt>
              <dd className="report-names-list">
                {person.other_names.map((n) => (
                  <span key={n}>{n}</span>
                ))}
              </dd>
            </div>
          )}
          <div>
            <dt>{t('Born')}</dt>
            <dd className="num">{person.birth_date ? `${date(person.birth_date)}${age != null ? ` · ${age}` : ''}` : <span className="muted">{t('Not set')}</span>}</dd>
          </div>
          <div>
            <dt>{t('Sex')}</dt>
            <dd>{person.sex ? t(person.sex[0].toUpperCase() + person.sex.slice(1)) : <span className="muted">{t('Not set')}</span>}</dd>
          </div>
          <div>
            <dt>{t('Blood group')}</dt>
            <dd>{person.blood_group || <span className="muted">{t('Not known')}</span>}</dd>
          </div>
        </dl>
        {canEdit && (
          <div className="row-wrap" style={{ gap: 8 }}>
            <Button icon="camera" onClick={() => setEditing(true)}>
              {person.photo_url ? t('Change photo') : t('Add a photo')}
            </Button>
            <Button icon="edit" onClick={() => setEditing(true)}>
              {t('Edit')}
            </Button>
          </div>
        )}
      </section>

      {person.role !== 'emergency' && (
      <div className="profile-grid coverage-grid" role="group" aria-label={t('Coverage and care')}>
        <CoverageCards pid={pid} personName={person.name} canEdit={canEdit} />
        <div className="stack">
          <CareTeam pid={pid} personName={person.name} canEdit={canEdit} />
        </div>
      </div>
      )}

      {profile.isLoading ? (
        <PageLoading />
      ) : profile.error ? (
        <ErrorState error={profile.error} retry={() => profile.refetch()} />
      ) : (
        <div className="profile-grid">
          {ORDER.map((kind) => {
            const d = KINDS[kind];
            const list = items.filter((i) => i.kind === kind);
            return (
              <section key={kind} className="card card-pad stack" aria-labelledby={`pk-${kind}`}>
                <div className="spread">
                  <h2 id={`pk-${kind}`} className="profile-h2">
                    {t(d.title)}
                  </h2>
                  {canEdit && (
                    <Button size="sm" variant="ghost" icon="plus" onClick={() => setAdding(kind)} aria-label={t('Add {what}', { what: t(d.one) })}>
                      {t('Add')}
                    </Button>
                  )}
                </div>
                {list.length ? (
                  <ul className="list">
                    {list.map((i) => {
                      const meta = itemMeta(kind, i, i18n);
                      const resolved = kind === 'condition' && i.date_to;
                      return (
                        <li key={i.id} className="profile-row">
                          <div className="grow stack" style={{ gap: 0 }}>
                            <span className={`strong ${resolved ? 'muted' : ''}`}>
                              {i.name} {i.sensitive && <Chip tone="accent">{t('Sensitive')}</Chip>}
                            </span>
                            {meta && <span className="small muted">{meta}</span>}
                          </div>
                          {canEdit && <IconButton icon="trash" label={t('Remove {name}', { name: i.name })} onClick={() => remove(i)} />}
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="small muted">{t(d.empty)}</p>
                )}
              </section>
            );
          })}
        </div>
      )}

      {canEdit && <PersonDialog open={editing} onClose={() => setEditing(false)} person={person} />}
      <AddItemDialog kind={adding} onClose={() => setAdding(null)} pid={pid} />
    </div>
  );
}
