import {
  forwardRef,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
  type CSSProperties,
} from 'react';
import { Link } from 'react-router-dom';
import type { Band, Flag, Person } from '@/api/types';
import { initials } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { statusInfo, toneClass } from '@/lib/status';
import { Icon, type IconName } from './Icon';

export { Icon, Logo } from './Icon';
export type { IconName } from './Icon';

// ---------------------------------------------------------------- buttons

type BtnVariant = 'default' | 'primary' | 'dark' | 'ghost' | 'link' | 'ok' | 'danger';
interface BtnProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: BtnVariant;
  size?: 'sm' | 'md' | 'lg';
  icon?: IconName;
  busy?: boolean;
  block?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button(
  { variant = 'default', size = 'md', icon, busy, block, className, children, disabled, type, ...rest },
  ref,
) {
  const cls = [
    'btn',
    variant !== 'default' && `btn-${variant}`,
    size !== 'md' && `btn-${size}`,
    block && 'btn-block',
    className,
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <button ref={ref} type={type ?? 'button'} className={cls} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? <span className="spinner" aria-hidden="true" /> : icon ? <Icon name={icon} size={18} /> : null}
      {children}
    </button>
  );
});

export function IconButton({
  icon,
  label,
  className,
  ...rest
}: { icon: IconName; label: string } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={`icon-btn ${className ?? ''}`} aria-label={label} title={label} {...rest}>
      <Icon name={icon} />
    </button>
  );
}

// ---------------------------------------------------------------- chips

export function StatusChip({
  flag,
  value,
  band,
  worded,
  className,
}: {
  flag: Flag | null | undefined;
  value?: number | null;
  band?: Pick<Band, 'low' | 'high'> | null;
  worded?: boolean;
  className?: string;
}) {
  const s = statusInfo(flag, value, band, worded);
  const { t } = useI18n();
  return (
    <span className={`chip ${toneClass(s.tone)} ${className ?? ''}`}>
      <span className="sym" aria-hidden="true">
        {s.sym}
      </span>
      {t(s.word)}
    </span>
  );
}

export function Chip({ children, tone, className }: { children: ReactNode; tone?: 'ok' | 'warn' | 'out' | 'accent' | 'outline'; className?: string }) {
  return <span className={`chip ${tone ? `chip-${tone}` : ''} ${className ?? ''}`}>{children}</span>;
}

// ---------------------------------------------------------------- avatar

export function Avatar({
  person,
  size = 'md',
  className,
}: {
  person: Pick<Person, 'name' | 'color'> & Partial<Pick<Person, 'photo_url'>>;
  size?: 'sm' | 'md' | 'lg' | 'xl';
  className?: string;
}) {
  // A photo that won't load (no connection, access just taken away) falls back to the initial.
  const [failed, setFailed] = useState<string | null>(null);
  const photo = person.photo_url && person.photo_url !== failed ? person.photo_url : null;
  return (
    <span
      className={`avatar ${size !== 'md' ? `avatar-${size}` : ''} ${className ?? ''}`}
      style={{ background: person.color }}
      aria-hidden="true"
    >
      {photo ? <img src={photo} alt="" onError={() => setFailed(photo)} /> : initials(person.name).slice(0, 1)}
    </span>
  );
}

// ---------------------------------------------------------------- loading

export function Skeleton({ w = '100%', h = 16, r, style }: { w?: number | string; h?: number | string; r?: number; style?: CSSProperties }) {
  return <span className="skel" style={{ width: w, height: h, borderRadius: r, ...style }} aria-hidden="true" />;
}

export function SkeletonCard({ lines = 3, height }: { lines?: number; height?: number }) {
  return (
    <div className="card card-pad stack-sm" aria-hidden="true" style={{ minHeight: height }}>
      <Skeleton w="40%" h={14} />
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} w={`${90 - i * 12}%`} h={12} />
      ))}
    </div>
  );
}

export function PageLoading({ label = 'Loading' }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div className="stack-lg" aria-busy="true" aria-label={t(label)}>
      <div className="stack-sm">
        <Skeleton w={120} h={14} />
        <Skeleton w={280} h={34} />
      </div>
      <div className="grid-auto">
        <SkeletonCard />
        <SkeletonCard />
        <SkeletonCard />
      </div>
      <SkeletonCard lines={5} />
    </div>
  );
}

// ---------------------------------------------------------------- states

export function EmptyState({
  title,
  children,
  action,
  icon,
  center,
  art,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  icon?: IconName;
  center?: boolean;
  art?: ReactNode;
}) {
  return (
    <div className={`empty ${center ? 'empty-center' : ''}`}>
      {art}
      {icon && (
        <span className="empty-icon" aria-hidden="true">
          <Icon name={icon} size={22} />
        </span>
      )}
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const { t } = useI18n();
  const msg = error instanceof Error ? error.message : t('Something went wrong.');
  return (
    <div className="banner banner-warn" role="alert">
      <Icon name="warn" />
      <div className="banner-body stack-sm">
        <strong>{t('Couldn’t load this.')}</strong>
        <span>{msg}</span>
      </div>
      {retry && (
        <Button size="sm" onClick={retry}>
          {t('Try again')}
        </Button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- dialog

/**
 * A native <dialog>: focus is trapped, Esc closes, the page behind is inert.
 * On phones it becomes a bottom sheet (CSS).
 */
export function Dialog({
  open,
  onClose,
  title,
  children,
  footer,
  wide,
  description,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  description?: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  // Once something is typed or chosen in it, a tap beside the dialog no longer closes it: on a phone the sheet leaves
  // a strip of page above it, and one stray tap there threw away a half-filled form, photos and all. Close, Cancel,
  // Esc and the phone's back gesture still close it; they're meant.
  const touched = useRef(false);
  const { t } = useI18n();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      touched.current = false;
      d.showModal();
    }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={`dialog ${wide ? 'dialog-wide' : ''}`}
      aria-labelledby={`${id}-t`}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onInput={() => {
        touched.current = true;
      }}
      onChange={() => {
        touched.current = true;
      }}
      onClick={(e) => {
        if (e.target === ref.current && !touched.current) onClose();
      }}
    >
      {open && (
        <>
          <div className="dialog-head">
            <div className="stack-sm">
              <h2 id={`${id}-t`}>{title}</h2>
              {description && <p className="muted small">{description}</p>}
            </div>
            <IconButton icon="close" label={t('Close')} onClick={onClose} />

          </div>
          <div className="dialog-body">{children}</div>
          {footer && <div className="dialog-foot">{footer}</div>}
        </>
      )}
    </dialog>
  );
}

// ---------------------------------------------------------------- form bits

export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={`field ${className ?? ''}`}>
      <span className="label">{label}</span>
      {children}
      {hint && !error && <span className="hint">{hint}</span>}
      {error && <span className="error-text">{error}</span>}
    </label>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
  size,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: ReactNode }[];
  label: string;
  size?: 'sm';
}) {
  return (
    <div className={`seg ${size === 'sm' ? 'seg-sm' : ''}`} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="stack" style={{ gap: 2 }}>
        <span className="strong">{label}</span>
        {hint && <span className="hint">{hint}</span>}
      </span>
    </label>
  );
}

export function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <p className="error-text" role="alert">
      {msg}
    </p>
  );
}

// ---------------------------------------------------------------- misc

export function PageHeader({
  title,
  sub,
  back,
  actions,
  eyebrow,
}: {
  title: ReactNode;
  sub?: ReactNode;
  back?: { to: string; label: string };
  actions?: ReactNode;
  eyebrow?: ReactNode;
}) {
  return (
    <header className="page-head">
      <div className="stack" style={{ gap: 4, minWidth: 0 }}>
        {back && (
          <Link to={back.to} className="back-link">
            <Icon name="chevronLeft" size={16} />
            {back.label}
          </Link>
        )}
        {eyebrow && <p className="muted small">{eyebrow}</p>}
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {actions && <div className="row-wrap">{actions}</div>}
    </header>
  );
}

export function Card({
  children,
  className,
  as: As = 'section',
  label,
  labelledBy,
}: {
  children: ReactNode;
  className?: string;
  as?: 'section' | 'div' | 'article' | 'aside';
  label?: string;
  labelledBy?: string;
}) {
  return (
    <As className={`card card-pad ${className ?? ''}`} aria-label={label} aria-labelledby={labelledBy}>
      {children}
    </As>
  );
}

export function SectionHead({ title, children, id }: { title: ReactNode; children?: ReactNode; id?: string }) {
  return (
    <div className="section-head">
      <h2 id={id}>{title}</h2>
      {children && <span className="muted small">{children}</span>}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd>{children}</kbd>;
}
