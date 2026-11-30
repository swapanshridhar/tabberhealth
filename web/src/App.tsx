import { lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { cantReach, onUnauthorized } from '@/api/client';
import { keys, useAppState, useMe } from '@/api/hooks';
import type { Me, SectionKey } from '@/api/types';
import { UnderstandGate } from '@/components/Notice';
import { ErrorState, Logo, PageLoading } from '@/components/ui';
import { Shell } from '@/layout/Shell';
import { forgetCards, keepFor, refreshCards, unreachable } from '@/lib/offline';
import { LanguageProvider } from '@/lib/i18n';
import { lastPerson, rememberPerson } from '@/lib/person';
import { sectionOn } from '@/lib/sections';
import { SwitchedOff } from '@/pages/SwitchedOff';
import { anyWaiting } from '@/lib/share';
import { ToastProvider } from '@/lib/toast';

// Every screen is its own chunk.
const Setup = lazy(() => import('@/pages/Setup'));
const Login = lazy(() => import('@/pages/Login'));
const NoPeople = lazy(() => import('@/pages/NoPeople'));
const SimpleApp = lazy(() => import('@/pages/simple/SimpleApp'));
const Today = lazy(() => import('@/pages/Today'));
const Summary = lazy(() => import('@/pages/Summary'));
const Review = lazy(() => import('@/pages/Review'));
const ReviewQueue = lazy(() => import('@/pages/ReviewQueue'));
const Records = lazy(() => import('@/pages/Records'));
const UploadPage = lazy(() => import('@/pages/UploadPage'));
const Share = lazy(() => import('@/pages/Share'));
const Timeline = lazy(() => import('@/pages/Timeline'));
const Labs = lazy(() => import('@/pages/Labs'));
const LabsCompare = lazy(() => import('@/pages/LabsCompare'));
const Marker = lazy(() => import('@/pages/Marker'));
const Ask = lazy(() => import('@/pages/Ask'));
const Medicines = lazy(() => import('@/pages/Medicines'));
const Body = lazy(() => import('@/pages/Body'));
const Visits = lazy(() => import('@/pages/Visits'));
const Doctors = lazy(() => import('@/pages/Doctors'));
const Imaging = lazy(() => import('@/pages/Imaging'));
const ScanViewer = lazy(() => import('@/pages/imaging/Viewer'));
const Reminders = lazy(() => import('@/pages/Reminders'));
const Paperwork = lazy(() => import('@/pages/Paperwork'));
const Exercise = lazy(() => import('@/pages/Exercise'));
const Visit = lazy(() => import('@/pages/Visit'));
const VisitPrep = lazy(() => import('@/pages/VisitPrep'));
const Profile = lazy(() => import('@/pages/Profile'));
const Emergency = lazy(() => import('@/pages/Emergency'));
const Settings = lazy(() => import('@/pages/Settings'));
const More = lazy(() => import('@/pages/More'));
const NotFound = lazy(() => import('@/pages/NotFound'));
const OfflineCards = lazy(() => import('@/pages/OfflineCards'));

function Splash() {
  return (
    <div className="splash" aria-busy="true" aria-label="Loading TabberHealth">
      <Logo size={40} />
    </div>
  );
}

/**
 * No answer from the server, before there was one: the paused query of a device that knows it's offline, a
 * request that failed to connect, or (away from home, where a server on the home network may never answer at
 * all) a wait of more than a few seconds. Then the emergency cards kept on this device open instead.
 */
function useCantReach(q: UseQueryResult<unknown>): boolean {
  const waiting = !q.data && q.fetchStatus === 'fetching';
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!waiting) return;
    const t = setTimeout(() => setSlow(true), 6000);
    return () => clearTimeout(t);
  }, [waiting]);
  return !q.data && (q.fetchStatus === 'paused' || unreachable(q.failureReason) || (waiting && slow));
}

/** The cards kept here, or `none` when there are none: what the app showed before. */
function Unreachable({ q, none }: { q: UseQueryResult<unknown>; none: ReactNode }) {
  const retry = useCallback(() => void q.refetch(), [q.refetch]);
  return (
    <Suspense fallback={<Splash />}>
      <OfflineCards retry={retry} none={none} />
    </Suspense>
  );
}

function Page({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="main-inner">
          <PageLoading />
        </div>
      }
    >
      {children}
    </Suspense>
  );
}

/** A section the household can switch off: while it's off, its page says so instead of asking the API. */
function Optional({ me, name, children }: { me: Me; name: SectionKey; children: ReactNode }) {
  return <Page>{sectionOn(me, name) ? children : <SwitchedOff me={me} name={name} />}</Page>;
}

/** Checks the person in the URL is one this account may see. */
function PersonGate({ me }: { me: Me }) {
  const { pid } = useParams();
  const loc = useLocation();
  const p = me.people.find((x) => x.id === pid);
  useEffect(() => {
    if (p) rememberPerson(p.id);
  }, [p]);
  if (!p) return <Navigate to="/" replace />;
  if (p.role === 'emergency' && !/\/(profile|emergency)(\/|$)/.test(loc.pathname)) {
    return <Navigate to={`/p/${p.id}/emergency`} replace />;
  }
  return <Outlet />;
}

function Home({ me }: { me: Me }) {
  if (!me.people.length) return <Navigate to="/welcome" replace />;
  const last = lastPerson();
  const p = me.people.find((x) => x.id === last) ?? me.people.find((x) => x.role === 'self') ?? me.people[0];
  return <Navigate to={`/p/${p.id}/${p.role === 'emergency' ? 'emergency' : 'today'}`} replace />;
}

function SignedIn() {
  const me = useMe();
  const { pathname } = useLocation();
  const nav = useNavigate();
  const ready = !!me.data?.understood;
  const cantReachMe = useCantReach(me);
  // Whoever is signed in here now: any other account's emergency cards leave this device at once, before
  // "Before you start" too. Then the cards this account may see are kept fresh, and any others go.
  const account = me.data?.id;
  const people = me.data?.people.map((p) => p.id).join(',');
  useEffect(() => {
    if (account) void keepFor(account);
  }, [account]);
  useEffect(() => {
    if (ready && me.data) void refreshCards(me.data);
    // when the account or whom it sees changes, not at every refetch of /me
  }, [ready, account, people]);
  // files shared while signed out, or while away from home, go in on the next open
  useEffect(() => {
    if (!ready || pathname === '/share') return;
    void anyWaiting().then((yes) => {
      if (yes) nav('/share', { replace: true });
    });
    // once per opening: every later file comes through /share itself
  }, [ready]);
  if (cantReachMe) {
    const none = me.isLoading ? <Splash /> : <div className="center-page"><ErrorState error={me.error ?? cantReach()} retry={() => me.refetch()} /></div>;
    return <Unreachable q={me} none={none} />;
  }
  if (me.isLoading) return <Splash />;
  if (me.error || !me.data) {
    return (
      <div className="center-page">
        <ErrorState error={me.error} retry={() => me.refetch()} />
      </div>
    );
  }
  const data = me.data;
  if (!data.understood) return <UnderstandGate />;
  // Each login's own language, simple mode or not. English is the key, so anything not translated yet reads in English.
  return (
    <LanguageProvider lang={data.language === 'hi' ? 'hi' : 'en'} remember>
      <SignedInRoutes data={data} pathname={pathname} />
    </LanguageProvider>
  );
}

function SignedInRoutes({ data, pathname }: { data: Me; pathname: string }) {
  if (pathname === '/share') {
    return (
      <Suspense fallback={<Splash />}>
        <Share me={data} />
      </Suspense>
    );
  }
  if (data.simple_mode) {
    return (
      <Suspense fallback={<Splash />}>
        <SimpleApp me={data} />
      </Suspense>
    );
  }
  return (
    <Routes>
      <Route element={<Shell me={data} />}>
        <Route index element={<Home me={data} />} />
        <Route path="welcome" element={<Page><NoPeople /></Page>} />
        <Route path="review" element={<Page><ReviewQueue /></Page>} />
        <Route path="settings/:tab?" element={<Page><Settings /></Page>} />
        <Route path="p/:pid" element={<PersonGate me={data} />}>
          <Route index element={<Navigate to="today" replace />} />
          <Route path="today" element={<Page><Today /></Page>} />
          <Route path="summary" element={<Page><Summary /></Page>} />
          <Route path="upload" element={<Page><UploadPage /></Page>} />
          <Route path="review/:docId" element={<Page><Review /></Page>} />
          <Route path="records" element={<Page><Records /></Page>} />
          <Route path="timeline" element={<Page><Timeline /></Page>} />
          <Route path="labs" element={<Page><Labs /></Page>} />
          <Route path="labs/compare" element={<Page><LabsCompare /></Page>} />
          <Route path="labs/:slug" element={<Page><Marker /></Page>} />
          <Route path="ask" element={<Page><Ask /></Page>} />
          <Route path="ask/:chatId" element={<Page><Ask /></Page>} />
          <Route path="medicines" element={<Page><Medicines /></Page>} />
          <Route path="body" element={<Page><Body /></Page>} />
          <Route path="imaging" element={<Page><Imaging /></Page>} />
          <Route path="imaging/view/:studyId" element={<Page><ScanViewer /></Page>} />
          <Route path="reminders" element={<Page><Reminders /></Page>} />
          <Route path="paperwork" element={<Optional me={data} name="paperwork"><Paperwork /></Optional>} />
          <Route path="exercise" element={<Optional me={data} name="exercise"><Exercise /></Optional>} />
          <Route path="visits" element={<Page><Visits /></Page>} />
          <Route path="doctors" element={<Page><Doctors /></Page>} />
          <Route path="visits/:vid" element={<Page><Visit /></Page>} />
          <Route path="visits/:vid/prep" element={<Page><VisitPrep /></Page>} />
          <Route path="profile" element={<Page><Profile /></Page>} />
          <Route path="emergency" element={<Page><Emergency /></Page>} />
          <Route path="more" element={<Page><More /></Page>} />
          <Route path="*" element={<Page><NotFound /></Page>} />
        </Route>
        <Route path="*" element={<Page><NotFound /></Page>} />
      </Route>
    </Routes>
  );
}

function Gate() {
  const state = useAppState();
  const qc = useQueryClient();
  // Once the wizard starts it stays up until its last step, even though the
  // account (and session) exist after step one.
  const [inSetup, setInSetup] = useState(false);
  useEffect(() => {
    if (state.data && !state.data.setup_complete) setInSetup(true);
  }, [state.data]);
  const cantReachState = useCantReach(state);
  // The server says nobody is signed in here (signed out elsewhere, or the session ran out): the cards kept
  // for that account go, so they're only ever on a device where it's signed in.
  const signedOut = state.data?.signed_in === false;
  useEffect(() => {
    if (signedOut) void forgetCards();
  }, [signedOut]);
  useEffect(
    () =>
      onUnauthorized(() => {
        qc.setQueryData(keys.state, (s: unknown) => (s && typeof s === 'object' ? { ...s, signed_in: false } : s));
      }),
    [qc],
  );
  if (cantReachState) {
    const none = state.isLoading ? <Splash /> : <div className="center-page"><ErrorState error={state.error ?? cantReach()} retry={() => state.refetch()} /></div>;
    return <Unreachable q={state} none={none} />;
  }
  if (state.isLoading) return <Splash />;
  if (state.error || !state.data) {
    return (
      <div className="center-page">
        <ErrorState error={state.error} retry={() => state.refetch()} />
      </div>
    );
  }
  if (!state.data.setup_complete || inSetup) {
    return (
      <Suspense fallback={<Splash />}>
        <Setup
          onDone={async (to?: string) => {
            await qc.invalidateQueries({ queryKey: keys.state });
            await qc.invalidateQueries({ queryKey: keys.me });
            setInSetup(false);
            if (to) window.history.replaceState(null, '', to);
          }}
        />
      </Suspense>
    );
  }
  if (!state.data.signed_in) {
    return (
      <Suspense fallback={<Splash />}>
        <Login state={state.data} />
      </Suspense>
    );
  }
  return <SignedIn />;
}

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Gate />
      </BrowserRouter>
    </ToastProvider>
  );
}
