import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useAccounts, useBackups, useHealth, useSettings } from '@/api/hooks';
import type { GeneralSettings, Me } from '@/api/types';
import { Button, Chip, Dialog, ErrorState, Field, Icon, SkeletonCard, Switch } from '@/components/ui';
import { fmtBytes } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { AIConnection, WithoutAI, isLocalUrl } from './AIConnection';
import { HelperCard, PrivacyCard, SupportLinesCard } from './AIPrivacy';
import { McpTokens } from './McpTokens';
import { ProblemsCard } from './Problems';
import { UsageCard } from './UsageCard';
import { SavedCheck } from './ModelCheck';
import { BackupForm } from './BackupForm';
import { PasswordInput } from './PasswordInput';

// ---------------------------------------------------------------- accounts

export function AccountsTab({ me }: { me: Me }) {
  const { t } = useI18n();
  const accounts = useAccounts();
  const qc = useQueryClient();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const remove = async () => {
    if (!removing) return;
    setBusy(true);
    try {
      await api.del(`/accounts/${removing.id}`);
      toast.show(t('{name} can no longer sign in', { name: removing.name }));
      setRemoving(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
      qc.invalidateQueries({ queryKey: keys.accounts });
    }
  };

  return (
    <div className="settings-section">
      <header>
        <div className="spread">
          <h2>{t('Accounts')}</h2>
          <Button icon="plus" variant="primary" onClick={() => setAdding(true)}>
            {t('Add an account')}
          </Button>
        </div>
        <p>{t('Accounts are who signs in. There is no self sign-up: only people you add here can sign in, with a password or single sign-on.')}</p>
      </header>
      {accounts.isLoading ? (
        <SkeletonCard lines={4} />
      ) : accounts.error ? (
        <ErrorState error={accounts.error} retry={() => accounts.refetch()} />
      ) : (
        <ul className="card list">
          {(accounts.data?.accounts ?? []).map((a) => (
            <li key={a.id} className="list-row" style={{ flexWrap: 'wrap' }}>
              <span className="avatar" aria-hidden="true" style={{ background: 'var(--ink-2)' }}>
                {a.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="strong">
                  {a.name}
                  {a.id === me.id ? ' ' + t('(you)') : ''}
                </span>
                <span className="small muted truncate">{a.email}</span>
              </span>
              <span className="row-wrap" style={{ gap: 6 }}>
                {a.is_admin && <Chip tone="accent">{t('Admin')}</Chip>}
                {a.sso && <Chip tone="outline">{t('Single sign-on')}</Chip>}
                {a.simple_mode && <Chip tone="outline">{t('Simple mode')}</Chip>}
              </span>
              {a.id !== me.id && (
                <Button size="sm" variant="ghost" onClick={() => setRemoving({ id: a.id, name: a.name })}>
                  {t('Remove')}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="hint">{t('To let an account see someone’s health record, give it access under People and access.')}</p>
      {adding && <AddAccountDialog me={me} onClose={() => setAdding(false)} />}
      <Dialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        title={t('Remove {name}', { name: removing?.name ?? '' })}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              {t('Cancel')}
            </Button>
            <Button variant="danger" busy={busy} onClick={remove}>
              {t('Remove account')}
            </Button>
          </>
        }
      >
        <p>{t('They will no longer be able to sign in. Health records stay as they are; only this account’s access goes.')}</p>
      </Dialog>
    </div>
  );
}

function AddAccountDialog({ me, onClose }: { me: Me; onClose: () => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [admin, setAdmin] = useState(false);
  const [simple, setSimple] = useState(false);
  const [personId, setPersonId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const linkable = me.people.filter((p) => p.role === 'caregiver' || p.role === 'self');

  const submit = async () => {
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) return setError(t('Enter an email address.'));
    if (!name.trim()) return setError(t('Enter a name.'));
    if (password && password.length < 10) return setError(t('A password needs at least 10 characters.'));
    setBusy(true);
    setError(null);
    try {
      await api.post('/accounts', {
        email: email.trim(),
        name: name.trim(),
        password: password || null,
        is_admin: admin,
        simple_mode: simple,
        person_id: personId || null,
      });
      qc.invalidateQueries({ queryKey: keys.accounts });
      if (personId) qc.invalidateQueries({ queryKey: keys.access(personId) });
      toast.show(t('{name} can now sign in', { name: name.trim() }));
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
      title={t('Add an account')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Add account')}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t('Name')}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" autoFocus />
        </Field>
        <Field label={t('Email')}>
          <input className="input" type="email" inputMode="email" autoCapitalize="none" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
        </Field>
      </div>
      <Field label={t('Password')} hint={t('Leave blank if they’ll use single sign-on. At least 10 characters otherwise.')}>
        <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
      </Field>
      <Field label={t('Their own record')} hint={t('If their health record is already here, link it so they own it')}>
        <select className="select" value={personId} onChange={(e) => setPersonId(e.target.value)}>
          <option value="">{t('None, or add it later')}</option>
          {linkable.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </Field>
      <Switch checked={simple} onChange={setSimple} label={t('Simple mode')} hint={t('Large text and only Today, Medicines and Visits. Good for parents.')} />
      <Switch checked={admin} onChange={setAdmin} label={t('Household admin')} hint={t('Manages accounts, AI and backups. Doesn’t grant health data.')} />
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

// ---------------------------------------------------------------- AI

export function AITab() {
  const { t } = useI18n();
  const settings = useSettings();
  const toast = useToast();
  const qc = useQueryClient();
  const llm = settings.data?.llm;
  const [turningOff, setTurningOff] = useState(false);
  const turnOff = async () => {
    if (!window.confirm(t('Turn the AI off? TabberHealth forgets the address, key and model. Your records stay as they are.'))) return;
    setTurningOff(true);
    try {
      await api.del('/settings/llm');
      qc.invalidateQueries({ queryKey: keys.settings });
      qc.invalidateQueries({ queryKey: keys.health });
      toast.show(t('AI turned off'));
    } catch (e) {
      toast.show(errorMessage(e));
    } finally {
      setTurningOff(false);
    }
  };
  const where =
    llm?.local === true
      ? t('On your network')
      : llm?.local === false
        ? <Chip tone="warn">{t('◆ Outside your network')}</Chip>
        : isLocalUrl(llm?.base_url ?? '')
          ? t('On your network')
          : t('Couldn’t tell');
  return (
    <div className="settings-section">
      <header>
        <h2>{t('AI')}</h2>
        <p>
          {t(
            'TabberHealth uses a language model to read reports and answer questions. Run one on your own network, or try a cloud service with your own key. TabberHealth checks what the model can do and adapts.',
          )}
        </p>
      </header>
      {settings.isLoading ? (
        <SkeletonCard lines={4} />
      ) : settings.error ? (
        <ErrorState error={settings.error} retry={() => settings.refetch()} />
      ) : (
        <>
          <div className="card card-pad stack">
            <dl className="status-list">
              <div className="status-row">
                <dt>{t('Status')}</dt>
                <dd>{llm?.enabled ? <Chip tone="ok">{t('● Connected')}</Chip> : <Chip tone="outline">{t('○ Not connected')}</Chip>}</dd>
              </div>
              {llm?.enabled && (
                <>
                  <div className="status-row">
                    <dt>{t('Provider')}</dt>
                    <dd>{llm.provider_name || t('Your own server')}</dd>
                  </div>
                  <div className="status-row">
                    <dt>{t('Model')}</dt>
                    <dd>{llm.model}</dd>
                  </div>
                  <div className="status-row">
                    <dt>{t('Where it runs')}</dt>
                    <dd>{where}</dd>
                  </div>
                  <div className="status-row">
                    <dt>{t('Tool calling')}</dt>
                    <dd>{llm.supports_tools == null ? t('Not tested yet') : llm.supports_tools ? t('Yes') : t('No, TabberHealth looks things up for it')}</dd>
                  </div>
                  <div className="status-row">
                    <dt>{t('Model check')}</dt>
                    <dd>{llm.check ? <SavedCheck check={llm.check} /> : t('Not checked yet: Test, then Check below')}</dd>
                  </div>
                </>
              )}
            </dl>
            {!llm?.enabled && <WithoutAI />}
            {llm?.enabled && (
              <div>
                <Button variant="danger" size="sm" busy={turningOff} onClick={turnOff}>
                  {t('Turn AI off')}
                </Button>
              </div>
            )}
          </div>
          <section className="card card-pad stack">
            <h3>{llm?.enabled ? t('Change the AI') : t('Connect an AI')}</h3>
            <AIConnection current={llm} onSaved={() => toast.show(t('AI settings saved'))} />
          </section>
          {settings.data && <PrivacyCard privacy={settings.data.ai_privacy} main={llm} />}
          {settings.data && <SupportLinesCard country={settings.data.support_lines} />}
          <HelperCard helper={settings.data?.llm_helper} />
          <McpTokens />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- backups

export function BackupsTab() {
  const { t, rich, dateTime } = useI18n();
  // The worker makes the backup: while one is on its way, keep looking, so it shows up as the message promises.
  const [waitingAfter, setWaitingAfter] = useState<string | null | undefined>(undefined);
  const b = useBackups(true, waitingAfter !== undefined ? 2000 : false);
  const qc = useQueryClient();
  const toast = useToast();
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const newest = b.data?.backups[0]?.name ?? null;
  useEffect(() => {
    if (waitingAfter !== undefined && newest !== waitingAfter) {
      setWaitingAfter(undefined);
      setMsg({ ok: true, text: t('Backup made.') });
    }
  }, [newest, waitingAfter, t]);
  const run = async () => {
    setRunning(true);
    setMsg(null);
    try {
      const out = await api.post<{ ok: boolean; queued?: boolean; message?: string; name?: string; file?: string }>('/backup/run');
      if (out.queued) setWaitingAfter(newest);
      setMsg({ ok: !!out.ok, text: out.message ?? (out.ok ? t('Backup made.') : t('The backup didn’t finish.')) });
    } catch (e) {
      setMsg({ ok: false, text: errorMessage(e) });
    } finally {
      setRunning(false);
      qc.invalidateQueries({ queryKey: keys.backups });
      qc.invalidateQueries({ queryKey: keys.health });
    }
  };
  const list = b.data?.backups ?? [];
  return (
    <div className="settings-section">
      <header>
        <h2>{t('Backups')}</h2>
        <p>{t('An encrypted copy of the database and every document, made each night and kept for as many days as you choose.')}</p>
      </header>
      {b.isLoading ? (
        <SkeletonCard lines={4} />
      ) : b.error ? (
        <ErrorState error={b.error} retry={() => b.refetch()} />
      ) : (
        <>
          <section className="card card-pad stack">
            <div className="spread">
              <div className="stack-sm" style={{ gap: 2 }}>
                <h3>{t('Saved backups')}</h3>
                <span className="small muted">
                  {rich('Folder on the server: {folder}', { folder: <code className="path">{b.data?.settings.folder}</code> })}
                </span>
              </div>
              <Button icon="history" onClick={run} busy={running} disabled={!b.data?.settings.configured}>
                {t('Back up now')}
              </Button>
            </div>
            {!b.data?.settings.configured && <p className="small muted">{t('Set a passphrase or key below to turn backups on.')}</p>}
            {msg && (
              <p className={msg.ok ? 'small' : 'error-text'} role="status">
                {msg.ok ? '✓ ' : ''}
                {msg.text}
              </p>
            )}
            {list.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>{t('Made')}</th>
                      <th>{t('File')}</th>
                      <th className="r">{t('Size')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((f) => (
                      <tr key={f.name}>
                        <td>{dateTime(f.at)}</td>
                        <td className="small muted">{f.name}</td>
                        <td className="r">{fmtBytes(f.size)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">{t('No backups yet.')}</p>
            )}
            <p className="hint">
              {rich('To restore, start TabberHealth on an empty data folder and run {cmd} with the passphrase. The documentation has the full steps.', {
                cmd: <code>tabberhealth restore &lt;file&gt;</code>,
              })}
            </p>
          </section>
          <section className="card card-pad stack">
            <h3>{t('How backups are made')}</h3>
            <BackupForm current={b.data?.settings} onSaved={() => toast.show(t('Backup settings saved'))} />
          </section>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- notifications

export function NotificationsTab() {
  const { t } = useI18n();
  const settings = useSettings();
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState<GeneralSettings>({ ntfy_url: '', ha_webhook: '', heartbeat_url: '', heartbeat_problems: true, checkin_reminder: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (settings.data) setV(settings.data.general);
  }, [settings.data]);
  // Shown under a saved address only while it's the one in the field
  const refused = (field: 'ntfy_url' | 'ha_webhook') =>
    settings.data && v[field] === settings.data.general[field] ? (settings.data.general_refused?.[field] ?? null) : null;
  const save = async () => {
    for (const u of [v.ntfy_url, v.ha_webhook, v.heartbeat_url]) {
      if (u && !/^https?:\/\//.test(u)) return setError(t('Addresses start with http:// or https://.'));
    }
    setBusy(true);
    setError(null);
    try {
      await api.put('/settings/general', v);
      qc.invalidateQueries({ queryKey: keys.settings });
      toast.show(t('Notification settings saved'));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const [beat, setBeat] = useState<string | null>(null);
  const testBeat = async () => {
    setBeat(null);
    try {
      await api.put('/settings/general', v);
      const out = await api.post<{ ok: boolean }>('/settings/heartbeat/test');
      setBeat(out.ok ? t('✓ Checked in. Your monitor should show TabberHealth as up.') : t('The monitor didn’t answer. Check the address.'));
    } catch (e) {
      setBeat(errorMessage(e));
    }
  };
  return (
    <div className="settings-section">
      <header>
        <h2>{t('Notifications')}</h2>
        <p>
          {t(
            'Medicine reminders go to your phone through ntfy or Home Assistant, both of which you run yourself. The household’s addresses below get every one: each names the person and the medicines, and the evening check-in reminder names who hasn’t checked in yet. When reports have been read, a message says how many values are ready to review, and nothing about whose they are or what they say.',
          )}
        </p>
        <p>
          {t(
            'Because reminders name people and their medicines, TabberHealth sends them only to a server on your network, unless whoever runs this server allowed an outside one in TABBERHEALTH_OUTSIDE_HOSTS, and then only over https.',
          )}
        </p>
        <p>
          {t(
            'Each person can also get reminders on their own phone. In Settings → You and display they choose a topic on this ntfy server, so it needs the ntfy address. Their own reminders come there without their name. Someone else’s come there, named, only when both say yes: they ask for them, and the person whose record it is allows it under People and access (for a child, or anyone without a login, someone who looks after them does). Emergency-only access never gets them.',
          )}
        </p>
      </header>
      {settings.isLoading ? (
        <SkeletonCard />
      ) : (
        <form
          className="card card-pad stack"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <Field label={t('ntfy topic address')} hint={t('For example http://192.168.1.20:8090/tabberhealth-family, on your network')} error={refused('ntfy_url')}>
            <input className="input" type="url" inputMode="url" value={v.ntfy_url} onChange={(e) => setV({ ...v, ntfy_url: e.target.value })} autoComplete="off" />
          </Field>
          <Field label={t('Home Assistant webhook')} hint={t('The full webhook address from an automation’s webhook trigger')} error={refused('ha_webhook')}>
            <input className="input" type="url" inputMode="url" value={v.ha_webhook} onChange={(e) => setV({ ...v, ha_webhook: e.target.value })} autoComplete="off" />
          </Field>
          <Field
            label={t('Evening check-in reminder')}
            hint={t('A nudge at this time for anyone who has checked in this month but not today. Leave empty for none.')}
          >
            <input
              className="input"
              type="time"
              value={v.checkin_reminder ?? ''}
              onChange={(e) => setV({ ...v, checkin_reminder: e.target.value })}
              style={{ maxWidth: 160 }}
            />
          </Field>
          <div className="stack-sm heartbeat">
            <span className="label">{t('Let a monitor watch TabberHealth')}</span>
            <span className="small muted">
              {t(
                'If TabberHealth or its server goes down, it can’t tell you itself. Give it the check-in address of a monitor you already run (an Uptime Kuma “push” monitor, or Healthchecks.io) and TabberHealth checks in every five minutes. When the check-ins stop, the monitor alerts you. A check-in carries no data about anyone.',
              )}
            </span>
            {settings.data?.heartbeat_from_env ? (
              <p className="small">
                {t('Set on the server (TABBERHEALTH_HEARTBEAT_URL); it’s checking in.')}{' '}
                <Button size="sm" variant="ghost" onClick={testBeat}>
                  {t('Check in now')}
                </Button>
              </p>
            ) : (
              <>
                <Field label={t('Check-in address')} hint={t('For example https://status.example.com/api/push/… or https://hc-ping.com/…')}>
                  <input
                    className="input"
                    type="url"
                    inputMode="url"
                    value={v.heartbeat_url}
                    onChange={(e) => setV({ ...v, heartbeat_url: e.target.value })}
                    autoComplete="off"
                  />
                </Field>
                <Switch
                  checked={v.heartbeat_problems}
                  onChange={(c) => setV({ ...v, heartbeat_problems: c })}
                  label={t('Also turn the monitor red when Health lists a problem')}
                  hint={t('Sends only how many problems there are, such as a failed backup.')}
                />
                <div>
                  <Button size="sm" onClick={testBeat} disabled={!v.heartbeat_url.trim()}>
                    {t('Check in now')}
                  </Button>
                </div>
              </>
            )}
            {beat && <p className="small" role="status">{beat}</p>}
          </div>
          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}
          <div>
            <Button type="submit" variant="primary" busy={busy}>
              {t('Save')}
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- health

export function HealthTab({ me }: { me: Me }) {
  const { t } = useI18n();
  const h = useHealth();
  const d = h.data;
  return (
    <div className="settings-section">
      <header>
        <h2>{t('Health of this install')}</h2>
        <p>{t('Checked every few seconds while this page is open.')}</p>
      </header>
      <ProblemsCard me={me} />
      <UsageCard />
      {h.isLoading ? (
        <SkeletonCard lines={6} />
      ) : h.error || !d ? (
        <ErrorState error={h.error} retry={() => h.refetch()} />
      ) : (
        <div className="card card-pad">
          <dl className="status-list">
            <div className="status-row">
              <dt>{t('Version')}</dt>
              <dd>TabberHealth {d.version}</dd>
            </div>
            <div className="status-row">
              <dt>{t('Database')}</dt>
              <dd>{d.database === 'ok' ? <Chip tone="ok">{t('● Working')}</Chip> : <Chip tone="out">▲ {d.database}</Chip>}</dd>
            </div>
            <div className="status-row">
              <dt>{t('AI')}</dt>
              <dd>{d.llm.configured ? <Chip tone="ok">● {d.llm.model}</Chip> : <Chip tone="outline">{t('○ Not connected')}</Chip>}</dd>
            </div>
            <div className="status-row">
              <dt>{t('Background jobs waiting')}</dt>
              <dd className="num">{d.jobs_pending}</dd>
            </div>
            <div className="status-row">
              <dt>{t('Free disk space')}</dt>
              <dd className="num">
                {d.disk_free_gb == null ? '—' : d.disk_free_gb < 5 ? <Chip tone="warn">◆ {d.disk_free_gb} GB</Chip> : `${d.disk_free_gb} GB`}
              </dd>
            </div>
            <div className="status-row">
              <dt>{t('Last backup')}</dt>
              <dd>{d.last_backup ?? <Chip tone="warn">{t('◆ None yet')}</Chip>}</dd>
            </div>
            <div className="status-row">
              <dt>{t('What leaves this server')}</dt>
              <dd style={{ fontWeight: 500 }}>
                <span className="row" style={{ gap: 6, justifyContent: 'flex-end' }}>
                  <Icon name="shield" size={16} />
                  {d.outbound}
                </span>
              </dd>
            </div>
          </dl>
        </div>
      )}
    </div>
  );
}
