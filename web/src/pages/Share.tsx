import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError, errorMessage } from '@/api/client';
import { invalidatePerson, keys } from '@/api/hooks';
import type { Doc, Me, ReportsResponse } from '@/api/types';
import { Button, Icon, Logo } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { lastPerson } from '@/lib/person';
import { askToTell, canAskToTell, reviewPath, useReading } from '@/lib/reading';
import { forgetWaiting, waitingFiles, type WaitingFile } from '@/lib/share';
import './Share.css';

type Phase = 'looking' | 'confirm' | 'sending' | 'sent' | 'away' | 'refused' | 'nothing';

/** The share sheet always opens the installed app's own window. A website can post
 *  a file to /share too, into an ordinary tab, so there it takes a tap. */
const inInstalledApp = () => window.matchMedia('(display-mode: standalone)').matches;

/**
 * Where Android's share sheet lands, in every mode, simple mode too: parents are
 * the ones forwarding WhatsApp PDFs. No form: the files go straight in, and the
 * report's own name and date say the rest.
 */
export default function Share({ me }: { me: Me }) {
  const { t } = useI18n();
  useDocumentTitle(t('Add a report'));
  const [params] = useSearchParams();
  const qc = useQueryClient();
  const [phase, setPhase] = useState<Phase>('looking');
  const [problem, setProblem] = useState<string | null>(null);
  const [out, setOut] = useState<ReportsResponse | null>(null);
  const waiting = useRef<WaitingFile[]>([]);
  const started = useRef(false);

  const send = useCallback(
    async (asked = false) => {
      waiting.current = await waitingFiles();
      if (!waiting.current.length) {
        setPhase('nothing');
        return;
      }
      // Asked first anywhere a website could have put it there.
      if (!asked && (!inInstalledApp() || waiting.current.some((w) => w.elsewhere))) {
        setPhase('confirm');
        return;
      }
      setPhase('sending');
      setProblem(null);
      const form = new FormData();
      waiting.current.forEach((w) => form.append('files', w.file, w.file.name));
      form.append('source', 'share');
      const last = lastPerson();
      if (last) form.append('person_id', last);
      try {
        const res = await api.upload<ReportsResponse>('/reports', form);
        await forgetWaiting(waiting.current.map((w) => w.key));
        invalidatePerson(qc, res.person_id);
        await qc.refetchQueries({ queryKey: keys.review }); // so what was just added is in the list below
        setOut(res);
        setPhase('sent');
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return; // the sign-in page takes over; the files wait
        if (e instanceof ApiError && e.status > 0) {
          setProblem(errorMessage(e));
          setPhase('refused');
        } else {
          setPhase('away');
        }
      }
    },
    [qc],
  );

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void send();
  }, [send]);

  const discard = async () => {
    await forgetWaiting();
    setPhase('nothing');
  };

  return (
    <div className="center-page">
      <main className="card share-card" aria-live="polite">
        <div className="share-brand">
          <Logo size={24} /> TabberHealth
        </div>
        {phase === 'looking' && <p className="muted">{t('One moment…')}</p>}
        {phase === 'confirm' && (
          <>
            <h1 className="share-title">{t('Add to TabberHealth?')}</h1>
            {waiting.current.map((w) => (
              <p key={w.key} className="row share-note">
                <Icon name="file" size={16} /> <span className="truncate">{w.file.name}</span>
              </p>
            ))}
            <p className="small muted">{t('Add it only if you sent it here yourself.')}</p>
            <Button variant="primary" block onClick={() => void send(true)}>
              {t('Add')}
            </Button>
            <Button variant="ghost" block onClick={() => void discard()}>
              {t('Don’t add it')}
            </Button>
          </>
        )}
        {phase === 'sending' && (
          <h1 className="row share-title">
            <span className="spinner" aria-hidden="true" /> {t('Sending…')}
          </h1>
        )}
        {phase === 'sent' && out && <Sent out={out} me={me} />}
        {phase === 'away' && (
          <>
            <h1 className="share-title">{t('Saved on this phone')}</h1>
            <p className="muted">
              {t('TabberHealth can’t be reached from here. Your report is kept on this phone, and it will be added the next time you open TabberHealth at home.')}
            </p>
            <Button onClick={() => void send(true)}>{t('Try again now')}</Button>
          </>
        )}
        {phase === 'refused' && (
          <>
            <h1 className="share-title">{t('That didn’t go in')}</h1>
            <p className="error-text" role="alert">
              {problem}
            </p>
            <div className="row-wrap">
              <Button onClick={() => void send(true)}>{t('Try again')}</Button>
              <Button variant="ghost" onClick={() => void discard()}>
                {t('Don’t add it')}
              </Button>
            </div>
          </>
        )}
        {phase === 'nothing' && (
          <>
            <h1 className="share-title">{params.has('lost') ? t('That didn’t reach TabberHealth') : t('Nothing to add')}</h1>
            <p className="muted">
              {params.has('lost')
                ? t('Share it again, please. If this keeps happening, open TabberHealth once first, then share.')
                : params.has('nofile')
                  ? t('TabberHealth takes PDFs and photos, and what you shared had neither. In WhatsApp, share the document itself, not a link to it.')
                  : t('Share a PDF or a photo to TabberHealth from another app, and it will show here.')}
            </p>
            <Link to="/" className="btn btn-block">
              {t('Open TabberHealth')}
            </Link>
          </>
        )}
      </main>
    </div>
  );
}

function Sent({ out, me }: { out: ReportsResponse; me: Me }) {
  const { t } = useI18n();
  const { docs } = useReading();
  const [asked, setAsked] = useState(false);
  // a report that's gone from the queue has been read and needs nobody: nothing was found to check
  const rows = useMemo<Doc[]>(() => out.added.map((a) => docs.find((d) => d.id === a.id) ?? { ...a, status: 'done' }), [out.added, docs]);
  const busy = rows.filter((d) => d.status === 'queued' || d.status === 'processing');
  const ready = rows.filter((d) => d.status === 'review');
  const failed = rows.filter((d) => d.status === 'failed');
  const filedElsewhere = [...new Set(rows.filter((d) => d.person_id && d.person_id !== out.person_id).map((d) => d.person_id))];
  const name = (id: string | null) => me.people.find((p) => p.id === id)?.name ?? '';
  const pages = busy.reduce((n, d) => n + (d.pages ?? 0), 0);
  const values = ready.reduce((n, d) => n + (d.counts.pending ?? 0) + (d.counts.auto ?? 0), 0);

  return (
    <>
      {busy.length > 0 ? (
        <>
          <h1 className="row share-title">
            <span className="spinner" aria-hidden="true" />{' '}
            {pages ? (pages === 1 ? t('Reading… 1 page') : t('Reading… {n} pages', { n: pages })) : t('Reading your report…')}
          </h1>
          <p className="muted">{t('You can close this. Today will show when it’s ready.')}</p>
          {canAskToTell() && !asked && (
            <Button
              variant="ghost"
              icon="bell"
              onClick={() => {
                setAsked(true);
                void askToTell();
              }}
            >
              {t('Tell me when it’s ready')}
            </Button>
          )}
        </>
      ) : ready.length > 0 ? (
        <>
          <h1 className="share-title">
            {values ? (values === 1 ? t('1 value ready to check') : t('{n} values ready to check', { n: values })) : t('Ready to check')}
          </h1>
          {me.simple_mode ? (
            <>
              <p className="muted">{t('A family member can check it before it joins the charts.')}</p>
              <Link to="/" className="btn btn-block">
                {t('Open TabberHealth')}
              </Link>
            </>
          ) : (
            <>
              <p className="muted">{t('Check it before it joins the charts.')}</p>
              <Link to={reviewPath(ready)} className="btn btn-dark btn-block">
                {t('Review now')}
              </Link>
            </>
          )}
        </>
      ) : failed.length > 0 ? (
        <>
          <h1 className="share-title">{t('TabberHealth couldn’t read that')}</h1>
          <p className="error-text" role="alert">
            {failed[0].error || t('Try a clearer copy of the report.')}
          </p>
        </>
      ) : rows.length > 0 ? (
        <>
          <h1 className="share-title">{t('Filed')}</h1>
          <p className="muted">{t('It’s in Records. TabberHealth found nothing on it to check.')}</p>
        </>
      ) : (
        <h1 className="share-title">{out.skipped.length === 1 ? t('Already added') : t('All already added')}</h1>
      )}

      {filedElsewhere.map((id) => (
        <p key={id} className="small row share-note">
          <Icon name="check" size={16} /> {t('The name on it is {name}’s, so it went to {name}’s record.', { name: name(id) })}
        </p>
      ))}
      {out.skipped.map((s, i) => (
        <p key={i} className="small muted">
          {s.filename}: {t(s.reason)}
        </p>
      ))}
      {(busy.length > 0 || !ready.length) && (
        <Link to="/" className="btn btn-block">
          {t('Open TabberHealth')}
        </Link>
      )}
    </>
  );
}
