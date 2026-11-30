import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { Me, Person, Role } from '@/api/types';
import { Button, Dialog, Field, FormError } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

/** For whoever looks after a record with no owner: offer it to the person it's about, who then decides. */
export function HandoverPanel({
  person,
  adult,
  offered,
  accounts,
  me,
}: {
  person: Person;
  adult: boolean;
  offered: { account_id: string; name: string } | null;
  accounts: { id: string; name: string; email: string }[];
  me: Me;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [to, setTo] = useState('');
  const refresh = () => qc.invalidateQueries({ queryKey: keys.access(person.id) });
  const act = async (fn: () => Promise<unknown>, done: string) => {
    try {
      await fn();
      toast.show(done);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      refresh();
    }
  };
  if (offered) {
    return (
      <div className="stack-sm">
        <span className="label">{t('Handing this record over')}</span>
        <p className="small">
          {t('Waiting for {name} to accept. Nothing changes until they do.', { name: offered.name })}{' '}
          <Button size="sm" variant="ghost" onClick={() => act(() => api.del(`/people/${person.id}/handover`), t('Offer cancelled'))}>
            {t('Cancel the offer')}
          </Button>
        </p>
      </div>
    );
  }
  const others = accounts.filter((a) => a.id !== me.id);
  return (
    <div className="stack-sm">
      <span className="label">{t('Hand this record over to {name}', { name: person.name })}</span>
      <p className="small muted">
        {adult ? `${t('{name} is 18 or older, so this may be a good time.', { name: person.name })} ` : ''}
        {t(
          '{name} needs an account here first. Once they accept, it’s their record, including everything in it now, even private entries. Your access ends unless they choose to keep it. Nothing moves on its own.',
          { name: person.name },
        )}
      </p>
      {others.length > 0 ? (
        <div className="row-wrap" style={{ gap: 8, alignItems: 'flex-end' }}>
          <Field label={t('Their account')}>
            <select className="select" value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">{t('Choose an account')}</option>
              {others.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} · {a.email}
                </option>
              ))}
            </select>
          </Field>
          <Button disabled={!to} onClick={() => act(() => api.post(`/people/${person.id}/handover`, { account_id: to }), t('Offer sent. They’ll see it when they sign in.'))}>
            {t('Offer it to them')}
          </Button>
        </div>
      ) : (
        <p className="small muted">{t('There’s no other account to offer it to yet. An admin can add one in Settings.')}</p>
      )}
    </div>
  );
}

interface Offer {
  person: string;
  people: { account_id: string; name: string; role: Role }[];
}

function AcceptDialog({ pid, from, onClose }: { pid: string; from: string | null; onClose: () => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [offer, setOffer] = useState<Offer | null>(null);
  const [keep, setKeep] = useState<Record<string, boolean>>({});
  const [sens, setSens] = useState<Record<string, boolean>>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get<Offer>(`/handovers/${pid}`).then(setOffer, setErr);
  }, [pid]);
  const finish = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: keys.me });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const accept = () =>
    finish(() =>
      api.post(`/handovers/${pid}/accept`, {
        keep: (offer?.people ?? []).filter((p) => keep[p.account_id]).map((p) => ({ account_id: p.account_id, role: 'viewer', share_sensitive: !!sens[p.account_id] })),
      }),
    );
  return (
    <Dialog
      open
      onClose={onClose}
      title={offer ? t('Take over {name}’s record?', { name: offer.person }) : t('Take over this record?')}
      description={t('{from} is offering you this record. It holds everything added so far, including private entries.', { from: from ?? t('Someone') })}
      footer={
        <>
          <Button variant="ghost" onClick={() => finish(() => api.post(`/handovers/${pid}/decline`))}>
            {t('No, thanks')}
          </Button>
          <Button variant="primary" busy={busy} onClick={accept}>
            {t('It’s mine')}
          </Button>
        </>
      }
    >
      <div className="stack-sm">
        <p>{t('Once you accept, you decide who sees it. You can change this later in Settings, and each record keeps an activity log.')}</p>
        {(offer?.people ?? []).length > 0 && <span className="label">{t('Who keeps seeing it? Anyone you leave unticked loses access.')}</span>}
        {(offer?.people ?? []).map((p) => (
          <div key={p.account_id} className="row-wrap" style={{ gap: 12 }}>
            <label className="check">
              <input type="checkbox" checked={!!keep[p.account_id]} onChange={(e) => setKeep((k) => ({ ...k, [p.account_id]: e.target.checked }))} />
              {t('{name} can still see it', { name: p.name })}
            </label>
            {keep[p.account_id] && (
              <label className="check small">
                <input type="checkbox" checked={!!sens[p.account_id]} onChange={(e) => setSens((k) => ({ ...k, [p.account_id]: e.target.checked }))} />
                {t('including private entries')}
              </label>
            )}
          </div>
        ))}
        <FormError error={err && errorMessage(err) ? err : null} />
      </div>
    </Dialog>
  );
}

/** For the person being offered a record: shown wherever they are until they answer. */
export function HandoverOffers({ me }: { me: Me }) {
  const { t } = useI18n();
  const [open, setOpen] = useState<{ pid: string; from: string | null } | null>(null);
  const offers = me.handovers ?? [];
  if (!offers.length) return null;
  return (
    <>
      {offers.map((o) => (
        <div key={o.person_id} className="banner banner-info" role="status">
          <div className="banner-body">
            {t('{from} is offering you {name}’s health record, to look after yourself.', { from: o.from ?? t('Someone'), name: o.name })}
          </div>
          <Button size="sm" onClick={() => setOpen({ pid: o.person_id, from: o.from })}>
            {t('Look at the offer')}
          </Button>
        </div>
      ))}
      {open && <AcceptDialog pid={open.pid} from={open.from} onClose={() => setOpen(null)} />}
    </>
  );
}
