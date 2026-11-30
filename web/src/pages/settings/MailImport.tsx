import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import type { MailSettings } from '@/api/types';
import { Button, Chip, Field, FormError, Icon, SkeletonCard, Switch } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { PasswordInput } from './PasswordInput';

const KEY = ['mail-settings'] as const;

/**
 * Lab reports by email, for a household admin: the household's Google app, the one address whose mail is read (a
 * tagged one, so nothing else in the mailbox is looked at), whom reports start with, and linking the mailbox,
 * read-only. Each report goes to Review like an upload.
 */
export function MailImport() {
  const { t, dateTime } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<MailSettings>('/settings/mail'), refetchInterval: (s) => (s.state.data?.checking ? 3000 : false) });
  const cur = q.data;
  const [on, setOn] = useState(false);
  const [clientId, setClientId] = useState('');
  const [secret, setSecret] = useState('');
  const [address, setAddress] = useState('');
  const [personId, setPersonId] = useState('');
  const [senders, setSenders] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const problem = params.get('mail_problem');

  useEffect(() => {
    if (cur) {
      setOn(cur.on);
      setClientId(cur.client_id);
      setAddress(cur.address);
      setPersonId(cur.person_id ?? '');
      setSenders(cur.senders.join(', '));
    }
  }, [cur]);
  useEffect(() => {
    if (params.get('mail') === 'linked') {
      toast.show(t('Mailbox linked. Reading its lab mail now.'));
      qc.invalidateQueries({ queryKey: KEY });
      setParams({}, { replace: true });
    }
  }, [params, setParams, toast, qc, t]);

  if (q.isLoading || !cur) return <SkeletonCard lines={3} />;

  const senderList = senders
    .split(/[\s,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const changed =
    on !== cur.on ||
    clientId !== cur.client_id ||
    !!secret ||
    address.trim().toLowerCase() !== cur.address ||
    personId !== (cur.person_id ?? '') ||
    senderList.join() !== cur.senders.join();

  const act = async (what: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(what);
    setError(null);
    try {
      await fn();
      if (done) toast.show(done);
      qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const save = () =>
    act(
      'save',
      async () => {
        await api.put('/settings/mail', { on, client_id: clientId, client_secret: secret || null, address, person_id: personId || null, senders: senderList });
        setSecret('');
      },
      on ? t('Lab reports by email turned on') : t('Saved'),
    );

  const link = () =>
    act('link', async () => {
      const r = await api.post<{ url: string }>('/settings/mail/link');
      window.location.assign(r.url);
    });

  return (
    <section className="card card-pad stack" aria-labelledby="conn-mail">
      <h3 id="conn-mail">{t('Lab reports by email')}</h3>
      <p className="small muted">
        {t(
          'Labs that email their reports can send them to one address, or you can forward them there. TabberHealth reads only mail sent to that address, takes its PDF and picture attachments, and puts each report in Review, as if it had been uploaded. It can only read the mailbox: it can’t send, delete or change anything in it.',
        )}
      </p>
      {problem && (
        <div className="banner banner-out" role="alert">
          <Icon name="warn" size={18} />
          <div className="banner-body">
            <strong>{t('Not linked.')}</strong> {problem}
          </div>
          <Button size="sm" variant="ghost" onClick={() => setParams({}, { replace: true })}>
            {t('Dismiss')}
          </Button>
        </div>
      )}
      <form
        className="stack conn-service"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <Switch
          checked={on}
          onChange={setOn}
          label={t('Read lab reports from a Gmail address')}
          hint={t('Uses the household’s own app in Google Cloud, with the Gmail API turned on and read-only access (gmail.readonly).')}
        />
        {on && (
          <>
            <div className="form-grid">
              <Field label={t('Address whose mail is read')} hint={t('A tagged address keeps the rest of the mailbox out of it, such as you+labs@example.com.')}>
                <input className="input" type="email" value={address} onChange={(e) => setAddress(e.target.value)} autoComplete="off" spellCheck={false} placeholder="you+labs@example.com" />
              </Field>
              <Field label={t('Reports start with')} hint={t('Each moves to whoever its printed name fits. One that fits nobody waits in Review for someone to say whose it is.')}>
                <select className="input" value={personId} onChange={(e) => setPersonId(e.target.value)}>
                  <option value="">{t('The first person added')}</option>
                  {cur.people.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t('Google app: client ID')}>
                <input className="input" value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" spellCheck={false} />
              </Field>
              <Field label={t('Google app: client secret')} hint={cur.has_secret ? t('Saved. Type a new one to replace it.') : undefined}>
                <PasswordInput value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" />
              </Field>
            </div>
            <Field
              label={t('Only from these senders (optional)')}
              hint={t('Addresses or @domains, separated by commas. Mail from them counts only when Gmail confirms the sender. Empty: from anyone, and each report still waits in Review.')}
            >
              <input className="input" value={senders} onChange={(e) => setSenders(e.target.value)} autoComplete="off" spellCheck={false} placeholder="results@example.org, @example.com" />
            </Field>
          </>
        )}
        <FormError error={error} />
        {changed && (
          <div>
            <Button type="submit" busy={busy === 'save'}>
              {t('Save')}
            </Button>
          </div>
        )}
      </form>
      {cur.on && !changed && (
        <div className="stack-sm">
          {cur.why ? (
            <div className="conn-status" role="status">
              <Chip tone="warn">{t('Can’t link yet')}</Chip>
              <span className="small">{cur.why}</span>
            </div>
          ) : cur.linked ? (
            <>
              <div className="conn-status" role="status">
                <Chip tone={cur.error ? 'warn' : 'ok'}>{cur.error ? t('Not working') : t('Linked')}</Chip>
                <span className="small">{t('Reading mail sent to {address} in {mailbox}, every hour.', { address: cur.address, mailbox: cur.mailbox ?? '' })}</span>
              </div>
              {cur.checking ? (
                <p className="small">{t('Checking now…')}</p>
              ) : (
                cur.last_tried_at && (
                  <p className="small">
                    {t('Last check, {when}:', { when: dateTime(cur.last_tried_at) })} {cur.error ?? cur.summary}
                  </p>
                )
              )}
              <div className="row-wrap">
                <Button size="sm" busy={busy === 'check'} disabled={cur.checking} onClick={() => act('check', () => api.post('/settings/mail/check'))}>
                  {t('Check now')}
                </Button>
                <Button size="sm" variant="ghost" busy={busy === 'link'} onClick={link}>
                  {t('Link again')}
                </Button>
                <Button size="sm" variant="ghost" busy={busy === 'unlink'} onClick={() => act('unlink', () => api.del('/settings/mail/link'), t('Mailbox unlinked'))}>
                  {t('Unlink')}
                </Button>
              </div>
            </>
          ) : (
            <>
              {cur.error && (
                <p className="small error-text" role="alert">
                  {cur.error}
                </p>
              )}
              <div>
                <Button variant="primary" busy={busy === 'link'} onClick={link}>
                  {t('Link the mailbox')}
                </Button>
              </div>
              <p className="xs muted">{t('Google asks you to sign in as the mailbox, then to allow reading its email. Choose the account the address belongs to.')}</p>
            </>
          )}
        </div>
      )}
      <details className="disclosure">
        <summary>{t('Setting up the Google app')}</summary>
        <div className="stack-sm small">
          <p>{t('In Google Cloud: turn on the Gmail API, add the gmail.readonly scope, and make a Web application client. Add this as its authorised redirect address:')}</p>
          {cur.redirect_uri ? <code className="mono conn-name">{cur.redirect_uri}</code> : <p className="muted">{t('This server needs its own address set first.')}</p>}
          <p>{t('Whoever runs the server lets it reach {hosts}.', { hosts: cur.hosts.join(', ') })}</p>
          <p>{t('Publish the app (In production) so the link doesn’t end after a week; Google will say it hasn’t verified it, which is expected for the household’s own app.')}</p>
        </div>
      </details>
      {q.error && <p className="small error-text">{errorMessage(q.error)}</p>}
    </section>
  );
}
