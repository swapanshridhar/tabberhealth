import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { keys, useAppState } from '@/api/hooks';
import { Button, FormError } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import './notice.css';

/**
 * What TabberHealth is and isn't. Everyone confirms reading it once (raise
 * notice.VERSION in the backend when it changes in substance), and it stays
 * in Settings -> About. docs/intended-use.md says the same at more length;
 * tests check both keep the essentials. Kept in English here; NoticeList shows it in the login's language.
 */
export const NOTICE: { title: string; text: string }[] = [
  {
    title: 'What it does',
    text: 'TabberHealth keeps your family’s health records, charts and explains them, and helps you prepare questions for your doctor.',
  },
  {
    title: 'Not a medical device, not a doctor',
    text: 'It doesn’t diagnose, triage or advise on treatment. Don’t start, stop or change a medicine because of something TabberHealth shows or says.',
  },
  {
    title: 'It can be wrong',
    text: 'Reports can be misread and AI answers can be mistaken. Check anything that matters against the original report and with your doctor.',
  },
  {
    title: 'Not an emergency service',
    text: 'It doesn’t watch over anyone or send alerts about how someone is. In an emergency, call your local emergency number.',
  },
  {
    title: 'Your server, your responsibility',
    text: 'Records stay on your household’s own server, and whoever runs it looks after it, including backups. If a cloud AI is connected, what is sent to it is handled under that company’s terms.',
  },
  {
    title: 'Free software, no warranty',
    text: 'TabberHealth is free software under the AGPL-3.0 licence and comes with no warranty.',
  },
];

export function NoticeList() {
  const { t } = useI18n();
  return (
    <dl className="notice-list">
      {NOTICE.map((n) => (
        <div key={n.title}>
          <dt>{t(n.title)}</dt>
          <dd>{t(n.text)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Shown once to each account, before anything else, until they confirm it. */
export function UnderstandGate() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const agree = async () => {
    setBusy(true);
    try {
      await api.patch('/me', { understood: true });
      await qc.invalidateQueries({ queryKey: keys.me });
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const signOut = async () => {
    await api.post('/logout').catch(() => undefined);
    window.location.assign('/');
  };
  return (
    <main className="center-page">
      <section className="card card-pad stack notice-gate" aria-labelledby="notice-title">
        <div className="stack-sm">
          <h1 id="notice-title">{t('Before you start')}</h1>
          <p className="muted">{t('A minute on what TabberHealth is and isn’t.')}</p>
        </div>
        <NoticeList />
        <FormError error={error} />
        <div className="row" style={{ gap: 12 }}>
          <Button variant="primary" onClick={agree} busy={busy}>
            {t('I understand')}
          </Button>
          <Button variant="ghost" onClick={signOut}>
            {t('Sign out')}
          </Button>
        </div>
      </section>
    </main>
  );
}

/** Settings -> About: the same words, the version, and where the source code is. */
export function AboutTab() {
  const { t, rich } = useI18n();
  const state = useAppState();
  const s = state.data;
  return (
    <div className="stack">
      <section className="card card-pad stack" aria-labelledby="about-what">
        <h2 id="about-what" className="section-title">
          {t('What TabberHealth is and isn’t')}
        </h2>
        <NoticeList />
      </section>
      <section className="card card-pad stack-sm" aria-labelledby="about-sw">
        <h2 id="about-sw" className="section-title">
          {t('The software')}
        </h2>
        <p>{t('TabberHealth {version}, free software under the GNU Affero General Public License, version 3 (AGPL-3.0).', { version: s?.version ?? '' })}</p>
        {s?.source_url && (
          <p>
            {rich('Source code for this version: {link}', {
              link: (
                <a href={s.source_url} target="_blank" rel="noreferrer noopener" style={{ overflowWrap: 'anywhere' }}>
                  {s.source_url}
                </a>
              ),
            })}
          </p>
        )}
        <p>
          <a href="/licenses.txt" target="_blank" rel="noreferrer noopener">
            {t('Licences of the software TabberHealth is built with')}
          </a>
        </p>
        <p className="small muted">
          {t('Epic and MyChart are trademarks of Epic Systems Corporation. Whoop, Wyze and the other products named in TabberHealth are trademarks of their owners. TabberHealth isn’t affiliated with, sponsored by or endorsed by any of them.')}
        </p>
      </section>
    </div>
  );
}
