import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { BackupFile, BackupSettings } from '@/api/types';
import { Button, Field, Icon, Logo, Segmented } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { ReportNames, cleanNames } from '@/components/people/ReportNames';
import { AIConnection, WithoutAI } from './settings/AIConnection';
import { BackupForm } from './settings/BackupForm';
import { PasswordInput } from './settings/PasswordInput';
import './settings/settings.css';

const STEPS = ['You', 'AI', 'Backups', 'Done'] as const;

interface You {
  setup_code: string;
  email: string;
  name: string;
  password: string;
  full_name: string;
  other_names: string[];
  birth_date: string;
  sex: '' | 'female' | 'male' | 'unsaid';
}

/** First run: the admin account and their own record, AI, backups. */
export default function Setup({ onDone }: { onDone: (to?: string) => void | Promise<void> }) {
  const { t } = useI18n();
  useDocumentTitle(t('Set up'));
  const [step, setStep] = useState(0);
  const [personId, setPersonId] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [aiDone, setAiDone] = useState(false);
  const [backupDone, setBackupDone] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus();
  }, [step]);

  return (
    <div className="center-page">
      <div className="auth-wrap">
        <main className="card auth-card wizard-card" aria-labelledby="wiz-title">
          <div className="spread">
            <div className="auth-brand">
              <Logo />
              TabberHealth
            </div>
            <span className="small muted">
              {t('Step {n} of {total}', { n: step + 1, total: STEPS.length })}
            </span>
          </div>
          <ol className="steps" aria-label={t('Setup steps')}>
            {STEPS.map((s, i) => (
              <li key={s} className={i < step ? 'is-done' : i === step ? 'is-current' : ''} aria-current={i === step ? 'step' : undefined}>
                {t(s)}
              </li>
            ))}
          </ol>
          {step === 0 && (
            <StepYou
              headingRef={heading}
              onCreated={(pid, em) => {
                setPersonId(pid);
                setEmail(em);
                setStep(1);
              }}
            />
          )}
          {step === 1 && (
            <StepAI
              headingRef={heading}
              onNext={(saved) => {
                setAiDone(saved);
                setStep(2);
              }}
            />
          )}
          {step === 2 && (
            <StepBackups
              headingRef={heading}
              onNext={(saved) => {
                setBackupDone(saved);
                setStep(3);
              }}
            />
          )}
          {step === 3 && <StepDone headingRef={heading} email={email} personId={personId} aiDone={aiDone} backupDone={backupDone} onDone={onDone} />}
        </main>
        <p className="auth-foot">{t('Your records stay on this server unless you choose a cloud AI. You can change any of this later in Settings.')}</p>
      </div>
    </div>
  );
}

function Head({ headingRef, title, children }: { headingRef: React.RefObject<HTMLHeadingElement | null>; title: string; children?: React.ReactNode }) {
  return (
    <div className="wizard-head">
      <h1 id="wiz-title" ref={headingRef} tabIndex={-1} style={{ outline: 'none' }}>
        {title}
      </h1>
      {children && <p className="muted">{children}</p>}
    </div>
  );
}

function StepYou({ headingRef, onCreated }: { headingRef: React.RefObject<HTMLHeadingElement | null>; onCreated: (pid: string, email: string) => void }) {
  const { t, rich } = useI18n();
  const [v, setV] = useState<You>({ setup_code: new URLSearchParams(location.search).get('setup') ?? '', email: '', name: '', password: '', full_name: '', other_names: [], birth_date: '', sex: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const set = <K extends keyof You>(k: K, val: You[K]) => setV((x) => ({ ...x, [k]: val }));

  const errs = {
    setup_code: !v.setup_code.trim() ? t('Enter the setup code from TabberHealth’s log.') : null,
    email: !/^\S+@\S+\.\S+$/.test(v.email.trim()) ? t('Enter an email address, like you@example.com.') : null,
    name: !v.name.trim() ? t('Enter the name you go by.') : null,
    password: v.password.length < 10 ? t('Use at least 10 characters.') : null,
  };
  const ok = !errs.setup_code && !errs.email && !errs.name && !errs.password;

  const submit = async () => {
    setTried(true);
    if (!ok) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api.post<{ ok: boolean; person_id: string }>('/setup', {
        setup_code: v.setup_code.trim(),
        email: v.email.trim(),
        name: v.name.trim(),
        password: v.password,
        full_name: v.full_name.trim() || null,
        other_names: cleanNames(v.other_names),
        birth_date: v.birth_date || null,
        sex: v.sex === 'female' || v.sex === 'male' ? v.sex : null,
      });
      onCreated(out.person_id, v.email.trim());
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  };

  return (
    <form
      className="stack-lg"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <Head headingRef={headingRef} title={t('Welcome to TabberHealth')}>
        {t('Start with your own account. You’ll be the household admin, and your own health record is created alongside it.')}
      </Head>
      <div className="stack">
        <Field
          label={t('Setup code')}
          hint={
            <>
              {rich('So only whoever runs the server can set it up. It’s in TabberHealth’s log when it starts: {logs}, or run {exec}.', {
                logs: <code className="path">docker logs tabberhealth</code>,
                exec: <code className="path">docker exec tabberhealth tabberhealth setup-code</code>,
              })}
            </>
          }
          error={tried ? errs.setup_code : null}
        >
          <input
            className="input"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            placeholder="ABCD-EFGH"
            value={v.setup_code}
            onChange={(e) => set('setup_code', e.target.value)}
            aria-invalid={tried && !!errs.setup_code}
            style={{ maxWidth: 220 }}
          />
        </Field>
        <div className="form-grid">
          <Field label={t('Your name')} hint={t('What TabberHealth calls you')} error={tried ? errs.name : null}>
            <input className="input" autoComplete="given-name" value={v.name} onChange={(e) => set('name', e.target.value)} autoFocus aria-invalid={tried && !!errs.name} />
          </Field>
          <Field label={t('Email')} error={tried ? errs.email : null}>
            <input
              className="input"
              type="email"
              inputMode="email"
              autoComplete="email"
              autoCapitalize="none"
              spellCheck={false}
              value={v.email}
              onChange={(e) => set('email', e.target.value)}
              aria-invalid={tried && !!errs.email}
            />
          </Field>
        </div>
        <Field label={t('Password')} hint={t('At least 10 characters')} error={tried ? errs.password : null}>
          <PasswordInput value={v.password} onChange={(e) => set('password', e.target.value)} autoComplete="new-password" aria-invalid={tried && !!errs.password} />
        </Field>
      </div>

      <div className="stack subhead">
        <div className="stack-sm">
          <h2>{t('Your record')}</h2>
          <p className="muted small">
            {t('TabberHealth matches the name and birth date printed on each report to the right person, so a report never lands in the wrong record.')}
          </p>
        </div>
        <ReportNames
          fullName={v.full_name}
          onFullName={(x) => set('full_name', x)}
          others={v.other_names}
          onOthers={(x) => set('other_names', x)}
          placeholder={v.name || undefined}
        />
        <div className="form-grid">
          <Field label={t('Birth date')}>
            <input className="input" type="date" autoComplete="bday" max={isoDay()} value={v.birth_date} onChange={(e) => set('birth_date', e.target.value)} />
          </Field>
          <Field label={t('Sex')} hint={t('Picks the right reference ranges')}>
            <select className="select" value={v.sex} onChange={(e) => set('sex', e.target.value as You['sex'])}>
              <option value="">{t('Choose')}</option>
              <option value="female">{t('Female')}</option>
              <option value="male">{t('Male')}</option>
              <option value="unsaid">{t('Prefer not to say')}</option>
            </select>
          </Field>
        </div>
      </div>

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div className="wizard-actions">
        <span />
        <Button type="submit" variant="primary" size="lg" busy={busy}>
          {t('Create my account')}
        </Button>
      </div>
    </form>
  );
}

function StepAI({ headingRef, onNext }: { headingRef: React.RefObject<HTMLHeadingElement | null>; onNext: (saved: boolean) => void }) {
  const { t } = useI18n();
  const [use, setUse] = useState<'yes' | 'no'>('yes');
  return (
    <div className="stack-lg">
      <Head headingRef={headingRef} title={t('Use an AI?')}>
        {t(
          'TabberHealth can use a language model to read any lab report and answer questions about your records. You can add one, change it or turn it off later in Settings → AI.',
        )}
      </Head>
      <Segmented
        label={t('Use an AI')}
        value={use}
        onChange={setUse}
        options={[
          { value: 'yes', label: t('Connect an AI') },
          { value: 'no', label: t('Not now') },
        ]}
      />
      {use === 'yes' ? (
        <AIConnection saveLabel={t('Save and continue')} autoCheck onSaved={() => onNext(true)} />
      ) : (
        <>
          <div className="card card-pad">
            <WithoutAI />
          </div>
          <div className="wizard-actions">
            <span />
            <Button variant="primary" size="lg" onClick={() => onNext(false)}>
              {t('Continue without AI')}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function StepBackups({ headingRef, onNext }: { headingRef: React.RefObject<HTMLHeadingElement | null>; onNext: (saved: boolean) => void }) {
  const { t } = useI18n();
  const q = useQuery({
    queryKey: keys.backups,
    queryFn: () => api.get<{ backups: BackupFile[]; settings: BackupSettings }>('/backup'),
    retry: false,
  });
  return (
    <div className="stack-lg">
      <Head headingRef={headingRef} title={t('Back up every night')}>
        {t('TabberHealth makes an encrypted copy of everything each night. Choose the passphrase that locks it.')}
      </Head>
      <BackupForm
        current={q.data?.settings}
        allowKey={false}
        saveLabel={t('Save and continue')}
        onSaved={() => onNext(true)}
        extraActions={
          <Button variant="ghost" onClick={() => onNext(false)}>
            {t('Skip for now')}
          </Button>
        }
      />
    </div>
  );
}

function StepDone({
  headingRef,
  email,
  personId,
  aiDone,
  backupDone,
  onDone,
}: {
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  email: string;
  personId: string | null;
  aiDone: boolean;
  backupDone: boolean;
  onDone: (to?: string) => void | Promise<void>;
}) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const cmd = `docker compose exec tabberhealth tabberhealth demo --account-email ${email || 'you@example.com'}`;
  const [copied, setCopied] = useState(false);
  const finish = async () => {
    setBusy(true);
    await onDone(personId ? `/p/${personId}/today` : '/');
  };
  return (
    <div className="stack-lg">
      <Head headingRef={headingRef} title={t('You’re set up')}>
        {aiDone ? t('The AI is connected.') : t('No AI yet; you can connect one any time in Settings.')}{' '}
        {backupDone ? t('Backups run every night.') : t('Backups are off until you set a passphrase in Settings.')}
      </Head>
      <div className="done-grid">
        <div className="done-card">
          <span className="icon-tile" aria-hidden="true">
            <Icon name="upload" />
          </span>
          <h2 style={{ fontSize: 'var(--t-lg)' }}>{t('Upload your first report')}</h2>
          <p className="muted small">{t('A lab PDF, a photo of a paper report, or a ZIP of years of them. Drop it anywhere on the page.')}</p>
          <Button variant="primary" onClick={finish} busy={busy} style={{ marginTop: 'auto' }}>
            {t('Open TabberHealth')}
          </Button>
        </div>
        <div className="done-card">
          <span className="icon-tile" aria-hidden="true">
            <Icon name="users" />
          </span>
          <h2 style={{ fontSize: 'var(--t-lg)' }}>{t('Try with demo data')}</h2>
          <p className="muted small">
            {t('A made-up family with years of results, medicines and visits. Run this on the server, then reload this page:')}
          </p>
          <code className="cmd">{cmd}</code>
          <Button
            size="sm"
            icon={copied ? 'check' : 'copy'}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(cmd);
                setCopied(true);
              } catch {
                setCopied(false);
              }
            }}
          >
            {copied ? t('Copied') : t('Copy command')}
          </Button>
        </div>
      </div>
    </div>
  );
}
