import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useCatalog, useQuestions, useVisits } from '@/api/hooks';
import type { Followup, Visit as VisitT } from '@/api/types';
import { Button, Chip, EmptyState, ErrorState, Icon, IconButton, PageHeader, PageLoading } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { fmtLong, isoDay, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { ConfirmDialog } from './meds/MedDialogs';
import { AfterVisit } from './visits/AfterVisit';
import { QuestionList } from './visits/QuestionList';
import { RecordVisit } from './visits/RecordVisit';
import { VisitDialog, visitBody, type VisitBody } from './visits/VisitDialog';
import { WhatChanged } from './visits/WhatChanged';
import './visits/visits.css';
import './Visit.css';

interface Row {
  key: string;
  text: string;
  due_on: string;
  analyte: string;
  reminder_id?: string;
  extra: Record<string, unknown>;
}

const toRow = (f: Followup, i: number): Row => {
  const { text, due_on, analyte, reminder_id, ...extra } = f;
  return { key: `f${i}`, text: text ?? '', due_on: due_on ?? '', analyte: analyte ?? '', reminder_id, extra };
};

function inMonths(n: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() + n);
  return isoDay(d);
}

function FollowupEditor({ visit, pid, canEdit }: { visit: VisitT; pid: string; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const catalog = useCatalog();
  const { t, tn, relDay } = useI18n();
  const initial = useMemo(() => (visit.followups ?? []).map(toRow), [visit.followups]);
  const [rows, setRows] = useState<Row[]>(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => setRows(initial), [initial]);
  const dirty = JSON.stringify(rows.map(({ key: _k, ...r }) => r)) !== JSON.stringify(initial.map(({ key: _k, ...r }) => r));
  const set = (key: string, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const save = async () => {
    setBusy(true);
    const followups: Followup[] = rows
      .filter((r) => r.text.trim())
      .map((r) => ({
        ...r.extra,
        text: r.text.trim(),
        due_on: r.due_on || null,
        analyte: r.analyte || null,
        ...(r.reminder_id ? { reminder_id: r.reminder_id } : {}),
      }));
    try {
      await api.patch(`/people/${pid}/visits/${visit.id}`, visitBody(visit, { followups }));
      qc.invalidateQueries({ queryKey: keys.visits(pid) });
      qc.invalidateQueries({ queryKey: keys.reminders(pid) });
      qc.invalidateQueries({ queryKey: keys.today(pid) });
      const n = followups.filter((f) => f.due_on && !f.reminder_id).length;
      toast.show(n ? tn(n, 'Saved. A reminder is set.', 'Saved. {n} reminders are set.') : t('Follow-ups saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const markers = catalog.data?.analytes ?? [];
  return (
    <div className="stack">
      {rows.length === 0 && (
        <p className="small muted">{t('After the visit, add what the doctor asked for: “repeat lipid panel in 3 months”. Anything with a date becomes a reminder.')}</p>
      )}
      <ul className="list fu-list">
        {rows.map((r) => (
          <li key={r.key} className="fu-row">
            <label className="field fu-text">
              <span className="sr-only">{t('Follow-up')}</span>
              <input className="input" value={r.text} disabled={!canEdit} onChange={(e) => set(r.key, { text: e.target.value })} placeholder={t('Repeat lipid panel')} />
            </label>
            <label className="field fu-date">
              <span className="sr-only">{t('Due on')}</span>
              <input
                type="date"
                className="input"
                value={r.due_on}
                disabled={!canEdit || !!r.reminder_id}
                onChange={(e) => set(r.key, { due_on: e.target.value })}
              />
            </label>
            <label className="field fu-marker">
              <span className="sr-only">{t('Marker to retest')}</span>
              <select className="select" value={r.analyte} disabled={!canEdit} onChange={(e) => set(r.key, { analyte: e.target.value })}>
                <option value="">{t('No marker')}</option>
                {markers.map((a) => (
                  <option key={a.slug} value={a.slug}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <span className="fu-state">
              {r.reminder_id ? (
                <Chip tone="ok">{t('✓ Reminder set')}</Chip>
              ) : r.due_on ? (
                <span className="xs muted">{t('Reminder {when}, once saved', { when: relDay(r.due_on) })}</span>
              ) : null}
            </span>
            {canEdit && <IconButton icon="close" label={t('Remove follow-up')} onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))} />}
          </li>
        ))}
      </ul>
      {canEdit && (
        <div className="row-wrap">
          <Button size="sm" icon="plus" onClick={() => setRows((rs) => [...rs, { key: `n${Date.now()}`, text: '', due_on: inMonths(3), analyte: '', extra: {} }])}>
            {t('Add follow-up')}
          </Button>
          {dirty && (
            <Button size="sm" variant="primary" busy={busy} onClick={save}>
              {t('Save follow-ups')}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function Notes({ visit, pid, canEdit }: { visit: VisitT; pid: string; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const [text, setText] = useState(visit.notes ?? '');
  const [busy, setBusy] = useState(false);
  useEffect(() => setText(visit.notes ?? ''), [visit.notes]);
  const dirty = text !== (visit.notes ?? '');
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/people/${pid}/visits/${visit.id}`, visitBody(visit, { notes: text.trim() || null }));
      qc.invalidateQueries({ queryKey: keys.visits(pid) });
      toast.show(t('Notes saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack-sm">
      <label htmlFor="visit-notes" className="sr-only">
        {t('Notes from the visit')}
      </label>
      <textarea
        id="visit-notes"
        className="textarea"
        rows={6}
        value={text}
        readOnly={!canEdit}
        onChange={(e) => setText(e.target.value)}
        placeholder={t('What the doctor said, what changed, what to do next…')}
      />
      {canEdit && (
        <div className="row-wrap">
          <Button size="sm" variant={dirty ? 'primary' : 'default'} disabled={!dirty} busy={busy} onClick={save}>
            {dirty ? t('Save notes') : t('Saved')}
          </Button>
        </div>
      )}
    </div>
  );
}

export default function Visit() {
  const { vid = '' } = useParams();
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const visits = useVisits(pid);
  const questions = useQuestions(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const { t, date, time, relDay, longDate } = useI18n();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const visit = [...(visits.data?.upcoming ?? []), ...(visits.data?.past ?? [])].find((v) => v.id === vid);
  useDocumentTitle(visit ? t('Visit with {name}', { name: visit.provider }) : t('Visit'));
  useAskContext(
    visit
      ? {
          label: t('Visit with {name}', { name: visit.provider }),
          context: `visit:${vid}`,
          placeholder: t('Ask about this visit with {name}…', { name: visit.provider }),
        }
      : null,
  );

  if (visits.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (visits.error) return <div className="main-inner"><ErrorState error={visits.error} retry={() => visits.refetch()} /></div>;
  if (!visit) {
    return (
      <div className="main-inner">
        <EmptyState title={t('This visit isn’t here')} icon="visits" action={<Link to={to('visits')} className="btn btn-primary">{t('All visits')}</Link>}>
          {t('It may have been deleted.')}
        </EmptyState>
      </div>
    );
  }
  const upcoming = (visits.data?.upcoming ?? []).some((v) => v.id === vid);
  const mine = (questions.data?.questions ?? []).filter((q) => q.visit_id === vid);
  const general = (questions.data?.questions ?? []).filter((q) => !q.visit_id && !q.done).length;

  const saveEdit = async (b: VisitBody) => {
    await api.patch(`/people/${pid}/visits/${vid}`, b);
    qc.invalidateQueries({ queryKey: keys.visits(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
    toast.show(t('Saved'));
  };

  return (
    <div className="main-inner visit-page">
      <PageHeader
        back={{ to: to('visits'), label: t('Visits') }}
        eyebrow={`${longDate(parseDate(visit.at)) ?? fmtLong(visit.at)} · ${time(visit.at)}${upcoming ? ` · ${relDay(visit.at.slice(0, 10))}` : ''}`}
        title={visit.provider}
        sub={[visit.specialty, visit.reason].filter(Boolean).join(' · ') || undefined}
        actions={
          <>
            <Link to={to(`visits/${vid}/prep`)} className="btn btn-dark">
              <Icon name="print" size={18} /> {upcoming ? t('Prepare') : t('Prep sheet')}
            </Link>
            {canEdit && (
              <>
                <Button icon="edit" onClick={() => setEditing(true)}>
                  {t('Edit')}
                </Button>
                <Button variant="ghost" icon="trash" onClick={() => setDeleting(true)} aria-label={t('Delete visit')} />
              </>
            )}
          </>
        }
      />

      {/* once it has happened, what came of it matters most */}
      {!upcoming && <AfterVisit visit={visit} pid={pid} personName={person.name} canEdit={canEdit} />}

      <div className="visit-grid">
        <section className="card card-pad stack" aria-labelledby="vq">
          <div className="section-head">
            <h2 id="vq">{t('Questions for this visit')}</h2>
            {general > 0 && <span className="muted small">{t('plus {n} general, on the prep sheet', { n: general })}</span>}
          </div>
          {!questions.isLoading && <QuestionList pid={pid} items={mine} visitId={vid} canEdit={canEdit} placeholder={t('Add a question for this visit…')} />}
        </section>

        <section className="card card-pad stack" aria-labelledby="vn">
          <h2 id="vn">{t('Notes')}</h2>
          <Notes visit={visit} pid={pid} canEdit={canEdit} />
        </section>
      </div>

      {!upcoming && (
        <div className="card card-pad">
          <WhatChanged pid={pid} vid={vid} />
        </div>
      )}

      <RecordVisit pid={pid} vid={vid} />

      <section className="card card-pad stack" aria-labelledby="vf">
        <div className="section-head">
          <h2 id="vf">{t('Follow-ups')}</h2>
          <span className="muted small">{t('retests and next steps become reminders')}</span>
        </div>
        <FollowupEditor visit={visit} pid={pid} canEdit={canEdit} />
      </section>

      {upcoming && <AfterVisit visit={visit} pid={pid} personName={person.name} canEdit={canEdit} />}

      <VisitDialog open={editing} initial={visit} personName={person.name} onClose={() => setEditing(false)} onSave={saveEdit} />
      <ConfirmDialog
        open={deleting}
        title={t('Delete this visit?')}
        body={t('The visit with {name} on {date} and its notes are removed. Questions, reminders, and the medicines and diagnoses from it stay.', {
          name: visit.provider,
          date: date(visit.at),
        })}
        confirm={t('Delete visit')}
        onClose={() => setDeleting(false)}
        onConfirm={async () => {
          await api.del(`/people/${pid}/visits/${vid}`);
          qc.invalidateQueries({ queryKey: keys.visits(pid) });
          qc.invalidateQueries({ queryKey: keys.today(pid) });
          qc.invalidateQueries({ queryKey: keys.timeline(pid) });
          toast.show(t('Visit deleted'));
          nav(to('visits'));
        }}
      />
    </div>
  );
}
