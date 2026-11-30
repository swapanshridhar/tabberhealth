import { useState, type InputHTMLAttributes } from 'react';
import { useI18n } from '@/lib/i18n';

/** A password box with a show/hide toggle. */
export function PasswordInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  const { t } = useI18n();
  return (
    <span className="pw-wrap">
      <input {...props} className={`input ${props.className ?? ''}`} type={show ? 'text' : 'password'} />
      <button type="button" className="pw-toggle" onClick={() => setShow((v) => !v)} aria-pressed={show} aria-label={show ? t('Hide password') : t('Show password')}>
        {show ? t('Hide') : t('Show')}
      </button>
    </span>
  );
}
