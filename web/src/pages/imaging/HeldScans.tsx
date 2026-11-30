import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, keys } from '@/api/hooks';
import type { HeldScan } from '@/api/types';
import { Avatar, Button, Icon } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { canEditRole, usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';

/**
 * Whose scan is this? Scan images whose printed name or birth date doesn't clearly fit the person they were
 * imported to. Nobody can open them until someone chooses, so a stranger's scan is never shown as theirs.
 */
export function HeldScanCard({ s }: { s: HeldScan }) {
  const { me, person } = usePerson();
  const qc = useQueryClient();
  const toast = useToast();
  const { t, tn, rich, date } = useI18n();
  const editable = me.people.filter((p) => canEditRole(p.role));
  const suggested = (s.person_hint?.suggest ?? []).map((id) => editable.find((p) => p.id === id)).filter((p) => !!p);
  const rest = editable.filter((p) => p.id !== person.id && !suggested.includes(p));
  const [other, setOther] = useState(rest[0]?.id ?? '');
  const [busy, setBusy] = useState(false);
  const reason = s.person_hint?.reason ?? 'no_name';
  const printed = s.printed_name ? `“${s.printed_name}”` : t('someone');
  const born = s.printed_birth_date ? date(s.printed_birth_date) : null;
  const name = person.name;
  const why = {
    name_differs: born
      ? t('The files are for {printed}, born {born}, which isn’t how {name}’s name is printed.', { printed, born, name })
      : t('The files are for {printed}, which isn’t how {name}’s name is printed.', { printed, name }),
    birth_differs: born
      ? t('The name fits {name}, but the birth date in the files ({born}) isn’t {name}’s.', { name, born })
      : t('The name fits {name}, but the birth date in the files isn’t {name}’s.', { name }),
    age_differs: t('The name fits {name}, but the age in the files ({age}) doesn’t fit {name}’s birth date.', { name, age: String(s.printed_age) }),
    fits_other: t('The name and birth date in the files fit someone else better than {name}.', { name }),
    several: t('{printed} could be more than one person in your family, and the files have no birth date to tell them apart.', { printed }),
    one_word: born
      ? t('The files only print {printed}, which could be anyone in your family.', { printed })
      : t('The files only print {printed} and no birth date, which could be anyone in your family.', { printed }),
    no_name: t('The files don’t carry a name or a birth date.'),
  }[reason];

  const choose = async (pid: string) => {
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/scans/${s.id}/place`, { person_id: pid });
      invalidatePerson(qc, person.id);
      invalidatePerson(qc, pid);
      qc.invalidateQueries({ queryKey: keys.me });
      const who = me.people.find((p) => p.id === pid);
      toast.show(pid === person.id ? t('Added to the scans') : who ? t('Moved to {name}’s scans', { name: who.name }) : t('Moved to their’s scans'));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="banner banner-warn whose-report" role="alert">
      <Icon name="question" />
      <div className="banner-body stack">
        <div className="stack-sm">
          <strong>{t('Whose scan is this?')}</strong>
          <span>
            {[s.modality_name ? t(s.modality_name) : s.modality_name, s.body_part, s.studied_on ? date(s.studied_on) : null].filter(Boolean).join(' · ')} ·{' '}
            {tn(s.series, '1 series', '{n} series')}, {tn(s.images, '1 image', '{n} images')}
          </span>
          <span>{why}</span>
          <span className="small">{t('Nobody can open these images until you choose.')}</span>
        </div>
        <div className="row-wrap">
          {suggested.map((p) => (
            <Button key={p.id} size="sm" variant="primary" busy={busy} onClick={() => choose(p.id)}>
              <Avatar person={p} size="sm" /> {t('It’s {name}’s', { name: p.name })}
            </Button>
          ))}
          <Button size="sm" variant={suggested.length ? 'default' : 'primary'} busy={busy} onClick={() => choose(person.id)}>
            {t('It’s {name}’s', { name: person.name })}
          </Button>
          {rest.length > 0 && (
            <span className="row" style={{ gap: 6 }}>
              <label className="sr-only" htmlFor={`held-${s.id}`}>
                {t('Someone else')}
              </label>
              <select id={`held-${s.id}`} className="select input-sm whose-report-select" value={other} onChange={(e) => setOther(e.target.value)}>
                {rest.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <Button size="sm" disabled={!other || busy} onClick={() => choose(other)}>
                {t('It’s theirs')}
              </Button>
            </span>
          )}
        </div>
        <span className="small">
          {rich('Not in the list? {link} and TabberHealth will suggest them here.', { link: <Link to="/settings">{t('Add them in Settings → People')}</Link> })}
        </span>
      </div>
    </div>
  );
}
