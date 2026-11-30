import { Link } from 'react-router-dom';
import { Icon, PageHeader, type IconName } from '@/components/ui';
import { AccountMenu } from '@/layout/Shell';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { sectionsOn } from '@/lib/sections';

const ITEMS: { sub: string; label: string; icon: IconName; hint: string }[] = [
  { sub: 'summary', label: 'Summary', icon: 'heart', hint: 'Where things stand, and what to raise with the doctor' },
  { sub: 'medicines', label: 'Medicines', icon: 'meds', hint: 'Current, past, today’s doses' },
  { sub: 'body', label: 'Body', icon: 'body', hint: 'Weight, blood pressure, journal' },
  { sub: 'visits', label: 'Visits', icon: 'visits', hint: 'Appointments and prep sheets' },
  { sub: 'doctors', label: 'Doctors', icon: 'doctors', hint: 'Who diagnosed, asked for and prescribed what' },
  { sub: 'imaging', label: 'Tests and scans', icon: 'scan', hint: 'X-rays, ECGs, other tests and what the reports say' },
  { sub: 'reminders', label: 'Reminders', icon: 'bell', hint: 'Retests and follow-ups, whenever they fall' },
  { sub: 'records', label: 'Records', icon: 'records', hint: 'Every document, inbox' },
  { sub: 'timeline', label: 'Timeline', icon: 'timeline', hint: 'Everything in date order' },
  { sub: 'profile', label: 'Profile', icon: 'profile', hint: 'Conditions, allergies, history' },
  { sub: 'emergency', label: 'Emergency card', icon: 'emergency', hint: 'Print or save' },
];

/** The phone's "More" tab: every section not in the bottom bar. */
export default function More() {
  const { person, me, to } = usePerson();
  const { t } = useI18n();
  useDocumentTitle(t('More'));
  const at = ITEMS.findIndex((i) => i.sub === 'reminders') + 1;
  const items = [...ITEMS.slice(0, at), ...sectionsOn(me), ...ITEMS.slice(at)];
  return (
    <div className="main-inner">
      <PageHeader title={t('More')} sub={t("{name}'s record", { name: person.name })} />
      <nav className="card more-list" aria-label={t('More sections')}>
        <ul className="list">
          {items.map((i) => (
            <li key={i.sub}>
              <Link to={to(i.sub)} className="list-row">
                <Icon name={i.icon} />
                <span className="grow stack" style={{ gap: 0 }}>
                  <span className="strong">{t(i.label)}</span>
                  <span className="small muted">{t(i.hint)}</span>
                </span>
                <Icon name="chevronRight" size={16} />
              </Link>
            </li>
          ))}
          <li>
            <Link to="/settings" className="list-row">
              <Icon name="settings" />
              <span className="grow strong">{t('Settings')}</span>

              <Icon name="chevronRight" size={16} />
            </Link>
          </li>
        </ul>
      </nav>
      <AccountMenu me={me} up={false} />
    </div>
  );
}
