import { useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useMe } from '@/api/hooks';
import type { Me } from '@/api/types';
import { AboutTab } from '@/components/Notice';
import { Button, Field, PageHeader, PageLoading, Segmented, Switch } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n, type Lang } from '@/lib/i18n';
import { getTheme, setTheme, type ThemeChoice } from '@/lib/theme';
import { useToast } from '@/lib/toast';
import { AccountsTab, AITab, BackupsTab, HealthTab, NotificationsTab } from './settings/AdminTabs';
import { ConnectionsTab } from './settings/ConnectionsTab';
import { PasswordInput } from './settings/PasswordInput';
import { PeopleTab } from './settings/PeopleTab';
import { SectionsTab } from './settings/SectionsTab';
import { PhoneSetup } from './settings/PhoneSetup';
import { MyReminders } from './settings/MyReminders';
import './settings/settings.css';

const TABS: { key: string; label: string; admin?: boolean }[] = [
  { key: 'people', label: 'People and access' },
  { key: 'connections', label: 'Connections' },
  { key: 'accounts', label: 'Accounts', admin: true },
  { key: 'ai', label: 'AI', admin: true },
  { key: 'backups', label: 'Backups', admin: true },
  { key: 'notifications', label: 'Notifications', admin: true },
  { key: 'sections', label: 'Sections', admin: true },
  { key: 'display', label: 'You and display' },
  { key: 'health', label: 'Health', admin: true },
  { key: 'about', label: 'About' },
];

export default function Settings() {
  const { tab } = useParams();
  const me = useMe();
  const { t } = useI18n();
  useDocumentTitle(t('Settings'));
  const data = me.data;
  if (!data)
    return (
      <div className="main-inner">
        <PageLoading />
      </div>
    );
  const tabs = TABS.filter((x) => !x.admin || data.is_admin);
  const current = tabs.find((x) => x.key === (tab ?? 'people'));
  if (!current) return <Navigate to="/settings" replace />;
  return (
    <div className="main-inner settings-layout">
      <PageHeader title={t('Settings')} sub={data.is_admin ? t('Your household’s TabberHealth') : t('Your account and the records you keep')} />
      <nav className="tabs" aria-label={t('Settings sections')}>
        {tabs.map((x) => (
          <Link key={x.key} to={x.key === 'people' ? '/settings' : `/settings/${x.key}`} aria-current={x.key === current.key ? 'page' : undefined}>
            {t(x.label)}
          </Link>
        ))}
      </nav>
      {current.key === 'people' && <PeopleTab me={data} />}
      {current.key === 'connections' && <ConnectionsTab me={data} />}
      {current.key === 'accounts' && <AccountsTab me={data} />}
      {current.key === 'ai' && <AITab />}
      {current.key === 'backups' && <BackupsTab />}
      {current.key === 'notifications' && <NotificationsTab />}
      {current.key === 'sections' && <SectionsTab />}
      {current.key === 'display' && <DisplayTab me={data} />}
      {current.key === 'health' && <HealthTab me={data} />}
      {current.key === 'about' && <AboutTab />}
    </div>
  );
}

function DisplayTab({ me }: { me: Me }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [theme, setThemeState] = useState<ThemeChoice>(getTheme());
  const [name, setName] = useState(me.name);
  const [savingName, setSavingName] = useState(false);
  const [current, setCurrent] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);
  const [simpleBusy, setSimpleBusy] = useState(false);
  const [langBusy, setLangBusy] = useState(false);
  const { t, lang } = useI18n();

  const saveName = async () => {
    if (!name.trim()) return;
    setSavingName(true);
    try {
      await api.patch('/me', { name: name.trim() });
      await qc.invalidateQueries({ queryKey: keys.me });
      toast.show(t('Name saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSavingName(false);
    }
  };

  const savePw = async () => {
    if (pw.length < 10) return setPwError(t('Use at least 10 characters.'));
    if (pw !== pw2) return setPwError(t('The two passwords don’t match.'));
    setPwBusy(true);
    setPwError(null);
    try {
      await api.patch('/me', { password: pw, current_password: current || null });
      setCurrent('');
      setPw('');
      setPw2('');
      toast.show(t('Password changed. Other devices are signed out.'));
    } catch (e) {
      setPwError(errorMessage(e));
    } finally {
      setPwBusy(false);
    }
  };

  const simple = async (on: boolean) => {
    setSimpleBusy(true);
    try {
      await api.patch('/me', { simple_mode: on });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      toast.error(errorMessage(e));
      setSimpleBusy(false);
    }
  };

  // Each login's own: the whole app, simple mode and the full one, follows it once /me comes back.
  const pickLanguage = async (next: Lang) => {
    if (next === lang) return;
    setLangBusy(true);
    try {
      await api.patch('/me', { language: next });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setLangBusy(false);
    }
  };

  return (
    <div className="settings-section">
      <header>
        <h2>{t('You and display')}</h2>
        <p>{t('These apply to your account only.')}</p>
      </header>
      <section className="card card-pad stack">
        <h3>{t('Display')}</h3>
        <div className="stack-sm">
          <span className="label">{t('Appearance')}</span>
          <Segmented
            label={t('Appearance')}
            value={theme}
            onChange={(choice) => {
              setTheme(choice);
              setThemeState(choice);
            }}
            options={[
              { value: 'system', label: t('Match system') },
              { value: 'light', label: t('Light') },
              { value: 'dark', label: t('Dark') },
            ]}
          />
        </div>
        <div className="stack-sm" aria-busy={langBusy || undefined}>
          <span className="label">{t('Language')}</span>
          {/* Each name in its own script, so whoever can read one of them finds it. */}
          <Segmented<Lang>
            label={t('Language')}
            value={lang}
            onChange={(next) => void pickLanguage(next)}
            options={[
              { value: 'en', label: <span lang="en">English</span> },
              { value: 'hi', label: <span lang="hi">हिन्दी</span> },
            ]}
          />
          <span className="hint">{t('For your login only. Some screens are still in English.')}</span>
        </div>
        <Switch
          checked={me.simple_mode}
          disabled={simpleBusy}
          onChange={simple}
          label={t('Simple mode')}
          hint={t('Large text and big buttons, with only Today, Medicines and Visits. Made for parents. You can turn it off from inside simple mode.')}
        />
      </section>
      <MyReminders />
      <PhoneSetup />
      <form
        className="card card-pad stack"
        onSubmit={(e) => {
          e.preventDefault();
          void saveName();
        }}
      >
        <h3>{t('Your account')}</h3>
        <div className="form-grid">
          <Field label={t('Name')}>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
          </Field>
          <Field label={t('Email')} hint={t('Ask your household admin to change it')}>
            <input className="input" value={me.email} readOnly aria-readonly="true" />
          </Field>
        </div>
        <div>
          <Button type="submit" busy={savingName} disabled={!name.trim() || name.trim() === me.name}>
            {t('Save name')}
          </Button>
        </div>
      </form>
      <form
        className="card card-pad stack"
        onSubmit={(e) => {
          e.preventDefault();
          void savePw();
        }}
      >
        <h3>{me.has_password ? t('Change password') : t('Set a password')}</h3>
        <input type="text" autoComplete="username" value={me.email} readOnly hidden />
        <div className="form-grid">
          {me.has_password && (
            <Field label={t('Current password')}>
              <PasswordInput value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />
            </Field>
          )}
          <Field label={t('New password')} hint={t('At least 10 characters')}>
            <PasswordInput value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
          </Field>
          <Field label={t('Type it again')}>
            <PasswordInput value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
          </Field>
        </div>
        {pwError && (
          <p className="error-text" role="alert">
            {pwError}
          </p>
        )}
        <div>
          <Button type="submit" busy={pwBusy} disabled={!pw || (me.has_password && !current)}>
            {me.has_password ? t('Change password') : t('Set password')}

          </Button>
        </div>
      </form>
    </div>
  );
}
