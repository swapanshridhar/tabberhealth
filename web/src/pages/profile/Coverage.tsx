import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useFromHospitals, usePaperwork } from '@/api/hooks';
import type { Coverage as CoverageKind, FromHospitals, InsuranceDetails, InsuranceExtra, Paper } from '@/api/types';
import { Button, Chip, Dialog, Field, FormError } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { cardDates } from '../paperwork/Insurance';

type Key = keyof InsuranceDetails | keyof InsuranceExtra;
const FIELDS: { key: Key; label: string; num?: boolean }[] = [
  { key: 'insurer', label: 'Insurer' },
  { key: 'plan', label: 'Plan' },
  { key: 'member_id', label: 'Member ID', num: true },
  { key: 'group_number', label: 'Group number', num: true },
  { key: 'subscriber_name', label: 'Subscriber' },
  { key: 'subscriber_id', label: 'Subscriber ID', num: true },
  { key: 'relation', label: 'Relationship to subscriber' },
  { key: 'payer_id', label: 'Payer ID', num: true },
  { key: 'rx_bin', label: 'Rx BIN', num: true },
  { key: 'rx_pcn', label: 'Rx PCN', num: true },
  { key: 'rx_group', label: 'Rx group', num: true },
  { key: 'copay_pcp', label: 'Copay: primary care' },
  { key: 'copay_specialist', label: 'Copay: specialist' },
  { key: 'copay_urgent', label: 'Copay: urgent care' },
  { key: 'copay_er', label: 'Copay: emergency room' },
  { key: 'phone', label: 'Member services', num: true },
  { key: 'provider_phone', label: 'For providers', num: true },
];
const COVERAGE: Record<CoverageKind, string> = { medical: 'Medical', dental: 'Dental', vision: 'Vision', pharmacy: 'Pharmacy' };

/**
 * A person's insurance and medical cards: the ones in force now (several at once, medical first), and the past ones,
 * kept with their pictures. A card's details are read off its pictures on the server, by rules and never an AI, to be
 * checked here; anything can be changed in place. A new card for the same cover gives the old one an end date.
 */
export function CoverageCards({ pid, personName, canEdit }: { pid: string; personName: string; canEdit: boolean }) {
  const q = usePaperwork(pid, 'insurance', '');
  const sent = useFromHospitals(pid);
  const { t } = useI18n();
  const [adding, setAdding] = useState<{ replaces?: Paper } | null>(null);
  const cards = q.data?.papers ?? [];
  const now = cards.filter((c) => c.standing !== 'expired');
  const past = cards.filter((c) => c.standing === 'expired');
  return (
    <section className="card card-pad stack" aria-labelledby="cov-cards">
      <div className="spread">
        <h2 id="cov-cards" className="profile-h2">
          {t('Insurance cards')}
        </h2>
        {canEdit && (
          <Button size="sm" variant="ghost" icon="plus" onClick={() => setAdding({})}>
            {t('Add a card')}
          </Button>
        )}
      </div>
      {q.isLoading ? null : now.length ? (
        <div className="stack">
          {now.map((c) => (
            <CardBlock key={c.id} c={c} pid={pid} canEdit={canEdit} onReplace={() => setAdding({ replaces: c })} />
          ))}
        </div>
      ) : (
        <p className="small muted">
          {t('No card in force. Add a photo of the front and back of {name}’s insurance card: its member ID, group and the rest are read from it, for you to check.', {
            name: personName,
          })}
        </p>
      )}
      {past.length > 0 && (
        <details className="disclosure">
          <summary className="small">{t('Past cards ({n})', { n: past.length })}</summary>
          <div className="stack" style={{ marginTop: 12 }}>
            {past.map((c) => (
              <CardBlock key={c.id} c={c} pid={pid} canEdit={canEdit} />
            ))}
          </div>
        </details>
      )}
      {!!sent.data?.insurance?.length && <OnFileAtHospital pid={pid} items={sent.data.insurance} canEdit={canEdit} />}
      <AddCardDialog target={adding} pid={pid} personName={personName} current={now} onClose={() => setAdding(null)} />
    </section>
  );
}

/** Insurance a hospital has on file. Added, it becomes a card with no pictures, its details to check against the card. */
function OnFileAtHospital({ pid, items, canEdit }: { pid: string; items: FromHospitals['insurance']; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const answer = async (i: FromHospitals['insurance'][number], add: boolean) => {
    setBusy(i.ref);
    try {
      await api.post(`/people/${pid}/from-hospitals/insurance`, { ref: i.ref, answer: add ? 'add' : 'no' });
      qc.invalidateQueries({ queryKey: keys.fromHospitals(pid) });
      if (add) {
        qc.invalidateQueries({ queryKey: keys.paperwork(pid) });
        toast.show(t('Added as a card'));
      }
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="stack-sm" aria-labelledby="cov-hospital">
      <h3 id="cov-hospital" className="small strong">
        {t('On file at the hospital')}
      </h3>
      {items.map((i) => (
        <article key={i.ref} className="coverage-card stack-sm" aria-label={i.insurer}>
          <div className="spread" style={{ alignItems: 'flex-start' }}>
            <div className="stack" style={{ gap: 2, minWidth: 0 }}>
              <strong className="conn-name">{[i.insurer, i.plan].filter(Boolean).join(' · ')}</strong>
              <span className="small muted">
                {[
                  i.member_id && t('Member ID {id}', { id: i.member_id }),
                  i.group_number && t('Group {group}', { group: i.group_number }),
                  i.relation,
                  i.starts && t('from {date}', { date: date(i.starts) }),
                  i.ends && t('to {date}', { date: date(i.ends) }),
                  i.from && t('from {source}', { source: i.from }),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
            {i.have && <Chip tone="outline">{t('Already a card')}</Chip>}
          </div>
          {canEdit && (
            <div className="row-wrap" style={{ gap: 6 }}>
              {!i.have && (
                <Button size="sm" variant="primary" busy={busy === i.ref} disabled={!!busy} onClick={() => void answer(i, true)}>
                  {t('Add as a card')}
                </Button>
              )}
              <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => void answer(i, false)}>
                {i.have ? t('Dismiss') : t('Not now')}
              </Button>
            </div>
          )}
        </article>
      ))}
    </div>
  );
}

function CardBlock({ c, pid, canEdit, onReplace }: { c: Paper; pid: string; canEdit: boolean; onReplace?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t, date } = useI18n();
  const [ending, setEnding] = useState(false);
  const base = `/people/${pid}/paperwork/${c.id}`;
  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.paperwork(pid) });
    qc.invalidateQueries({ queryKey: keys.emergency(pid) });
  };
  const save = async (body: Record<string, unknown>, done = t('Saved')) => {
    try {
      await api.patch(base, body);
      toast.show(done);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const read = new Set(c.read_fields ?? []);
  const shown = FIELDS.filter((f) => c[f.key]);
  const dates = cardDates(c, t, date);
  return (
    <article className="coverage-card stack-sm" aria-label={c.title}>
      <div className="spread" style={{ alignItems: 'flex-start' }}>
        <div className="stack" style={{ gap: 2, minWidth: 0 }}>
          <strong className="conn-name">{c.title}</strong>
          <span className="small muted">{[c.coverage ? t(COVERAGE[c.coverage]) : null, dates].filter(Boolean).join(' · ')}</span>
        </div>
        <div className="row-wrap" style={{ gap: 6 }}>
          {c.standing === 'upcoming' && <Chip tone="outline">{t('Starts {date}', { date: c.dated_on ? date(c.dated_on) : '' })}</Chip>}
          {c.standing === 'active' && <Chip tone="ok">{t('In force')}</Chip>}
          {c.standing === 'expired' && <Chip tone="outline">{t('Ended')}</Chip>}
        </div>
      </div>
      {c.files.length > 0 && (
        <div className="coverage-pictures">
          {c.files.map((f) => (
            <a key={f.n} href={`/api${base}/files/${f.n}`} target="_blank" rel="noreferrer" aria-label={f.n === 0 ? t('Open the front') : f.n === 1 ? t('Open the back') : t('Open picture {n}', { n: f.n + 1 })}>
              <img src={`/api${base}/files/${f.n}/preview.png`} alt="" loading="lazy" />
            </a>
          ))}
        </div>
      )}
      {c.reading && <p className="small muted">{t('Reading the card…')}</p>}
      {canEdit ? (
        <>
          {c.details_to_check && (
            <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
              <span className="badge">{t('To check')}</span>
              <span className="small muted">
                {c.files.length ? t('Read from the card’s pictures. Check them against it, and change any here.') : t('From the hospital’s record. Check them against the card, and change any here.')}
              </span>
            </div>
          )}
          <div className="form-grid coverage-fields">
            {FIELDS.map((f) => (
              <Field key={f.key} label={t(f.label)} hint={read.has(f.key) && c.details_to_check ? (c.files.length ? t('Read from the card') : t('From the hospital')) : undefined}>
                <input
                  className={`input${f.num ? ' num' : ''}`}
                  defaultValue={(c[f.key] as string | null | undefined) ?? ''}
                  key={`${f.key}:${c[f.key] ?? ''}`}
                  placeholder={t('Not on the card')}
                  onBlur={(e) => {
                    const v = e.target.value.trim();
                    if (v !== ((c[f.key] as string | null | undefined) ?? '')) void save({ [f.key]: v || null });
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                  }}
                />
              </Field>
            ))}
          </div>
          <div className="row-wrap" style={{ gap: 8 }}>
            {c.details_to_check && (
              <Button size="sm" variant="ok" icon="check" onClick={() => save({ checked: true }, t('Checked'))}>
                {t('These look right')}
              </Button>
            )}
            {c.standing !== 'expired' && onReplace && (
              <Button size="sm" onClick={onReplace}>
                {t('Replace with a new card')}
              </Button>
            )}
            {c.standing !== 'expired' && (
              <Button size="sm" variant="ghost" onClick={() => setEnding(true)}>
                {t('It has ended')}
              </Button>
            )}
            {c.standing === 'expired' && (
              <Button size="sm" variant="ghost" onClick={() => save({ expires_on: null }, t('Back in force'))}>
                {t('It’s still in force')}
              </Button>
            )}
          </div>
        </>
      ) : shown.length ? (
        <dl className="report-details">
          {shown.map((f) => (
            <div key={f.key}>
              <dt className="small muted">{t(f.label)}</dt>
              <dd className={f.num ? 'num' : undefined}>{c[f.key] as string}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <EndDialog open={ending} title={c.title} starts={c.dated_on} onClose={() => setEnding(false)} onSave={(on) => save({ expires_on: on }, t('Moved to past cards'))} />
    </article>
  );
}

function EndDialog({ open, title, starts, onClose, onSave }: { open: boolean; title: string; starts: string | null; onClose: () => void; onSave: (on: string) => Promise<void> }) {
  const [on, setOn] = useState(isoDay(new Date()));
  const { t } = useI18n();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t('When did {title} end?', { title })}
      description={t('It stays in the history with its pictures, under Past cards.')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button
            variant="primary"
            disabled={!on || (!!starts && on < starts)}
            onClick={async () => {
              await onSave(on);
              onClose();
            }}
          >
            {t('Save')}
          </Button>
        </>
      }
    >
      <Field label={t('Its last day')}>
        <input type="date" className="input" value={on} min={starts ?? undefined} onChange={(e) => setOn(e.target.value)} />
      </Field>
    </Dialog>
  );
}

function AddCardDialog({
  target,
  pid,
  personName,
  current,
  onClose,
}: {
  target: { replaces?: Paper } | null;
  pid: string;
  personName: string;
  current: Paper[];
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const { t } = useI18n();
  const [coverage, setCoverage] = useState<CoverageKind>('medical');
  const [front, setFront] = useState<File | null>(null);
  const [back, setBack] = useState<File | null>(null);
  const [starts, setStarts] = useState(isoDay(new Date()));
  const [replaces, setReplaces] = useState<string>('');
  const [onCard, setOnCard] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [opened, setOpened] = useState<typeof target>(null);
  if (target !== opened) {
    // a fresh dialog each time it opens, for a new card or to replace one
    setOpened(target);
    setFront(null);
    setBack(null);
    setStarts(isoDay(new Date()));
    setError(null);
    setCoverage(target?.replaces?.coverage ?? 'medical');
    setReplaces(target?.replaces?.id ?? '');
    setOnCard(target?.replaces?.on_emergency_card ?? true);
  }
  const sameCover = current.filter((c) => (c.coverage ?? 'medical') === coverage && c.standing === 'active');
  const go = async () => {
    if (!front) return;
    setBusy(true);
    setError(null);
    try {
      const f = new FormData();
      f.append('files', front);
      if (back) f.append('files', back);
      f.append('kind', 'insurance');
      f.append('title', 'Insurance card');
      f.append('coverage', coverage);
      f.append('dated_on', starts);
      f.append('on_emergency_card', String(onCard));
      if (replaces) f.append('replaces', replaces);
      await api.upload(`/people/${pid}/paperwork`, f);
      qc.invalidateQueries({ queryKey: keys.paperwork(pid) });
      qc.invalidateQueries({ queryKey: keys.emergency(pid) });
      toast.show(t('Card added. Reading it now.'));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={target?.replaces ? t('Replace with a new card') : t('Add an insurance card')}
      description={
        target?.replaces
          ? t('“{title}” stays in {name}’s history with its pictures, ending the day before this one starts.', { title: target.replaces.title, name: personName })
          : t('For {name}. Read on this server, never by an AI. You check what was read.', { name: personName })
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} disabled={!front || !starts} onClick={go}>
            {t('Add card')}
          </Button>
        </>
      }
    >
      <div className="stack">
        <div className="form-grid">
          <Field label={t('Cover')}>
            <select className="input" value={coverage} onChange={(e) => setCoverage(e.target.value as CoverageKind)}>
              {Object.entries(COVERAGE).map(([k, v]) => (
                <option key={k} value={k}>
                  {t(v)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('In force from')} hint={t('If the card prints an effective date, that’s used instead.')}>
            <input type="date" className="input" value={starts} onChange={(e) => setStarts(e.target.value)} />
          </Field>
          <Field label={t('Front of the card')}>
            <input className="input" type="file" accept="image/*,application/pdf" onChange={(e) => setFront(e.target.files?.[0] ?? null)} />
          </Field>
          <Field label={t('Back of the card')} hint={t('Optional, but the pharmacy codes and phone numbers are usually there.')}>
            <input className="input" type="file" accept="image/*,application/pdf" onChange={(e) => setBack(e.target.files?.[0] ?? null)} />
          </Field>
        </div>
        {!target?.replaces && sameCover.length > 0 && (
          <Field label={t('Does it replace a card?')} hint={t('The old one ends the day before this one starts, and stays under Past cards.')}>
            <select className="input" value={replaces} onChange={(e) => setReplaces(e.target.value)}>
              <option value="">{t('No, it’s as well as the others')}</option>
              {sameCover.map((c) => (
                <option key={c.id} value={c.id}>
                  {t('Yes, it replaces {title}', { title: c.title })}
                </option>
              ))}
            </select>
          </Field>
        )}
        <label className="row" style={{ gap: 8 }}>
          <input type="checkbox" checked={onCard} onChange={(e) => setOnCard(e.target.checked)} />
          <span className="small">{t('Show it on the emergency card')}</span>
        </label>
        <FormError error={error} />
      </div>
    </Dialog>
  );
}
