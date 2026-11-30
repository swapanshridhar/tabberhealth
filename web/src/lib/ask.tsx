// The Ask bar knows the page it is on. Pages declare their context with
// useAskContext(); the shell's floating bar and rail read it.

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export interface AskPageContext {
  /** shown in the bar's chip, e.g. "LDL cholesterol" */
  label: string;
  /** sent to the API, e.g. "marker:ldl" */
  context?: string;
  placeholder?: string;
}

interface AskState {
  page: AskPageContext | null;
  setPage: (c: AskPageContext | null) => void;
  railOpen: boolean;
  /** open the rail, optionally sending a question straight away */
  open: (question?: string) => void;
  close: () => void;
  pending: string | null;
  takePending: () => string | null;
  /** whether the current page shows Ask itself (Today's docked rail, the Ask page) */
  docked: boolean;
  setDocked: (v: boolean) => void;
}

const Ctx = createContext<AskState | null>(null);

export function AskProvider({ children }: { children: ReactNode }) {
  const [page, setPage] = useState<AskPageContext | null>(null);
  const [railOpen, setRailOpen] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [docked, setDocked] = useState(false);
  // On a page that shows Ask itself (Today's docked rail) the question goes
  // there; everywhere else the rail opens.
  const open = useCallback(
    (q?: string) => {
      if (q) setPending(q);
      if (!docked) setRailOpen(true);
    },
    [docked],
  );
  const close = useCallback(() => setRailOpen(false), []);
  const takePending = useCallback(() => {
    const p = pending;
    setPending(null);
    return p;
  }, [pending]);
  const value = useMemo(
    () => ({ page, setPage, railOpen, open, close, pending, takePending, docked, setDocked }),
    [page, railOpen, open, close, pending, takePending, docked],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAsk(): AskState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAsk outside AskProvider');
  return v;
}

/** Declare what the Ask bar is about while this page is mounted. */
export function useAskContext(c: AskPageContext | null) {
  const { setPage } = useAsk();
  const key = c ? `${c.label}|${c.context ?? ''}|${c.placeholder ?? ''}` : '';
  useEffect(() => {
    setPage(c);
    return () => setPage(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, setPage]);
}

/** Pages that show Ask themselves hide the floating bar. */
export function useAskDocked() {
  const { setDocked } = useAsk();
  useEffect(() => {
    setDocked(true);
    return () => setDocked(false);
  }, [setDocked]);
}
