// Quiet confirmations and errors. Plain words, no exclamation marks.

import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';

interface Toast {
  id: number;
  text: string;
  tone: 'default' | 'error';
  action?: { label: string; run: () => void };
}

interface ToastApi {
  show: (text: string, opts?: { tone?: Toast['tone']; action?: Toast['action']; ms?: number }) => void;
  error: (text: string) => void;
}

const Ctx = createContext<ToastApi | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const n = useRef(0);
  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const show = useCallback<ToastApi['show']>(
    (text, opts) => {
      const id = ++n.current;
      setItems((xs) => [...xs.slice(-2), { id, text, tone: opts?.tone ?? 'default', action: opts?.action }]);
      window.setTimeout(() => dismiss(id), opts?.ms ?? (opts?.action ? 6000 : 3500));
    },
    [dismiss],
  );
  const api = useMemo<ToastApi>(() => ({ show, error: (t) => show(t, { tone: 'error', ms: 6000 }) }), [show]);
  return (
    <Ctx.Provider value={api}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast${t.tone === 'error' ? ' toast-error' : ''}`}>
            <span className="grow">{t.text}</span>
            {t.action && (
              <button
                type="button"
                onClick={() => {
                  t.action?.run();
                  dismiss(t.id);
                }}
              >
                {t.action.label}
              </button>
            )}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export function useToast(): ToastApi {
  const v = useContext(Ctx);
  if (!v) throw new Error('useToast outside ToastProvider');
  return v;
}
