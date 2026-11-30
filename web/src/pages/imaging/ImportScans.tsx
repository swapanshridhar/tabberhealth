import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { errorMessage } from '@/api/client';
import { useScans } from '@/api/hooks';
import type { ScanImport } from '@/api/types';
import { Button, Dialog, Icon } from '@/components/ui';
import { fmtBytes } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { droppedFiles, sendScans, worthSending, type Sent } from './upload';

/** Bring in a scan CD, or the files a hospital sent: one ZIP, or a folder's worth of files of any name. */
export function ImportScans({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { person, to } = usePerson();
  const { t, tn, rich } = useI18n();
  const pid = person.id;
  const scans = useScans(pid);
  const qc = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const [sent, setSent] = useState<Sent | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [importId, setImportId] = useState<string | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const pick = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);
  const limit = scans.data?.max_bytes ?? 5_000_000_000;
  const total = files.reduce((s, f) => s + f.size, 0);
  const coarse = typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches;

  useEffect(() => {
    if (!open) {
      ctrl.current?.abort();
      setFiles([]);
      setSent(null);
      setError(null);
      setImportId(null);
    }
  }, [open]);

  const add = (list: File[]) => setFiles((cur) => [...cur, ...list.filter(worthSending)]);
  const start = async () => {
    setError(null);
    ctrl.current = new AbortController();
    setSent({ bytes: 0, total });
    try {
      const id = await sendScans(pid, files, setSent, ctrl.current.signal);
      setImportId(id);
      qc.invalidateQueries({ queryKey: ['scans', pid] });
    } catch (e) {
      if (!ctrl.current.signal.aborted) setError(errorMessage(e));
      setSent(null);
    }
  };
  const imp = scans.data?.imports.find((i) => i.id === importId) ?? null;
  const sending = !!sent && !importId;
  const done = imp && (imp.status === 'done' || imp.status === 'failed');

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('Import scan images')}
      description={t('From a scan CD, or the files the imaging centre sent. The images are kept as they are and no AI looks at them.')}
      wide
      footer={
        importId ? (
          <Button variant="primary" onClick={onClose}>
            {done ? t('Done') : t('Close')}
          </Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>
              {t('Cancel')}
            </Button>
            <Button variant="primary" onClick={start} busy={sending} disabled={!files.length || total > limit}>
              {files.length ? t('Import {files} to {name}', { files: tn(files.length, '1 file', '{n} files'), name: person.name }) : t('Import')}
            </Button>
          </>
        )
      }
    >
      {importId ? (
        <ImportProgress imp={imp} personName={person.name} viewTo={(id) => to(`imaging/view/${id}`)} onClose={onClose} />
      ) : (
        <div className="stack">
          <div
            className="pick-zone"
            onDragOver={(e) => e.preventDefault()}
            onDrop={async (e) => {
              e.preventDefault();
              e.stopPropagation();
              add(await droppedFiles(e.dataTransfer.items, e.dataTransfer.files));
            }}
          >
            <Icon name="scan" size={28} />
            <p>
              {rich('{drop}, or choose them. Files with odd names or no extension are fine: TabberHealth finds the scans inside.', {
                drop: <strong>{t('Drop the CD’s folder or a ZIP here')}</strong>,
              })}
            </p>
            <div className="row-wrap" style={{ justifyContent: 'center' }}>
              <Button icon="file" onClick={() => pick.current?.click()} disabled={sending}>
                {t('Choose files')}
              </Button>
              {!coarse && (
                <Button icon="zip" onClick={() => folder.current?.click()} disabled={sending}>
                  {t('Choose a folder')}
                </Button>
              )}
            </div>
            <input ref={pick} type="file" multiple hidden onChange={(e) => (add(Array.from(e.target.files ?? [])), (e.target.value = ''))} />
            <input
              ref={folder}
              type="file"
              hidden
              {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
              onChange={(e) => (add(Array.from(e.target.files ?? [])), (e.target.value = ''))}
            />
          </div>
          {files.length > 0 && (
            <div className="spread">
              <span>
                <strong>{tn(files.length, '1 file', '{n} files')}</strong> · {fmtBytes(total)}
              </span>
              {!sending && (
                <Button size="sm" variant="ghost" onClick={() => setFiles([])}>
                  {t('Clear')}
                </Button>
              )}
            </div>
          )}
          {total > limit && (
            <p className="error-text" role="alert">
              {t('That’s more than {size}, the most one import can hold. Import one disc or folder at a time.', { size: fmtBytes(limit) })}
            </p>
          )}
          {sent && (
            <div className="stack-sm" aria-live="polite">
              <progress className="scan-progress" max={sent.total || 1} value={sent.bytes} aria-label={t('Sending')} />
              <span className="small muted">
                {t('Sending {sent} of {total}. Keep this open until it’s sent; reading then carries on by itself.', { sent: fmtBytes(sent.bytes), total: fmtBytes(sent.total) })}
              </span>
            </div>
          )}
          <p className="small muted">
            {t('Up to {size} at a time. Whose scan it is is checked against the name in the files, as with reports.', { size: fmtBytes(limit) })}
          </p>
          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </Dialog>
  );
}

export function ImportProgress({ imp, personName, viewTo, onClose }: { imp: ScanImport | null; personName: string; viewTo: (id: string) => string; onClose: () => void }) {
  const { t, tn, date } = useI18n();
  if (!imp || imp.status === 'queued' || imp.status === 'receiving') {
    return (
      <p className="row muted" aria-live="polite">
        <span className="spinner" aria-hidden="true" /> {t('Sent. Waiting to be read. You can close this; the Scans page shows when it’s ready.')}
      </p>
    );
  }
  if (imp.status === 'reading') {
    const pct = imp.bytes_in ? Math.min(99, Math.round((100 * imp.bytes_read) / imp.bytes_in)) : 0;
    return (
      <div className="stack-sm" aria-live="polite">
        <progress className="scan-progress" max={100} value={pct} aria-label={t('Reading')} />
        <span className="row muted">
          <span className="spinner" aria-hidden="true" />{' '}
          {t('Reading the files · {pct}% · {images} so far', { pct, images: tn(imp.images_added, '1 image', '{n} images') })}
        </span>
      </div>
    );
  }
  return (
    <div className="stack" aria-live="polite">
      {imp.status === 'failed' && (
        <p className="error-text" role="alert">
          {imp.error}
        </p>
      )}
      {imp.studies.length > 0 && (
        <ul className="list file-list" aria-label={t('Scans found')}>
          {imp.studies.map((s) => (
            <li key={s.study_id} className="list-row">
              <Icon name="scan" />
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="strong">
                  {[s.modality_name ? t(s.modality_name) : s.modality_name, s.body_part, s.studied_on ? date(s.studied_on) : t('no date')].filter(Boolean).join(' · ')}
                </span>
                <span className="small muted">
                  {tn(s.series, '1 series', '{n} series')}, {tn(s.images, '1 image', '{n} images')}
                  {s.known ? ` · ${s.added ? t('{images} were already here', { images: tn(s.known, '1 image', '{n} images') }) : t('already here: nothing added')}` : ''}
                  {s.held
                    ? ` · ${t('waiting: whose scan is this?')}`
                    : s.elsewhere
                      ? ` · ${t('on {name}’s record', { name: s.elsewhere })}`
                      : s.attached
                        ? ` · ${t('added to the scan on {name}’s record', { name: personName })}`
                        : ''}
                </span>
              </span>
              {!s.held && !s.elsewhere && (
                <Link className="btn btn-sm" to={viewTo(s.study_id)} onClick={onClose}>
                  {t('Look')}
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
      {imp.notes.map((n, i) => (
        <p key={i} className="small muted">
          {n}
        </p>
      ))}
    </div>
  );
}
