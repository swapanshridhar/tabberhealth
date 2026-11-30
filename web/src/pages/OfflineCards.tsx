// What opens when TabberHealth can't be reached: the emergency cards kept on this device, and nothing else
// of anyone's record. With none kept, the page that was there before (`none`) shows instead. When the
// server answers again, the app takes over by itself.

import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { Button, Icon, Logo, PageHeader } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { LanguageProvider, rememberedLang, useI18n } from '@/lib/i18n';
import { savedCards, type SavedCard } from '@/lib/offline';
import { SavedCardPage, useSavedWhen } from './Emergency';
import './Emergency.css';

export default function OfflineCards({ retry, none }: { retry: () => void; none: ReactNode }) {
  const [cards, setCards] = useState<SavedCard[] | null>(null);
  const [n, setN] = useState(0);
  const reload = useCallback(() => setN((x) => x + 1), []);
  useEffect(() => {
    let live = true;
    void savedCards().then((c) => live && setCards(c));
    return () => {
      live = false;
    };
  }, [n]);
  useEffect(() => {
    window.addEventListener('online', retry);
    return () => window.removeEventListener('online', retry);
  }, [retry]);
  if (!cards) return null; // a moment, reading them
  if (!cards.length) return <>{none}</>;
  // No one is signed in to say which language: the one last used on this device.
  return (
    <LanguageProvider lang={rememberedLang()}>
      <Routes>
        <Route path="p/:pid/emergency" element={<OfflineCard cards={cards} onGone={reload} />} />
        <Route path="*" element={<OfflineStart cards={cards} retry={retry} />} />
      </Routes>
    </LanguageProvider>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="offline">
      <header className="offline-top no-print">
        <Link to="/" className="offline-brand">
          <Logo size={24} />
          TabberHealth
        </Link>
        <span className="small muted">{t('Not connected')}</span>
      </header>
      <main id="main" className="main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

function OfflineCard({ cards, onGone }: { cards: SavedCard[]; onGone: () => void }) {
  const { pid = '' } = useParams();
  const nav = useNavigate();
  const card = cards.find((c) => c.pid === pid);
  const { t } = useI18n();
  useDocumentTitle(`${t('Emergency card')}${card ? ` · ${card.name}` : ''}`);
  if (!card) return <Navigate to="/" replace />;
  return (
    <Frame>
      <SavedCardPage
        pid={pid}
        name={card.name}
        back={{ to: '/', label: t('Cards on this device') }}
        onGone={() => {
          onGone();
          nav('/', { replace: true });
        }}
      />
    </Frame>
  );
}

function OfflineStart({ cards, retry }: { cards: SavedCard[]; retry: () => void }) {
  const { t } = useI18n();
  const when = useSavedWhen();
  useDocumentTitle(t('Emergency cards on this device'));
  return (
    <Frame>
      <div className="main-inner">
        <PageHeader title={t('TabberHealth can’t be reached')} sub={t('The emergency cards kept on this device open without a connection.')} />
        <ul className="offline-list" aria-label={t('Emergency cards on this device')}>
          {cards.map((c) => (
            <li key={c.pid}>
              <Link to={`/p/${c.pid}/emergency`} className="card card-pad offline-item" style={{ ['--person' as string]: c.color }}>
                <Icon name="emergency" />
                <span className="stack" style={{ gap: 2 }}>
                  <span className="strong">{t('{name}’s emergency card', { name: c.name })}</span>
                  <span className="small muted">{t('Saved {when}', { when: when(c.saved_at) })}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <div>
          <Button onClick={retry}>{t('Try again')}</Button>
        </div>
      </div>
    </Frame>
  );
}
