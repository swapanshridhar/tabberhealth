import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useCare, useDoctors } from '@/api/hooks';
import type { DoctorEntry, DoctorGroup, NotConnected } from '@/api/types';
import { Button, Dialog, EmptyState, ErrorState, Field, FormError, Icon, IconButton, PageHeader, PageLoading } from '@/components/ui';
import { fmtDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import './doctors/doctors.css';

const ROLES: [string, string][] = [
  ['diagnosed', 'Diagnosed'],
  ['ordered', 'Asked for'],
  ['performed', 'Did or read'],
  ['prescribed', 'Prescribed'],
  ['upcoming', 'Coming up'],
  ['visit', 'Visits'],
  ['referred', 'Referred'],
  ['referred_to', 'Referred to them'],
  ['care_team', 'On the care team'],
  ['at', 'Reports and tests from here'],
];
const THING: Record<string, string> = { diagnosis: 'Diagnosis', medicine: 'Medicine', report: 'Report', scan: 'Test or scan' };

function summary(g: DoctorGroup): string {
  const counts = ROLES.map(([role, label]) => [label, g.entries.filter((e) => e.role === role).length] as const).filter(([, n]) => n);
  const bits = counts.map(([label, n]) => `${label} ${n}`);
  return [...bits, g.last_on ? `Last ${fmtDate(g.last_on)}` : null].filter(Boolean).join(' · ');
}

function recordPath(e: DoctorEntry): string | null {
  const r = e.record;
  if (!r) return null;
  return { visit: `visits/${r.id}`, scan: `imaging?scan=${r.id}`, report: `review/${r.id}`, medicine: 'medicines', diagnosis: 'profile' }[r.type];
}

function Entry({ e, canEdit, onRemove }: { e: DoctorEntry; canEdit: boolean; onRemove: (e: DoctorEntry) => void }) {
  const { to } = usePerson();
  const path = recordPath(e);
  const meta = [e.on ? fmtDate(e.on) : 'No date', e.place, e.ordered_on ? `asked for ${fmtDate(e.ordered_on)}` : null, e.from ? `from ${e.from}` : null].filter(Boolean).join(' · ');
  const removable = canEdit && (e.record?.type === 'diagnosis' || e.record?.type === 'medicine');
  return (
    <li className="doctor-entry">
      <div className="grow stack" style={{ gap: 0, minWidth: 0 }}>
        <span className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
          {path ? <Link to={to(path)}>{e.what}</Link> : <span>{e.what}</span>}
          {e.to_check && <span className="badge">To check</span>}
        </span>
        <span className="small muted">{meta}</span>
        {e.follow_up.map((f) => (
          <span key={f} className="small">
            Follow-up: {f}
          </span>
        ))}
      </div>
      {removable && <IconButton icon="trash" label={`Remove the connection to ${e.what}`} onClick={() => onRemove(e)} />}
    </li>
  );
}

function Group({
  g,
  others,
  notConnected,
  canEdit,
  onChanged,
  pcp,
}: {
  g: DoctorGroup;
  others: DoctorGroup[];
  notConnected: NotConnected[];
  canEdit: boolean;
  onChanged: () => void;
  /** The person's primary care doctor's name, from their care team. */
  pcp: string | null;
}) {
  const { person } = usePerson();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [merging, setMerging] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const base = `/people/${person.id}/doctors`;
  const unmerge = async (key: string) => {
    try {
      await api.post(`${base}/unmerge`, { kind: g.kind, key });
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const remove = async (e: DoctorEntry) => {
    try {
      await api.post(`${base}/disconnect`, { type: e.record?.type, id: e.record?.id });
      onChanged();
    } catch (x) {
      toast.error(errorMessage(x));
    }
  };
  const qc = useQueryClient();
  const isPcp = g.kind === 'doctor' && !!pcp && g.names.some((n) => n.name.toLowerCase() === pcp.toLowerCase());
  const makePcp = async () => {
    try {
      const out = await api.post<{ ended: { name: string } | null }>(`/people/${person.id}/care`, {
        role: 'primary_care',
        name: g.name,
        address: g.address,
        since: new Date().toISOString().slice(0, 10),
      });
      for (const k of [keys.care(person.id), keys.emergency(person.id), keys.summary(person.id)]) qc.invalidateQueries({ queryKey: k });
      toast.show(out.ended ? `${g.name} is now the primary care doctor. ${out.ended.name} moved to past, on Profile.` : `${g.name} is now the primary care doctor, on Profile.`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const merged = g.names.filter((n) => n.merged);
  return (
    <li className="doctor-row">
      <button type="button" className="doctor-head" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="grow stack" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong">{g.name}</span>
          <span className="small muted">{summary(g)}</span>
        </span>
        {isPcp && <span className="badge">Primary care</span>}
        {g.to_check && <span className="badge">To check</span>}
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={18} />
      </button>
      {open && (
        <div className="doctor-body stack">
          {g.address && <span className="small">{g.address}</span>}
          {merged.length > 0 && (
            <div className="stack-sm">
              <span className="eyebrow">Also printed as</span>
              <ul className="list">
                {merged.map((n) => (
                  <li key={n.key} className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
                    <span>{n.name}</span>
                    {canEdit && (
                      <Button size="sm" variant="ghost" onClick={() => unmerge(n.key)} aria-label={`Separate ${n.name}`}>
                        Separate
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {ROLES.map(([role, label]) => {
            const rows = g.entries.filter((e) => e.role === role);
            return rows.length ? (
              <div key={role} className="stack-sm">
                <span className="eyebrow">{label}</span>
                <ul className="list">
                  {rows.map((e, i) => (
                    <Entry key={i} e={e} canEdit={canEdit} onRemove={remove} />
                  ))}
                </ul>
              </div>
            ) : null;
          })}
          {canEdit && (
            <div className="row-wrap" style={{ gap: 8 }}>
              {g.kind === 'doctor' && !isPcp && (
                <Button size="sm" variant="ghost" onClick={makePcp}>
                  Make primary care doctor
                </Button>
              )}
              {others.length > 0 && (
                <Button size="sm" variant="ghost" onClick={() => setMerging(true)}>
                  Join with another name
                </Button>
              )}
              {g.kind === 'doctor' && notConnected.length > 0 && (
                <Button size="sm" variant="ghost" icon="link" onClick={() => setConnecting(true)}>
                  Connect something
                </Button>
              )}
            </div>
          )}
        </div>
      )}
      {merging && <MergeDialog g={g} others={others} onClose={() => setMerging(false)} onDone={onChanged} />}
      {connecting && <ConnectDialog g={g} items={notConnected} onClose={() => setConnecting(false)} onDone={onChanged} />}
    </li>
  );
}

function MergeDialog({ g, others, onClose, onDone }: { g: DoctorGroup; others: DoctorGroup[]; onClose: () => void; onDone: () => void }) {
  const { person } = usePerson();
  const [other, setOther] = useState(others[0]?.key ?? '');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/doctors/merge`, { kind: g.kind, key: other, into: g.key });
      onDone();
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Join with ${g.name}`}
      description="Only join names you know are the same. TabberHealth never joins them for you, and you can separate them again."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" busy={busy} onClick={save}>
            Join
          </Button>
        </>
      }
    >
      <Field label="The same as">
        <select className="select" value={other} onChange={(e) => setOther(e.target.value)}>
          {others.map((o) => (
            <option key={o.key} value={o.key}>
              {o.name}
            </option>
          ))}
        </select>
      </Field>
      <FormError error={err} />
    </Dialog>
  );
}

function ConnectDialog({ g, items, onClose, onDone }: { g: DoctorGroup; items: NotConnected[]; onClose: () => void; onDone: () => void }) {
  const { person } = usePerson();
  const [pick, setPick] = useState(`${items[0]?.type}:${items[0]?.id}`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async () => {
    const [type, id] = pick.split(':');
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/doctors/connect`, { type, id, name: g.name });
      onDone();
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Connect to ${g.name}`}
      description="Things with no doctor against them yet."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" busy={busy} onClick={save}>
            Connect
          </Button>
        </>
      }
    >
      <Field label="What to connect">
        <select className="select" value={pick} onChange={(e) => setPick(e.target.value)}>
          {items.map((i) => (
            <option key={`${i.type}:${i.id}`} value={`${i.type}:${i.id}`}>
              {THING[i.type]}: {i.label}
              {i.on ? `, ${fmtDate(i.on)}` : ''}
            </option>
          ))}
        </select>
      </Field>
      <FormError error={err} />
    </Dialog>
  );
}

export default function Doctors() {
  const { person, canEdit } = usePerson();
  const { t } = useI18n();
  const pid = person.id;
  useDocumentTitle(`${t('Doctors')} · ${person.name}`);
  const q = useDoctors(pid);
  const care = useCare(pid);
  const qc = useQueryClient();
  const pcp = care.data?.providers.find((c) => c.role === 'primary_care' && c.current)?.name ?? null;
  if (q.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (q.error) return <div className="main-inner"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const doctors = q.data?.doctors ?? [];
  const clinics = q.data?.clinics ?? [];
  const notConnected = q.data?.not_connected ?? [];
  const changed = () => {
    qc.invalidateQueries({ queryKey: keys.doctors(pid) });
    qc.invalidateQueries({ queryKey: keys.profile(pid) });
    qc.invalidateQueries({ queryKey: keys.imaging(pid) });
    qc.invalidateQueries({ queryKey: keys.meds(pid) });
  };
  const list = (groups: DoctorGroup[]) => (
    <ul className="card list">
      {groups.map((g) => (
        <Group key={g.key} g={g} others={groups.filter((o) => o.key !== g.key)} notConnected={notConnected} canEdit={canEdit} onChanged={changed} pcp={pcp} />
      ))}
    </ul>
  );
  return (
    <div className="main-inner">
      <PageHeader title={t('Doctors')} sub={`Who has looked after ${person.name}, and what connects them to the record`} />
      <p className="small muted">Each line comes from a report, a hospital or something typed in. Two names are only treated as one person when you join them.</p>
      {doctors.length === 0 && clinics.length === 0 ? (
        <EmptyState title="No doctors yet" icon="visits">
          Doctors and clinics appear here from visits, reports, tests and medicines.
        </EmptyState>
      ) : (
        <>
          {doctors.length > 0 && (
            <section className="stack" aria-labelledby="doctors-h">
              <h2 id="doctors-h">Doctors</h2>
              {list(doctors)}
            </section>
          )}
          {clinics.length > 0 && (
            <section className="stack" aria-labelledby="clinics-h">
              <h2 id="clinics-h">Clinics and labs</h2>
              {list(clinics)}
            </section>
          )}
        </>
      )}
    </div>
  );
}
