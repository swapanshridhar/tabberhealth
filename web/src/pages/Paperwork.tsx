import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage, paperFileUrl } from '@/api/client';
import { invalidatePerson, keys, usePaperwork } from '@/api/hooks';
import type { Paper } from '@/api/types';
import { Button, Chip, Dialog, EmptyState, ErrorState, Field, Icon, PageHeader, PageLoading, Segmented } from '@/components/ui';
import { daysBetween, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { cardDates, InsuranceDetailsList } from './paperwork/Insurance';
import { PAPER_KINDS, PaperDialog, type PaperBody } from './paperwork/PaperDialog';
import './paperwork/paperwork.css';

/** When a card or certificate runs out, said so it stands out once it's near. */
export function Expiry({ on }: { on: string }) {
  const { t, date, relDay } = useI18n();
  const d = parseDate(on);
  const left = d ? daysBetween(new Date(), d) : 0;
  if (left < 0) return <Chip tone="warn">{t('Ran out {date}', { date: date(on) })}</Chip>;
  if (left <= 30) return <Chip tone="warn">{t('Runs out {when}', { when: relDay(on) })}</Chip>;
  return <span className="small muted">{t('Runs out {date}', { date: date(on) })}</span>;
}

/** Where an insurance or medical card stands today, said so an old one can't be mistaken for the one to use. */
function CardStanding({ p }: { p: Paper }) {
  const { t, date } = useI18n();
  return (
    <span className="row-wrap" style={{ gap: 8 }}>
      {p.standing === 'expired' ? (
        <Chip tone="warn">{t('Expired {date}', { date: date(p.expires_on) })}</Chip>
      ) : p.standing === 'upcoming' ? (
        <Chip tone="outline">{t('Starts {date}', { date: date(p.dated_on) })}</Chip>
      ) : (
        <>
          <Chip tone="ok">{t('Current')}</Chip>
          {p.expires_on && <Expiry on={p.expires_on} />}
        </>
      )}
    </span>
  );
}

function Row({
  p,
  pid,
  canEdit,
  linkedTo,
  onEdit,
  onDelete,
  onMove,
  onReplace,
}: {
  p: Paper;
  pid: string;
  canEdit: boolean;
  linkedTo: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onMove: () => void;
  onReplace: () => void;
}) {
  const { to } = usePerson();
  const { t, tn, date } = useI18n();
  const [open, setOpen] = useState(linkedTo);
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (linkedTo) ref.current?.scrollIntoView({ block: 'center' });
  }, [linkedTo]);
  const reading = p.files.some((f) => f.text_status === 'queued');
  return (
    <li ref={ref} className="paper-row">
      <button type="button" className="paper-head" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <Icon name="folder" size={22} />
        <span className="grow stack" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong paper-title">{p.title}</span>
          <span className="small muted">{[
              t(p.kind_name),
              p.standing ? cardDates(p, t, date) : p.dated_on ? date(p.dated_on) : null,
              tn(p.files.length, '1 file', '{n} files'),
              p.on_emergency_card && p.standing === 'active' ? t('On the emergency card') : null,
            ]
              .filter(Boolean)
              .join(' · ')}</span>
        </span>
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={18} />
      </button>
      {(p.expires_on || p.found || p.standing) && (
        <div className="paper-meta stack-sm">
          {p.standing ? <CardStanding p={p} /> : p.expires_on && <Expiry on={p.expires_on} />}
          {p.found && <span className="small paper-found">“…{p.found}…”</span>}
        </div>
      )}
      {open && (
        <div className="paper-body stack">
          <div className="paper-pages">
            {p.files.map((f) => (
              <a key={f.n} href={paperFileUrl(pid, p.id, f.n)} target="_blank" rel="noreferrer" className="paper-page" aria-label={t('Open {name}', { name: f.filename })}>
                <img src={`${paperFileUrl(pid, p.id, f.n)}/preview.png`} alt={`${p.title}, ${f.filename}`} loading="lazy" />
              </a>
            ))}
          </div>
          {p.kind === 'insurance' && <InsuranceDetailsList i={p} t={t} />}
          {p.notes && <p className="paper-notes">{p.notes}</p>}
          {p.reminder && (
            <span className="small">
              <Link to={to(`reminders?r=${p.reminder.id}`)}>
                {p.reminder.done ? t('Its reminder is done') : t('Reminder set for {date}', { date: date(p.reminder.due_on) })}
              </Link>
            </span>
          )}
          {reading && <span className="small muted">{t('Reading the words on it, so it can be searched…')}</span>}
          <div className="row-wrap" style={{ gap: 8 }}>
            {p.files.map((f) => (
              <a key={f.n} className="btn btn-sm" href={`${paperFileUrl(pid, p.id, f.n)}?download=true`} download={f.filename}>
                <Icon name="download" size={16} /> {p.files.length > 1 ? t('Download {name}', { name: f.filename }) : t('Download')}
              </a>
            ))}
            {canEdit && (
              <>
                {p.standing && p.standing !== 'expired' && (
                  <Button size="sm" icon="plus" onClick={onReplace}>
                    {t('Replace with a new card')}
                  </Button>
                )}
                <Button size="sm" variant="ghost" icon="edit" onClick={onEdit}>
                  {t('Change')}
                </Button>
                {!p.standing && (
                  <Button size="sm" variant="ghost" icon="records" onClick={onMove}>
                    {t('Move to Records to be read')}
                  </Button>
                )}
                <Button size="sm" variant="ghost" icon="trash" onClick={onDelete}>
                  {t('Delete')}
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

export default function Paperwork() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, rich, date } = useI18n();
  useDocumentTitle(`${t('Paperwork')} · ${person.name}`);
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState('all');
  const [typed, setTyped] = useState('');
  const [q, setQ] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), 250);
    return () => clearTimeout(t);
  }, [typed]);
  const data = usePaperwork(pid, kind, q);
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const [editing, setEditing] = useState<Paper | null>(null);
  const [deleting, setDeleting] = useState<Paper | null>(null);
  const [moving, setMoving] = useState<Paper | null>(null);
  const [replacing, setReplacing] = useState<Paper | null>(null);
  const adding = params.get('add') === '1';

  if (data.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (data.error) return <div className="main-inner"><ErrorState error={data.error} retry={() => data.refetch()} /></div>;
  const papers = data.data?.papers ?? [];
  const present = data.data?.present ?? [];
  const filtering = kind !== 'all' || !!q;
  const cards = papers.filter((p) => p.kind === 'insurance');
  const pastCards = cards.filter((p) => p.standing === 'expired');
  const currentCards = cards.filter((p) => p.standing !== 'expired');
  const otherPapers = papers.filter((p) => p.kind !== 'insurance');

  const changed = () => {
    qc.invalidateQueries({ queryKey: keys.paperwork(pid) });
    qc.invalidateQueries({ queryKey: keys.reminders(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
    qc.invalidateQueries({ queryKey: keys.emergency(pid) });
  };
  const add = async (b: PaperBody, files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append('files', f, f.name));
    for (const [k, v] of Object.entries(b)) if (v != null) form.append(k, String(v));
    const out = await api.upload<Paper>(`/people/${pid}/paperwork`, form);
    changed();
    toast.show(
      b.replaces
        ? t('New card added. The old one is kept in the history.')
        : out.reminder
          ? t('Added. Reminder set for {date}', { date: date(out.reminder.due_on) })
          : t('Added to paperwork'),
    );
  };
  const rows = (list: Paper[]) =>
    list.map((p) => (
      <Row
        key={p.id}
        p={p}
        pid={pid}
        canEdit={canEdit}
        linkedTo={params.get('paper') === p.id}
        onEdit={() => setEditing(p)}
        onDelete={() => setDeleting(p)}
        onMove={() => setMoving(p)}
        onReplace={() => setReplacing(p)}
      />
    ));
  const closeAdd = () => {
    const p = new URLSearchParams(params);
    p.delete('add');
    setParams(p, { replace: true });
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Paperwork')}
        sub={t("{name}'s insurance cards, letters, bills and other papers", { name: person.name })}
        actions={
          canEdit && (
            <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
              {t('Add paperwork')}
            </Button>
          )
        }
      />
      <p className="small muted">
        {t('Kept here so you can find them quickly. TabberHealth reads the words on them, on this server, only so you can search. They’re never sent to an AI and never read for lab values.')}
      </p>

      {(present.length > 0 || filtering) && (
        <div className="paper-tools stack-sm">
          <Field label={t('Search paperwork')}>
            <input className="input" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={t('A word on the card, a name, a note')} />
          </Field>
          {present.length > 1 && (
            <div className="paper-filter">
              <Segmented
                size="sm"
                label={t('Which papers')}
                value={kind}
                onChange={setKind}
                options={[{ value: 'all', label: t('All') }, ...present.map((k) => ({ value: k, label: t(PAPER_KINDS[k]) }))]}
              />
            </div>
          )}
        </div>
      )}

      {papers.length ? (
        <>
          {(cards.length > 0 || !filtering) && (
            <section className="stack-sm" aria-labelledby="paper-cards-h">
              <div className="spread">
                <h2 id="paper-cards-h" className="section-title">
                  {t('Insurance and medical cards')}
                </h2>
                {canEdit && (
                  <Button size="sm" icon="plus" onClick={() => setParams({ add: '1' })}>
                    {t('Add a card')}
                  </Button>
                )}
              </div>
              {currentCards.length > 0 ? (
                <ul className="card list" aria-label={t('Current cards')}>
                  {rows(currentCards)}
                </ul>
              ) : (
                <p className="small muted">{pastCards.length ? t('No current card. The earlier ones are below.') : t('No current card yet.')}</p>
              )}
              {pastCards.length > 0 && (
                <>
                  <h3 className="small strong">{t('Card history')}</h3>
                  <p className="small muted">{t('Cards that have ended, kept for the record. They aren’t on the emergency card.')}</p>
                  <ul className="card list" aria-label={t('Card history')}>
                    {rows(pastCards)}
                  </ul>
                </>
              )}
            </section>
          )}
          {otherPapers.length > 0 && (
            <ul className="card list" aria-label={t('Papers')}>
              {rows(otherPapers)}
            </ul>
          )}
        </>
      ) : filtering ? (
        <EmptyState title={t('Nothing matches')} icon="search">
          {q ? t('No paper has “{q}” on it, in its title or in its notes.', { q }) : t('No papers of this kind.')}
        </EmptyState>
      ) : (
        <EmptyState
          title={t('No paperwork yet')}
          icon="folder"
          action={
            canEdit ? (
              <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
                {t('Add paperwork')}
              </Button>
            ) : undefined
          }
        >
          {rich('A photo of the insurance card, front and back, a letter from a doctor, a receipt for an FSA or HSA claim. Lab reports go in {link}, where their values are read.', {
            link: <Link to={to('records')}>{t('Records')}</Link>,
          })}
        </EmptyState>
      )}

      <PaperDialog open={canEdit && adding} personName={person.name} onClose={closeAdd} onSave={add} />
      <PaperDialog open={!!replacing} replacing={replacing} personName={person.name} onClose={() => setReplacing(null)} onSave={add} />
      <PaperDialog
        open={!!editing}
        initial={editing}
        personName={person.name}
        onClose={() => setEditing(null)}
        onSave={async (b) => {
          await api.patch(`/people/${pid}/paperwork/${editing?.id}`, b);
          changed();
          toast.show(t('Saved'));
        }}
      />
      <Dialog
        open={!!moving}
        onClose={() => setMoving(null)}
        title={t('Move this to Records?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setMoving(null)}>
              {t('Cancel')}
            </Button>
            <Button
              variant="primary"
              onClick={async () => {
                try {
                  await api.post(`/people/${pid}/paperwork/${moving?.id}/to-records`);
                  changed();
                  invalidatePerson(qc, pid);
                  setMoving(null);
                  toast.show(t('Moved to Records. Reading it now.'));
                  nav(to('records'));
                } catch (e) {
                  toast.error(errorMessage(e));
                }
              }}
            >
              {t('Move to Records')}
            </Button>
          </>
        }
      >
        <p className="muted">
          {t('For a lab report added here by mistake. In Records, TabberHealth reads its values for you to check, as it does with every report. It leaves Paperwork.')}
        </p>
      </Dialog>
      <Dialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title={t('Delete this paper?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              {t('Keep it')}
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api.del(`/people/${pid}/paperwork/${deleting?.id}`);
                  changed();
                  toast.show(t('Deleted'));
                } catch (e) {
                  toast.error(errorMessage(e));
                }
                setDeleting(null);
              }}
            >
              {t('Delete')}
            </Button>
          </>
        }
      >
        {deleting && (
          <p className="muted">
            {deleting.reminder && !deleting.reminder.done
              ? deleting.files.length > 1
                ? t('“{title}” and its files, and its reminder, will be deleted. This can’t be undone.', { title: deleting.title })
                : t('“{title}” and its file, and its reminder, will be deleted. This can’t be undone.', { title: deleting.title })
              : deleting.files.length > 1
                ? t('“{title}” and its files will be deleted. This can’t be undone.', { title: deleting.title })
                : t('“{title}” and its file will be deleted. This can’t be undone.', { title: deleting.title })}
            {deleting.standing && ` ${t('Only delete a card added by mistake. A card that has ended is worth keeping in the history.')}`}
          </p>
        )}
      </Dialog>
    </div>
  );
}
