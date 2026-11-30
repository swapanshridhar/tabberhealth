import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { AppState } from '@/api/types';
import { Button, Field, Icon, Logo } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { PasswordInput } from './settings/PasswordInput';
import './settings/settings.css';

// Why a single sign-on was turned away: the server sends the browser back here with one of these (oidc_callback).
// English here, translated where it's shown.
const REFUSED: Record<string, string> = {
  'not-added': 'Ask your household admin to add you to TabberHealth first.',
  'linked-elsewhere': 'That TabberHealth account is linked to a different sign-in. Ask your household admin.',
  unverified: 'Your sign-in provider hasn’t confirmed this email address, so TabberHealth can’t link it. Ask your household admin.',
  'no-email': 'The sign-in provider didn’t share an email address.',
  cancelled: 'Sign-in was cancelled.',
  expired: 'Sign-in expired. Try again.',
};

export default function Login({ state }: { state: AppState }) {
  const { t } = useI18n();
  useDocumentTitle(t('Sign in'));
  const qc = useQueryClient();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refused] = useState(() => REFUSED[new URLSearchParams(window.location.search).get('signin') ?? ''] ?? null);
  useEffect(() => {
    // said once: a reload shows the plain sign-in page
    if (new URLSearchParams(window.location.search).has('signin')) window.history.replaceState(null, '', window.location.pathname);
  }, []);

  const submit = async () => {
    if (!email.trim() || !password) {
      setError(t('Enter your email and password.'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.post('/login', { email: email.trim(), password });
      await qc.invalidateQueries({ queryKey: keys.state });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  };

  return (
    <div className="center-page">
      <div className="auth-wrap">
        <main className="card auth-card" aria-labelledby="signin-title">
          <div className="auth-brand">
            <Logo />
            TabberHealth
          </div>
          <div className="stack-sm">
            <h1 id="signin-title">{t('Sign in')}</h1>
            <p className="muted">{t('Your family’s health record, on your own server.')}</p>
          </div>
          {state.oidc && (
            <>
              <a className="btn btn-lg btn-block" href="/api/oidc/login">
                <Icon name="shield" size={18} />
                {t('Sign in with {name}', { name: state.oidc_name })}
              </a>
              {refused && (
                <p className="error-text" role="alert">
                  {t(refused)}
                </p>
              )}
              <div className="or-line">{t('or with a password')}</div>
            </>
          )}
          <form
            className="stack"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <Field label={t('Email')}>
              <input
                className="input"
                type="email"
                inputMode="email"
                autoComplete="email"
                autoCapitalize="none"
                spellCheck={false}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoFocus
                required
              />
            </Field>
            <Field label={t('Password')}>
              <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
            </Field>
            {error && (
              <p className="error-text" role="alert">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" size="lg" block busy={busy}>
              {t('Sign in')}
            </Button>
          </form>
          <p className="small muted">{t('Forgot your password? Ask your household admin for help.')}</p>
        </main>
        <p className="auth-foot">
          {t('TabberHealth {version} · runs on your server · nothing leaves the house unless you set it to', { version: state.version })}
        </p>
      </div>
    </div>
  );
}
