import { useEffect, useRef, useState } from 'react';
import type { Result } from '@/api/types';
import { RangeBar } from '@/components/charts/RangeBar';
import { Button, Icon, StatusChip } from '@/components/ui';
import { fmtNum, rangeText } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { trustMark } from '@/lib/status';
import { MarkerPicker } from './MarkerPicker';

export interface ResultEdit {
  analyte?: string;
  value?: number;
  unit?: string;
  collected_on?: string;
  remember_name?: boolean;
}

export const blockingIssues = (r: Result) => r.issues.filter((i) => i.code !== 'converted');
/** A value read off a page that needs a person to say which test it is. A coded record's own name needs no such thing. */
export const needsTest = (r: Result) => r.issues.some((i) => i.code === 'unmapped');

export function rangeLabel(r: Result, t: (text: string) => string = (x) => x): string {
  if (r.ref_text) return r.ref_text;
  if (r.ref_low == null && r.ref_high == null) return t('No range printed');
  return `${rangeText(r.ref_low, r.ref_high)} ${r.unit_std ?? r.unit ?? ''}`.trim();
}

export function ValueRow({
  r,
  selected,
  editing,
  readOnly,
  correctable,
  onSelect,
  onEdit,
  onCancelEdit,
  onSave,
  onConfirm,
  onReject,
  onKeep,
  onUndo,
}: {
  r: Result;
  selected: boolean;
  editing: boolean;
  readOnly: boolean;
  /** On a finished report: nothing left to confirm, but what's there can still be put right. */
  correctable?: boolean;
  onSelect: () => void;
  onEdit: () => void;
  onCancelEdit: () => void;
  onSave: (patch: ResultEdit) => void;
  onConfirm: () => void;
  onReject: () => void;
  /** Keep a test TabberHealth doesn't know under the name the report gives it. */
  onKeep?: () => void;
  onUndo?: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const { t, date } = useI18n();
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [selected]);

  const issues = r.issues;
  const blocking = blockingIssues(r);
  const unmapped = needsTest(r);
  const done = r.status === 'confirmed' || r.status === 'rejected';
  const mark = trustMark(r.status);
  const printedDiffers = r.printed_name && r.printed_name.toLowerCase() !== r.name.toLowerCase();
  const wordy = `${r.value_text ?? ''}${r.unit ?? ''}${r.ref_text ?? ''}`.length > 40; // a hospital's result can be a paragraph
  const worded = r.value == null && !!r.value_text; // "Negative": no number, so no bar to put it on

  return (
    <div
      ref={ref}
      className={`vrow ${selected ? 'is-selected' : ''} ${blocking.length && !done ? 'has-issue' : ''} is-${r.status}`}
      aria-current={selected ? 'true' : undefined}
      onClick={(e) => {
        if ((e.target as HTMLElement).closest('button, a, input, select, textarea, label')) return;
        onSelect();
      }}
    >
      <div className={`vrow-main ${wordy ? 'is-wordy' : ''}`}>
        <div className="stack" style={{ gap: 2, minWidth: 0 }}>
          <span className="vrow-name">
            {unmapped ? <em>{t('Unknown test')}</em> : r.name}
            {r.common && <span className="muted small"> · {r.common}</span>}
          </span>
          {(printedDiffers || unmapped) && r.printed_name && (
            <span className="xs muted">{t('On the report: “{name}”', { name: r.printed_name })}</span>
          )}
        </div>
        <div className="vrow-value">
          <span className="num vrow-num">
            {r.value != null ? fmtNum(r.value) : (r.value_text ?? '—')} <span className="unit">{r.unit}</span>
          </span>
          <span className="xs muted">{rangeLabel(r, t)}</span>
        </div>
      </div>

      <div className="vrow-meta row-wrap">
        <StatusChip flag={r.flag} value={r.value_std} band={{ low: r.ref_low, high: r.ref_high }} worded={worded} />
        {!worded && <RangeBar value={r.value_std} low={r.ref_low} high={r.ref_high} flag={r.flag} unit={r.unit_std} width={120} />}
        {r.value_std != null && r.unit_std && r.unit && r.unit_std !== r.unit && (
          <span className="xs muted num">
            = {fmtNum(r.value_std)} {r.unit_std}
          </span>
        )}
        {r.confidence != null && r.confidence < 0.9 && !done && <span className="xs muted">{t('Confidence {n}%', { n: Math.round(r.confidence * 100) })}</span>}
        {r.page && (
          <span className="xs muted">
            {t('Page {n}', { n: r.page })}
            {r.collected_on ? ` · ${date(r.collected_on)}` : ''}
          </span>
        )}
        {r.status !== 'pending' && (
          <span className={`xs vrow-mark mark-${r.status}`}>
            {mark.sym} {t(mark.word)}
          </span>
        )}
      </div>

      {issues.length > 0 && !done && (
        <ul className="vrow-issues">
          {issues.map((i, k) => (
            <li key={k} className={i.code === 'converted' ? 'is-info' : i.code === 'critical' ? 'is-critical' : ''}>
              <Icon name={i.code === 'converted' ? 'info' : 'warn'} size={16} />
              <span>{i.text}</span>
            </li>
          ))}
        </ul>
      )}

      {readOnly && correctable && !editing && r.status !== 'rejected' && (
        <div className="vrow-actions row-wrap">
          <Button size="sm" variant="ghost" icon="edit" onClick={onEdit}>
            {t('Edit')}
          </Button>
        </div>
      )}

      {editing && (!readOnly || correctable) ? (
        <EditForm r={r} onCancel={onCancelEdit} onSave={onSave} />
      ) : (
        !readOnly && (
          <div className="vrow-actions row-wrap">
            {unmapped && r.status === 'pending' ? (
              <>
                <Button size="sm" variant="primary" onClick={onEdit}>
                  {t('Choose which test this is')}
                </Button>
                {onKeep && (
                  <Button size="sm" variant="ghost" onClick={onKeep}>
                    {t('Keep as printed')}
                  </Button>
                )}
              </>
            ) : r.status === 'pending' || r.status === 'auto' ? (
              <Button size="sm" variant={selected ? 'primary' : 'default'} icon="check" onClick={onConfirm}>
                {r.status === 'auto' ? t('Confirm') : t('Looks right')}
              </Button>
            ) : null}
            {r.status !== 'rejected' && (
              <Button size="sm" variant="ghost" icon="edit" onClick={onEdit}>
                {t('Edit')}
              </Button>
            )}
            {!done && (
              <Button size="sm" variant="ghost" onClick={onReject}>
                {t('Not a value')}
              </Button>
            )}
            {done && onUndo && r.status === 'rejected' && (
              <Button size="sm" variant="ghost" onClick={onUndo}>
                {t('Keep it after all')}
              </Button>
            )}
          </div>
        )
      )}
    </div>
  );
}

function EditForm({ r, onCancel, onSave }: { r: Result; onCancel: () => void; onSave: (p: ResultEdit) => void }) {
  const [analyte, setAnalyte] = useState<string | null>(r.analyte);
  const [value, setValue] = useState(r.value != null ? String(r.value) : '');
  const [unit, setUnit] = useState(r.unit ?? '');
  const [date, setDate] = useState(r.collected_on ?? '');
  const [remember, setRemember] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const { t } = useI18n();

  const save = () => {
    const patch: ResultEdit = {};
    if (analyte && analyte !== r.analyte) {
      patch.analyte = analyte;
      patch.remember_name = remember;
    }
    if (value.trim() !== (r.value != null ? String(r.value) : '')) {
      const v = Number(value.replace(',', '.'));
      if (!Number.isFinite(v)) {
        setErr(t('Enter a number, like 5.4'));
        return;
      }
      patch.value = v;
    }
    if (unit.trim() !== (r.unit ?? '')) patch.unit = unit.trim();
    if (date && date !== r.collected_on) patch.collected_on = date;
    if (!Object.keys(patch).length) {
      onCancel();
      return;
    }
    onSave(patch);
  };

  return (
    <form
      className="vrow-edit"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
          onCancel();
        }
      }}
    >
      <MarkerPicker
        value={analyte}
        onChange={(s) => setAnalyte(s)}
        label={r.printed_name ? t('Which test is “{name}”?', { name: r.printed_name }) : t('Marker')}
        autoFocus={!r.analyte}
      />
      {analyte && analyte !== r.analyte && r.printed_name && (
        <label className="check small">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          {t('Remember “{name}” for next time', { name: r.printed_name })}
        </label>
      )}
      <div className="vrow-edit-grid">
        <label className="field">
          <span className="label">{t('Value')}</span>
          <input
            className="input num"
            inputMode="decimal"
            value={value}
            autoFocus={!!r.analyte}
            aria-invalid={err ? true : undefined}
            onChange={(e) => {
              setValue(e.target.value);
              setErr(null);
            }}
          />
        </label>
        <label className="field">
          <span className="label">{t('Unit')}</span>
          <input className="input" value={unit} onChange={(e) => setUnit(e.target.value)} />
        </label>
        <label className="field">
          <span className="label">{t('Collected')}</span>
          <input className="input" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
      </div>
      {err && <p className="error-text">{err}</p>}
      <div className="row-wrap">
        <Button type="submit" size="sm" variant="primary">
          {t('Save')}
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          {t('Cancel')}
        </Button>
      </div>
    </form>
  );
}
