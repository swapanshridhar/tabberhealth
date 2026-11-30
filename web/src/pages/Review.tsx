import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, keys, useDocument, useToday } from '@/api/hooks';
import type { Doc, DocDetail, Result } from '@/api/types';
import { FluidSparkline } from '@/components/charts/Sparkline';
import { Avatar, Button, Dialog, EmptyState, ErrorState, Icon, PageLoading, StatusChip } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { fmtNum } from '@/lib/format';
import { useDocumentTitle, useHotkeys, useMediaQuery } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { canEditRole, usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { PagePanel } from './review/PagePanel';
import { blockingIssues, needsTest, ValueRow, type ResultEdit } from './review/ValueRow';
import { bookedThemselves, DocumentDetails } from './imaging/DocumentDetails';
import { StudyCard } from './imaging/StudyCard';
import { AsTestDialog, CopyNotice, JoinDialog } from './review/CopyAndJoin';
import './Review.css';

const METHOD: Record<string, string> = {
  text: 'read by the AI from the PDF’s text, no OCR needed',
  rules: 'read from the page text by TabberHealth’s rules',
  ocr: 'read with OCR from a scan or photo',
  vision: 'read by the vision model from a scan or photo',
  structured: 'imported from structured data (C-CDA or FHIR)',
};

export default function Review() {
  const { docId = '' } = useParams();
  const [search] = useSearchParams();
  const { person, me } = usePerson();
  const q = useDocument(docId);
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const [removing, setRemoving] = useState(false);
  const [removeBusy, setRemoveBusy] = useState(false);
  const [joining, setJoining] = useState(false);
  const [asTest, setAsTest] = useState(false);
  const [keepingAll, setKeepingAll] = useState(false);
  const phone = useMediaQuery('(max-width: 860px)');
  const { t, tn, rich, date } = useI18n();

  const [overrides, setOverrides] = useState<Record<string, Partial<Result>>>({});
  const [selectedId, setSelectedId] = useState<string | null>(search.get('result'));
  const [editingId, setEditingId] = useState<string | null>(null);
  const [showRest, setShowRest] = useState(false);
  const [showDone, setShowDone] = useState(false);
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState(false);
  const [busyAll, setBusyAll] = useState(false);
  const [finished, setFinished] = useState(false);

  useAskContext({ label: t('This report'), context: `document:${docId}`, placeholder: t('Ask about this report…') });

  const data = q.data;
  const doc = data?.document;
  const docPerson = me.people.find((p) => p.id === doc?.person_id) ?? person;
  const canEdit = canEditRole(docPerson.role);
  const readOnly = !canEdit || doc?.status === 'done';
  useDocumentTitle(doc ? t('Review · {name}', { name: doc.lab_name ?? doc.filename }) : t('Review'));

  const results: Result[] = useMemo(
    () => (data?.results ?? []).map((r) => (overrides[r.id] ? { ...r, ...overrides[r.id] } : r)),
    [data, overrides],
  );

  // A number with no known test needs one chosen. A worded answer ("Negative") is complete as it stands; an unusual one carries an issue.
  const attention = results.filter((r) => r.status === 'pending' && (blockingIssues(r).length > 0 || (!r.analyte && r.value != null)));
  const rest = results.filter((r) => (r.status === 'pending' && !attention.includes(r)) || r.status === 'auto');
  // Values whose only question is which test they are: they can all be kept under the report's own names at once.
  const keepable = attention.filter((r) => needsTest(r) && blockingIssues(r).every((i) => i.code === 'unmapped' || i.code === 'new_name'));
  const done = results.filter((r) => r.status === 'confirmed' || r.status === 'rejected');
  const pendingLeft = results.filter((r) => r.status === 'pending').length;

  const sourceView = doc?.status === 'done';
  const ordered = sourceView
    ? [...results].sort((a, b) => (a.page ?? 0) - (b.page ?? 0) || (a.line ?? 0) - (b.line ?? 0))
    : [...attention, ...(showRest || !attention.length ? rest : []), ...(showDone ? done : [])];

  // default selection and the page that goes with it
  useEffect(() => {
    if (!data) return;
    if (!selectedId || !results.some((r) => r.id === selectedId)) {
      const first = search.get('result') ?? attention[0]?.id ?? rest[0]?.id ?? results[0]?.id ?? null;
      setSelectedId(first);
    }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  const selected = results.find((r) => r.id === selectedId) ?? null;
  useEffect(() => {
    if (selected?.page) setPage(selected.page);
  }, [selected?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // the selected value may sit in a folded group
  useEffect(() => {
    if (!selected) return;
    if (rest.includes(selected) && attention.length) setShowRest(true);
    if (done.includes(selected) && !sourceView) setShowDone(true);
  }, [selected?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const patchLocal = (id: string, p: Partial<Result> | null) =>
    setOverrides((o) => {
      const n = { ...o };
      if (p) n[id] = { ...n[id], ...p };
      else delete n[id];
      return n;
    });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.doc(docId) });
    invalidatePerson(qc, docPerson.id);
  };

  const nextAfter = (id: string) => {
    const i = ordered.findIndex((r) => r.id === id);
    const cand = ordered.slice(i + 1).find((r) => r.status === 'pending' || r.status === 'auto');
    return cand?.id ?? ordered.find((r) => r.id !== id && r.status === 'pending')?.id ?? id;
  };

  const confirm = async (r: Result) => {
    if (needsTest(r) && r.value != null) {
      setEditingId(r.id);
      return;
    }
    const prev = overrides[r.id];
    patchLocal(r.id, { status: 'confirmed' });
    setSelectedId(nextAfter(r.id));
    try {
      await api.post<Result>(`/results/${r.id}/confirm`);
      refresh();
    } catch (e) {
      patchLocal(r.id, prev ?? null);
      toast.error(errorMessage(e));
    }
  };

  /** A test TabberHealth doesn't know, kept under the name the report gives it. */
  const keep = async (r: Result) => {
    const prev = overrides[r.id];
    patchLocal(r.id, { status: 'confirmed' });
    setSelectedId(nextAfter(r.id));
    try {
      await api.post<Result>(`/results/${r.id}/keep-as-printed`);
      refresh();
    } catch (e) {
      patchLocal(r.id, prev ?? null);
      toast.error(errorMessage(e));
    }
  };

  const keepAll = async () => {
    setKeepingAll(true);
    try {
      const out = await api.post<{ kept: number }>(`/documents/${docId}/keep-as-printed`);
      toast.show(tn(out.kept, '1 value kept as printed', '{n} values kept as printed'));
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setKeepingAll(false);
    }
  };

  const reject = async (r: Result) => {
    const prev = overrides[r.id];
    patchLocal(r.id, { status: 'rejected' });
    setSelectedId(nextAfter(r.id));
    try {
      await api.post<Result>(`/results/${r.id}/reject`);
      refresh();
      toast.show(t('{name} left out', { name: r.printed_name ?? r.name }), {
        action: { label: t('Undo'), run: () => confirm({ ...r, status: 'pending' }) },
      });
    } catch (e) {
      patchLocal(r.id, prev ?? null);
      toast.error(errorMessage(e));
    }
  };

  const save = async (r: Result, patch: ResultEdit) => {
    const prev = overrides[r.id];
    const local: Partial<Result> = {};
    if (patch.value !== undefined) local.value = patch.value;
    if (patch.unit !== undefined) local.unit = patch.unit;
    if (patch.collected_on !== undefined) local.collected_on = patch.collected_on;
    patchLocal(r.id, local);
    setEditingId(null);
    try {
      const out = await api.patch<Result>(`/results/${r.id}`, patch);
      // the server re-runs units and flags; take its answer
      qc.setQueryData<DocDetail>(keys.doc(docId), (d) => (d ? { ...d, results: d.results.map((x) => (x.id === r.id ? out : x)) } : d));
      patchLocal(r.id, null);
      toast.show(t('Saved. Check it, then confirm.'));
    } catch (e) {
      patchLocal(r.id, prev ?? null);
      setEditingId(r.id);
      toast.error(errorMessage(e));
    }
  };

  const patchDoc = async (body: Partial<Pick<Doc, 'collected_on' | 'fasting' | 'lab_name'>> & { person_id?: string }) => {
    try {
      const out = await api.patch<Doc>(`/documents/${docId}`, body);
      qc.setQueryData<DocDetail>(keys.doc(docId), (d) => (d ? { ...d, document: { ...d.document, ...out, counts: d.document.counts } } : d));
      refresh();
      if (body.person_id) qc.invalidateQueries({ queryKey: keys.me }); // it may have learned a printed name
      if (body.person_id && body.person_id !== person.id) {
        qc.invalidateQueries({ queryKey: keys.today(person.id) });
        const to = me.people.find((p) => p.id === body.person_id);
        toast.show(to ? t('Moved to {name}’s record', { name: to.name }) : t('Moved to their record'));
        nav(`/p/${body.person_id}/review/${docId}`, { replace: true });
      }
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  // Held until someone says whose report it is.
  const unplaced = doc?.status === 'review' && (doc.person_check === 'mismatch' || doc.person_check === 'unknown');

  /** Confirm the rest. With nothing flagged left, confirm the whole report. */
  const confirmRest = async () => {
    if (unplaced || readOnly) return;
    const targets = rest.filter((r) => r.analyte || r.value == null);
    const ids = targets.map((r) => r.id);
    if (!ids.length && attention.length) return;
    setBusyAll(true);
    ids.forEach((id) => patchLocal(id, { status: 'confirmed' }));
    try {
      if (!attention.length) {
        await api.post(`/documents/${docId}/confirm`);
        setFinished(true);
      } else {
        await Promise.all(ids.map((id) => api.post(`/results/${id}/confirm`)));
        setSelectedId(attention[0]?.id ?? null);
        toast.show(`${tn(ids.length, '1 value confirmed.', '{n} values confirmed.')} ${tn(attention.length, '1 value still need a look.', '{n} values still need a look.')}`);
      }
      refresh();
    } catch (e) {
      ids.forEach((id) => patchLocal(id, null));
      toast.error(errorMessage(e));
      refresh();
    } finally {
      setBusyAll(false);
    }
  };

  // when the last value is handled one by one, the report is done too
  useEffect(() => {
    if (data && !readOnly && results.length && pendingLeft === 0 && !rest.length && !finished && !busyAll && done.length === results.length) {
      setFinished(true);
    }
  }, [pendingLeft, rest.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const move = (d: number) => {
    if (!ordered.length) return;
    const i = Math.max(0, ordered.findIndex((r) => r.id === selectedId));
    const n = ordered[Math.min(ordered.length - 1, Math.max(0, i + d))];
    setSelectedId(n.id);
    setEditingId(null);
  };

  useHotkeys(
    {
      j: () => move(1),
      k: () => move(-1),
      // Enter on a focused button stays that button's (useHotkeys skips it)
      enter: () => {
        if (selected && !readOnly && !unplaced && (selected.status === 'pending' || selected.status === 'auto')) void confirm(selected);
      },
      e: () => selected && !readOnly && setEditingId(selected.id),
      x: () => selected && !readOnly && selected.status !== 'rejected' && selected.status !== 'confirmed' && void reject(selected),
      'shift+enter': () => void confirmRest(),
      escape: () => setEditingId(null),
    },
    !!data && !editingId,
  );

  if (q.isLoading) {
    return (
      <div className="main-inner wide">
        <PageLoading label={t('Loading the report')} />
      </div>
    );
  }
  if (q.error || !data || !doc) {
    return (
      <div className="main-inner">
        <ErrorState error={q.error} retry={() => q.refetch()} />
      </div>
    );
  }

  const what = doc.lab_name ?? doc.title ?? doc.filename;
  const title = doc.collected_on
    ? t(sourceView ? 'Source: {what}, {date}' : 'Review: {what}, {date}', { what, date: date(doc.collected_on) })
    : t(sourceView ? 'Source: {what}' : 'Review: {what}', { what });

  const header = (
    <header className="page-head">
      <div className="stack" style={{ gap: 4, minWidth: 0 }}>
        <Link to={`/p/${docPerson.id}/records`} className="back-link">
          <Icon name="chevronLeft" size={16} />
          {t('Records')}
        </Link>
        <h1 className="review-title">{title}</h1>
        <p className="sub">
          {doc.kind === 'imaging' ? '' : `${tn(results.length, '1 value', '{n} values')} · `}
          {doc.pages ? tn(doc.pages, '1 page', '{n} pages') : ''}
          {doc.method ? ` · ${METHOD[doc.method] ? t(METHOD[doc.method]) : doc.method}` : ''}
          {doc.auto_accept ? ` · ${t('values that passed every check were accepted')}` : ''}
        </p>
      </div>
      {!readOnly && !phone && doc.kind !== 'imaging' && (
        <div className="keys small muted" aria-label={t('Keyboard shortcuts')}>
          <span>
            <kbd>J</kbd> <kbd>K</kbd> {t('move')}
          </span>
          <span>
            <kbd>Enter</kbd> {t('confirm')}
          </span>
          <span>
            <kbd>E</kbd> {t('edit')}
          </span>
          <span>
            <kbd>X</kbd> {t('reject')}
          </span>
          <span>
            <kbd>⇧</kbd>
            <kbd>Enter</kbd> {t('confirm the report')}
          </span>
        </div>
      )}
    </header>
  );

  if (doc.status === 'queued' || doc.status === 'processing') {
    return (
      <div className="main-inner">
        {header}
        <div className="card card-pad reading" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <div className="stack-sm">
            <strong>{doc.status === 'queued' ? t('Waiting to be read') : doc.pages ? tn(doc.pages, 'Reading 1 page…', 'Reading {n} pages…') : t('Reading…')}</strong>
            <span className="muted">{t('This runs in the background. You can leave this page; Today will show when the values are ready.')}</span>
          </div>
        </div>
      </div>
    );
  }

  const failed = doc.status === 'failed';
  const removeReport = async () => {
    setRemoveBusy(true);
    try {
      await api.del(`/documents/${docId}`);
      invalidatePerson(qc, person.id);
      toast.show(t('{name} removed', { name: doc.filename }));
      nav(`/p/${person.id}/records`, { replace: true });
    } catch (e) {
      toast.error(errorMessage(e));
      setRemoveBusy(false);
    }
  };
  const readAgain = async () => {
    try {
      await api.post(`/documents/${docId}/reprocess`);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <div className="main-inner wide review">
      {header}

      {failed && (
        <div className="banner banner-warn" role="alert">
          <Icon name="warn" />
          <div className="banner-body stack-sm">
            <strong>{t('Couldn’t read this report.')}</strong>
            <span>{doc.error ?? t('Something went wrong while reading it.')}</span>
          </div>
          {canEdit && (
            <Button size="sm" onClick={readAgain}>
              {t('Try again')}
            </Button>
          )}
        </div>
      )}

      {canEdit && (
        <div className="row-wrap">
          {doc.kind === 'imaging' && data.study?.status === 'pending' && (
            <>
              <Button size="sm" onClick={readAgain}>
                {t('Read again')}
              </Button>
              <span className="small muted">{t('Reads the printed words again and replaces what’s on the card. Your own notes stay.')}</span>
            </>
          )}
          {(doc.status === 'review' || doc.status === 'done') && doc.method === 'structured' && (
            <>
              <Button size="sm" onClick={readAgain}>
                {t('Read again')}
              </Button>
              <span className="small muted">{t('Uses everything TabberHealth knows now. What you’ve already checked stays as it is.')}</span>
            </>
          )}
          {(doc.mime === 'application/pdf' || doc.mime.startsWith('image/')) && !failed && (
            <Button size="sm" variant="ghost" icon="link" onClick={() => setJoining(true)}>
              {t('Join with another report')}
            </Button>
          )}
          {doc.kind !== 'imaging' && doc.status === 'review' && results.length > 0 && results.every((r) => r.status === 'pending' || r.status === 'rejected') && (
            <Button size="sm" variant="ghost" onClick={() => setAsTest(true)}>
              {t('It’s a test, not lab values')}
            </Button>
          )}
          <Button size="sm" variant="ghost" icon="trash" onClick={() => setRemoving(true)}>
            {t('Remove report')}
          </Button>
        </div>
      )}
      {canEdit && <JoinDialog doc={doc} open={joining} onClose={() => setJoining(false)} />}
      {canEdit && <AsTestDialog doc={doc} values={results.filter((r) => r.status !== 'rejected').length} open={asTest} onClose={() => setAsTest(false)} onDone={() => { refresh(); invalidatePerson(qc, docPerson.id); }} />}

      <CopyNotice doc={doc} canEdit={canEdit} onRemove={() => setRemoving(true)} onKept={() => { refresh(); invalidatePerson(qc, docPerson.id); }} />

      <Dialog
        open={removing}
        onClose={() => setRemoving(false)}
        title={t('Remove this document?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(false)}>
              {t('Keep it')}
            </Button>
            <Button variant="danger" busy={removeBusy} onClick={removeReport}>
              {t('Remove document and its values')}
            </Button>
          </>
        }
      >
        <p>
          {rich("{file} and every value read from it will leave {name}'s charts. This can’t be undone.", { file: <strong>{doc.filename}</strong>, name: person.name })}
        </p>
      </Dialog>

      {!failed && <ReadingGaps doc={doc} />}

      {unplaced && <WhoseReport doc={doc} canEdit={canEdit} onPatch={patchDoc} />}

      {doc.import_note?.length > 0 && <ImportNote doc={doc} pid={docPerson.id} />}

      <Details doc={doc} canEdit={canEdit && !sourceView && !unplaced} onPatch={patchDoc} />
      {!data.study && <DocumentDetails doc={doc} canEdit={canEdit && !unplaced} onChange={refresh} />}

      {finished ? (
        <Finished pid={docPerson.id} n={done.filter((r) => r.status === 'confirmed').length} />
      ) : null}

      <div className="review-split">
        <PagePanel
          doc={doc}
          page={page}
          setPage={setPage}
          pageTexts={data.page_texts}
          results={results}
          selected={selected}
          onPick={(id) => {
            setSelectedId(id);
            setEditingId(null);
          }}
          expanded={expanded}
          setExpanded={setExpanded}
        />

        <section className="values" aria-label={t('Values found')}>
          {data.study && <StudyCard study={data.study} personName={docPerson.name} canEdit={canEdit} fromScan={doc.method === 'ocr'} onChange={() => { refresh(); qc.invalidateQueries({ queryKey: keys.imaging(docPerson.id) }); qc.invalidateQueries({ queryKey: keys.reminders(docPerson.id) }); }} />}
          {!results.length && !failed && !data.study && !doc.import_note?.length && (
            <EmptyState title={t('No values found on this report')}>
              {t('It may be a letter or an image without results. It stays in Records with its pages.')}
            </EmptyState>
          )}

          {sourceView && !data.study ? (
            <>
              <div className="spread">
                <h2 className="values-h">{t('Values from this report')}</h2>
                <span className="small muted">{tn(done.filter((r) => r.status === 'confirmed').length, '1 value confirmed', '{n} values confirmed')}</span>
              </div>
              <div className="vlist">
                {ordered.map((r) => (
                  <ValueRow
                    key={r.id}
                    r={r}
                    selected={r.id === selectedId}
                    editing={editingId === r.id}
                    readOnly
                    correctable={canEdit}
                    onSelect={() => setSelectedId(r.id)}
                    onEdit={() => {
                      setSelectedId(r.id);
                      setEditingId(r.id);
                    }}
                    onCancelEdit={() => setEditingId(null)}
                    onSave={(p) => save(r, p)}
                    onConfirm={() => undefined}
                    onReject={() => undefined}
                  />
                ))}
              </div>
            </>
          ) : (
            <>
              {attention.length > 0 && (
                <>
                  <div className="spread">
                    <h2 className="values-h">{attention.length === 1 ? t('Check this one first') : t('Check these {n} first', { n: attention.length })}</h2>
                    <span className="small muted">
                      {t('{done} of {n} done', { done: done.length, n: results.length })}
                    </span>
                  </div>
                  {keepable.length >= 2 && !readOnly && (
                    <div className="row-wrap">
                      <Button size="sm" busy={keepingAll} disabled={unplaced} onClick={keepAll}>
                        {t('Keep all {n} as printed', { n: keepable.length })}
                      </Button>
                      <span className="small muted">{t('Tests TabberHealth doesn’t know, under the names on the report. They go to Other results on Labs, not a chart.')}</span>
                    </div>
                  )}
                  <div className="vlist">
                    {attention.map((r) => (
                      renderRow(r)
                    ))}
                  </div>
                </>
              )}

              {rest.length > 0 && (
                <div className={`card rest ${attention.length ? '' : 'rest-only'}`}>
                  <div className="spread rest-head">
                    <div className="stack" style={{ gap: 2 }}>
                      <strong>
                        {tn(rest.length, '1 value looks right', '{n} values look right')}
                      </strong>
                      <span className="small muted">{t('Known names, expected units, plausible values, no duplicates')}</span>
                    </div>
                    <div className="row-wrap">
                      {/* the same as the button below the list, without scrolling past every value to reach it */}
                      {!readOnly && (showRest || !attention.length) && rest.length > 1 && (
                        <Button size="sm" variant="primary" icon="check" onClick={confirmRest} busy={busyAll} disabled={unplaced}>
                          {t('Confirm all {n}', { n: rest.length })}
                        </Button>
                      )}
                      {attention.length > 0 && (
                        <Button size="sm" variant="ghost" aria-expanded={showRest} onClick={() => setShowRest((v) => !v)}>
                          {showRest ? t('Hide') : t('Show them')}
                        </Button>
                      )}
                    </div>
                  </div>
                  {(showRest || !attention.length) && (
                    <div className="vlist">
                      {rest.map((r) => (
                        renderRow(r)
                      ))}
                    </div>
                  )}
                  {!readOnly && (
                    <Button variant="dark" block onClick={confirmRest} busy={busyAll} disabled={unplaced} title={unplaced ? t('Say whose report this is first') : undefined}>
                      {attention.length ? t('Confirm these {n}', { n: rest.length }) : t('{n} look right · Confirm the report', { n: rest.length })}
                    </Button>
                  )}
                </div>
              )}

              {!rest.length && !attention.length && pendingLeft === 0 && !finished && results.length > 0 && (
                <p className="muted small">{t('Every value on this report has been handled.')}</p>
              )}

              {done.length > 0 && (
                <div className="done-group">
                  <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showDone} onClick={() => setShowDone((v) => !v)}>
                    <Icon name={showDone ? 'chevronDown' : 'chevronRight'} size={16} />
                    {tn(done.length, '1 value done', '{n} values done')}
                  </button>
                  {showDone && (
                    <div className="vlist">
                      {done.map((r) => (
                        renderRow(r)
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );

  function renderRow(r: Result) {
    return (
      <ValueRow
        key={r.id}
        r={r}
        selected={r.id === selectedId}
        editing={editingId === r.id}
        readOnly={readOnly}
        onSelect={() => {
          setSelectedId(r.id);
          if (editingId !== r.id) setEditingId(null);
        }}
        onEdit={() => {
          setSelectedId(r.id);
          setEditingId(r.id);
        }}
        onCancelEdit={() => setEditingId(null)}
        onSave={(p) => save(r, p)}
        onConfirm={() => (unplaced ? toast.error(t('Say whose report this is first.')) : confirm(r))}
        onReject={() => reject(r)}
        onKeep={() => (unplaced ? toast.error(t('Say whose report this is first.')) : keep(r))}
        onUndo={() => confirm(r)}
      />
    );
  }
}

/** "page 2", "pages 2 and 5", "pages 2, 3 and 5" */
function pageList(pages: number[], t: (text: string, vars?: Record<string, string | number>) => string): string {
  const last = pages[pages.length - 1];
  return pages.length === 1 ? t('page {n}', { n: last }) : t('pages {list} and {last}', { list: pages.slice(0, -1).join(', '), last });
}

/** What the reader didn't get through, so a short list of values isn't taken for the whole report. */
function ReadingGaps({ doc }: { doc: Doc }) {
  const unread = doc.reading_gaps?.unread ?? [];
  const cut = doc.reading_gaps?.cut_off ?? [];
  const { t } = useI18n();
  if (!unread.length && !cut.length && !doc.error) return null;
  return (
    <div className="banner banner-warn" role="alert">
      <Icon name="warn" />
      <div className="banner-body stack-sm">
        <strong>{t('The list below may not be the whole report.')}</strong>
        {!!unread.length && <span>{t('TabberHealth couldn’t read {pages}, or found nothing there. Look at the page in case it holds results.', { pages: pageList(unread, t) })}</span>}
        {!!cut.length && <span>{t('The AI stopped partway through {pages}. Compare the page with the list, and add anything missing.', { pages: pageList(cut, t) })}</span>}
        {doc.error && <span>{doc.error}</span>}
      </div>
    </div>
  );
}

/** What a file import brought in, in its own words: counts, dates, and what was left out and why. */
function ImportNote({ doc, pid }: { doc: Doc; pid: string }) {
  const readings = doc.import_note.some((l) => l.startsWith('Added') && !/^Added \d+ vaccination/.test(l));
  const { t } = useI18n();
  return (
    <section className="card card-pad stack-sm" aria-labelledby="import-note">
      <h2 id="import-note">{t('What came in')}</h2>
      <ul className="stack-sm import-note">
        {doc.import_note.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
      {readings && (
        <Link to={`/p/${pid}/body`} className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>
          {t('See them on Body')}
        </Link>
      )}
    </section>
  );
}

function Details({ doc, canEdit, onPatch }: { doc: Doc; canEdit: boolean; onPatch: (b: Partial<Pick<Doc, 'collected_on' | 'fasting'>>) => void }) {
  const { me } = usePerson();
  const p = me.people.find((x) => x.id === doc.person_id);
  const check = doc.person_check;
  const { t, date, dateTime } = useI18n();
  return (
    <section className="card details" aria-label={t('Report details')}>
      <div className="detail">
        <span className="eyebrow">{t('Person')}</span>
        <span className="row strong" style={{ gap: 8 }}>
          {p && <Avatar person={p} size="sm" />}
          {p?.full_name ?? p?.name ?? '—'}
          {check === 'match' && (
            <span className="chip chip-ok" title={t('Name and date of birth match')}>
              ✓
            </span>
          )}
          {check === 'mismatch' && <span className="chip chip-out">{t('✕ Doesn’t match')}</span>}
          {check === 'unknown' && <span className="chip chip-warn">{t('? Not sure')}</span>}
        </span>
        <span className="small muted">
          {check === 'match'
            ? t('Name and date of birth match')
            : check === 'mismatch'
              ? doc.printed_name
                ? t('The report says {name}', { name: doc.printed_name })
                : t('The report says someone else')
              : doc.printed_name
                ? t('Printed: {name}', { name: doc.printed_name })
                : t('No name printed on the report')}
        </span>
      </div>
      <div className="detail">
        <span className="eyebrow">{doc.kind === 'imaging' ? t('Date of the scan') : t('Collected')}</span>
        {canEdit ? (
          <input
            className="input input-sm"
            type="date"
            aria-label={t('Collection date')}
            defaultValue={doc.collected_on ?? ''}
            key={doc.collected_on ?? 'none'}
            onBlur={(e) => {
              const v = e.target.value;
              if (v && v !== doc.collected_on) onPatch({ collected_on: v });
            }}
          />
        ) : (
          <span className="strong">{date(doc.collected_on)}</span>
        )}
        {!doc.collected_on && doc.status === 'review' && doc.kind !== 'imaging' && (
          <span className="small" role="status" style={{ color: 'var(--warn-fg)' }}>
            {t('TabberHealth couldn’t find when this test was taken. Add the date, or its values can’t go on the charts.')}
          </span>
        )}
        {doc.status === 'review' && doc.date_other && (
          <span className="small" style={{ color: 'var(--warn-fg)' }}>
            {t('The AI read {date}. Check the page.', { date: date(doc.date_other) })}
          </span>
        )}
        <span className="small muted">{t('Added {date}', { date: dateTime(doc.created_at) })}</span>
      </div>
      <div className="detail">
        <span className="eyebrow">{doc.kind === 'imaging' ? t('Where · doctor') : t('Lab · doctor')}</span>
        <span className="strong">{doc.lab_name ?? (doc.kind === 'imaging' ? t('Not printed') : t('Lab not printed'))}</span>
        <span className="small muted">
          {bookedThemselves(doc.ordering_doctor) ? t('Booked themselves, no doctor') : (doc.ordering_doctor ?? t('No doctor printed'))}
        </span>
      </div>
      <div className="detail">
        <span className="eyebrow">{doc.kind === 'imaging' ? t('File') : t('Fasting')}</span>
        {doc.kind === 'imaging' ? null : canEdit ? (
          <select
            className="select input-sm"
            aria-label={t('Fasting')}
            value={doc.fasting == null ? '' : doc.fasting ? 'yes' : 'no'}
            onChange={(e) => onPatch({ fasting: e.target.value === '' ? null : e.target.value === 'yes' })}
          >
            <option value="">{t('Not stated')}</option>
            <option value="yes">{t('Yes')}</option>
            <option value="no">{t('No')}</option>
          </select>
        ) : (
          <span className="strong">{doc.fasting == null ? t('Not stated') : doc.fasting ? t('Yes') : t('No')}</span>
        )}
        <span className="small muted">{doc.filename}</span>
      </div>
    </section>
  );
}

/**
 * Whose report is this? Shown whenever the name or birth date on a report
 * doesn't clearly match the person it was added to. Explains why in plain
 * words, offers whoever it looks like, and holds every value until someone
 * chooses. Choosing remembers how the name was printed.
 */
function WhoseReport({ doc, canEdit, onPatch }: { doc: Doc; canEdit: boolean; onPatch: (b: { person_id: string }) => void }) {
  const { me } = usePerson();
  const current = me.people.find((p) => p.id === doc.person_id);
  const editable = me.people.filter((p) => canEditRole(p.role));
  const suggested = (doc.person_hint?.suggest ?? []).map((id) => editable.find((p) => p.id === id)).filter((p) => !!p);
  const rest = editable.filter((p) => p.id !== current?.id && !suggested.includes(p));
  const [to, setTo] = useState(rest[0]?.id ?? '');
  const { t, rich, date } = useI18n();
  const reason = doc.person_hint?.reason ?? (doc.person_check === 'unknown' ? 'no_name' : 'name_differs');
  const who = current?.name ?? t('this person');
  const printed = doc.printed_name ? `“${doc.printed_name}”` : t('someone');
  const born = doc.printed_birth_date ? date(doc.printed_birth_date) : null;
  const theirs = current?.birth_date ? date(current.birth_date) : null;
  const vars = { printed, born: born ?? '', who, theirs: theirs ?? '', age: String(doc.printed_age) };
  const why = {
    name_differs: born
      ? t('The report is for {printed}, born {born}, which isn’t how {who}’s name is printed.', vars)
      : t('The report is for {printed}, which isn’t how {who}’s name is printed.', vars),
    birth_differs: t(
      born
        ? theirs
          ? 'The name fits {who}, but the birth date on the report ({born}) isn’t {who}’s ({theirs}).'
          : 'The name fits {who}, but the birth date on the report ({born}) isn’t {who}’s.'
        : theirs
          ? 'The name fits {who}, but the birth date on the report isn’t {who}’s ({theirs}).'
          : 'The name fits {who}, but the birth date on the report isn’t {who}’s.',
      vars,
    ),
    age_differs: theirs
      ? t('The name fits {who}, but the age on the report ({age}) doesn’t fit {who}’s birth date ({theirs}).', vars)
      : t('The name fits {who}, but the age on the report ({age}) doesn’t fit {who}’s birth date.', vars),
    fits_other: t('The name and birth date on the report fit someone else better than {who}.', vars),
    several: t('{printed} could be more than one person in your family, and the report has no birth date to tell them apart.', vars),
    one_word: born
      ? t('The report only prints {printed}, which could be anyone in your family.', vars)
      : t('The report only prints {printed} and no birth date, which could be anyone in your family.', vars),
    no_name: t('The report doesn’t print a name or a birth date.'),
  }[reason];

  return (
    <div className="banner banner-warn whose-report" role="alert">
      <Icon name="question" />
      <div className="banner-body stack">
        <div className="stack-sm">
          <strong>{t('Whose report is this?')}</strong>
          <span>{why}</span>
          <span className="small">{t('Nothing on it goes into anyone’s record until you choose.')}</span>
        </div>
        {canEdit && (
          <div className="row-wrap">
            {suggested.map((p) => (
              <Button key={p.id} size="sm" variant="primary" onClick={() => onPatch({ person_id: p.id })}>
                <Avatar person={p} size="sm" /> {t('It’s {name}’s', { name: p.name })}
              </Button>
            ))}
            {current && (
              <Button size="sm" variant={suggested.length ? 'default' : 'primary'} onClick={() => onPatch({ person_id: current.id })}>
                {t(reason === 'birth_differs' ? 'It’s {name}’s; the birth date on it is wrong' : reason === 'age_differs' ? 'It’s {name}’s; the age on it is wrong' : 'It’s {name}’s', { name: current.name })}
              </Button>
            )}
            {rest.length > 0 && (
              <span className="row" style={{ gap: 6 }}>
                <label className="sr-only" htmlFor="move-to">
                  {t('Someone else')}
                </label>
                <select id="move-to" className="select input-sm whose-report-select" value={to} onChange={(e) => setTo(e.target.value)}>
                  {rest.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <Button size="sm" disabled={!to} onClick={() => onPatch({ person_id: to })}>
                  {t('It’s theirs')}
                </Button>
              </span>
            )}
          </div>
        )}
        {canEdit && (
          <span className="small">
            {doc.printed_name && reason !== 'birth_differs' && reason !== 'age_differs' && reason !== 'one_word'
              ? `${t('Choosing remembers “{name}” as a way that person’s name is printed, so the next report like this goes straight through.', { name: doc.printed_name })} `
              : ''}
            {rich('Not in the list? {link} and TabberHealth will suggest them here.', { link: <Link to="/settings">{t('Add them in Settings → People')}</Link> })}
          </span>
        )}
      </div>
    </div>
  );
}

function Finished({ pid, n }: { pid: string; n: number }) {
  const today = useToday(pid);
  const items = today.data?.what_changed.items ?? [];
  const { t, tn } = useI18n();
  return (
    <section className="card card-pad finished fade-up" aria-live="polite">
      <div className="spread">
        <div className="stack" style={{ gap: 2 }}>
          <strong className="finished-title">
            <Icon name="check" /> {t('Report confirmed')}
          </strong>
          <span className="muted small">{tn(n, '1 value now in the charts.', '{n} values now in the charts.')}</span>
        </div>
        <Link to={`/p/${pid}/today`} className="btn btn-primary">
          {t('See what changed')}
        </Link>
      </div>
      {items.length > 0 && (
        <div className="grid-auto">
          {items.slice(0, 3).map((it, i) => (
            <Link key={it.analyte} to={`/p/${pid}/labs/${it.analyte}`} className="card card-pad stack-sm fade-up finished-card" style={{ animationDelay: `${i * 80}ms` }}>
              <div className="spread" style={{ flexWrap: 'nowrap' }}>
                <span className="strong truncate">{it.name}</span>
                <StatusChip flag={it.status} value={it.value} band={it.band} />
              </div>
              <span className="num">
                <span className="value-lg">{fmtNum(it.value)}</span> <span className="unit">{it.unit}</span>
              </span>
              <FluidSparkline points={it.points} band={it.band} status={it.status} height={36} label={t('{name} trend', { name: it.name })} />
              <span className="small ink2">{it.sentence}</span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
