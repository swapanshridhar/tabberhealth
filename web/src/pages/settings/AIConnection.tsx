import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { AIProvider, LLMPublic, LLMTestResult, ModelCheckSaved } from '@/api/types';
import { Button, Field, Icon } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { ModelCheck } from './ModelCheck';
import './settings.css';

interface Detected {
  found: { base_url: string; models: string[] }[];
}

interface Providers {
  providers: AIProvider[];
  local_only: boolean;
}

/** True when the address is this machine or a private network, judged from
 *  the text alone. The server's answer (which resolves names) wins when known. */
export function isLocalUrl(url: string): boolean {
  try {
    const h = new URL(url).hostname.toLowerCase();
    if (!h) return true;
    if (h === 'localhost' || h.endsWith('.local') || h.endsWith('.lan') || h.endsWith('.internal') || h.endsWith('.home.arpa')) return true;
    if (!h.includes('.')) return true; // a docker service name such as "ollama"
    if (/^127\./.test(h) || /^10\./.test(h) || /^192\.168\./.test(h) || /^169\.254\./.test(h)) return true;
    const m = /^172\.(\d+)\./.exec(h);
    if (m && Number(m[1]) >= 16 && Number(m[1]) <= 31) return true;
    if (h === '::1' || h === '[::1]' || h.startsWith('[fd') || h.startsWith('[fc')) return true;
    return false;
  } catch {
    return true;
  }
}

const trimUrl = (u: string) => u.trim().replace(/\/+$/, '');

/** "Name: value" lines to a header map; null when the box is empty. */
function parseHeaders(text: string): Record<string, string> | null {
  const out: Record<string, string> = {};
  for (const line of text.split('\n')) {
    const i = line.indexOf(':');
    if (i > 0) out[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return Object.keys(out).length ? out : null;
}

/** What still works, and what doesn't, with no AI connected. */
export function WithoutAI() {
  const { t, rich } = useI18n();
  return (
    <div className="stack-sm">
      <strong>{t('Without an AI')}</strong>
      <ul className="without-ai">
        <li>
          <b>{t('Ask is off.')}</b> {t('You can’t ask questions about your records in plain words.')}
        </li>
        <li>
          <b>{t('Reports are read by built-in rules only.')}</b>{' '}
          {t('Common tests on clear reports still come in by themselves. Other tests, and photos or scans the rules can’t read, you type in yourself.')}
        </li>
        <li>{rich('{what} aren’t filled in for you.', { what: <b>{t('Lab name, doctor and report type')}</b> })}</li>
      </ul>
      <p className="small muted">{t('Everything else works: records, charts, Review, typing in values, the emergency card and backups.')}</p>
    </div>
  );
}

/**
 * Connect TabberHealth to an AI: Ollama, your own server, a cloud provider, or
 * any other OpenAI-compatible service. Shows what the chosen one needs,
 * tests it, then saves. Used by the setup wizard and by Settings → AI.
 */
export function AIConnection({
  current,
  onSaved,
  saveLabel,
  extraActions,
  autoCheck,
  slot = 'main',
}: {
  current?: LLMPublic | null;
  onSaved?: (cfg: LLMPublic) => void;
  saveLabel?: string;
  extraActions?: React.ReactNode;
  /** Start "Check this model" as soon as a Test succeeds (the setup wizard). */
  autoCheck?: boolean;
  /** "helper": the cloud AI for one-off questions; only cloud and other services are offered. */
  slot?: 'main' | 'helper';
}) {
  const { t, tn, rich } = useI18n();
  const q = slot === 'helper' ? '?slot=helper' : '';
  const qc = useQueryClient();
  const provQ = useQuery({ queryKey: keys.providers, queryFn: () => api.get<Providers>('/settings/llm/providers'), staleTime: Infinity });
  const detect = useQuery({
    queryKey: keys.detect,
    queryFn: () => api.get<Detected>('/settings/llm/detect'),
    staleTime: 60_000,
    retry: false,
  });
  const list = provQ.data?.providers ?? [];
  const localOnly = provQ.data?.local_only ?? current?.local_only ?? false;
  const found = detect.data?.found ?? [];

  const [providerId, setProviderId] = useState(current?.provider ?? '');
  const [baseUrl, setBaseUrl] = useState(current?.base_url ?? '');
  const [apiKey, setApiKey] = useState('');
  const [headersText, setHeadersText] = useState('');
  const [model, setModel] = useState(current?.model ?? '');
  const [visionModel, setVisionModel] = useState(current?.vision_model ?? '');
  const [models, setModels] = useState<string[]>([]);
  const [test, setTest] = useState<LLMTestResult | null>(null);
  const [testedFor, setTestedFor] = useState('');
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [where, setWhere] = useState<boolean | null>(null);
  const [checked, setChecked] = useState<{ for: string; result: ModelCheckSaved } | null>(null);

  const p = list.find((x) => x.id === providerId);

  useEffect(() => {
    if (current) {
      setProviderId(current.provider);
      setBaseUrl(current.base_url);
      setModel(current.model);
      setVisionModel(current.vision_model);
    }
  }, [current]);

  // Nothing saved yet and an Ollama answered: offer it first.
  useEffect(() => {
    if (slot === 'main' && !providerId && !current?.base_url && found.length) choose('ollama');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [found.length]);

  // Ask the server whether a typed address is on this network (it resolves names).
  useEffect(() => {
    setWhere(null);
    const url = trimUrl(baseUrl);
    if (!url || p?.where === 'cloud') return;
    const timer = setTimeout(() => {
      api
        .post<{ local: boolean | null }>('/settings/llm/where', { base_url: url })
        .then((r) => setWhere(r.local))
        .catch(() => setWhere(null));
    }, 500);
    return () => clearTimeout(timer);
  }, [baseUrl, p?.where]);

  const choose = (id: string) => {
    const next = list.find((x) => x.id === id);
    const mine = current && current.provider === id;
    setProviderId(id);
    setBaseUrl(mine ? current.base_url : id === 'ollama' ? (found[0]?.base_url ?? '') : (next?.base_url ?? ''));
    setModels(id === 'ollama' ? (found[0]?.models ?? []) : []);
    setModel(mine ? current.model : id === 'ollama' ? (found[0]?.models[0] ?? '') : '');
    setVisionModel(mine ? current.vision_model : '');
    setApiKey('');
    setHeadersText('');
    setTest(null);
    setError(null);
  };

  const sameAsSaved = !!current && providerId === current.provider && trimUrl(baseUrl) === trimUrl(current.base_url);
  const keyKept = sameAsSaved && !!current?.has_key;
  const needsKey = p?.key === 'required' && !apiKey && !keyKept;
  const headers = parseHeaders(headersText);

  const body = () => ({
    provider: providerId,
    base_url: trimUrl(baseUrl),
    api_key: apiKey ? apiKey : null,
    headers,
    model: model.trim(),
    vision_model: visionModel.trim(),
  });
  const sig = () => JSON.stringify(body());

  const runTest = async () => {
    setTesting(true);
    setError(null);
    setTest(null);
    try {
      const out = await api.post<LLMTestResult>(`/settings/llm/test${q}`, body());
      setTest(out);
      setTestedFor(sig());
      if (out.models?.length) setModels(out.models);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setTesting(false);
    }
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    const tested = test?.ok && test.latency_s != null && testedFor === sig();
    try {
      const cfg = await api.put<LLMPublic>(`/settings/llm${q}`, {
        ...body(),
        supports_tools: tested ? (test.supports_tools ?? null) : null,
        quirks: tested ? (test.quirks ?? {}) : {},
        check: checked?.for === sig() ? checked.result : {},
      });
      setApiKey('');
      setHeadersText('');
      qc.invalidateQueries({ queryKey: keys.settings });
      qc.invalidateQueries({ queryKey: keys.health });
      onSaved?.(cfg);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const groups = useMemo(
    () => [
      ...(slot === 'helper' ? [] : [{ label: t('On your network'), items: list.filter((x) => x.where === 'local') }]),
      { label: t('Cloud services'), items: list.filter((x) => x.where === 'cloud') },
      { label: t('Anything else'), items: list.filter((x) => x.where === 'other') },
    ],
    [list, slot, t],
  );

  const outside = p?.where === 'cloud' || (p && trimUrl(baseUrl) !== '' && where === false);
  const modelOptions = Array.from(new Set([...(model ? [model] : []), ...models]));

  return (
    <div className="stack">
      <Field label={t('Provider')} hint={localOnly ? t('This TabberHealth only allows an AI on your own network.') : undefined}>
        <select className="select" value={providerId} onChange={(e) => choose(e.target.value)} disabled={provQ.isLoading}>
          {!providerId && <option value="">{t('Choose where the AI runs')}</option>}
          {groups.map((g) => (
            <optgroup key={g.label} label={g.label}>
              {g.items.map((x) => (
                <option key={x.id} value={x.id} disabled={localOnly && x.where === 'cloud'}>
                  {x.name}
                  {x.experimental ? ` ${t('(experimental)')}` : ''}
                  {localOnly && x.where === 'cloud' ? ` ${t('(off on this server)')}` : ''}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </Field>

      {p && (p.note || p.key_url) && (
        <p className="small muted">
          {p.note}
          {p.note && p.key_url ? ' ' : ''}
          {p.key_url && (
            <a href={p.key_url} target="_blank" rel="noreferrer noopener">
              {t('Get a key from {name} ↗', { name: p.name })}
            </a>
          )}
        </p>
      )}

      {providerId === 'ollama' && (
        <>
          {detect.isLoading && (
            <p className="row muted small">
              <span className="spinner" aria-hidden="true" /> {t('Looking for Ollama on this network…')}
            </p>
          )}
          {found.map((f) => (
            <div key={f.base_url} className={`ai-found ${trimUrl(baseUrl) === f.base_url ? 'is-on' : ''}`}>
              <span className="ai-found-icon" aria-hidden="true">
                <Icon name="server" />
              </span>
              <div className="grow stack-sm" style={{ gap: 2 }}>
                <strong>{t('Ollama found')}</strong>
                <span className="small muted truncate">
                  {f.base_url} · {f.models.length ? tn(f.models.length, '{n} model', '{n} models') : t('no models pulled yet')}
                </span>
              </div>
              <Button
                size="sm"
                variant={trimUrl(baseUrl) === f.base_url ? 'ok' : 'primary'}
                onClick={() => {
                  setBaseUrl(f.base_url);
                  setModels(f.models);
                  if (!model || !f.models.includes(model)) setModel(f.models[0] ?? '');
                  setTest(null);
                }}
              >
                {trimUrl(baseUrl) === f.base_url ? t('✓ Using this') : t('Use this')}
              </Button>
            </div>
          ))}
          {!detect.isLoading && !found.length && (
            <div className="banner banner-info">
              <Icon name="info" />
              <div className="banner-body">
                {rich('No Ollama answered on the usual addresses. Enter the address of one on another computer, or start one next to TabberHealth with {cmd}.', {
                  cmd: <code className="path">docker compose --profile llm up -d</code>,
                })}
              </div>
            </div>
          )}
          {found.some((f) => f.base_url === trimUrl(baseUrl) && !f.models.length) && (
            <p className="small muted">
              {rich('Pull a model first, for example {big} (about 15 GB of memory) or {small} (about 11 GB), then press Test.', {
                big: <code className="path">ollama pull gemma4:26b-a4b-it-qat</code>,
                small: <code className="path">gemma4:12b</code>,
              })}
            </p>
          )}
        </>
      )}

      {p?.experimental && (
        <div className="banner banner-warn" role="note">
          <Icon name="warn" />
          <div className="banner-body">
            <strong>{t('Experimental, not tested with TabberHealth.')}</strong>{' '}
            {t('Use Test to see whether it answers. Some services need settings TabberHealth doesn’t have; add any headers they ask for under More options.')}
          </div>
        </div>
      )}

      {p && (
        <div className="stack">
          <div className="form-grid">
            <Field
              label={t('Address')}
              hint={
                p.where === 'cloud'
                  ? t('Filled in for {name}', { name: p.name })
                  : p.id === 'ollama'
                    ? t('Usually ends in :11434/v1')
                    : t('Ends in /v1 for most servers')
              }
            >
              <input
                className="input"
                type="url"
                inputMode="url"
                value={baseUrl}
                placeholder={p.id === 'ollama' ? 'http://192.168.1.20:11434/v1' : 'https://ai.example.com/v1'}
                onChange={(e) => {
                  setBaseUrl(e.target.value);
                  setTest(null);
                }}
                autoComplete="off"
              />
            </Field>
            {p.key !== 'none' && (
              <Field
                label={p.key === 'required' ? t('API key') : t('API key (optional)')}
                hint={
                  keyKept
                    ? t('A key is saved. Leave blank to keep it.')
                    : p.key === 'required'
                      ? t('Stored on this server and never shown again')
                      : t('Only if the server needs one')
                }
              >
                <input
                  className="input"
                  type="password"
                  value={apiKey}
                  onChange={(e) => {
                    setApiKey(e.target.value);
                    setTest(null);
                  }}
                  autoComplete="off"
                  placeholder={keyKept ? '••••••••' : p.key === 'required' ? t('Paste your key') : t('Optional')}
                />
              </Field>
            )}
            <Field label={t('Model')} hint={models.length ? undefined : t('Press Test to list the models, or type a name')}>
              {/* a list only once the server has given one: a name being typed stays in the box */}
              {models.length > 0 ? (
                <select className="select" value={model} onChange={(e) => setModel(e.target.value)}>
                  {!model && <option value="">{t('Choose a model')}</option>}
                  {modelOptions.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              ) : (
                <input className="input" value={model} placeholder={t('Model name')} onChange={(e) => setModel(e.target.value)} autoComplete="off" />
              )}
            </Field>
            <Field label={t('Model for scans and photos (optional)')} hint={t('Reads the page image instead of OCR text, if it can see images')}>
              <input className="input" value={visionModel} placeholder={t('Leave blank to skip')} onChange={(e) => setVisionModel(e.target.value)} autoComplete="off" />
            </Field>
          </div>

          {p.headers && (
            <details className="disclosure" open={!!headersText || (sameAsSaved && !!current?.header_names.length)}>
              <summary>{t('More options')}</summary>
              <Field
                label={t('Extra headers')}
                hint={
                  sameAsSaved && current?.header_names.length
                    ? t('Saved: {names}. Leave blank to keep them.', { names: current.header_names.join(', ') })
                    : t('One “Name: value” per line, for gateways that need more than a key. Stored like the key and never shown again.')
                }
              >
                <textarea
                  className="input"
                  rows={3}
                  value={headersText}
                  placeholder={'CF-Access-Client-Id: …\nCF-Access-Client-Secret: …'}
                  onChange={(e) => {
                    setHeadersText(e.target.value);
                    setTest(null);
                  }}
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
            </details>
          )}

          {outside && (
            <div className="banner banner-warn" role="note">
              <Icon name="cloud" />
              <div className="banner-body">
                <strong>{t('This address is outside your network.')}</strong>{' '}
                {t('Questions and the health values the AI looks up will be sent to it. Use a model on your own server if you want nothing to leave the house.')}
              </div>
            </div>
          )}

          {test && (
            <div className={`banner ${test.ok ? 'banner-info' : 'banner-warn'}`} role="status">
              <Icon name={test.ok ? 'check' : 'warn'} />
              <div className="banner-body stack-sm">
                <strong>{test.ok ? (test.latency_s != null ? t('Connected, and it answered') : t('Reached the server')) : t('Couldn’t connect')}</strong>
                {test.message && <span>{test.message}</span>}
                {test.ok && test.latency_s != null && (
                  <dl className="test-facts">
                    <div>
                      <dt>{t('Answered in')}</dt>
                      <dd className="num">{test.latency_s} s</dd>
                    </div>
                    {test.reply && (
                      <div>
                        <dt>{t('Reply')}</dt>
                        <dd>“{test.reply}”</dd>
                      </div>
                    )}
                    <div>
                      <dt>{t('Tool calling')}</dt>
                      <dd>{test.supports_tools ? t('Yes') : t('No, TabberHealth looks things up for it')}</dd>
                    </div>
                    <div>
                      <dt>{t('Answers in the right shape')}</dt>
                      <dd>{test.structured ? t('Yes') : t('No, it may misread some reports')}</dd>
                    </div>
                  </dl>
                )}
                {test.ok && !model && models.length > 0 && <span className="small">{t('Pick a model above, then test again.')}</span>}
              </div>
            </div>
          )}
          {test?.ok && test.latency_s != null && testedFor === sig() && (
            <ModelCheck
              key={testedFor}
              slot={slot}
              auto={autoCheck}
              body={() => ({ ...body(), supports_tools: test.supports_tools ?? null, quirks: test.quirks ?? {} })}
              onDone={(result) => setChecked(result ? { for: testedFor, result } : null)}
            />
          )}

          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}

          <div className="row-wrap">
            <Button onClick={runTest} busy={testing} disabled={!trimUrl(baseUrl) || needsKey}>
              {t('Test')}
            </Button>
            <Button variant="primary" onClick={save} busy={saving} disabled={!trimUrl(baseUrl) || !model.trim() || needsKey}>
              {saveLabel ?? t('Save')}
            </Button>
            {extraActions}
          </div>
        </div>
      )}
      {!p && extraActions && <div className="row-wrap">{extraActions}</div>}
    </div>
  );
}
