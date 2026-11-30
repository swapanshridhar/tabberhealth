import { useEffect, useId, useRef } from 'react';
import { Button, Field, IconButton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import './people.css';

/** The full name as printed on reports, plus the other ways labs print it
 *  ("Alex J", "EXAMPLE, ALEX J"). TabberHealth checks each report against all of
 *  them, so a relative with the same surname never matches by accident. */
export function ReportNames({
  fullName,
  onFullName,
  others,
  onOthers,
  placeholder,
  hint,
}: {
  fullName: string;
  onFullName: (v: string) => void;
  others: string[];
  onOthers: (v: string[]) => void;
  placeholder?: string;
  hint?: string;
}) {
  const id = useId();
  const { t } = useI18n();
  const rows = useRef<(HTMLInputElement | null)[]>([]);
  const added = useRef(false);
  useEffect(() => {
    if (added.current) rows.current[others.length - 1]?.focus();
    added.current = false;
  }, [others.length]);

  const set = (i: number, v: string) => onOthers(others.map((n, j) => (j === i ? v : n)));
  const add = () => {
    added.current = true;
    onOthers([...others, '']);
  };

  return (
    <div className="report-names stack-sm">
      <Field label={t('Full name as printed on reports')} hint={hint ?? t('For example “Alex Jordan Example”')}>
        <input className="input" autoComplete="name" value={fullName} placeholder={placeholder} onChange={(e) => onFullName(e.target.value)} />
      </Field>
      {others.length > 0 && (
        <div className="stack-sm" role="group" aria-labelledby={id}>
          <span className="label" id={id}>
            {t('Also printed as')}
          </span>
          {others.map((n, i) => (
            <div className="report-name-row" key={i}>
              <input
                ref={(el) => {
                  rows.current[i] = el;
                }}
                className="input"
                autoComplete="off"
                aria-label={t('Other way the name is printed, {n}', { n: i + 1 })}
                value={n}
                onChange={(e) => set(i, e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    if (n.trim()) add();
                  }
                }}
              />
              <IconButton icon="close" label={n.trim() ? t('Remove {name}', { name: n.trim() }) : t('Remove this name')} onClick={() => onOthers(others.filter((_, j) => j !== i))} />
            </div>
          ))}
        </div>
      )}
      <div className="report-names-add">
        <Button variant="link" icon="plus" onClick={add}>
          {t('Add another way it’s printed')}
        </Button>
        <span className="hint">
          {t('Labs often shorten names, like “Alex J”. Order, commas and titles like “Mr.” don’t matter. TabberHealth also remembers a new one when you say a report is yours.')}
        </span>
      </div>
    </div>
  );
}

/** Trimmed, without blanks, ready to send. */
export const cleanNames = (names: string[]) => names.map((n) => n.trim()).filter(Boolean);
