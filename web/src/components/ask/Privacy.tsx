import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { keys } from '@/api/hooks';
import type { AIInfo, AskPreview, ChatAI, ChatMessage, SentMessage } from '@/api/types';
import { Button, Dialog, Icon } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';

/** Which AIs this person's questions can go to. */
export function useChatAI(pid: string) {
  return useQuery({ queryKey: keys.chatAI(pid), queryFn: () => api.get<ChatAI>(`/people/${pid}/chats/ai`), staleTime: 60_000 });
}

/** "OpenAI" for a cloud AI, "your AI" for one on the network. */
export const aiName = (ai: AIInfo | null | undefined, t: (text: string) => string) => (!ai ? t('the AI') : ai.outside ? ai.provider : t('your AI'));

/**
 * Before a question goes to an AI outside the house: what it will see, what
 * stays here, and a clear Send or Cancel. Nothing is sent until Send.
 */
export function SendDialog({
  preview,
  helper,
  onSend,
  onCancel,
  note,
}: {
  /** A help note: it doesn't wait for this choice. */
  note?: ReactNode;
  preview: AskPreview | null;
  /** Going to the one-off cloud AI: no "don't ask again", it always asks. */
  helper: boolean;
  onSend: (dontAskAgain: boolean) => void;
  onCancel: () => void;
}) {
  const { t, rich } = useI18n();
  const { me } = usePerson();
  const [dontAsk, setDontAsk] = useState(false);
  const p = preview;
  return (
    <Dialog
      open={!!p}
      onClose={onCancel}
      title={p ? t('Send this question to {provider}?', { provider: p.ai.provider }) : ''}
      description={helper ? t('Just this question. Your next one goes back to your own AI.') : undefined}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" onClick={() => onSend(dontAsk)}>
            {t('Send to {provider}', { provider: p?.ai.provider ?? '' })}
          </Button>
        </>
      }
    >
      {p && (
        <div className="stack send-preview">
          {note}
          {p.hide_identity ? (
            <div className="banner banner-info">
              <Icon name="shield" />
              <div className="banner-body">
                <strong>{t('TabberHealth hides who this is about.')}</strong>{' '}
                {t('{provider} gets the question and the values it needs to answer, not who they belong to.', { provider: p.ai.provider })}
              </div>
            </div>
          ) : (
            <div className="banner banner-warn">
              <Icon name="warn" />
              <div className="banner-body">
                <strong>{t('Names and details are included.')}</strong>{' '}
                {me.is_admin
                  ? rich('Hiding who this is about is turned off in {link}.', { link: <Link to="/settings/ai">{t('Settings → AI')}</Link> })
                  : t('Hiding who this is about is turned off.')}
              </div>
            </div>
          )}
          <div className="stack-sm">
            <span className="label">{t('What {provider} will see', { provider: p.ai.provider })}</span>
            <div className="sent-box">
              <p>
                <span className="muted small">{t('Question:')} </span>“{p.question}”
              </p>
              <p>
                <span className="muted small">{t('About:')} </span>
                {p.about}
              </p>
              <p className="small muted">
                {p.hide_identity
                  ? t('Plus the results, medicines and visits it looks up to answer, with labs and doctors as “Lab 1”, “Doctor 1”.')
                  : t('Plus the results, medicines and visits it looks up to answer.')}
              </p>
            </div>
          </div>
          <div className="stack-sm">
            <span className="label">{t('What stays here')}</span>
            <ul className="stays-list small">
              {p.withheld.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
          <p className="xs muted">
            {t(
              '{provider} still knows the account the AI key belongs to and sees the values themselves. Only an AI on your own network keeps everything at home.',
              { provider: p.ai.provider },
            )}
          </p>
          {!helper && me.is_admin && (
            <label className="check small">
              <input type="checkbox" checked={dontAsk} onChange={(e) => setDontAsk(e.target.checked)} />
              {t('Don’t ask before each question (you can turn this back on in Settings → AI)')}
            </label>
          )}
        </div>
      )}
    </Dialog>
  );
}

// English, translated where it's shown
const ROLE: Record<SentMessage['role'], string> = {
  system: 'Instructions and context',
  user: 'Question',
  assistant: 'Asked to look up',
  tool: 'TabberHealth answered with',
};

/** Under an answer from an AI outside the house: where it went, and exactly what was sent. */
export function SentTo({ m }: { m: ChatMessage }) {
  const { t } = useI18n();
  const to = m.meta.sent_to;
  if (!to) return null;
  return (
    <details className="disclosure sent-to">
      <summary>
        <Icon name="cloud" size={14} />{' '}
        {to.shielded
          ? t('Sent to {provider}, without who it’s about', { provider: to.provider })
          : t('Sent to {provider}, with names and details', { provider: to.provider })}{' '}
        · {t('What was sent')}
      </summary>
      <ol className="sent-list">
        {(m.meta.sent ?? []).map((s, i) => (
          <li key={i}>
            <span className="label">
              {t(ROLE[s.role])}
              {s.name ? `: ${s.name}` : ''}
            </span>
            {s.looked_up ? <span className="small">{s.looked_up.join(', ')}</span> : <pre className="sent-text">{s.content}</pre>}
          </li>
        ))}
      </ol>
    </details>
  );
}
