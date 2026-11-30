import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { useMe } from '@/api/hooks';
import { Button, Field } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { canEditRole } from '@/lib/person';
import { useToast } from '@/lib/toast';

interface PhoneKey {
  id: string;
  name: string;
  created: string;
  last_used: string | null;
}

const KEYS = ['phone-keys'];
const isIphone = /iPhone|iPad|iPod/.test(navigator.userAgent);

function Copy({ text, label }: { text: string; label: string }) {
  const toast = useToast();
  const { t } = useI18n();
  return (
    <div className="stack-sm">
      <span className="small muted">{label}</span>
      <code className="path phone-value">{text}</code>
      <div>
        <Button
          size="sm"
          onClick={() => {
            if (!navigator.clipboard) return toast.error(t('Couldn’t copy. Press and hold the text instead.'));
            navigator.clipboard.writeText(text).then(
              () => toast.show(t('Copied')),
              () => toast.error(t('Couldn’t copy. Press and hold the text instead.')),
            );
          }}
        >
          {t('Copy')}
        </Button>
      </div>
    </div>
  );
}

/** Sending reports to TabberHealth from another app: the share sheet on Android, a Shortcut on iPhone. */
export function PhoneSetup() {
  const me = useMe();
  const canAdd = !!me.data?.people.some((p) => canEditRole(p.role));
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState<{ token: string; url: string } | null>(null);
  const { t, rich, dateTime } = useI18n();
  const b = (s: string) => <strong>{s}</strong>;
  const keys = useQuery({ queryKey: KEYS, queryFn: () => api.get<{ keys: PhoneKey[] }>('/phone-keys'), enabled: canAdd });

  const create = async () => {
    setBusy(true);
    try {
      const out = await api.post<{ token: string; url: string }>('/phone-keys', { name: name.trim() || t('My phone') });
      setFresh({ token: out.token, url: new URL(out.url, location.origin).href });
      setName('');
      qc.invalidateQueries({ queryKey: KEYS });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (k: PhoneKey) => {
    if (!window.confirm(t('Remove “{name}”? Its Shortcut stops working.', { name: k.name }))) return;
    await api.del(`/phone-keys/${k.id}`);
    qc.invalidateQueries({ queryKey: KEYS });
  };

  const android = (
    <details className="phone-how" open={!isIphone}>
      <summary>{t('On Android')}</summary>
      <ol>
        <li>{rich('Open TabberHealth in Chrome and choose {a} or {b} from the browser’s menu.', { a: b('Add to Home screen'), b: b('Install app') })}</li>
        <li>{rich('In WhatsApp or your email, share the report and choose {app}.', { app: b('TabberHealth') })}</li>
      </ol>
      <p className="small muted">
        {t('That’s all: no form. TabberHealth reads whose report it is and the date from the page, and you check the values before they join the charts.')}
      </p>
    </details>
  );

  const iphone = (
    <details className="phone-how" open={isIphone}>
      <summary>{t('On iPhone')}</summary>
      <p className="small muted">{t('iPhones don’t let web apps appear in the share sheet, so a Shortcut does it. Setting it up takes about two minutes, once.')}</p>
      <div className="form-grid">
        <Field label={t('Name')} hint={t('So you know which phone it is')}>
          <input className="input" value={name} placeholder={t('My iPhone')} maxLength={60} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        </Field>
      </div>
      <div>
        <Button onClick={create} busy={busy}>
          {t('Make a key for this phone')}
        </Button>
      </div>
      {fresh && (
        <div className="banner banner-info" role="status">
          <div className="banner-body stack">
            <strong>{t('Copy these into the Shortcut now: the key isn’t shown again.')}</strong>
            <Copy label={t('Address')} text={fresh.url} />
            <Copy label="Authorization" text={`Bearer ${fresh.token}`} />
          </div>
        </div>
      )}
      <ol>
        <li>{rich('In the {app} app, make a new Shortcut named {name}.', { app: b('Shortcuts'), name: b('Add to TabberHealth') })}</li>
        <li>
          {rich('In its details, turn on {show}, and let it receive {images} and {pdfs}.', { show: b('Show in Share Sheet'), images: b('Images'), pdfs: b('PDFs') })}
        </li>
        <li>
          {rich(
            'Add the action {action} and paste the address. Under {more}: Method {post}; add a header named {header} with the value above; Request Body {form}; add a {file} field named {files} and set it to {input}.',
            {
              action: b('Get Contents of URL'),
              more: b('Show More'),
              post: b('POST'),
              header: <code className="path">Authorization</code>,
              form: b('Form'),
              file: b('File'),
              files: <code className="path">files</code>,
              input: b('Shortcut Input'),
            },
          )}
        </li>
        <li>{rich('Add the action {action} and set its text to {contents}.', { action: b('Show Notification'), contents: b('Contents of URL') })}</li>
      </ol>
      <p className="small muted">
        {t(
          'The key can add reports for your account and nothing else: it can’t read anything, and what it sends waits for you to check. Removing it here stops it. Share one report at a time, up to 50 MB.',
        )}
      </p>
    </details>
  );

  if (!canAdd) return null; // a view-only account has nothing to add to
  return (
    <section className="card card-pad stack" aria-labelledby="phone-setup">
      <div className="stack-sm">
        <h3 id="phone-setup">{t('Add reports from your phone')}</h3>
        <p className="small muted">{t('Send a report from WhatsApp, email or a lab’s app straight to TabberHealth.')}</p>
      </div>
      {isIphone ? iphone : android}
      {isIphone ? android : iphone}
      {(keys.data?.keys.length ?? 0) > 0 && (
        <ul className="list">
          {keys.data!.keys.map((k) => (
            <li key={k.id} className="list-row">
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="strong">{k.name}</span>
                <span className="small muted">
                  {k.last_used ? t('Last used {date}', { date: dateTime(k.last_used) }) : t('Made {date}, not used yet', { date: dateTime(k.created) })}
                </span>
              </span>
              <Button size="sm" variant="ghost" onClick={() => void remove(k)}>
                {t('Remove')}

              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
