import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { useMe } from '@/api/hooks';
import { Button, Field } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

interface Token {
  id: string;
  name: string;
  created: string;
}

/**
 * Tokens for other AI clients (Open WebUI, an agent) to read one person's
 * record through TabberHealth's read-only MCP server. Each is shown once.
 */
export function McpTokens() {
  const { t, rich, dateTime } = useI18n();
  const me = useMe();
  const qc = useQueryClient();
  const toast = useToast();
  const people = me.data?.people ?? [];
  const [pid, setPid] = useState('');
  const [name, setName] = useState('');
  const [fresh, setFresh] = useState<{ token: string; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const who = pid || people[0]?.id || '';
  const key = ['mcp-tokens', who];
  const tokens = useQuery({ queryKey: key, queryFn: () => api.get<{ tokens: Token[] }>(`/people/${who}/mcp-tokens`), enabled: !!who });

  const create = async () => {
    setBusy(true);
    try {
      const out = await api.post<{ token: string; url: string }>(`/people/${who}/mcp-tokens?name=${encodeURIComponent(name.trim() || 'AI client')}`);
      setFresh({ token: out.token, url: new URL(out.url, location.origin).href });
      setName('');
      qc.invalidateQueries({ queryKey: key });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (tok: Token) => {
    if (!window.confirm(t('Remove “{name}”? Anything using it stops working.', { name: tok.name }))) return;
    await api.del(`/people/${who}/mcp-tokens/${tok.id}`);
    qc.invalidateQueries({ queryKey: key });
  };

  return (
    <section className="card card-pad stack">
      <div className="stack-sm">
        <h3>{t('Other AI clients')}</h3>
        <p className="small muted">
          {t(
            'Let another AI tool, such as Open WebUI or an agent, read one person’s confirmed results through TabberHealth’s read-only MCP server. Each token reads that one record and nothing else, and only for as long as you can.',
          )}
        </p>
      </div>
      <div className="form-grid">
        <Field label={t('Whose record')}>
          <select className="select" value={who} onChange={(e) => setPid(e.target.value)}>
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('Name')} hint={t('So you know which client it is')}>
          <input className="input" value={name} placeholder="Open WebUI" onChange={(e) => setName(e.target.value)} autoComplete="off" />
        </Field>
      </div>
      <div>
        <Button onClick={create} busy={busy} disabled={!who}>
          {t('Create a token')}
        </Button>
      </div>
      {fresh && (
        <div className="banner banner-info" role="status">
          <div className="banner-body stack-sm">
            <strong>{t('Copy it now: it isn’t shown again.')}</strong>
            <span className="small">
              {rich('Server address: {address}', { address: <code className="path">{fresh.url}</code> })}
            </span>
            <span className="small">
              {rich('Header: {header}', { header: <code className="path">Authorization: Bearer {fresh.token}</code> })}
            </span>
          </div>
        </div>
      )}
      {(tokens.data?.tokens.length ?? 0) > 0 && (
        <ul className="list">
          {tokens.data!.tokens.map((tok) => (
            <li key={tok.id} className="list-row">
              <span className="grow stack" style={{ gap: 0 }}>
                <span className="strong">{tok.name}</span>
                <span className="small muted">{t('Created {date}', { date: dateTime(tok.created) })}</span>
              </span>
              <Button size="sm" variant="ghost" onClick={() => remove(tok)}>
                {t('Remove')}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
