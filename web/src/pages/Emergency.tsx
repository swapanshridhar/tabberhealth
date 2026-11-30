import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError, cantReach, cardInsuranceUrl, errorMessage } from '@/api/client';
import { keys, useEmergency, usePaperwork } from '@/api/hooks';
import type { CardInsurance, Emergency as E } from '@/api/types';
import { Button, Chip, ErrorState, Icon, PageHeader, PageLoading, Segmented, Switch } from '@/components/ui';
import { ageFrom, daysBetween, fmtDate, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { forgetCard, keepFor, keepsCopy, saveCard, setKeepsCopy, unreachable, useOnline, useSavedCard } from '@/lib/offline';
import { usePerson } from '@/lib/person';
import { sectionOn } from '@/lib/sections';
import { useToast } from '@/lib/toast';
import { cardDates, InsuranceDetailsList } from './paperwork/Insurance';
import './Emergency.css';

type Format = 'wallet' | 'a4';
/** Where an insurance card's picture comes from: the server, or the copy kept on this device. */
type Picture = (paperId: string, n: number) => string | undefined;

const list = (xs: string[], none: string) => (xs.length ? xs.join(' · ') : none);

/** One line per card, for the wallet's little space: who insures, and the numbers a hospital asks for. */
const walletLine = (i: CardInsurance) =>
  [[i.insurer || i.title, i.plan].filter(Boolean).join(' '), i.member_id && `ID ${i.member_id}`, i.group_number && `Group ${i.group_number}`]
    .filter(Boolean)
    .join(' · ');

/** When a copy was kept on this device, in the reader's language: "today at 09:40". */
export function useSavedWhen() {
  const i = useI18n();
  return (iso: string) => {
    const d = new Date(iso);
    const days = daysBetween(d, new Date());
    const time = i.time(d);
    if (days === 0) return i.t('today at {time}', { time });
    if (days === 1) return i.t('yesterday at {time}', { time });
    return i.t('on {date} at {time}', { date: i.date(d), time });
  };
}

const ranOut = (i: CardInsurance) => {
  const d = parseDate(i.expires_on);
  return !!d && d < new Date(new Date().toDateString());
};

function Wallet({ e, updated }: { e: E; updated: Date }) {
  const age = ageFrom(e.birth_date);
  return (
    <div className="wallet-pair" aria-label="Wallet card, front and back">
      <div className="wallet wallet-front">
        <div className="wallet-top">
          <span className="wallet-tag">
            <Icon name="emergency" size={12} /> Medical information
          </span>
          {e.blood_group && (
            <span className="wallet-blood" aria-label={`Blood group ${e.blood_group}`}>
              {e.blood_group}
            </span>
          )}
        </div>
        <div className="wallet-name">{e.name}</div>
        <div className="wallet-sub">
          {e.birth_date ? `Born ${fmtDate(e.birth_date)}${age != null ? ` (${age})` : ''}` : 'Birth date not recorded'}
        </div>
        <div className="wallet-field wallet-allergy">
          <span>Allergies</span>
          <strong>{list(e.allergies.map((a) => `${a.name}${a.detail ? ` (${a.detail})` : ''}`), 'None known')}</strong>
        </div>
        <div className="wallet-field">
          <span>Conditions</span>
          <strong>{list(e.conditions.map((c) => c.name), 'None recorded')}</strong>
        </div>
      </div>
      <div className="wallet wallet-back">
        <div className="wallet-field">
          <span>Current medicines</span>
          <strong>{list(e.medications, 'None')}</strong>
        </div>
        {(e.implants ?? []).length > 0 && (
          <div className="wallet-field">
            <span>Implants</span>
            <strong>{list((e.implants ?? []).map((i) => i.name), '')}</strong>
          </div>
        )}
        <div className="wallet-field">
          <span>In an emergency call</span>
          {e.contacts.length ? (
            e.contacts.slice(0, 3).map((c) => (
              <strong key={c.id} className="wallet-contact">
                {c.name}
                {c.detail ? ` · ${c.detail}` : ''}
              </strong>
            ))
          ) : (
            <strong>Not recorded</strong>
          )}
        </div>
        {e.primary_care && (
          <div className="wallet-field">
            <span>Primary care doctor</span>
            <strong className="wallet-contact">
              {e.primary_care.name}
              {e.primary_care.phone ? ` · ${e.primary_care.phone}` : ''}
            </strong>
          </div>
        )}
        {e.insurance.length > 0 && (
          <div className="wallet-field">
            <span>Insurance</span>
            {e.insurance.slice(0, 2).map((i) => (
              <strong key={i.id} className="wallet-contact">
                {walletLine(i)}
              </strong>
            ))}
            {e.insurance.length > 2 && <strong className="wallet-contact">+{e.insurance.length - 2} more on the full page</strong>}
          </div>
        )}
        <div className="wallet-foot">Updated {fmtDate(updated)}</div>
      </div>
    </div>
  );
}

function A4({ e, picture, updated }: { e: E; picture: Picture; updated: Date }) {
  const age = ageFrom(e.birth_date);
  return (
    <article className="a4" aria-label="Emergency information, full page">
      <header className="a4-head">
        <div>
          <div className="a4-eyebrow">
            <Icon name="emergency" size={14} /> Emergency medical information
          </div>
          <h2 className="a4-name">{e.name}</h2>
          <div className="a4-sub">{e.birth_date ? `Born ${fmtDate(e.birth_date)}${age != null ? ` · age ${age}` : ''}` : 'Birth date not recorded'}</div>
        </div>
        <div className="a4-blood">
          <span>Blood group</span>
          <strong>{e.blood_group || 'Unknown'}</strong>
        </div>
      </header>
      <section className="a4-sec a4-allergy">
        <h3>Allergies</h3>
        {e.allergies.length ? (
          <ul>
            {e.allergies.map((a) => (
              <li key={a.id}>
                <strong>{a.name}</strong>
                {a.detail ? ` · ${a.detail}` : ''}
              </li>
            ))}
          </ul>
        ) : (
          <p>None known</p>
        )}
      </section>
      <div className="a4-two">
        <section className="a4-sec">
          <h3>Conditions</h3>
          {e.conditions.length ? (
            <ul>
              {e.conditions.map((c) => (
                <li key={c.id}>
                  <strong>{c.name}</strong>
                  {c.detail ? ` · ${c.detail}` : ''}
                  {c.date_from ? ` · since ${c.date_from.slice(0, 4)}` : ''}
                </li>
              ))}
            </ul>
          ) : (
            <p>None recorded</p>
          )}
        </section>
        <section className="a4-sec">
          <h3>Current medicines</h3>
          {e.medications.length ? (
            <ul>
              {e.medications.map((m, i) => (
                <li key={i}>
                  <strong>{m}</strong>
                </li>
              ))}
            </ul>
          ) : (
            <p>None</p>
          )}
        </section>
      </div>
      {(e.implants ?? []).length > 0 && (
        <section className="a4-sec">
          <h3>Implants</h3>
          <ul>
            {(e.implants ?? []).map((i) => (
              <li key={i.id}>
                <strong>{i.name}</strong>
                {i.detail ? ` · ${i.detail}` : ''}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="a4-sec">
        <h3>Emergency contacts</h3>
        {e.contacts.length ? (
          <ul>
            {e.contacts.map((c) => (
              <li key={c.id}>
                <strong>{c.name}</strong>
                {c.detail ? ` · ${c.detail}` : ''}
              </li>
            ))}
          </ul>
        ) : (
          <p>Not recorded</p>
        )}
      </section>
      {(e.primary_care || e.pharmacy) && (
        <section className="a4-sec">
          <h3>Primary care and pharmacy</h3>
          <ul>
            {e.primary_care && (
              <li>
                <strong>{e.primary_care.name}</strong>
                {[e.primary_care.practice, e.primary_care.phone].filter(Boolean).map((x) => ` · ${x}`).join('')}
              </li>
            )}
            {e.pharmacy && (
              <li>
                <strong>{e.pharmacy.name}</strong>
                {[e.pharmacy.phone, e.pharmacy.address].filter(Boolean).map((x) => ` · ${x}`).join('')}
              </li>
            )}
          </ul>
        </section>
      )}
      {e.insurance.length > 0 && (
        <section className="a4-sec">
          <h3>Insurance</h3>
          <div className="stack">
            {e.insurance.map((i) => (
              <div key={i.id} className="a4-ins" aria-label={i.title}>
                <InsuranceDetailsList i={i} />
                {(i.dated_on || i.expires_on) && <p className="small">{cardDates(i)}</p>}
                {i.pictures.some((n) => picture(i.id, n)) && (
                  <div className="a4-ins-pics">
                    {i.pictures.map((n, k) => {
                      const src = picture(i.id, n);
                      return src && <img key={n} src={src} alt={`${i.title}, picture ${k + 1} of ${i.pictures.length}`} />;
                    })}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      <footer className="a4-foot">Updated {fmtDate(updated)} from TabberHealth. Sensitive items are never printed here.</footer>
    </article>
  );
}

/** Which of the person's insurance cards in Paperwork show on this card, of those not yet ended. */
function InsuranceOnCard({ pid, name }: { pid: string; name: string }) {
  const { to } = usePerson();
  const i = useI18n();
  const { t, rich } = i;
  const papers = usePaperwork(pid, 'insurance', '');
  const qc = useQueryClient();
  const toast = useToast();
  // As ticked, until the server has it: the box changes when it's pressed, not a moment later.
  const [ticked, setTicked] = useState<Record<string, boolean>>({});
  if (papers.isLoading || papers.error) return null;
  const all = papers.data?.papers ?? [];
  const cards = all.filter((c) => c.standing !== 'expired');
  const toggle = async (id: string, on: boolean) => {
    setTicked((t) => ({ ...t, [id]: on }));
    try {
      await api.patch(`/people/${pid}/paperwork/${id}`, { on_emergency_card: on });
      await Promise.all([qc.invalidateQueries({ queryKey: keys.emergency(pid) }), qc.invalidateQueries({ queryKey: keys.paperwork(pid) })]);
      toast.show(t(on ? 'On the card' : 'Taken off the card'));
    } catch (err) {
      toast.show(errorMessage(err));
    } finally {
      setTicked(({ [id]: _, ...rest }) => rest);
    }
  };
  return (
    <section className="card card-pad stack-sm emg-insurance" aria-labelledby="emg-ins-h">
      <h2 id="emg-ins-h" className="section-title">
        {t('Insurance on the card')}
      </h2>
      {cards.length ? (
        <>
          <p className="small muted">
            {t('Its details, and on the full page its pictures. Anyone who can see {name}’s emergency card sees them, emergency-only access too.', { name })}
          </p>
          {cards.map((c) => (
            <label key={c.id} className="check">
              <input
                type="checkbox"
                checked={ticked[c.id] ?? c.on_emergency_card}
                disabled={c.id in ticked}
                onChange={(ev) => void toggle(c.id, ev.target.checked)}
              />
              <span>
                {t('Show {title}', { title: c.title })}
                {c.member_id && (
                  <span className="hint num" style={{ display: 'block' }}>
                    {t('Member ID {id}', { id: c.member_id })}
                  </span>
                )}
                {c.standing === 'upcoming' && (
                  <span className="hint" style={{ display: 'block' }}>
                    {t('Starts {date}, and shows on the card from then.', { date: i.date(c.dated_on) })}
                  </span>
                )}
              </span>
            </label>
          ))}
        </>
      ) : (
        <p className="small muted">
          {rich(all.length ? 'No current insurance card in {name}’s paperwork. {add}, with its member ID, to show it here.' : 'No insurance card in {name}’s paperwork yet. {add}, with its member ID, to show it here.', {
            name,
            add: <Link to={to('paperwork?add=1')}>{t('Add one')}</Link>,
          })}
        </p>
      )}
    </section>
  );
}

/** Cards that have ended, for anyone who can open Paperwork. They're never on the card itself. */
function CardHistory({ pid }: { pid: string }) {
  const { to } = usePerson();
  const i = useI18n();
  const { t } = i;
  const papers = usePaperwork(pid, 'insurance', '');
  const past = (papers.data?.papers ?? []).filter((c) => c.standing === 'expired');
  if (!past.length) return null;
  return (
    <section className="card card-pad stack-sm emg-insurance" aria-labelledby="emg-history-h">
      <h2 id="emg-history-h" className="section-title">
        {t('Card history')}
      </h2>
      <p className="small muted">{t('Cards that have ended, kept for the record. They aren’t on the emergency card.')}</p>
      <ul className="list">
        {past.map((c) => (
          <li key={c.id} className="stack" style={{ gap: 2, padding: '8px 0' }}>
            <span className="row-wrap" style={{ gap: 8 }}>
              <Link to={to(`paperwork?paper=${c.id}`)} className="strong">
                {c.title}
              </Link>
              <Chip tone="warn">{t('Expired {date}', { date: i.date(c.expires_on) })}</Chip>
            </span>
            {c.dated_on && (
              <span className="small muted num">
                {i.date(c.dated_on)} – {i.date(c.expires_on)}
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The switch that keeps a copy of the card on this device, or deletes it at once. */
function KeepCopy({ pid, on, onChange }: { pid: string; on: boolean; onChange: (on: boolean) => void }) {
  const toast = useToast();
  const { t } = useI18n();
  return (
    <div className="emg-keep">
      <Switch
        checked={on}
        onChange={(v) => {
          onChange(v);
          void setKeepsCopy(pid, v).then(() => toast.show(t(v ? 'A copy is kept on this device' : 'Deleted from this device')));
        }}
        label={t('Keep a copy on this device to open without a connection')}
        hint={t('Only this card, brought up to date whenever TabberHealth opens here. Signing out deletes it.')}
      />
    </div>
  );
}

/**
 * The card's page, live or from the copy kept on this device. `saved` is when that copy was made: then the
 * page says so, and the card's "Updated" is that day, never today.
 */
export function CardPage({
  e,
  name,
  picture,
  saved,
  keep,
  missingLink,
  insurance,
  back,
}: {
  e: E;
  name: string;
  picture: Picture;
  saved?: string;
  keep: ReactNode;
  missingLink?: ReactNode;
  insurance?: ReactNode;
  back?: { to: string; label: string };
}) {
  const [format, setFormat] = useState<Format>('wallet');
  const { t, lang } = useI18n();
  const when = useSavedWhen();
  const updated = saved ? new Date(saved) : new Date();
  // A copy kept on this device can outlive a card: one that has ended since is left off, as the server would.
  const card = { ...e, insurance: e.insurance.filter((i) => !ranOut(i)) };
  const missing = [
    !e.blood_group && t('blood group'),
    !e.allergies.length && t('allergies (or that there are none)'),
    !e.contacts.length && t('an emergency contact'),
  ].filter(Boolean) as string[];

  return (
    <div className={`main-inner emg-page emg-${format}`}>
      <div className="no-print stack">
        <PageHeader
          title={t('Emergency card')}
          sub={t('What a paramedic or a new doctor needs about {name}, at a glance', { name })}
          back={back}
          actions={
            <Button variant="primary" icon="print" onClick={() => window.print()}>
              {t('Print')}
            </Button>
          }
        />
        {saved && (
          <div className="banner banner-warn" role="status">
            <Icon name="info" />
            <div className="banner-body">{t('Saved on this device {when}. It may be out of date.', { when: when(saved) })}</div>
          </div>
        )}
        <div className="spread">
          <Segmented<Format>
            label={t('Format')}
            value={format}
            onChange={setFormat}
            options={[
              { value: 'wallet', label: t('Wallet size') },
              { value: 'a4', label: t('Full page') },
            ]}
          />
          <p className="small muted emg-private">
            <Icon name="lock" size={16} /> {t('Printed or saved on this device only. There is no link to it from outside the house.')}
          </p>
        </div>
        {lang !== 'en' && (
          // The card is for whoever reads it in an emergency, often in a hospital that reads English: it stays English.
          <p className="small muted">{t('The card itself stays in English, so any doctor or paramedic can read it.')}</p>
        )}
        {keep}
        {missing.length > 0 && (
          <div className="banner banner-info">
            <Icon name="info" />
            <div className="banner-body">
              {t('Add {missing} to make the card complete.', { missing: missing.join(', ') })} {missingLink}
            </div>
          </div>
        )}
      </div>

      {insurance && <div className="no-print">{insurance}</div>}

      <div className="emg-print">{format === 'wallet' ? <Wallet e={card} updated={updated} /> : <A4 e={card} picture={picture} updated={updated} />}</div>

      {format === 'wallet' && (
        <p className="small muted no-print">
          {t('Prints at credit-card size, front and back side by side. Cut along the edges, fold in the middle, and keep it with your ID. To save a PDF, choose “Save as PDF” as the printer.')}
        </p>
      )}
    </div>
  );
}

/** The card kept on this device, as the page shows it when the server can't be reached. */
export function SavedCardPage({ pid, name, onGone, back }: { pid: string; name: string; onGone: () => void; back?: { to: string; label: string } }) {
  const kept = useSavedCard(pid, true);
  useEffect(() => {
    if (kept.ready && !kept.saved) onGone();
  }, [kept.ready, kept.saved, onGone]);
  if (!kept.saved) return <div className="main-inner"><PageLoading /></div>;
  const pictures = kept.saved.pictures;
  return (
    <CardPage
      e={kept.saved.card}
      name={name || kept.saved.name}
      picture={(id, n) => pictures[`${id}/${n}`]}
      saved={kept.saved.saved_at}
      back={back}
      keep={<KeepCopy pid={pid} on onChange={(v) => !v && kept.reload()} />}
    />
  );
}

export default function Emergency() {
  const { person, me, canEdit, to } = usePerson();
  const { t } = useI18n();
  useDocumentTitle(`${t('Emergency card')} · ${person.name}`);
  const em = useEmergency(person.id);
  const [keep, setKeep] = useState(() => keepsCopy(person.id));
  useEffect(() => setKeep(keepsCopy(person.id)), [person.id]);

  // Opened online, the copy on this device is brought up to date; refused, it's deleted.
  const online = useOnline();
  useEffect(() => {
    if (!em.data || !keep || !online) return;
    const card = em.data;
    const at = em.dataUpdatedAt;
    void keepFor(me.id).then(() => saveCard(me.id, person, card, at));
    // once for each answer from the server, not each render
  }, [em.dataUpdatedAt, keep, online, me.id, person.id]);
  useEffect(() => {
    if (em.error instanceof ApiError && (em.error.status === 403 || em.error.status === 404)) void forgetCard(person.id);
  }, [em.error, person.id]);

  // No connection, or no answer from the server: the copy kept here, saying how old it is. Even with the card
  // still in memory from a moment ago, the page never shows it as if it were live.
  const noAnswer = !online || em.fetchStatus === 'paused' || unreachable(em.error);
  const [noCopy, setNoCopy] = useState(false);
  useEffect(() => setNoCopy(false), [person.id]);
  useEffect(() => {
    if (!noAnswer) setNoCopy(false); // connected again: the next time it isn't, look for a copy again
  }, [noAnswer]);
  if (noAnswer && !noCopy) return <SavedCardPage pid={person.id} name={person.name} onGone={() => setNoCopy(true)} />;
  if (em.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (!em.data || (em.error && !noAnswer)) return <div className="main-inner"><ErrorState error={em.error ?? cantReach()} retry={() => em.refetch()} /></div>;
  return (
    <CardPage
      e={em.data}
      name={person.name}
      // switched off, there's no copy here: the card as last fetched, saying when
      saved={noAnswer ? new Date(em.dataUpdatedAt).toISOString() : undefined}
      picture={(id, n) => cardInsuranceUrl(person.id, id, n)}
      keep={<KeepCopy pid={person.id} on={keep} onChange={setKeep} />}
      missingLink={canEdit && <Link to={to('profile')}>{t('Open the profile')}</Link>}
      insurance={
        sectionOn(me, 'paperwork') &&
        person.role !== 'emergency' && (
          <div className="stack">
            {canEdit && <InsuranceOnCard pid={person.id} name={person.name} />}
            <CardHistory pid={person.id} />
          </div>
        )
      }
    />
  );
}
