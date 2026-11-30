import type { InsuranceDetails } from '@/api/types';
import { fmtDate } from '@/lib/format';
import { translate } from '@/lib/i18n';
import './Insurance.css';

const LABELS: [keyof InsuranceDetails, string][] = [
  ['insurer', 'Insurer'],
  ['plan', 'Plan'],
  ['member_id', 'Member ID'],
  ['group_number', 'Group number'],
  ['phone', 'Phone'],
];

type Words = (text: string, vars?: Record<string, string | number>) => string;
/** English, filling in the places: for the emergency card itself, which stays in English. */
const english: Words = (text, vars) => translate('en', text, vars);

/**
 * From which date to which date a card applied, however much of that is known. In English unless given the screen's
 * words and dates (`useI18n`'s `t` and `date`): the emergency card itself stays in English.
 */
export function cardDates(
  { dated_on, expires_on }: { dated_on: string | null; expires_on: string | null },
  t: Words = english,
  date: (s: string) => string = fmtDate,
): string | null {
  if (dated_on && expires_on) return t('{from} to {to}', { from: date(dated_on), to: date(expires_on) });
  if (dated_on) return t('From {date}', { date: date(dated_on) });
  return expires_on ? t('Until {date}', { date: date(expires_on) }) : null;
}

/** The details typed in for an insurance card, those there are. */
export const insuranceLines = (i: InsuranceDetails) => LABELS.filter(([k]) => i[k]).map(([k, label]) => ({ key: k, label, value: i[k] as string }));

/** `t` translates the labels; left out, they stay in English, as on the emergency card. */
export function InsuranceDetailsList({ i, className, t = english }: { i: InsuranceDetails; className?: string; t?: Words }) {
  const lines = insuranceLines(i);
  if (!lines.length) return null;
  return (
    <dl className={`ins-details ${className ?? ''}`}>
      {lines.map((l) => (
        <div key={l.key}>
          <dt>{t(l.label)}</dt>
          <dd className={l.key === 'member_id' || l.key === 'group_number' || l.key === 'phone' ? 'num' : undefined}>{l.value}</dd>
        </div>
      ))}
    </dl>
  );
}
