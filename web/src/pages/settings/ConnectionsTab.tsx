import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useConnectionSettings, useConnections, useHospitals } from '@/api/hooks';
import type { AccessLasts, Connection, ConnectionService, ConnectionSettings, Connections, Hospital, Me } from '@/api/types';
import { Button, Chip, Dialog, ErrorState, Field, FormError, Icon, Segmented, SkeletonCard, Switch } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { useUpload } from '@/components/upload/Upload';
import { MailImport } from './MailImport';
import { PasswordInput } from './PasswordInput';

type Translate = (text: string, vars?: Record<string, string | number>) => string;

const COMES_IN =
  'Records only come in. TabberHealth signs in where you say and asks for that person’s own records; nothing about anyone’s health is sent out.';

/**
 * Connections that bring a person's own records in from their health system (SMART on FHIR, such as Epic MyChart) or from
 * Whoop. Whoever runs the server decides whether it may reach them at all; a household admin turns each on; someone who
 * keeps a person's record connects it for them.
 */
export function ConnectionsTab({ me }: { me: Me }) {
  const { t } = useI18n();
  const q = useConnections();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const problem = params.get('problem');

  useEffect(() => {
    if (params.get('connected')) {
      toast.show(t('Connected. Bringing records in now.'));
      qc.invalidateQueries({ queryKey: keys.connections });
      setParams({}, { replace: true });
    }
  }, [params, setParams, toast, qc, t]);

  return (
    <div className="settings-section">
      <header>
        <h2>{t('Connections')}</h2>
        <p>
          {t('Bring someone’s readings in from their devices and their records from their health system’s patient portal, and keep them up to date.')}{' '}
          {t(COMES_IN)}
        </p>
      </header>
      {problem && (
        <div className="banner banner-out" role="alert">
          <Icon name="warn" size={18} />
          <div className="banner-body">
            <strong>{t('Not connected.')}</strong> {problem}
          </div>
          <Button size="sm" variant="ghost" onClick={() => setParams({}, { replace: true })}>
            {t('Dismiss')}
          </Button>
        </div>
      )}
      {q.isLoading ? (
        <SkeletonCard lines={3} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : q.data && !q.data.available ? (
        <section className="card card-pad stack" aria-labelledby="conn-off">
          <h3 id="conn-off">{t('Not available on this server')}</h3>
          <p>{q.data.why}</p>
          {me.is_admin && (
            <p className="small muted">
              {t(
                'It needs the outside addresses it may reach to be listed in TabberHealth’s settings on the server, and this server’s own address. The install guide’s “Connections” section says how.',
              )}
            </p>
          )}
        </section>
      ) : q.data ? (
        <>
          {me.is_admin && <HouseholdCard data={q.data} />}
          {me.is_admin && <MailImport />}
          <PeopleConnections data={q.data} isAdmin={me.is_admin} />
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------- the household's settings (admin)

const REGISTER: Record<ConnectionService, string> = {
  smart:
    'The client ID from the app your household registered at fhir.epic.com (or with another health system). One registration covers every hospital that uses Epic. A client secret is only needed for a confidential app, which can keep checking without anyone signing in again. Epic gives each hospital its own, which you add when you first connect it; one entered here is used for any hospital without its own.',
  whoop: 'The client ID and secret from the app your household registered on Whoop’s developer dashboard.',
  wyze: 'Nothing to register for the household: each person signs in with their own Wyze account and the developer key they make at Wyze.',
};

function HouseholdCard({ data }: { data: Connections }) {
  const { t, rich } = useI18n();
  const s = useConnectionSettings();
  const qc = useQueryClient();
  const toast = useToast();
  const [every, setEvery] = useState<'6' | '12' | '24'>('6');
  useEffect(() => {
    if (s.data) setEvery(String(s.data.every_hours) as '6' | '12' | '24');
  }, [s.data]);

  const saveEvery = async (v: '6' | '12' | '24') => {
    setEvery(v);
    try {
      await api.put('/settings/connections', { every_hours: Number(v) });
      qc.invalidateQueries({ queryKey: keys.connections });
      toast.show(t('Checking every {n} hours', { n: v }));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  if (s.isLoading || !s.data) return <SkeletonCard lines={3} />;
  return (
    <section className="card card-pad stack" aria-labelledby="conn-household">
      <h3 id="conn-household">{t('For the household')}</h3>
      <p className="small muted">
        {t(
          'Only you, as a household admin, see this. Turn on what your household uses, with the app registration you made for it. Then anyone who keeps a person’s record can connect it below.',
        )}
      </p>
      <ServiceSettings service="smart" title="Hospital records" data={data} />
      <HospitalKinds lacks={s.data.smart_lacks} older={s.data.smart_older} />
      <HospitalSecrets rows={s.data.hospital_secrets} />
      <ServiceSettings service="whoop" title="Whoop" data={data} />
      <ServiceSettings service="wyze" title="Wyze scale" data={data} />
      <div className="stack-sm">
        <span className="label">{t('Check hospital records every')}</span>
        <Segmented
          label={t('Check hospital records every')}
          value={every}
          onChange={saveEvery}
          options={[
            { value: '6', label: t('6 hours') },
            { value: '12', label: t('12 hours') },
            { value: '24', label: t('day') },
          ]}
        />
      </div>
      <DeviceTimes times={s.data.device_times} />
      <details className="disclosure">
        <summary>{t('What this server may reach')}</summary>
        <div className="stack-sm small">
          <p>
            {rich('Set by whoever runs the server: {hosts}. Nothing else outside your home can be reached by a connection.', {
              hosts: <strong className="conn-name">{s.data.hosts.join(', ')}</strong>,
            })}
          </p>
          <p>
            {rich('The address to register as the redirect (callback) address: {address}', {
              address: <code className="mono conn-name">{s.data.redirect_uri}</code>,
            })}
          </p>
        </div>
      </details>
    </section>
  );
}

/** When Whoop and Wyze are checked: at these times every day, on the server's clock. */
function DeviceTimes({ times }: { times: string[] }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState(times);
  useEffect(() => setV(times), [times]);

  const save = async (next: string[]) => {
    const kept = [...new Set(next.filter(Boolean))].sort();
    setV(kept.length ? next : times);
    if (!kept.length || kept.join() === times.join()) return;
    try {
      await api.put('/settings/connections', { device_times: kept });
      qc.invalidateQueries({ queryKey: keys.connections });
      qc.invalidateQueries({ queryKey: keys.connectionSettings });
      toast.show(t('Checking Whoop and Wyze at {times}', { times: listed(kept, t) }));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <div className="stack-sm">
      <span className="label" id="device-times">
        {t('Check Whoop and Wyze every day at')}
      </span>
      <div className="row-wrap" role="group" aria-labelledby="device-times">
        {v.map((tm, i) => (
          <span key={i} className="row-wrap">
            <input
              className="input"
              type="time"
              aria-label={t('Time {n}', { n: i + 1 })}
              value={tm}
              onChange={(e) => setV(v.map((x, j) => (j === i ? e.target.value : x)))}
              onBlur={() => save(v)}
              style={{ maxWidth: 140 }}
            />
            {v.length > 1 && (
              <Button size="sm" variant="ghost" aria-label={t('Remove {time}', { time: tm })} onClick={() => save(v.filter((_, j) => j !== i))}>
                <Icon name="close" size={16} />
              </Button>
            )}
          </span>
        ))}
        {v.length < 4 && (
          <Button size="sm" variant="ghost" onClick={() => setV([...v, ''])}>
            {t('Add a time')}
          </Button>
        )}
      </div>
      <p className="xs muted">{t('On the server’s clock. A device’s readings come in at these times, or when someone presses Check now.')}</p>
    </div>
  );
}

/** The hospitals with a secret of their own. Each can be replaced or forgotten; none can be read back. */
function HospitalSecrets({ rows }: { rows: { address: string; name: string }[] }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [secret, setSecret] = useState<Record<string, string>>({});
  const save = async (address: string, name: string, value: string) => {
    try {
      await api.put('/settings/connections', { hospital_secret: { address, client_secret: value } });
      setSecret((s) => ({ ...s, [address]: '' }));
      qc.invalidateQueries({ queryKey: keys.connectionSettings });
      qc.invalidateQueries({ queryKey: ['hospitals'] });
      toast.show(value ? t('Secret replaced for {name}', { name }) : t('Secret forgotten for {name}', { name }));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  if (!rows.length) return null;
  return (
    <div className="stack-sm conn-service">
      <span className="label">{t('Each hospital’s secret')}</span>
      <ul className="conn-list">
        {rows.map((h) => (
          <li key={h.address} className="conn">
            <strong className="conn-name">{h.name}</strong>
            <Field label={t('New secret for {name}', { name: h.name })} hint={t('Saved. Type a new one to replace it.')}>
              <PasswordInput value={secret[h.address] ?? ''} onChange={(e) => setSecret((s) => ({ ...s, [h.address]: e.target.value }))} autoComplete="off" />
            </Field>
            <div className="row-wrap">
              <Button size="sm" disabled={!secret[h.address]?.trim()} onClick={() => save(h.address, h.name, secret[h.address].trim())}>
                {t('Replace')}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => save(h.address, h.name, '')}>
                {t('Forget')}
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** "a, b and c", with the "and" in the reader's language. */
const listed = (xs: string[], t: Translate) =>
  xs.length < 2 ? xs.join('') : t('{a} and {b}', { a: xs.slice(0, -1).join(', '), b: xs[xs.length - 1] });

/** What the household's hospital connections can't bring yet, and what an admin does about it. */
const LASTS: [AccessLasts, string][] = [
  ['forever', 'Until I take it back'],
  ['1y', '1 year'],
  ['6m', '6 months'],
  ['3m', '3 months'],
  ['1m', '1 month'],
  ['1w', '1 week'],
  ['1d', '1 day'],
  ['date', 'Until a date'],
];

/** How long the person allowed at the hospital's page, which the hospital doesn't tell TabberHealth: asked once per
 * sign-in, so Today can say a month before the access runs out. */
function HowLong({ c, canEdit, onSaved }: { c: Connection; canEdit: boolean; onSaved: () => void }) {
  const { t, date } = useI18n();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [lasts, setLasts] = useState<AccessLasts | ''>('');
  const [until, setUntil] = useState('');
  const [busy, setBusy] = useState(false);
  if (c.service !== 'smart' || c.status !== 'on') return null;
  const save = async (l: AccessLasts, u?: string) => {
    setBusy(true);
    try {
      await api.put(`/connections/${c.id}/access`, { lasts: l, until: u || null });
      setEditing(false);
      setLasts('');
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  if (c.access_lasts && !editing) {
    const ends = c.access_until
      ? c.ending
        ? t('Access until {date}. Sign in again before then to keep records coming in.', { date: date(c.access_until) })
        : t('Access until {date}.', { date: date(c.access_until) })
      : c.ending
        ? t('Access until you take it back. Sign in again before then to keep records coming in.')
        : t('Access until you take it back.');
    return (
      <p className={`small${c.ending ? ' error-text' : ''}`}>
        {ends}{' '}
        {canEdit && (
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
            {t('Change')}
          </Button>
        )}
      </p>
    );
  }
  if (!canEdit) return null;
  return (
    <div className="stack-sm">
      <Field label={t('How long did you allow access?')} hint={t('The hospital’s page asked when you signed in. Today says so a month before it ends.')}>
        <select
          className="input"
          value={lasts}
          disabled={busy}
          onChange={(e) => {
            const v = e.target.value as AccessLasts | '';
            setLasts(v);
            if (v && v !== 'date') void save(v);
          }}
        >
          <option value="">{t('Choose…')}</option>
          {LASTS.map(([k, label]) => (
            <option key={k} value={k}>
              {t(label)}
            </option>
          ))}
        </select>
      </Field>
      {lasts === 'date' && (
        <div className="row-wrap">
          <input
            className="input"
            type="date"
            aria-label={t('The day it ends')}
            value={until}
            onChange={(e) => setUntil(e.target.value)}
            style={{ maxWidth: 200 }}
          />
          <Button size="sm" variant="primary" busy={busy} disabled={!until} onClick={() => void save('date', until)}>
            {t('Save')}
          </Button>
        </div>
      )}
    </div>
  );
}

function HospitalKinds({ lacks, older }: { lacks: ConnectionSettings['smart_lacks']; older: number }) {
  const { t, tn } = useI18n();
  if (!lacks.length && !older) return null;
  return (
    <div className="stack-sm conn-kinds" role="status" aria-label={t('What hospitals aren’t giving')}>
      {lacks.length > 0 && (
        <p className="small">
          {t(
            'A hospital didn’t give {what}: your household’s app registration doesn’t have them yet. At fhir.epic.com, add these to it: {types}. Then each person signs in again, on their card below.',
            { what: listed(lacks.map((k) => k.what), t), types: listed(lacks.map((k) => `${k.type} (read)`), t) },
          )}
        </p>
      )}
      {older > 0 && (
        <p className="small">
          {tn(
            older,
            'A hospital connection was made before TabberHealth asked for procedures, visit notes, referrals and medicines. Signing in again, on its card below, brings those in too.',
            '{n} hospital connections were made before TabberHealth asked for procedures, visit notes, referrals and medicines. Signing in again, on each card below, brings those in too.',
          )}
        </p>
      )}
    </div>
  );
}

function ServiceSettings({ service, title, data }: { service: ConnectionService; title: string; data: Connections }) {
  const { t } = useI18n();
  const s = useConnectionSettings();
  const qc = useQueryClient();
  const toast = useToast();
  const cur = s.data?.[service];
  const [on, setOn] = useState(false);
  const [wider, setWider] = useState(false);
  const [clientId, setClientId] = useState('');
  const [secret, setSecret] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (cur) {
      setOn(cur.on);
      setWider(cur.wider);
      setClientId(cur.client_id);
    }
  }, [cur]);
  const name = t(title);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.put('/settings/connections', {
        [service]: { on, wider, client_id: clientId, client_secret: secret || null },
      });
      setSecret('');
      qc.invalidateQueries({ queryKey: keys.connectionSettings });
      qc.invalidateQueries({ queryKey: keys.connections });
      toast.show(on ? t('{title} turned on', { title: name }) : t('{title} saved', { title: name }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (!cur) return null;
  const changed = on !== cur.on || wider !== cur.wider || clientId !== cur.client_id || !!secret;
  const registers = service !== 'wyze';
  const status = cur.on && !changed ? serviceStatus(data, service, t) : null;
  return (
    <form
      className="stack conn-service"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <Switch checked={on} onChange={setOn} label={name} hint={t(REGISTER[service])} />
      {status && (
        <div className="conn-status" role="status">
          <Chip tone={status.tone}>{status.label}</Chip>
          <span className="small">{status.text}</span>
        </div>
      )}
      {on && registers && (
        <div className="form-grid">
          <Field label={t('{title}: client ID', { title: name })}>
            <input className="input" value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" spellCheck={false} />
          </Field>
          <Field
            label={t('{title}: client secret', { title: name })}
            hint={cur.has_secret ? t('Saved. Type a new one to replace it.') : service === 'smart' ? t('Leave empty for a public app.') : undefined}
          >
            <PasswordInput value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" />
          </Field>
        </div>
      )}
      {on && service === 'smart' && (
        <Switch
          checked={wider}
          onChange={setWider}
          label={t('Also ask who cared for them')}
          hint={t(
            'Asks hospitals for who ordered each test, visits and care teams, for the Doctors page. Read-only. Each person has to sign in again for it to start, and a hospital may need these added to your app registration first. Off, the names already on reports are still used.',
          )}
        />
      )}
      <FormError error={error} />
      {!status && (
        <div>
          <Button type="submit" busy={busy} disabled={!changed}>
            {t('Save {what}', { what: service === 'smart' ? t(title.toLowerCase()) : name })}
          </Button>
        </div>
      )}
    </form>
  );
}

/** Saved isn't connected: what turning it on has and hasn't done yet, and what to press next. */
function serviceStatus(data: Connections, service: ConnectionService, t: Translate): { tone: 'ok' | 'warn' | 'out'; label: string; text: string } {
  const why = data.services.find((s) => s.key === service)?.why;
  if (why) return { tone: 'warn', label: t('Can’t connect yet'), text: why };
  const who = (lapsed: boolean) => [...new Set(data.people.filter((p) => p.connections.some((c) => c.service === service && (c.state === 'disconnected') === lapsed)).map((p) => p.name))].join(', ');
  if (who(true)) return { tone: 'out', label: t('Sign in again'), text: t('Saved. {who} needs signing in again, on their card below.', { who: who(true) }) };
  if (who(false)) return { tone: 'ok', label: t('Connected'), text: t('Saved, and connected for {who}.', { who: who(false) }) };
  const next = { whoop: 'Connect Whoop', wyze: 'Connect Wyze', smart: 'Connect a health system' }[service];
  return { tone: 'warn', label: t('Not connected yet'), text: t('Saved, but nobody is connected yet. Next, press {next} on a person’s card below.', { next: t(next) }) };
}

// ---------------------------------------------------------------- each person's connections

function PeopleConnections({ data, isAdmin }: { data: Connections; isAdmin: boolean }) {
  const { t, lang } = useI18n();
  const [adding, setAdding] = useState<{
    personId: string;
    name: string;
    connected: string[];
  } | null>(null);
  const smart = data.services.find((s) => s.key === 'smart');
  const whoop = data.services.find((s) => s.key === 'whoop');
  const toast = useToast();
  const upload = useUpload();
  const [starting, setStarting] = useState<string | null>(null);

  const startWhoop = async (personId: string) => {
    setStarting(personId);
    try {
      const out = await api.post<{ authorize_url: string }>(`/people/${personId}/connections`, { service: 'whoop' });
      window.location.assign(out.authorize_url);
    } catch (e) {
      toast.error(errorMessage(e));
      setStarting(null);
    }
  };

  // One Whoop account per person, so once there's a row for it, that row says how it is and how to sign in again.
  const offerWhoop = (p: Connections['people'][number]) => p.can_edit && whoop?.on && !whoop.why && !p.connections.some((c) => c.service === 'whoop');
  const wyze = data.services.find((s) => s.key === 'wyze');
  const offerWyze = (p: Connections['people'][number]) => p.can_edit && wyze?.on && !wyze.why && !p.connections.some((c) => c.service === 'wyze');
  const [wyzeFor, setWyzeFor] = useState<{ personId: string; name: string } | null>(null);

  if (!data.people.length) return <p className="muted">{t('There are no records you keep yet.')}</p>;
  const smartOn = !!smart?.on && !smart.why;
  const whoopOn = !!whoop?.on && !whoop.why;
  const row = (p: Connections['people'][number], c: Connection) => (
    <ConnectionRow key={c.id} c={c} personName={p.name} canEdit={p.can_edit} checks={checksText(data, c, t)} onWyze={() => setWyzeFor({ personId: p.id, name: p.name })} />
  );
  const wyzeOn = !!wyze?.on && !wyze.why;
  const offAsk = data.people.some((p) => p.can_edit) && !smartOn && !whoopOn && !wyzeOn && (
    <p className="xs muted">{t('A household admin turns connections on here, in Settings → Connections.')}</p>
  );
  return (
    <>
      <section className="card card-pad stack" aria-labelledby="conn-devices">
        <div className="section-head">
          <h3 id="conn-devices">{t('Devices and apps')}</h3>
          <span className="muted small">{t('a reading a day; flagged on Today when one stops')}</span>
        </div>
        {data.people.map((p) => {
          const mine = p.connections.filter((c) => c.kind === 'device');
          if (!mine.length && !offerWhoop(p) && !offerWyze(p)) return null;
          return (
            <div key={p.id} className="stack-sm" role="group" aria-label={t('{name}’s devices', { name: p.name })}>
              <h4 className="conn-person">{p.name}</h4>
              <ul className="conn-list">
                {mine.map((c) => row(p, c))}
                {offerWhoop(p) && (
                  <li className="conn">
                    <div className="spread" style={{ alignItems: 'flex-start' }}>
                      <div className="stack-sm" style={{ gap: 2, minWidth: 0 }}>
                        <strong className="conn-name">Whoop</strong>
                        <span className="xs muted">{t('Sign in with {name}’s own Whoop account to bring in recovery, sleep, strain and workouts.', { name: p.name })}</span>
                      </div>
                      <Chip tone="outline">{lang === 'hi' ? 'जुड़ा नहीं' : 'Not connected'}</Chip>
                    </div>
                    <div className="row-wrap">
                      <Button size="sm" variant="primary" icon="plus" busy={starting === p.id} onClick={() => startWhoop(p.id)}>
                        {t('Connect Whoop')}
                      </Button>
                    </div>
                  </li>
                )}
                {offerWyze(p) && (
                  <li className="conn">
                    <div className="spread" style={{ alignItems: 'flex-start' }}>
                      <div className="stack-sm" style={{ gap: 2, minWidth: 0 }}>
                        <strong className="conn-name">{t('Wyze scale')}</strong>
                        <span className="xs muted">{t('Sign in with {name}’s own Wyze account to bring in weight and body fat.', { name: p.name })}</span>
                      </div>
                      <Chip tone="outline">{lang === 'hi' ? 'जुड़ा नहीं' : 'Not connected'}</Chip>
                    </div>
                    <div className="row-wrap">
                      <Button size="sm" variant="primary" icon="plus" onClick={() => setWyzeFor({ personId: p.id, name: p.name })}>
                        {t('Connect Wyze')}
                      </Button>
                    </div>
                  </li>
                )}
              </ul>
            </div>
          );
        })}
        {!data.people.some((p) => p.connections.some((c) => c.kind === 'device') || offerWhoop(p) || offerWyze(p)) && (
          <p className="small muted">{t('Nothing connected.')}</p>
        )}
        {offAsk}
      </section>

      <section className="card card-pad stack" aria-labelledby="conn-records">
        <div className="section-head">
          <h3 id="conn-records">{t('Medical records')}</h3>
          <span className="muted small">{t('a hospital’s patient portal, such as Epic MyChart')}</span>
        </div>
        {data.people.map((p) => {
          const mine = p.connections.filter((c) => c.kind === 'records');
          if (!mine.length && !(p.can_edit && smartOn)) return null;
          return (
            <div key={p.id} className="stack-sm" role="group" aria-label={t('{name}’s medical records', { name: p.name })}>
              <h4 className="conn-person">{p.name}</h4>
              {mine.length > 0 ? <ul className="conn-list">{mine.map((c) => row(p, c))}</ul> : <p className="small muted">{t('Nothing connected.')}</p>}
              {p.can_edit && smartOn && (
                <>
                  <div className="row-wrap">
                    <Button icon="plus" onClick={() => setAdding({ personId: p.id, name: p.name, connected: p.connections.map((c) => c.base_url ?? '') })}>
                      {t('Connect a health system')}
                    </Button>
                  </div>
                  <p className="xs muted">
                    {t('Search for the hospital by name. Each hospital {name} uses is its own connection, so add as many as you need.', { name: p.name })}
                  </p>
                </>
              )}
            </div>
          );
        })}
        {!data.people.some((p) => p.connections.some((c) => c.kind === 'records') || (p.can_edit && smartOn)) && (
          <p className="small muted">{t('Nothing connected.')}</p>
        )}
        {offAsk}
      </section>

      <section className="card card-pad stack" aria-labelledby="conn-files">
        <div className="section-head">
          <h3 id="conn-files">{t('Files you bring in')}</h3>
          <span className="muted small">{t('not live: upload a new export when you want the latest')}</span>
        </div>
        <ul className="conn-files small">
          <li>
            <strong>Apple Health.</strong>{' '}
            {t(
              'In the Health app, your picture → Export All Health Data. Weight, blood pressure, heart rate, steps and clinical records. Scales and watches that write to Apple Health come in this way.',
            )}
          </li>
          <li>
            <strong>Health Connect.</strong>{' '}
            {t('On Android, Health Connect → Export. Weight, body fat, sleep, heart rate and more, from any app that writes to it.')}
          </li>
          <li>
            <strong>Whoop.</strong> {t('Whoop’s own data export, for the years before a live connection.')}
          </li>
          <li>
            <strong>{t('ABHA and portal downloads.')}</strong> {t('Records downloaded from ABHA or a hospital portal, as PDFs or FHIR files.')}
          </li>
        </ul>
        <div className="row-wrap">
          <Button icon="upload" onClick={() => upload.open()}>
            {t('Upload an export')}
          </Button>
        </div>
      </section>
      <ConnectSmartDialog target={adding} endpointList={data.endpoint_list} isAdmin={isAdmin} onClose={() => setAdding(null)} />
      <ConnectWyzeDialog target={wyzeFor} onClose={() => setWyzeFor(null)} />
    </>
  );
}

/**
 * Wyze has no sign-in page for other apps, so the person's own Wyze sign-in and developer key are typed here. TabberHealth
 * sends them to Wyze once, keeps the access Wyze gives back, and keeps neither the password nor the key.
 */
function ConnectWyzeDialog({ target, onClose }: { target: { personId: string; name: string } | null; onClose: () => void }) {
  const { t, rich } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState({ email: '', password: '', key_id: '', api_key: '' });
  const [pending, setPending] = useState<{ id: string; how: 'totp' | 'sms' } | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (!target) {
      setF({ email: '', password: '', key_id: '', api_key: '' });
      setPending(null);
      setCode('');
      setError(null);
    }
  }, [target]);
  const done = () => {
    qc.invalidateQueries({ queryKey: keys.connections });
    toast.show(t('Connected. Bringing readings in now.'));
    onClose();
  };
  const go = async () => {
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      if (pending) {
        await api.post(`/connections/${pending.id}/wyze-code`, { code: code.trim() });
        done();
        return;
      }
      const out = await api.post<{ connected: boolean; id?: string; needs_code?: 'totp' | 'sms' }>(`/people/${target.personId}/connections/wyze`, f);
      if (out.connected) done();
      else if (out.id && out.needs_code) setPending({ id: out.id, how: out.needs_code });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const ready = pending ? code.trim().length >= 4 : !!(f.email.trim() && f.password && f.key_id.trim() && f.api_key.trim());
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={target ? t('Connect {name}’s Wyze scale', { name: target.name }) : t('Connect a Wyze scale')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} disabled={!ready} onClick={go}>
            {pending ? t('Finish') : t('Connect')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) void go();
        }}
      >
        {pending ? (
          <Field
            label={t('Code')}
            hint={pending.how === 'totp' ? t('The 6-digit code your authenticator app shows for Wyze.') : t('The code Wyze just sent by text message.')}
          >
            <input className="input" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" autoFocus />
          </Field>
        ) : (
          <>
            <details className="disclosure">
              <summary>{t('Getting a Wyze key ID and API key')}</summary>
              <ol className="small stack-sm" style={{ paddingLeft: '1.2em', margin: 0 }}>
                <li>
                  {rich('Open {link} and sign in with the same Wyze account the scale uses.', {
                    link: (
                      <a href="https://developer-api-console.wyze.com/#/apikey/view" target="_blank" rel="noreferrer noopener">
                        developer-api-console.wyze.com
                      </a>
                    ),
                  })}
                </li>
                <li>{t('Press Create an API key. Wyze allows one per account, valid for a year.')}</li>
                <li>{t('Press View, and copy the Key ID and the API Key into the boxes below.')}</li>
              </ol>
            </details>
            <div className="form-grid">
              <Field label={t('Wyze email')}>
                <input className="input" type="email" value={f.email} onChange={set('email')} autoComplete="off" spellCheck={false} />
              </Field>
              <Field label={t('Wyze password')}>
                <PasswordInput value={f.password} onChange={set('password')} autoComplete="off" />
              </Field>
              <Field label="Key ID">
                <input className="input" value={f.key_id} onChange={set('key_id')} autoComplete="off" spellCheck={false} />
              </Field>
              <Field label={t('API key')}>
                <PasswordInput value={f.api_key} onChange={set('api_key')} autoComplete="off" />
              </Field>
            </div>
            <p className="xs muted">
              {t(
                'Sent to Wyze once, to sign in. TabberHealth keeps the access Wyze gives back, not the password or the key, and only reads {name}’s own weigh-ins, not others on the same scale.',
                { name: target?.name ?? 'their' },
              )}
            </p>
          </>
        )}
        <FormError error={error} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

const STATE: Record<Connection['state'], { label: string; tone: 'ok' | 'warn' | 'out' }> = {
  connected: { label: 'Connected', tone: 'ok' },
  stale: { label: 'Stale', tone: 'warn' },
  disconnected: { label: 'Disconnected', tone: 'out' },
  held: { label: 'Waiting for you', tone: 'warn' },
};

/** How often a connection is checked, in words: a device at the household's times, a hospital every so many hours. */
const checksText = (data: Connections, c: Connection, t: Translate) =>
  c.kind === 'device'
    ? t('at {times}', { times: listed(data.device_times, t) })
    : data.every_hours === 24
      ? t('every day')
      : t('every {n} hours', { n: data.every_hours });

function ConnectionRow({
  c,
  personName,
  canEdit,
  checks,
  onWyze,
}: {
  c: Connection;
  personName: string;
  canEdit: boolean;
  checks: string;
  onWyze: () => void;
}) {
  const { t, rich, date, dateTime } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: keys.connections });

  const act = async (what: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(what);
    try {
      await fn();
      if (done) toast.show(done);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
      refresh();
    }
  };
  const signInAgain = () =>
    c.service === 'wyze' ? onWyze() : act('signin', async () => {
      const out = await api.post<{ authorize_url: string }>(`/people/${c.person_id}/connections`, {
        service: c.service,
        address: c.base_url ?? '',
      });
      window.location.assign(out.authorize_url);
    });
  const st = c.quiet ? { label: 'Nothing new', tone: 'warn' as const } : STATE[c.state];
  const here = useRef<HTMLLIElement>(null);
  const { hash } = useLocation();
  useEffect(() => {
    if (hash === `#conn-${c.id}`) here.current?.scrollIntoView({ block: 'center' });
  }, [hash, c.id]);
  const openReview = <Link to="/review">{t('Open Review')}</Link>;
  const openRecords = <Link to={`/p/${c.person_id}/records`}>{t('Open Records')}</Link>;
  return (
    <li id={`conn-${c.id}`} ref={here} className={`conn${hash === `#conn-${c.id}` ? ' conn-here' : ''}`}>
      <div className="spread" style={{ alignItems: 'flex-start' }}>
        <div className="stack-sm" style={{ gap: 2, minWidth: 0 }}>
          <strong className="conn-name">{c.name}</strong>
          {c.service === 'smart' && c.name !== c.address && <span className="xs muted conn-name">{c.address}</span>}
          {c.connected_at && (
            <span className="xs muted">
              {c.state === 'disconnected'
                ? t('First connected {date}', { date: date(c.connected_at) })
                : t('Connected since {date}', { date: date(c.connected_at) })}
            </span>
          )}
        </div>
        <Chip tone={st.tone}>{c.checking ? t('Checking…') : t(st.label)}</Chip>
      </div>
      {c.status === 'held' && (
        <p className="small">
          {rich('This Whoop account is in the name of {who}, which doesn’t look like {name}. Nothing comes in until you say it’s theirs.', {
            who: <strong>{c.printed_name ?? t('someone else')}</strong>,
            name: personName,
          })}
        </p>
      )}
      {c.waiting > 0 && (
        <p className="small">
          {c.waiting === 1
            ? rich('A download from here is in another name or birth date, so it waits for you to say whose it is. {link}', { link: openReview })
            : rich('{n} downloads from here are in another name or birth date, so they wait for you to say whose they are. {link}', {
                n: c.waiting,
                link: openReview,
              })}
        </p>
      )}
      {c.unread > 0 && (
        <p className="small error-text">
          {c.unread === 1
            ? rich('A download from here couldn’t be read, so it isn’t in the record yet. {link} and press Try again.', { link: openRecords })
            : rich('{n} downloads from here couldn’t be read, so they aren’t in the record yet. {link} and press Try again.', {
                n: c.unread,
                link: openRecords,
              })}
        </p>
      )}
      {c.whoop_lacks.length > 0 && (
        <p className="small">
          {c.whoop_lacks.length === 2
            ? t('Connected before TabberHealth asked for workouts, height, weight and max heart rate. Sign in again to bring those in too.')
            : c.whoop_lacks[0] === 'workout'
              ? t('Connected before TabberHealth asked for workouts. Sign in again to bring those in too.')
              : t('Connected before TabberHealth asked for height, weight and max heart rate. Sign in again to bring those in too.')}{' '}
          {t('If Whoop won’t let you, a household admin first ticks them for your app on Whoop’s developer dashboard.')}
        </p>
      )}
      {c.older && (
        <p className="small">
          {t('Connected before TabberHealth asked for procedures, visit notes, referrals and medicines. Sign in again to bring those in too.')}
        </p>
      )}
      {c.lacks.length > 0 && (
        <p className="small">
          {c.lacks.length === 1
            ? t(
                '{name} didn’t give {what}, because your household’s app registration doesn’t have it yet. Once a household admin adds it at fhir.epic.com, sign in again.',
                { name: c.name, what: listed(c.lacks.map((k) => k.what), t) },
              )
            : t(
                '{name} didn’t give {what}, because your household’s app registration doesn’t have them yet. Once a household admin adds them at fhir.epic.com, sign in again.',
                { name: c.name, what: listed(c.lacks.map((k) => k.what), t) },
              )}
        </p>
      )}
      <HowLong c={c} canEdit={canEdit} onSaved={refresh} />
      {c.summary && c.last_ok_at && (
        <p className="small">{t('Last check, {when}: {summary}', { when: dateTime(c.last_ok_at), summary: c.summary })}</p>
      )}
      {c.kind === 'device' && (
        <p className="small">
          {c.last_reading_at ? t('Newest reading {date}.', { date: date(c.last_reading_at) }) : t('No readings yet.')}
          {c.quiet ? ' ' + t('Nothing new for a couple of days: check it’s being worn and its app has synced, then press Check now.') : ''}
        </p>
      )}
      {c.state === 'stale' && !c.error && (
        <p className="small">
          {c.last_ok_at
            ? t(
                'Nothing has come in for longer than it should: the last check that worked was {when}. Press Check now to try again, or Sign in again if it keeps happening.',
                { when: dateTime(c.last_ok_at) },
              )
            : t('Nothing has come in for longer than it should. Press Check now to try again, or Sign in again if it keeps happening.')}
        </p>
      )}
      {c.error && (
        <p className="small error-text" role="alert">
          {c.error}
        </p>
      )}
      {c.status === 'on' && (
        <p className="xs muted">
          {c.next_at && !c.checking ? t('Checks {when}, next {next}.', { when: checks, next: dateTime(c.next_at) }) : t('Checks {when}.', { when: checks })}
        </p>
      )}
      {canEdit && (
        <div className="row-wrap">
          {c.status === 'held' && (
            <Button
              size="sm"
              variant="primary"
              busy={busy === 'theirs'}
              onClick={() => act('theirs', () => api.post(`/connections/${c.id}/theirs`), t('Bringing records in now'))}
            >
              {t('It’s {name}’s', { name: personName })}
            </Button>
          )}
          {c.status === 'on' && (
            <Button size="sm" busy={busy === 'check' || c.checking} onClick={() => act('check', () => api.post(`/connections/${c.id}/check`))}>
              {t('Check now')}
            </Button>
          )}
          {(c.status === 'sign_in_again' || c.state === 'stale' || c.older || c.lacks.length > 0 || c.whoop_lacks.length > 0) && (
            <Button size="sm" variant={c.status === 'sign_in_again' ? 'primary' : undefined} busy={busy === 'signin'} onClick={signInAgain}>
              {t('Sign in again')}
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => setRemoving(true)}>
            {t('Disconnect')}
          </Button>
        </div>
      )}
      <Dialog
        open={removing}
        onClose={() => setRemoving(false)}
        title={t('Disconnect {name}?', { name: c.name })}
        footer={
          <>
            <Button onClick={() => setRemoving(false)}>{t('Keep it')}</Button>
            <Button
              variant="danger"
              busy={busy === 'remove'}
              onClick={() =>
                act('remove', async () => {
                  const out = await api.del<{ revoked: boolean }>(`/connections/${c.id}`);
                  setRemoving(false);
                  toast.show(out.revoked ? t('Disconnected, and its access was taken back') : t('Disconnected. TabberHealth forgot its access.'));
                })
              }
            >
              {t('Disconnect')}
            </Button>
          </>
        }
      >
        <p>
          {t('TabberHealth stops checking and forgets its access to {name}’s records there. What it already brought in stays in the record.', {
            name: personName,
          })}
        </p>
        {c.service === 'smart' && (
          <p className="small muted">{t('Some health systems can only take the access back from their own portal. Look for “apps” or “sharing” there.')}</p>
        )}
      </Dialog>
    </li>
  );
}

const sameAddress = (a: string, b: string) => a.replace(/\/+$/, '').toLowerCase() === b.replace(/\/+$/, '').toLowerCase();

/** Find a hospital by the name people know it by, from the list this server keeps. What it runs on doesn't matter to them. */
function HospitalSearch({
  hospitals,
  connected,
  isAdmin,
  needsOwnSecret,
  chosen,
  onChoose,
}: {
  hospitals: Hospital[];
  connected: string[];
  isAdmin: boolean;
  needsOwnSecret: (h: Hospital) => boolean;
  chosen: Hospital | null;
  onChoose: (h: Hospital | null) => void;
}) {
  const { t } = useI18n();
  const [text, setText] = useState('');
  const words = text.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const found = hospitals
    .filter((h) => (words.length ? words.every((w) => h.name.toLowerCase().includes(w)) : h.allowed))
    .sort((a, b) => Number(b.allowed) - Number(a.allowed))
    .slice(0, 8);
  return (
    <div className="stack-sm">
      <Field
        label={t('Find the hospital or clinic')}
        hint={t(
          'Search by the name you know it by. You don’t need to know what software it uses: most large US hospitals run their patient portal on Epic, often under a name of their own.',
        )}
      >
        <input
          className="input"
          type="search"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            onChoose(null);
          }}
          autoComplete="off"
          placeholder={t('For example, Mayo Clinic')}
        />
      </Field>
      {words.length > 0 && !found.length && <p className="small muted">{t('No hospital by that name in this server’s list.')}</p>}
      {found.length > 0 && (
        <ul className="conn-hospitals" aria-label={t('Hospitals')}>
          {found.map((h) => {
            const already = connected.some((c) => sameAddress(c, h.address));
            const waiting = h.allowed && !already && needsOwnSecret(h) && !isAdmin;
            const can = h.allowed && !already && !waiting;
            const note = already
              ? t('Already connected')
              : waiting
                ? t('Waiting for your household admin to add its secret.')
                : h.allowed
                  ? t('Ready to connect')
                  : isAdmin
                    ? t('Not allowed on this server yet. It needs {host}.', { host: h.host })
                    : t('Not set up on this server yet. Ask your household admin.');
            const body = (
              <>
                <strong className="conn-name">{h.name}</strong>
                <span className="xs muted conn-name">{note}</span>
              </>
            );
            return (
              <li key={`${h.name} ${h.address}`}>
                {can ? (
                  <button type="button" className="conn-hospital" aria-pressed={chosen === h} onClick={() => onChoose(h)}>
                    {body}
                  </button>
                ) : (
                  <div className="conn-hospital is-off">{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function ConnectSmartDialog({
  target,
  endpointList,
  isAdmin,
  onClose,
}: {
  target: { personId: string; name: string; connected: string[] } | null;
  endpointList: string;
  isAdmin: boolean;
  onClose: () => void;
}) {
  const { t, rich } = useI18n();
  const list = useHospitals(!!target);
  const hospitals = list.data?.hospitals ?? [];
  const [byHand, setByHand] = useState(false);
  const [chosen, setChosen] = useState<Hospital | null>(null);
  const [secret, setSecret] = useState('');
  const [address, setAddress] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (!target) {
      setAddress('');
      setName('');
      setError(null);
      setChosen(null);
      setByHand(false);
      setSecret('');
    }
  }, [target]);
  const searching = hospitals.length > 0 && !byHand;
  const needsOwnSecret = (h: Hospital) => !!list.data?.uses_secrets && !list.data.shared_secret && !h.has_secret;
  // Only an admin adds a secret: for a hospital without one when choosing it, or for any address typed by hand.
  const asksSecret = isAdmin && (searching ? !!chosen && !chosen.has_secret && !list.data?.shared_secret : true);
  const secretRequired = searching && !!chosen && needsOwnSecret(chosen);
  const secretMissing = secretRequired && !secret.trim();
  const secretFor = String(searching ? chosen?.name : t('this hospital'));
  const go = async () => {
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api.post<{ authorize_url: string }>(`/people/${target.personId}/connections`, {
        service: 'smart',
        address: searching ? (chosen?.address ?? '') : address.trim(),
        name: searching ? (chosen?.name ?? '') : name.trim(),
        client_secret: secret.trim(),
      });
      window.location.assign(out.authorize_url);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={t('Connect {name}’s health system', { name: target?.name ?? '' })}
      description={t('You’ll sign in at the health system’s own page, as you do for its patient portal.')}
      footer={
        <>
          <Button onClick={onClose}>{t('Cancel')}</Button>
          <Button variant="primary" busy={busy} disabled={searching ? !chosen || secretMissing : !address.trim()} onClick={go}>
            {t('Continue to sign in')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void go();
        }}
      >
        {searching ? (
          <>
            <HospitalSearch
              hospitals={hospitals}
              connected={target?.connected ?? []}
              isAdmin={isAdmin}
              needsOwnSecret={needsOwnSecret}
              chosen={chosen}
              onChoose={(h) => {
                setChosen(h);
                setSecret('');
              }}
            />
            <p className="small">
              <button type="button" className="btn-link" onClick={() => setByHand(true)}>
                {t('It isn’t listed. Enter its address instead')}
              </button>
            </p>
          </>
        ) : (
          <>
              <Field
                label={t('The health system’s FHIR address')}
                hint={rich('It starts with https:// and often ends in /api/FHIR/R4. Epic lists every health system’s at {link}.', {
                  link: (
                    <a href={endpointList} target="_blank" rel="noreferrer noopener">
                      open.epic.com
                    </a>
                  ),
                })}
              >
                <input
                  className="input"
                  type="url"
                  inputMode="url"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="https://"
                />
              </Field>
              <Field label={t('What to call it (optional)')} hint={t('For example the hospital’s name')}>
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
              </Field>
          </>
        )}
        {asksSecret && (
          <Field
            label={secretRequired ? t('Client secret for {name}', { name: secretFor }) : t('Client secret for {name} (optional)', { name: secretFor })}
            hint={t(
              'Each hospital has its own. In Epic it’s under Build Apps, Review & Manage Downloads, then this hospital. It’s saved encrypted, and you only add it once.',
            )}
          >
            <PasswordInput value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" />
          </Field>
        )}
        <p className="small muted">{t(COMES_IN)}</p>
        <FormError error={error} />
      </form>
    </Dialog>
  );
}
