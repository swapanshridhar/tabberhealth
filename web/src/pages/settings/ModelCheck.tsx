import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '@/api/client';
import type { CheckResult, CheckStatus, CheckStep, CheckVerdict, ModelCheckSaved } from '@/api/types';
import { Button, Chip } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

// The words here stay English; they're translated where they're shown.

const STEPS: { step: CheckStep; label: string }[] = [
  { step: 'report', label: 'Reading reports' },
  { step: 'scan', label: 'Scans and photos' },
  { step: 'ask', label: 'Ask' },
];

const STATUS: Record<CheckStatus, { tone: 'ok' | 'warn' | 'out' | 'outline'; text: string }> = {
  good: { tone: 'ok', text: '✓ Good' },
  limited: { tone: 'warn', text: '◐ Works, with limits' },
  poor: { tone: 'out', text: '✕ Not good enough' },
  skipped: { tone: 'outline', text: '– Not available' },
};

export const VERDICT: Record<CheckVerdict, { tone: 'ok' | 'warn' | 'out'; title: string; text: string }> = {
  ready: { tone: 'ok', title: 'Ready', text: 'This model does what TabberHealth needs.' },
  limited: {
    tone: 'warn',
    title: 'Works, with limits',
    text: 'TabberHealth can use it. Check new reports in Review a little more carefully, or try a larger model.',
  },
  unsuitable: {
    tone: 'out',
    title: 'Not suitable',
    text: 'It doesn’t read reports reliably. Try a larger model; gemma4:12b is a good start if you have about 11 GB of memory.',
  },
};

export function verdictOf(steps: Partial<Record<CheckStep, CheckStatus>>): CheckVerdict {
  if (steps.report === 'poor') return 'unsuitable';
  if (steps.report === 'limited' || steps.ask === 'limited' || steps.ask === 'poor' || steps.scan === 'limited' || steps.scan === 'poor')
    return 'limited';
  return 'ready';
}

/**
 * "Check this model": reads made-up reports and answers a question about a
 * made-up record with the chosen AI, one step at a time, and grades it.
 * `body` is the AI settings being edited; `onDone` gets the result to save.
 */
export function ModelCheck({
  body,
  auto,
  onDone,
  slot = 'main',
}: {
  body: () => Record<string, unknown>;
  slot?: 'main' | 'helper';
  auto?: boolean;
  onDone: (saved: ModelCheckSaved | null) => void;
}) {
  const { t } = useI18n();
  const [results, setResults] = useState<Partial<Record<CheckStep, CheckResult>>>({});
  const [running, setRunning] = useState<CheckStep | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  const started = useRef(false);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const run = async () => {
    started.current = true;
    setResults({});
    setError(null);
    onDone(null);
    const got: Partial<Record<CheckStep, CheckResult>> = {};
    let quirks: Record<string, unknown> | undefined;
    try {
      for (const { step } of STEPS) {
        if (!alive.current) return;
        setRunning(step);
        const r = await api.post<CheckResult>(`/settings/llm/check${slot === 'helper' ? '?slot=helper' : ''}`, { ...body(), ...(quirks ? { quirks } : {}), step });
        quirks = r.quirks ?? quirks;
        got[step] = r;
        if (alive.current) setResults({ ...got });
      }
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
      return;
    } finally {
      if (alive.current) setRunning(null);
    }
    const steps = Object.fromEntries(Object.entries(got).map(([k, v]) => [k, v.status])) as ModelCheckSaved['steps'];
    onDone({ verdict: verdictOf(steps), at: new Date().toISOString(), steps });
  };

  useEffect(() => {
    if (auto && !started.current) void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto]);

  const done = STEPS.every(({ step }) => results[step]);
  const verdict = done ? VERDICT[verdictOf(Object.fromEntries(STEPS.map(({ step }) => [step, results[step]!.status])))] : null;

  return (
    <section className="model-check stack-sm" aria-live="polite">
      <div className="spread">
        <strong>{t('Check this model')}</strong>
        <Button size="sm" onClick={run} busy={!!running}>
          {done || error ? t('Check again') : running ? t('Checking') : t('Check')}
        </Button>
      </div>
      <p className="small muted">
        {t(
          'Reads two made-up lab reports and a made-up scan, and answers one question about a made-up record. No real data is used, so it’s safe with any provider. Takes a minute or two.',
        )}
      </p>
      {(running || Object.keys(results).length > 0) && (
        <ul className="check-steps">
          {STEPS.map(({ step, label }) => {
            const r = results[step];
            return (
              <li key={step}>
                <div className="spread">
                  <span>{t(label)}</span>
                  {r ? (
                    <Chip tone={STATUS[r.status].tone}>{t(STATUS[r.status].text)}</Chip>
                  ) : running === step ? (
                    <span className="small muted row">
                      <span className="spinner" aria-hidden="true" /> {t('Checking…')}
                    </span>
                  ) : (
                    <span className="small muted">{t('Waiting')}</span>
                  )}
                </div>
                {r && <span className="small muted">{r.summary}</span>}
              </li>
            );
          })}
        </ul>
      )}
      {verdict && (
        <div className={`banner ${verdict.tone === 'ok' ? 'banner-info' : 'banner-warn'}`} role="status">
          <div className="banner-body">
            <strong>{t(verdict.title)}.</strong> {t(verdict.text)}
          </div>
        </div>
      )}
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

/** One line for the status card: "Ready, checked 4 Nov 2026". */
export function SavedCheck({ check }: { check: ModelCheckSaved }) {
  const { t, date } = useI18n();
  const v = VERDICT[check.verdict];
  return (
    <span className="row-wrap" style={{ gap: 8 }}>
      <Chip tone={v.tone}>{t(v.title)}</Chip>
      <span className="small muted">{t('checked {date}', { date: date(check.at.slice(0, 10)) })}</span>
    </span>
  );
}
