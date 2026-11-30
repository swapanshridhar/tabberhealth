import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, keys, useDocuments } from '@/api/hooks';
import type { Doc, Me, UploadResponse } from '@/api/types';
import { Avatar, Button, Dialog, Icon, Switch } from '@/components/ui';
import { fmtBytes } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { canEditRole } from '@/lib/person';
import { ScanDialog } from './Scan';
import './upload.css';

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.heic,.webp,.tif,.tiff,.zip,.xml,.json,.csv,.db,.sqlite,application/pdf,image/*,application/zip';

interface UploadApi {
  /** open the upload sheet, optionally with files already chosen */
  open: (files?: File[], personId?: string, kind?: 'imaging') => void;
  /** open the camera to photograph a paper report, page by page; filed by the name on it */
  scan: (personId?: string) => void;
}

const Ctx = createContext<UploadApi | null>(null);

export function useUpload(): UploadApi {
  const v = useContext(Ctx);
  if (!v) throw new Error('useUpload outside UploadProvider');
  return v;
}

/**
 * Upload from anywhere: the provider owns the sheet and the drop-anywhere
 * overlay. Whose record the files go to is always on screen.
 */
export function UploadProvider({ me, personId, children }: { me: Me; personId: string | null; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [target, setTarget] = useState<string | null>(personId);
  const [kind, setKind] = useState<'imaging' | undefined>();
  const [dragging, setDragging] = useState(false);
  // 'name': filed by the name on the report; 'chosen': the sheet's own choice, never overruled
  const [scanning, setScanning] = useState<'name' | 'chosen' | null>(null);
  const depth = useRef(0);
  const { t, rich } = useI18n();

  useEffect(() => {
    if (!open) setTarget(personId);
  }, [personId, open]);

  const api_ = useMemo<UploadApi>(
    () => ({
      open: (fs, pid, k) => {
        setFiles(fs ?? []);
        setKind(k);
        if (pid) setTarget(pid);
        setOpen(true);
      },
      scan: (pid) => {
        if (pid) setTarget(pid);
        setOpen(false);
        setScanning('name');
      },
    }),
    [],
  );

  // drop anywhere on the page
  useEffect(() => {
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth.current += 1;
      setDragging(true);
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const leave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth.current = Math.max(0, depth.current - 1);
      if (!depth.current) setDragging(false);
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth.current = 0;
      setDragging(false);
      const fs = Array.from(e.dataTransfer?.files ?? []);
      if (fs.length) {
        setFiles((cur) => (open ? [...cur, ...fs] : fs));
        setOpen(true);
      }
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragover', over);
    window.addEventListener('dragleave', leave);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragover', over);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('drop', drop);
    };
  }, [open]);

  const editable = me.people.filter((p) => canEditRole(p.role));
  const targetPerson = editable.find((p) => p.id === target) ?? editable[0];

  return (
    <Ctx.Provider value={api_}>
      {children}
      {dragging && (
        <div className="drop-overlay" aria-hidden="true">
          <div className="drop-target">
            <Icon name="upload" size={36} />
            <h2>{t('Drop to add reports')}</h2>
            <p className="muted">
              {targetPerson
                ? rich("They’ll go to {name}'s record. You can change that next.", { name: <strong>{targetPerson.name}</strong> })
                : t('Choose whose record next.')}
            </p>
            <p className="small muted">{t('PDFs, photos, ZIPs of many reports, or portal downloads (C-CDA, FHIR)')}</p>
          </div>
        </div>
      )}
      <UploadSheet
        open={open}
        onClose={() => {
          setOpen(false);
          setFiles([]);
        }}
        files={files}
        setFiles={setFiles}
        me={me}
        target={targetPerson?.id ?? null}
        setTarget={setTarget}
        kind={kind}
        onScan={() => {
          setOpen(false);
          setFiles([]);
          setScanning('chosen');
        }}
      />
      <ScanDialog open={!!scanning} onClose={() => setScanning(null)} person={targetPerson ?? null} chosen={scanning === 'chosen'} />
    </Ctx.Provider>
  );
}

function UploadSheet({
  open,
  onClose,
  files,
  setFiles,
  me,
  target,
  setTarget,
  kind,
  onScan,
}: {
  open: boolean;
  onClose: () => void;
  files: File[];
  setFiles: (f: File[] | ((cur: File[]) => File[])) => void;
  me: Me;
  target: string | null;
  setTarget: (id: string) => void;
  kind?: 'imaging';
  onScan: () => void;
}) {
  const qc = useQueryClient();
  const [autoAccept, setAutoAccept] = useState(false);
  const [together, setTogether] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const pick = useRef<HTMLInputElement>(null);
  const cam = useRef<HTMLInputElement>(null);
  const editable = me.people.filter((p) => canEditRole(p.role));
  const person = editable.find((p) => p.id === target);
  const { t, tn, rich } = useI18n();

  useEffect(() => {
    if (!open) {
      setResult(null);
      setError(null);
      setBusy(false);
    }
  }, [open]);

  const many = files.length > 3 || files.some((f) => /\.zip$/i.test(f.name));
  // two printouts from one visit, say: only PDFs and photos can be one report
  const canJoin = files.length > 1 && files.every((f) => f.type === 'application/pdf' || f.type.startsWith('image/') || /\.(pdf|png|jpe?g|heic|webp|tiff?)$/i.test(f.name));
  const asOne = together && canJoin;

  const submit = async () => {
    if (!person || !files.length) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    files.forEach((f) => form.append('files', f, f.name));
    form.append('auto_accept', String(autoAccept));
    if (asOne) form.append('together', 'true');
    if (kind) form.append('kind', kind);
    try {
      const out = await api.upload<UploadResponse>(`/people/${person.id}/documents`, form);
      setResult(out);
      setFiles([]);
      setTogether(false);
      invalidatePerson(qc, person.id);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const addFiles = (list: FileList | null) => {
    if (list?.length) setFiles((cur) => [...cur, ...Array.from(list)]);
  };

  if (!editable.length) {
    return (
      <Dialog open={open} onClose={onClose} title={t('Add reports')}>
        <p className="muted">{t('You can view these records but not add to them. Ask the person or their caregiver to upload.')}</p>
      </Dialog>
    );
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={result ? t('Reading your reports') : kind ? t('Add a scan or its report') : t('Add reports')}
      description={kind && !result ? t('A written report is read and waits for you to check it. A picture of the scan is only kept: no AI looks at it.') : undefined}
      wide
      footer={
        result ? (
          <Button variant="primary" onClick={onClose}>
            {t('Done')}
          </Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>
              {t('Cancel')}
            </Button>
            <Button variant="primary" onClick={submit} busy={busy} disabled={!files.length || !person}>
              {asOne
                ? t('Add as one report to {name}', { name: person?.name ?? '…' })
                : files.length
                  ? tn(files.length, 'Add 1 file to {name}', 'Add {n} files to {name}', { name: person?.name ?? '…' })
                  : t('Add files')}
            </Button>
          </>
        )
      }
    >
      {result && person ? (
        <Processing personId={person.id} personName={person.name} added={result.added} skipped={result.skipped} onClose={onClose} />
      ) : (
        <>
          <fieldset className="whose-pick">
            <legend className="label">{t('Whose record')}</legend>
            <div className="people">
              {editable.map((p) => (
                <label key={p.id} className={`person-radio ${p.id === target ? 'is-on' : ''}`} style={{ ['--person' as string]: p.color }}>
                  <input type="radio" name="upload-person" value={p.id} checked={p.id === target} onChange={() => setTarget(p.id)} className="sr-only" />
                  <Avatar person={p} />
                  {p.name}
                </label>
              ))}
            </div>
            <p className="hint">{t('TabberHealth also checks the name and birth date printed on each report, and stops you if they don’t match.')}</p>
          </fieldset>

          <div
            className="pick-zone"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              e.stopPropagation();
              addFiles(e.dataTransfer.files);
            }}
          >
            <Icon name="upload" size={28} />
            <p>
              {rich('{drop} or choose them. PDFs, photos, ZIPs of many reports, portal downloads, and exports from Apple Health, Health Connect, Whoop or ABHA.', {
                drop: <strong>{t('Drop files here')}</strong>,
              })}
            </p>
            <div className="row-wrap" style={{ justifyContent: 'center' }}>
              <Button icon="file" onClick={() => pick.current?.click()}>
                {t('Choose files')}
              </Button>
              {kind ? (
                // a picture of a scan is kept as it is: no cropping to a page
                <Button icon="camera" onClick={() => cam.current?.click()}>
                  {t('Take a photo')}
                </Button>
              ) : (
                <Button icon="camera" onClick={onScan} disabled={!person}>
                  {t('Photograph pages')}
                </Button>
              )}
            </div>
            <input ref={pick} type="file" multiple accept={ACCEPT} hidden onChange={(e) => addFiles(e.target.files)} />
            <input ref={cam} type="file" accept="image/*" capture="environment" hidden onChange={(e) => addFiles(e.target.files)} />
          </div>

          {files.length > 0 && (
            <ul className="list file-list" aria-label={t('Files to add')}>
              {files.map((f, i) => (
                <li key={`${f.name}-${i}`} className="list-row">
                  <Icon name={/\.zip$/i.test(f.name) ? 'zip' : 'file'} />
                  <span className="grow truncate">{f.name}</span>
                  <span className="small muted num">{fmtBytes(f.size)}</span>
                  <button type="button" className="icon-btn" aria-label={t('Remove {name}', { name: f.name })} onClick={() => setFiles((cur) => cur.filter((_, j) => j !== i))}>
                    <Icon name="close" size={16} />
                  </button>
                </li>
              ))}
            </ul>
          )}

          {canJoin && (
            <Switch
              checked={together}
              onChange={setTogether}
              label={t('Read them together, as one test')}
              hint={t('For reports from the same test or visit, such as printouts from two machines. They become one report, with every page, read as one. Leave it off for separate reports.')}
            />
          )}
          <Switch
            checked={autoAccept}
            onChange={setAutoAccept}
            label={t('Accept values that pass every check')}
            hint={
              many
                ? t('Useful for years of history. These are marked auto-checked (◐) and anyone can confirm them later. Values that fail any check still wait for you.')
                : t('For bulk imports. Values that fail any check always wait for you.')
            }
          />
          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}
        </>
      )}
    </Dialog>
  );
}

/**
 * Choose files, drop them, or take a photo with the phone's camera. The upload sheet uses it, and so does
 * Paperwork, which keeps a plain photo: a card isn't a page to find and straighten.
 */
export function FilePicker({ onFiles, accept = ACCEPT, children }: { onFiles: (files: File[]) => void; accept?: string; children: ReactNode }) {
  const pick = useRef<HTMLInputElement>(null);
  const cam = useRef<HTMLInputElement>(null);
  const { t } = useI18n();
  const take = (input: HTMLInputElement) => {
    const fs = Array.from(input.files ?? []); // copied before the input is cleared, which empties its list
    input.value = ''; // so the same file can be chosen again after it's removed
    if (fs.length) onFiles(fs);
  };
  return (
    <div
      className="pick-zone"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        e.stopPropagation();
        const fs = Array.from(e.dataTransfer.files);
        if (fs.length) onFiles(fs);
      }}
    >
      <Icon name="upload" size={28} />
      <p>{children}</p>
      <div className="row-wrap" style={{ justifyContent: 'center' }}>
        <Button icon="file" onClick={() => pick.current?.click()}>
          {t('Choose files')}
        </Button>
        <Button icon="camera" onClick={() => cam.current?.click()}>
          {t('Take a photo')}
        </Button>
      </div>
      <input
        ref={pick}
        type="file"
        multiple
        accept={accept}
        hidden
        onChange={(e) => take(e.target)}
      />
      <input
        ref={cam}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => take(e.target)}
      />
    </div>
  );
}

export function DocStatusLine({ d }: { d: Doc }) {
  const n = (d.counts.pending ?? 0) + (d.counts.auto ?? 0) + (d.counts.confirmed ?? 0);
  const { t, tn } = useI18n();
  switch (d.status) {
    case 'queued':
      return <span className="muted">{t('Waiting to be read')}</span>;
    case 'processing':
      return (
        <span className="row" style={{ gap: 6 }}>
          <span className="spinner" aria-hidden="true" /> {d.pages ? tn(d.pages, 'Reading… 1 page', 'Reading… {n} pages') : t('Reading…')}
        </span>
      );
    case 'review':
      return (
        <span>
          {tn(d.counts.pending ?? 0, '1 value ready to review', '{n} values ready to review')}
          {d.person_check === 'mismatch' || d.person_check === 'unknown' ? ` · ${t('whose is it?')}` : ''}
          {d.copy_of ? ` · ${t('looks like a copy')}` : ''}
        </span>
      );
    case 'done':
      return <span className="muted">{n ? tn(n, '1 value filed', '{n} values filed') : t('Filed')}</span>;
    case 'failed':
      return <span className="error-text">{d.error || t('Couldn’t read this file.')}</span>;
    default:
      return null;
  }
}

function Processing({
  personId,
  personName,
  added,
  skipped,
  onClose,
}: {
  personId: string;
  personName: string;
  added: Doc[];
  skipped: UploadResponse['skipped'];
  onClose: () => void;
}) {
  const docs = useDocuments(personId);
  const qc = useQueryClient();
  const ids = new Set(added.map((d) => d.id));
  const live = (docs.data?.documents ?? []).filter((d) => ids.has(d.id));
  const rows = added.map((a) => live.find((d) => d.id === a.id) ?? a);
  const busy = rows.some((d) => d.status === 'queued' || d.status === 'processing');
  const { t, date } = useI18n();
  useEffect(() => {
    if (!busy) qc.invalidateQueries({ queryKey: keys.today(personId) });
  }, [busy, personId, qc]);
  return (
    <div className="stack">
      <p className="muted">
        {busy
          ? t('Reading in the background for {name}. You can close this; Today will show when values are ready.', { name: personName })
          : t("Done reading. Check the values before they join {name}'s charts.", { name: personName })}
      </p>
      {rows.length > 0 && (
        <ul className="list file-list">
          {rows.map((d) => (
            <li key={d.id} className="list-row">
              <Icon name="file" />
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="truncate strong">{d.lab_name || d.title || d.filename}</span>
                <span className="small">
                  <DocStatusLine d={d} />
                  {d.collected_on ? ` · ${t('collected {date}', { date: date(d.collected_on) })}` : ''}
                </span>
                {d.status !== 'failed' && d.import_note?.[0] && <span className="small muted">{d.import_note[0]}</span>}
              </span>
              {(d.status === 'review' || d.status === 'done') && (
                <Link className="btn btn-sm" to={`/p/${personId}/review/${d.id}`} onClick={onClose}>
                  {d.status === 'review' ? t('Review') : t('Open')}
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
      {skipped.length > 0 && (
        <div className="stack-sm">
          <span className="label">{t('Skipped')}</span>
          {skipped.map((s, i) => (
            <span key={i} className="small muted">
              {s.filename}: {s.reason}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
