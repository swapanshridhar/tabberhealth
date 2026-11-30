import { useId, useMemo, useRef, useState } from 'react';
import { useCatalog } from '@/api/hooks';
import type { CatalogAnalyte } from '@/api/types';
import { useI18n } from '@/lib/i18n';

/** Search the bundled catalog for the standard marker a printed name maps to. */
export function MarkerPicker({
  value,
  onChange,
  label,
  autoFocus,
}: {
  value: string | null;
  onChange: (slug: string, a: CatalogAnalyte) => void;
  label?: string;
  autoFocus?: boolean;
}) {
  const cat = useCatalog();
  const { t } = useI18n();
  const id = useId();
  const current = cat.data?.analytes.find((a) => a.slug === value);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  const matches = useMemo(() => {
    const all = cat.data?.analytes ?? [];
    const s = q.trim().toLowerCase();
    if (!s) return all.slice(0, 12);
    return all
      .map((a) => {
        const hay = `${a.name} ${a.common ?? ''} ${a.slug}`.toLowerCase();
        const score = a.name.toLowerCase().startsWith(s) ? 3 : hay.includes(s) ? 2 : s.split(/\s+/).every((w) => hay.includes(w)) ? 1 : 0;
        return { a, score };
      })
      .filter((x) => x.score > 0)
      .sort((x, y) => y.score - x.score || x.a.name.localeCompare(y.a.name))
      .slice(0, 12)
      .map((x) => x.a);
  }, [cat.data, q]);

  const systems = cat.data?.systems ?? {};
  const pick = (a: CatalogAnalyte) => {
    onChange(a.slug, a);
    setQ('');
    setOpen(false);
  };

  return (
    <div className="field marker-picker" ref={box}>
      <label className="label" htmlFor={id}>
        {label ?? t('Marker')}
      </label>
      <div style={{ position: 'relative' }}>
        <input
          id={id}
          className="input"
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={open && matches[sel] ? `${id}-${matches[sel].slug}` : undefined}
          autoFocus={autoFocus}
          placeholder={current ? `${current.name} (${current.unit})` : t('Search: ferritin, LDL, TSH…')}
          value={q}
          onFocus={() => setOpen(true)}
          onBlur={(e) => {
            if (!box.current?.contains(e.relatedTarget as Node)) setOpen(false);
          }}
          onChange={(e) => {
            setQ(e.target.value);
            setSel(0);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setOpen(true);
              setSel((s) => Math.min(matches.length - 1, s + 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setSel((s) => Math.max(0, s - 1));
            } else if (e.key === 'Enter' && open && matches[sel]) {
              e.preventDefault();
              e.stopPropagation();
              pick(matches[sel]);
            } else if (e.key === 'Escape' && open) {
              e.stopPropagation();
              setOpen(false);
            }
          }}
        />
        {open && (
          <div className="popover" id={`${id}-list`} role="listbox" style={{ top: 'calc(100% + 4px)', left: 0, right: 0 }}>
            {cat.isLoading && <div className="small muted" style={{ padding: 8 }}>{t('Loading the catalog…')}</div>}
            {!cat.isLoading && !matches.length && <div className="small muted" style={{ padding: 8 }}>{t('No marker matches “{q}”.', { q })}</div>}
            {matches.map((a, i) => (
              <button
                key={a.slug}
                id={`${id}-${a.slug}`}
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={i === sel}
                onMouseMove={() => setSel(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(a)}
              >
                <span className="grow stack" style={{ gap: 0 }}>
                  <span className="strong">{a.name}</span>
                  <span className="xs muted">
                    {a.common ? `${a.common} · ` : ''}
                    {systems[a.system] ?? a.system} · {a.unit}
                  </span>
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
