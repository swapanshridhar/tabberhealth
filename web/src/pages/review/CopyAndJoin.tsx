import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, useDocument, useDocuments } from '@/api/hooks';
import type { Doc } from '@/api/types';
import { Button, Dialog, Icon } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

const name = (d: Doc) => d.lab_name || d.title || d.filename;
const readable = (d: Doc) => d.mime === 'application/pdf' || d.mime.startsWith('image/');

/** A new photo or a fresh download of a report already in the record. The person decides; nothing is removed for them. */
export function CopyNotice(props: { doc: Doc; canEdit: boolean; onRemove: () => void; onKept: () => void }) {
  return props.doc.copy_of ? <Copy {...props} first={props.doc.copy_of} /> : null;
}

function Copy({ doc, first: firstId, canEdit, onRemove, onKept }: { doc: Doc; first: string; canEdit: boolean; onRemove: () => void; onKept: () => void }) {
  const other = useDocument(firstId);
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const { t, rich, date } = useI18n();
  const first = other.data?.document;
  const keep = async () => {
    setBusy(true);
    try {
      await api.post(`/documents/${doc.id}/not-a-copy`);
      toast.show(t('Kept both'));
      onKept();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="banner banner-warn" role="alert">
      <Icon name="warn" />
      <div className="banner-body stack-sm">
        <strong>{t('This looks like a report that’s already in the record.')}</strong>
        <span>
          {first
            ? rich(
                first.collected_on
                  ? first.created_at
                    ? 'It matches {link}, from {date}, added {added}.'
                    : 'It matches {link}, from {date}.'
                  : first.created_at
                    ? 'It matches {link}, added {added}.'
                    : 'It matches {link}.',
                {
                  link: <Link to={`/p/${first.person_id}/review/${first.id}`}>{name(first)}</Link>,
                  date: date(first.collected_on),
                  added: date(first.created_at),
                },
              )
            : t('It matches one added earlier.')}{' '}
          {t('Its values are the same, so keeping both would count them twice.')}
        </span>
        {canEdit && (
          <div className="row-wrap">
            <Button size="sm" variant="primary" onClick={onRemove}>
              {t('Remove this copy')}
            </Button>
            <Button size="sm" variant="ghost" busy={busy} onClick={keep}>
              {t('It’s a different report, keep both')}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

/** Reports added one by one that are one test, such as two machines' printouts from one visit: read again as one. */
export function JoinDialog({ doc, open, onClose }: { doc: Doc; open: boolean; onClose: () => void }) {
  const docs = useDocuments(doc.person_id ?? '');
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { t, date } = useI18n();
  const others = (docs.data?.documents ?? []).filter((d) => d.id !== doc.id && readable(d) && d.status !== 'queued' && d.status !== 'processing');
  const close = () => {
    setChosen([]);
    setError(null);
    onClose();
  };
  const join = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api.post<{ document: Doc }>(`/documents/${doc.id}/join`, { others: chosen });
      invalidatePerson(qc, doc.person_id ?? '');
      toast.show(t('Joined. Reading them as one report'));
      close();
      nav(`/p/${out.document.person_id}/review/${out.document.id}`, { replace: true });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={t('Join with another report')}
      description={t('For reports that are one test, such as printouts from two machines at the same visit. They’re read again as one report, this one’s pages first. Your notes on them come along.')}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} disabled={!chosen.length} onClick={join}>
            {chosen.length ? t('Join {n} reports', { n: chosen.length + 1 }) : t('Join')}
          </Button>
        </>
      }
    >
      {others.length ? (
        <fieldset className="stack-sm join-list">
          <legend className="label">{t('Which reports go with “{name}”?', { name: name(doc) })}</legend>
          {others.map((d) => (
            <label key={d.id} className="check">
              <input
                type="checkbox"
                checked={chosen.includes(d.id)}
                onChange={(e) => setChosen((cur) => (e.target.checked ? [...cur, d.id] : cur.filter((x) => x !== d.id)))}
              />
              <span className="stack" style={{ gap: 0 }}>
                <span>{name(d)}</span>
                <span className="small muted">
                  {[d.collected_on ? date(d.collected_on) : null, d.created_at ? t('added {date}', { date: date(d.created_at) }) : null, d.status === 'done' ? t('checked') : null].filter(Boolean).join(' · ')}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      ) : (
        <p className="muted">{t('There’s no other PDF or photo report in this record to join it with.')}</p>
      )}
      <p className="small muted">{t('A report with values you’ve already confirmed can’t be joined. Remove it, then add its file again with the others and tick “Read them together”.')}</p>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

/** A report read as lab values that is a test's own figures, such as a foot scan's widths and angles: one test to check, as read. */
export function AsTestDialog({ doc, values, open, onClose, onDone }: { doc: Doc; values: number; open: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { t } = useI18n();
  const close = () => {
    setError(null);
    onClose();
  };
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/documents/${doc.id}/as-test`);
      toast.show(t('Now a test. Check its figures, then save it.'));
      close();
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={t('Make it a test')}
      description={t('For a report whose figures are a test’s own, such as a foot scan’s widths, angles and pressures, rather than blood or urine results.')}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={go}>
            {t('Make it a test')}
          </Button>
        </>
      }
    >
      <p>
        {values === 1
          ? t('Its figure becomes one test under Tests and scans, as they were read, to check once. Nothing goes on the lab charts.')
          : t('Its {n} figures become one test under Tests and scans, as they were read, to check once. Nothing goes on the lab charts.', { n: values })}
      </p>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}
