import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useReminders } from '@/api/hooks';
import type { Reminder, ReminderSource } from '@/api/types';
import { Button, Chip, EmptyState, ErrorState, PageHeader, PageLoading } from '@/components/ui';
import { useAskContext } from '@/lib/ask';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { ConfirmDialog } from './meds/MedDialogs';
import { ReminderDialog } from './reminders/ReminderDialog';
import './reminders/reminders.css';

function Source({ s }: { s: ReminderSource }) {
  const { to } = usePerson();
  const { t, rich, date } = useI18n();
  const place = { scan: `imaging?scan=${s.id}`, visit: `visits/${s.id}`, marker: `labs/${s.id}`, paper: `paperwork?paper=${s.id}` }[s.kind];
  const what = s.kind === 'visit' ? t('visit with {name}', { name: s.label }) : s.label;
  return (
    <span className="small muted">
      {rich('From {link}', {
        link: (
          <Link to={to(place)}>
            {what}
            {s.on ? `, ${date(s.on)}` : ''}
          </Link>
        ),
      })}
    </span>
  );
}

function Row({
  r,
  late,
  target,
  canEdit,
  onDone,
  onEdit,
  onDelete,
}: {
  r: Reminder;
  late?: boolean;
  target: boolean;
  canEdit: boolean;
  onDone: (done: boolean) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const ref = useRef<HTMLLIElement>(null);
  const { t, date, relDay } = useI18n();
  useEffect(() => {
    if (target) ref.current?.scrollIntoView({ block: 'center' });
  }, [target]);
  return (
    <li ref={ref} className={`rem-row ${r.done ? 'is-done' : ''} ${target ? 'is-target' : ''}`}>
      <div className="stack rem-main">
        <span className="rem-text">{r.text}</span>
        <span className="row-wrap small muted" style={{ gap: 8 }}>
          {date(r.due_on)}
          {!r.done && (late ? <Chip tone="warn">{relDay(r.due_on)}</Chip> : ` · ${relDay(r.due_on)}`)}
        </span>
        {r.source && <Source s={r.source} />}
      </div>
      {canEdit && (
        <div className="row-wrap rem-actions">
          {r.done ? (
            <Button size="sm" variant="ghost" onClick={() => onDone(false)} aria-label={t('Undo “{text}”', { text: r.text })}>
              {t('Undo')}
            </Button>
          ) : (
            <Button size="sm" variant="ghost" icon="check" onClick={() => onDone(true)} aria-label={t('Mark “{text}” done', { text: r.text })}>
              {t('Done')}
            </Button>
          )}
          <Button size="sm" variant="ghost" icon="edit" onClick={onEdit} aria-label={t('Change “{text}”', { text: r.text })}>
            {t('Change')}
          </Button>
          <Button size="sm" variant="ghost" icon="trash" onClick={onDelete} aria-label={t('Delete “{text}”', { text: r.text })}>
            {t('Delete')}
          </Button>
        </div>
      )}
    </li>
  );
}

export default function Reminders() {
  const { person, canEdit } = usePerson();
  const pid = person.id;
  const { t, date } = useI18n();
  useDocumentTitle(`${t('Reminders')} · ${person.name}`);
  useAskContext({ label: t('Reminders'), context: 'reminders', placeholder: t("Ask about {name}'s record…", { name: person.name }) });
  const q = useReminders(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const [params] = useSearchParams();
  const target = params.get('r');
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Reminder | null>(null);
  const [deleting, setDeleting] = useState<Reminder | null>(null);
  const [showDone, setShowDone] = useState(false);
  const targetDone = !!target && !!q.data?.done.some((r) => r.id === target);
  useEffect(() => {
    if (targetDone) setShowDone(true);
  }, [targetDone]);

  if (q.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (q.error) return <div className="main-inner"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const { overdue = [], upcoming = [], done = [] } = q.data ?? {};

  const base = `/people/${pid}/reminders`;
  const changed = () => {
    qc.invalidateQueries({ queryKey: keys.reminders(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
    qc.invalidateQueries({ queryKey: keys.imaging(pid) }); // a scan's card says what became of its reminder
    qc.invalidateQueries({ queryKey: keys.visits(pid) }); // and a visit shows its follow-ups
  };
  const setDone = async (r: Reminder, to: boolean) => {
    try {
      await api.patch(`${base}/${r.id}`, { done: to });
      changed();
      toast.show(to ? t('Marked done') : t('Back on the list'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const row = (r: Reminder, late?: boolean) => (
    <Row key={r.id} r={r} late={late} target={r.id === target} canEdit={canEdit} onDone={(d) => setDone(r, d)} onEdit={() => setEditing(r)} onDelete={() => setDeleting(r)} />
  );
  const nothing = !overdue.length && !upcoming.length;

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Reminders')}
        sub={t("{name}'s retests and follow-ups, past due first", { name: person.name })}
        actions={
          canEdit && (
            <Button variant="primary" icon="plus" onClick={() => setAdding(true)}>
              {t('Add reminder')}
            </Button>
          )
        }
      />
      <p className="small muted">{t('Each one comes up on Today when it’s within 60 days. TabberHealth doesn’t send a message about them.')}</p>

      {nothing && !done.length && (
        <EmptyState
          title={t('No reminders yet')}
          icon="bell"
          action={
            canEdit ? (
              <Button variant="primary" icon="plus" onClick={() => setAdding(true)}>
                {t('Add reminder')}
              </Button>
            ) : undefined
          }
        >
          {t('A scan that says when to repeat it adds one when you confirm it. So does a retest on a marker, or a dated follow-up from a visit.')}
        </EmptyState>
      )}
      {nothing && done.length > 0 && <p className="muted">{t('Nothing coming up.')}</p>}

      {overdue.length > 0 && (
        <section aria-labelledby="rem-late" className="stack">
          <div className="section-head">
            <h2 id="rem-late">{t('Past due')}</h2>
          </div>
          <ul className="card list">{overdue.map((r) => row(r, true))}</ul>
        </section>
      )}
      {upcoming.length > 0 && (
        <section aria-labelledby="rem-next" className="stack">
          <div className="section-head">
            <h2 id="rem-next">{t('Coming up')}</h2>
          </div>
          <ul className="card list">{upcoming.map((r) => row(r))}</ul>
        </section>
      )}
      {done.length > 0 && (
        <details className="disclosure stack" open={showDone} onToggle={(e) => setShowDone(e.currentTarget.open)}>
          <summary>{t('Done ({n})', { n: done.length })}</summary>
          <ul className="card list">{done.map((r) => row(r))}</ul>
        </details>
      )}

      <ReminderDialog
        open={adding}
        title={t('Add a reminder')}
        description={t('For {name}.', { name: person.name })}
        saveLabel={t('Add reminder')}
        onClose={() => setAdding(false)}
        onSave={async (text, due_on) => {
          await api.post(base, { text, due_on });
          changed();
          toast.show(t('Reminder set for {date}', { date: date(due_on) }));
        }}
      />
      <ReminderDialog
        open={!!editing}
        title={t('Change this reminder')}
        initial={editing ?? undefined}
        saveLabel={t('Save')}
        onClose={() => setEditing(null)}
        onSave={async (text, due_on) => {
          await api.patch(`${base}/${editing?.id}`, { text, due_on });
          changed();
          toast.show(t('Reminder changed'));
        }}
      />
      <ConfirmDialog
        open={!!deleting}
        title={t('Delete this reminder?')}
        body={t('“{text}” is removed. This can’t be undone.', { text: deleting?.text ?? '' })}
        confirm={t('Delete reminder')}
        onClose={() => setDeleting(null)}
        onConfirm={async () => {
          await api.del(`${base}/${deleting?.id}`);
          changed();
          toast.show(t('Reminder deleted'));
        }}
      />
    </div>
  );
}
