import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { keys, useReviewQueue, useSettings } from '@/api/hooks';
import type { Me, Person } from '@/api/types';
import { Conversation } from '@/components/ask/Conversation';
import { Avatar, Dialog, Icon, IconButton, Logo, type IconName } from '@/components/ui';
import { HandoverOffers } from '@/components/people/Handover';
import { ReadingBar } from '@/components/upload/ReadingBar';
import { UploadProvider, useUpload } from '@/components/upload/Upload';
import { AskProvider, useAsk } from '@/lib/ask';
import { modKey, useHotkeys } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { canEditRole, forgetLocalData, lastPerson, personPath, PersonContext } from '@/lib/person';
import { getTheme, setTheme, type ThemeChoice } from '@/lib/theme';
import { CommandBarContext } from '@/lib/commandbar';
import { sectionOn, sectionsOn } from '@/lib/sections';
import { CommandBar } from './CommandBar';

type Section = { sub: string; label: string; icon: IconName };

const SECTIONS: Section[] = [
  { sub: 'today', label: 'Today', icon: 'today' },
  { sub: 'summary', label: 'Summary', icon: 'heart' },
  { sub: 'timeline', label: 'Timeline', icon: 'timeline' },
  { sub: 'labs', label: 'Labs', icon: 'labs' },
  { sub: 'medicines', label: 'Medicines', icon: 'meds' },
  { sub: 'body', label: 'Body', icon: 'body' },
  { sub: 'visits', label: 'Visits', icon: 'visits' },
  { sub: 'doctors', label: 'Doctors', icon: 'doctors' },
  { sub: 'imaging', label: 'Tests and scans', icon: 'scan' },
  { sub: 'reminders', label: 'Reminders', icon: 'bell' },
  { sub: 'records', label: 'Records', icon: 'records' },
  { sub: 'ask', label: 'Ask', icon: 'ask' },
];

const EMERGENCY_ONLY = new Set(['profile', 'emergency']);

/** The core sections, with the household's switched-on ones after Reminders. */
function sectionsFor(me: Me): Section[] {
  const at = SECTIONS.findIndex((s) => s.sub === 'reminders') + 1;
  return [...SECTIONS.slice(0, at), ...sectionsOn(me), ...SECTIONS.slice(at)];
}

/** Where to go when switching person: the same section, not a detail page. */
function sectionOf(pathname: string): string {
  const m = /^\/p\/[^/]+\/([^/?]+)/.exec(pathname);
  const s = m?.[1] ?? 'today';
  if (s === 'review') return 'records';
  return s;
}

export function Shell({ me }: { me: Me }) {
  return (
    <AskProvider>
      <ShellInner me={me} />
    </AskProvider>
  );
}

function ShellInner({ me }: { me: Me }) {
  const match = useMatch('/p/:pid/*');
  const pid = match?.params.pid ?? (me.people.some((p) => p.id === lastPerson()) ? lastPerson() : (me.people[0]?.id ?? null));
  const person = me.people.find((p) => p.id === pid) ?? null;
  const ask = useAsk();
  const [cmdk, setCmdk] = useState(false);
  const [quick, setQuick] = useState(false);
  const askInput = useRef<HTMLInputElement>(null);
  const cmdkApi = useMemo(() => ({ open: () => setCmdk(true) }), []);
  const { t } = useI18n();

  useHotkeys({
    'mod+k': () => setCmdk((v) => !v),
    'mod+j': () => {
      if (ask.railOpen) ask.close();
      else if (ask.docked) document.getElementById('q-docked')?.focus();
      else askInput.current?.focus();
    },
    '/': () => setCmdk(true),
  });

  const ctx = person
    ? { person, me, canEdit: canEditRole(person.role), to: (sub = '') => personPath(person.id, sub) }
    : null;
  // Emergency-only access has the card and the profile, as the sidebar shows: nothing to ask about or add to.
  const emergencyOnly = person?.role === 'emergency';

  const body = (
    <div className={`shell ${ask.railOpen && person ? 'rail-open' : ''}`} style={person ? { ['--person' as string]: person.color } : undefined}>
      <a href="#main" className="skip-link">
        {t('Skip to content')}
      </a>
      <Sidebar me={me} person={person} onSearch={() => setCmdk(true)} />
      <div className="main-col">
        <Topbar me={me} person={person} onSearch={() => setCmdk(true)} />
        <ReadingBar />
        <main id="main" className="main" tabIndex={-1}>
          <HandoverOffers me={me} />
          <Outlet />
        </main>
        {person && !emergencyOnly && !ask.docked && !ask.railOpen && <AskBar inputRef={askInput} person={person} />}
      </div>
      {person && ask.railOpen && <AskRail person={person} />}
      <Tabbar person={emergencyOnly ? null : person} onAdd={() => setQuick(true)} />
      <CommandBar open={cmdk} onClose={() => setCmdk(false)} me={me} pid={person?.id ?? null} />
      {person && <QuickAdd open={quick} onClose={() => setQuick(false)} person={person} me={me} />}
    </div>
  );

  return (
    <UploadProvider me={me} personId={person && canEditRole(person.role) ? person.id : null}>
      <CommandBarContext.Provider value={cmdkApi}>
        {ctx ? <PersonContext.Provider value={ctx}>{body}</PersonContext.Provider> : body}
      </CommandBarContext.Provider>
    </UploadProvider>
  );
}

// ---------------------------------------------------------------- sidebar

export function PersonSwitcher({ me, person, compact }: { me: Me; person: Person | null; compact?: boolean }) {
  const loc = useLocation();
  const { t } = useI18n();
  const section = sectionOf(loc.pathname);
  if (!me.people.length) return null;
  return (
    <div className="people" role="list" aria-label={t('Whose record')}>
      {me.people.map((p) => {
        const current = p.id === person?.id;
        const sub = p.role === 'emergency' ? 'emergency' : person?.role === 'emergency' && EMERGENCY_ONLY.has(section) ? 'today' : section;
        return (
          <span key={p.id} role="listitem" style={{ display: 'contents' }}>
            <Link
              to={personPath(p.id, loc.pathname.startsWith('/p/') ? sub : 'today')}
              className={`person-btn ${compact || me.people.length > 3 ? 'compact' : ''}`}
              aria-current={current ? 'true' : undefined}
              aria-label={current ? t('{name}, showing now', { name: p.name }) : t('Switch to {name}', { name: p.name })}
              title={p.full_name ?? p.name}
              style={{ ['--person' as string]: p.color }}
            >
              <Avatar person={p} />
              <span className="person-name">{p.name}</span>
            </Link>
          </span>
        );
      })}
    </div>
  );
}

function Sidebar({ me, person, onSearch }: { me: Me; person: Person | null; onSearch: () => void }) {
  const queue = useReviewQueue();
  const settings = useSettings(me.is_admin);
  const toReview = (queue.data?.documents ?? []).filter((d) => d.person_id === person?.id && d.status === 'review').length;
  const emergencyOnly = person?.role === 'emergency';
  const llm = settings.data?.llm;
  const { t } = useI18n();
  return (
    <nav className="sidebar" aria-label={t('Main')}>
      <Link to={person ? personPath(person.id, emergencyOnly ? 'emergency' : 'today') : '/'} className="brand">
        <Logo />
        TabberHealth
      </Link>
      {me.people.length > 0 && (
        <div className="whose">
          <span className="eyebrow">{t('Whose record')}</span>
          <PersonSwitcher me={me} person={person} />
        </div>
      )}
      <button type="button" className="search-trigger" onClick={onSearch}>
        <Icon name="search" size={16} />
        <span className="grow">{t('Search or ask…')}</span>
        <kbd>{modKey}K</kbd>
      </button>
      {person && (
        <div className="nav">
          {(emergencyOnly ? [] : sectionsFor(me)).map((s) => (
            <NavLink key={s.sub} to={personPath(person.id, s.sub)}>
              <Icon name={s.icon} size={18} />
              {t(s.label)}
              {s.sub === 'records' && toReview > 0 && (
                <span className="badge" aria-label={t('{n} to review', { n: toReview })}>
                  {toReview}
                </span>
              )}
            </NavLink>
          ))}
          <div className="nav-sep" />
          <NavLink to={personPath(person.id, 'profile')}>
            <Icon name="profile" size={18} />
            {t('Profile')}
          </NavLink>
          <NavLink to={personPath(person.id, 'emergency')}>
            <Icon name="emergency" size={18} />
            {t('Emergency card')}
          </NavLink>
        </div>
      )}
      <div className="side-foot">
        {me.is_admin && llm && (
          <Link to="/settings/ai" className="row small" style={{ gap: 8, color: 'inherit', textDecoration: 'none' }}>
            <span className={`ai-dot ${llm.enabled ? '' : 'off'}`} aria-hidden="true" />
            {llm.enabled
              ? `${llm.local === false ? `AI: ${llm.provider_name || t('outside your network')}` : t('AI runs on your network')} · ${llm.model}`
              : t('No AI connected')}
          </Link>
        )}
        <AccountMenu me={me} />
      </div>
    </nav>
  );
}

export function AccountMenu({ me, up = true }: { me: Me; up?: boolean }) {
  const [open, setOpen] = useState(false);
  const [theme, setThemeState] = useState<ThemeChoice>(getTheme());
  const qc = useQueryClient();
  const nav = useNavigate();
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);
  const signOut = async () => {
    await api.post('/logout').catch(() => undefined);
    await forgetLocalData();
    qc.clear();
    nav('/');
    window.location.reload();
  };
  const simple = async () => {
    await api.patch('/me', { simple_mode: true });
    await qc.invalidateQueries({ queryKey: keys.me });
  };
  const pickTheme = (choice: ThemeChoice) => {
    setTheme(choice);
    setThemeState(choice);
  };
  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <button type="button" className="account-btn" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen((v) => !v)}>
        <span className="avatar avatar-sm" aria-hidden="true" style={{ background: 'var(--ink-2)' }}>
          {me.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="grow truncate">
          <span className="strong">{me.name}</span>
          <span className="xs muted" style={{ display: 'block' }}>
            {me.is_admin ? t('Household admin') : me.email}
          </span>
        </span>
        <Icon name="chevronDown" size={16} />
      </button>
      {open && (
        <div className="popover" role="menu" style={up ? { bottom: 'calc(100% + 6px)', left: 0, right: 0 } : { top: 'calc(100% + 6px)', right: 0 }}>
          <Link to="/settings" className="menu-item" role="menuitem" onClick={() => setOpen(false)}>
            <Icon name="settings" size={18} /> {t('Settings')}
          </Link>
          <button type="button" className="menu-item" role="menuitem" onClick={simple}>
            <Icon name="user" size={18} /> {t('Switch to simple mode')}
          </button>
          <div className="menu-item" role="group" aria-label={t('Appearance')} style={{ cursor: 'default' }}>
            <Icon name={theme === 'dark' ? 'moon' : 'sun'} size={18} />
            <span className="grow">{t('Appearance')}</span>
            <select className="select input-sm" style={{ width: 110 }} value={theme} onChange={(e) => pickTheme(e.target.value as ThemeChoice)} aria-label={t('Appearance')}>
              <option value="system">{t('System')}</option>
              <option value="light">{t('Light')}</option>
              <option value="dark">{t('Dark')}</option>
            </select>
          </div>
          <button type="button" className="menu-item" role="menuitem" onClick={signOut}>
            <Icon name="logout" size={18} /> {t('Sign out')}
          </button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- phone

function Topbar({ me, person, onSearch }: { me: Me; person: Person | null; onSearch: () => void }) {
  const { t } = useI18n();
  return (
    <div className="topbar">
      <PersonSwitcher me={me} person={person} compact />
      <IconButton icon="search" label={t('Search or ask')} onClick={onSearch} />
    </div>
  );
}

function Tabbar({ person, onAdd }: { person: Person | null; onAdd: () => void }) {
  const queue = useReviewQueue();
  const { t } = useI18n();
  if (!person) return null;
  const toReview = (queue.data?.documents ?? []).filter((d) => d.person_id === person.id && d.status === 'review').length;
  const p = (s: string) => personPath(person.id, s);
  return (
    <nav className="tabbar" aria-label={t('Sections')}>
      <NavLink to={p('today')} className="tab-with-badge">
        <Icon name="today" />
        {t('Today')}
        {toReview > 0 && (
          <span className="badge" aria-label={t('{n} to review', { n: toReview })}>
            {toReview}
          </span>
        )}
      </NavLink>
      <NavLink to={p('labs')}>
        <Icon name="labs" />
        {t('Labs')}
      </NavLink>
      <button type="button" className="tab-add" onClick={onAdd} aria-label={t("Add to {name}'s record", { name: person.name })}>
        <span className="plus">
          <Icon name="plus" />
        </span>
      </button>
      <NavLink to={p('ask')}>
        <Icon name="ask" />
        {t('Ask')}
      </NavLink>
      <NavLink to={p('more')}>
        <Icon name="more" />
        {t('More')}
      </NavLink>
    </nav>
  );
}

function QuickAdd({ open, onClose, person, me }: { open: boolean; onClose: () => void; person: Person; me: Me }) {
  const upload = useUpload();
  const nav = useNavigate();
  const { t } = useI18n();
  const go = (sub: string) => {
    onClose();
    nav(personPath(person.id, sub));
  };
  const Item = ({ icon, label, hint, wide, onClick }: { icon: IconName; label: string; hint: string; wide?: boolean; onClick: () => void }) => (
    <button type="button" className={`quick-item ${wide ? 'is-wide' : ''}`} onClick={onClick}>
      <span className="quick-icon">
        <Icon name={icon} />
      </span>
      <span className="stack" style={{ gap: 0 }}>
        <span className="strong">{label}</span>
        <span className="small muted">{hint}</span>
      </span>
    </button>
  );
  if (!canEditRole(person.role)) {
    return (
      <Dialog open={open} onClose={onClose} title={t('Add')}>
        <p className="muted">{t("You can view {name}'s record but not add to it.", { name: person.name })}</p>
      </Dialog>
    );
  }
  return (
    <Dialog open={open} onClose={onClose} title={t("Add to {name}'s record", { name: person.name })}>
      <div className="quick-grid">
        <Item
          icon="camera"
          label={t('Photograph a report')}
          hint={t('Each page. It goes to whoever’s name is on it')}
          wide
          onClick={() => {
            onClose();
            upload.scan(person.id);
          }}
        />
        <Item
          icon="file"
          label={t('Add a file')}
          hint={t('PDF, photo or ZIP')}
          onClick={() => {
            onClose();
            upload.open(undefined, person.id);
          }}
        />
        <Item icon="scale" label={t('Weight')} hint={t('Three taps')} onClick={() => go('body?add=weight')} />
        <Item icon="heart" label={t('Blood pressure')} hint={t('Systolic and diastolic')} onClick={() => go('body?add=bp')} />
        <Item icon="edit" label={t('Symptom')} hint={t('A note in the journal')} onClick={() => go('body?add=journal')} />
        <Item icon="meds" label={t('Medicine')} hint={t('Or a supplement')} onClick={() => go('medicines?add=1')} />
        <Item icon="visits" label={t('Visit')} hint={t('An appointment')} onClick={() => go('visits?add=1')} />
        <Item icon="scan" label={t('Scan or X-ray')} hint={t('What was done, and the report')} onClick={() => go('imaging?add=1')} />
        {sectionOn(me, 'paperwork') && <Item icon="folder" label={t('Paperwork')} hint={t('An insurance card, a letter, a bill')} onClick={() => go('paperwork?add=1')} />}
        {sectionOn(me, 'exercise') && <Item icon="activity" label={t('Exercise')} hint={t('A walk, a run, a swim')} onClick={() => go('exercise?add=1')} />}
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------- Ask

function AskBar({ inputRef, person }: { inputRef: React.RefObject<HTMLInputElement | null>; person: Person }) {
  const ask = useAsk();
  const [q, setQ] = useState('');
  const { t } = useI18n();
  const label = ask.page?.label;
  return (
    <div className="askbar-wrap">
      <form
        className="askbar"
        onSubmit={(e) => {
          e.preventDefault();
          if (!q.trim()) {
            ask.open();
            return;
          }
          ask.open(q.trim());
          setQ('');
        }}
      >
        <Icon name="ask" className="ask-star" />
        <span className="chip chip-accent ctx-chip">{label ?? person.name}</span>
        <label className="sr-only" htmlFor="askbar-input">
          {label ? t('Ask about {what}', { what: label }) : t("Ask about {name}'s records", { name: person.name })}
        </label>
        <input
          id="askbar-input"
          ref={inputRef}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={ask.page?.placeholder ?? t("Ask about {name}'s records…", { name: person.name })}
          autoComplete="off"
        />
        <kbd aria-hidden="true">{modKey}J</kbd>
        <button type="submit" className="send" aria-label={t('Ask')}>
          <Icon name="arrowUp" size={18} />
        </button>
      </form>
    </div>
  );
}

function AskRail({ person }: { person: Person }) {
  const ask = useAsk();
  const [chatId, setChatId] = useState<string | undefined>();
  const [initial, setInitial] = useState<string | null>(null);
  const [n, setN] = useState(0);
  const { t } = useI18n();
  useEffect(() => {
    if (ask.pending) setInitial(ask.takePending());
  }, [ask.pending, ask]);
  useEffect(() => {
    setChatId(undefined);
    setN((x) => x + 1);
  }, [person.id]);
  return (
    <aside className="rail" aria-label={t('Ask about {name}', { name: person.name })}>
      <div className="rail-head">
        <h2>
          <Icon name="ask" /> {t('Ask TabberHealth')}
        </h2>
        <div className="row" style={{ gap: 2 }}>
          {chatId && (
            <Link to={personPath(person.id, `ask/${chatId}`)} className="btn btn-sm btn-ghost">
              {t('Open in Ask')}
            </Link>
          )}
          <IconButton
            icon="plus"
            label={t('New conversation')}
            onClick={() => {
              setChatId(undefined);
              setInitial(null);
              setN((x) => x + 1);
            }}
          />
          <IconButton icon="close" label={t('Close Ask')} onClick={ask.close} />

        </div>
      </div>
      <Conversation
        key={n}
        compact
        chatId={chatId}
        onChatId={setChatId}
        context={ask.page?.context}
        contextLabel={ask.page?.label}
        placeholder={ask.page?.placeholder}
        initialQuestion={initial}
      />
    </aside>
  );
}

export function ShellFallback({ children }: { children: ReactNode }) {
  return <div className="main-inner">{children}</div>;
}
