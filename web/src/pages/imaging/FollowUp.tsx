import { Link } from 'react-router-dom';
import type { ImagingStudy } from '@/api/types';
import { Button } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

/** When a scan's follow-up falls, and plainly whether anything will remind anyone of it. */
export function FollowUp({ s, canEdit, to, onRemind }: { s: ImagingStudy; canEdit: boolean; to: (sub: string) => string; onRemind: () => void }) {
  const { t, date } = useI18n();
  const f = s.follow_up_status;
  if (!f) return null;
  const counted = f.due_on ? t('Follow-up around {date}, counted from the scan date.', { date: date(f.due_on) }) : '';
  const said = {
    reminder: counted,
    to_check: `${counted} ${t('A reminder is set once the report is checked.')}`,
    not_set: `${counted} ${t('No reminder is set.')}`,
    too_old: t('Follow-up would have been around {date}, over a year ago, so there’s no reminder.', { date: date(f.due_on) }),
    no_date: t('No date in this follow-up, so there’s no reminder.'),
    no_scan_date: t('This scan has no date, so its follow-up can’t be counted and there’s no reminder.'),
  }[f.state];
  const offer = canEdit && s.status === 'confirmed' && (f.state === 'not_set' || f.state === 'no_date' || f.state === 'no_scan_date');
  return (
    <div className="scan-followup row-wrap small muted">
      {said && <span>{said}</span>}
      {f.reminder && (
        <Link to={to(`reminders?r=${f.reminder.id}`)}>
          {f.reminder.done ? t('Reminder for {date} is done', { date: date(f.reminder.due_on) }) : t('Reminder set for {date}', { date: date(f.reminder.due_on) })}
        </Link>
      )}
      {offer && (
        <Button size="sm" variant="ghost" icon="bell" onClick={onRemind}>
          {t('Set a reminder')}
        </Button>
      )}
    </div>
  );
}
