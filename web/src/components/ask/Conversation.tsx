import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError, errorMessage } from '@/api/client';
import { keys, useChat, useSeries, useSettings, useToday } from '@/api/hooks';
import type { AskPreview, AskResponse, ChatMessage, Citation, Question, SupportKind } from '@/api/types';
import { Avatar, Button, Icon, Segmented, Skeleton } from '@/components/ui';
import { MarkerChart } from '@/components/charts/MarkerChart';
import { fmtNum } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { HelpNote } from '@/components/wellbeing/Support';
import { SendDialog, SentTo, aiName, useChatAI } from './Privacy';
import './ask.css';

const NUM = /(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(\s?%)?/g;

/** Light formatting: paragraphs, "- " lists, **bold**, and number marks. */
const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function RichText({
  text,
  unverified,
  guideline,
  yours,
  badDates = [],
}: {
  text: string;
  unverified: Set<string>;
  guideline: Set<string>;
  /** Numbers the person gave themselves: not from the record, but not suspect either. */
  yours: Set<string>;
  /** Dates in the answer that aren't in the record, marked like unverified numbers. */
  badDates?: string[];
}) {
  const { t } = useI18n();
  const blocks = text.trim().split(/\n{2,}/);
  const dateRe = badDates.length ? new RegExp(`(${badDates.map(escapeRe).join('|')})`, 'g') : null;
  const inline = (s: string, key: string): ReactNode[] =>
    dateRe
      ? s.split(dateRe).flatMap((seg, j) =>
          badDates.includes(seg) ? (
            <mark key={`${key}-d${j}`} className="num-unverified" title={t('This date isn’t in your records. Check it before relying on it.')}>
              {seg}
              <span className="sr-only"> {t('(unverified date)')}</span>
            </mark>
          ) : (
            numbers(seg, `${key}-d${j}`)
          ),
        )
      : numbers(s, key);
  const numbers = (s: string, key: string): ReactNode[] => {
    const out: ReactNode[] = [];
    s.split(/(\*\*[^*]+\*\*)/g).forEach((part, i) => {
      const bold = part.startsWith('**') && part.endsWith('**');
      const body = bold ? part.slice(2, -2) : part;
      const pieces: ReactNode[] = [];
      let last = 0;
      for (const m of body.matchAll(NUM)) {
        const raw = m[1];
        const idx = m.index ?? 0;
        if (unverified.has(raw) || guideline.has(raw) || yours.has(raw)) {
          pieces.push(body.slice(last, idx));
          pieces.push(
            unverified.has(raw) ? (
              <mark key={`${key}-${i}-${idx}`} className="num-unverified" title={t('Not found in your records. Check it before relying on it.')}>
                {m[0]}
                <span className="sr-only"> {t('(unverified)')}</span>
              </mark>
            ) : yours.has(raw) ? (
              <span key={`${key}-${i}-${idx}`} className="num-yours" title={t('You gave this number. It isn’t from your records.')}>
                {m[0]}
                <span className="sr-only"> {t('(a number you gave)')}</span>
              </span>
            ) : (
              <span key={`${key}-${i}-${idx}`} className="num-guideline" title={t('General medical guideline, not from your records')}>
                {m[0]}
                <sup aria-label={t('guideline')}> ⓘ</sup>
              </span>
            ),
          );
          last = idx + m[0].length;
        }
      }
      pieces.push(body.slice(last));
      out.push(bold ? <strong key={`${key}-${i}`}>{pieces}</strong> : <Fragment key={`${key}-${i}`}>{pieces}</Fragment>);
    });
    return out;
  };
  return (
    <>
      {blocks.map((b, bi) => {
        const lines = b.split('\n');
        if (lines.every((l) => /^\s*([-*•]|\d+\.)\s+/.test(l))) {
          const ordered = /^\s*\d+\./.test(lines[0]);
          const items = lines.map((l, li) => <li key={li}>{inline(l.replace(/^\s*([-*•]|\d+\.)\s+/, ''), `${bi}-${li}`)}</li>);
          return ordered ? <ol key={bi}>{items}</ol> : <ul key={bi}>{items}</ul>;
        }
        return (
          <p key={bi}>
            {lines.map((l, li) => (
              <Fragment key={li}>
                {li > 0 && <br />}
                {inline(l, `${bi}-${li}`)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </>
  );
}

function CitationChip({ c }: { c: Citation }) {
  const { t, date } = useI18n();
  const { person, to } = usePerson();
  const s = useSeries(person.id, c.analyte);
  const pt = s.data?.points.find((p) => p.date === c.date && Math.abs(p.value - c.value) < 1e-6) ?? s.data?.points.find((p) => p.date === c.date);
  const href = pt?.document_id ? to(`review/${pt.document_id}?result=${pt.id}`) : to(`labs/${c.analyte}`);
  return (
    <Link to={href} className="pill-link cite" title={pt?.document_id ? t('Open the source page') : t('Open this marker')}>
      <Icon name="file" size={14} />
      <span className="num">
        {c.name} {fmtNum(c.value)} {c.unit ?? ''}
      </span>
      <span className="muted">· {date(c.date)}</span>
      {c.lab && <span className="muted">· {c.lab}</span>}
    </Link>
  );
}

function InlineChart({ slug }: { slug: string }) {
  const { t } = useI18n();
  const { person, to } = usePerson();
  const s = useSeries(person.id, slug);
  if (s.isLoading) return <Skeleton h={180} />;
  if (!s.data || !s.data.points.length) return null;
  return (
    <figure className="ask-figure">
      <div className="spread">
        <strong>{s.data.name}</strong>
        <Link to={to(`labs/${slug}`)} className="small">
          {t('Open chart →')}
        </Link>
      </div>
      <MarkerChart
        pid={person.id}
        name={s.data.name}
        unit={s.data.unit}
        points={s.data.points}
        band={s.data.band}
        target={s.data.target}
        meds={s.data.medications}
        height={190}
        compact
        showLegend={false}
      />
      <figcaption className="xs muted">{t('Drawn by TabberHealth from your confirmed results, not by the AI.')}</figcaption>
    </figure>
  );
}

function CheckBadge({ m }: { m: ChatMessage }) {
  const { t, tn } = useI18n();
  const c = m.meta.check;
  if (!c) return null;
  const n = c.verified.length;
  const bad = c.unverified.length;
  const badDates = c.dates_unverified?.length ?? 0;
  if (bad || badDates) {
    const nums = bad ? tn(bad, '{n} number', '{n} numbers') : '';
    const dates = badDates ? tn(badDates, '{n} date', '{n} dates') : '';
    const parts = nums && dates ? t('{a} and {b}', { a: nums, b: dates }) : nums || dates;
    return (
      <span className="chip chip-warn" title={t('Numbers and dates the app could not find in your records are marked in the answer')}>
        ◆ {t('{parts} not found in your records, marked', { parts })}
      </span>
    );
  }
  const yours = c.yours?.length ?? 0;
  const fromYou = tn(yours, '{n} number from you, not your records', '{n} numbers from you, not your records');
  if (!n && yours)
    return (
      <span className="chip" title={t('Numbers you gave are shown as yours, not checked against your records')}>
        {fromYou}
      </span>
    );
  if (!n && !c.guideline.length) return null;
  return (
    <span className="chip chip-ok" title={t('Every number was checked against what TabberHealth looked up')}>
      ✓{' '}
      {n
        ? yours
          ? tn(n, '{n} number matches your records', '{n} numbers match your records')
          : tn(n, 'All {n} number matches your records', 'All {n} numbers match your records')
        : t('No numbers to check')}
      {!!yours && n ? `; ${fromYou}` : ''}
    </span>
  );
}

function AssistantMessage({ m, question, compact }: { m: ChatMessage; question?: string; compact?: boolean }) {
  const { t } = useI18n();
  const { person, canEdit } = usePerson();
  const toast = useToast();
  const qc = useQueryClient();
  const [added, setAdded] = useState(false);
  const unverified = useMemo(() => new Set(m.meta.check?.unverified ?? []), [m.meta.check]);
  const guideline = useMemo(() => new Set(m.meta.check?.guideline ?? []), [m.meta.check]);
  const yours = useMemo(() => new Set(m.meta.check?.yours ?? []), [m.meta.check]);
  const addQuestion = async () => {
    if (!question) return;
    setAdded(true);
    try {
      await api.post<Question>(`/people/${person.id}/questions`, { text: question, source: 'Ask' });
      qc.invalidateQueries({ queryKey: keys.questions(person.id) });
      toast.show(t('Added to visit questions'));
    } catch (e) {
      setAdded(false);
      toast.error(errorMessage(e));
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(m.content);
      toast.show(t('Copied'));
    } catch {
      toast.error(t('Couldn’t copy. Select the text instead.'));
    }
  };
  const tools = m.meta.tools ?? [];
  return (
    <article className="msg msg-bot fade-up" aria-label={t('Answer')}>
      {m.meta.support && <HelpNote kind={m.meta.support} self={person.role === 'self'} name={person.name} />}
      <div className="msg-text">
        <RichText text={m.content} unverified={unverified} guideline={guideline} yours={yours} badDates={m.meta.check?.dates_unverified} />
      </div>
      {!!m.meta.citations?.length && (
        <div className="cites" aria-label={t('Sources')}>
          {m.meta.citations.map((c, i) => (
            <CitationChip key={i} c={c} />
          ))}
        </div>
      )}
      {(m.meta.charts ?? []).slice(0, compact ? 1 : 2).map((slug) => (
        <InlineChart key={slug} slug={slug} />
      ))}
      <SentTo m={m} />
      <div className="row-wrap msg-meta">
        <CheckBadge m={m} />
        {!!m.meta.check?.guideline.length && <span className="xs muted">{t('ⓘ guideline = general medical knowledge, not from your records')}</span>}
      </div>
      {tools.length > 0 && (
        <details className="disclosure how">
          <summary>{t('How I got this')}</summary>
          <ol className="how-list">
            {tools.map((tool, i) => (
              <li key={i}>
                {tool.summary} <code>{tool.tool}</code>
              </li>
            ))}
            <li>{t('Checked every number in the answer against those results')}</li>
          </ol>
        </details>
      )}
      <div className="row-wrap msg-actions">
        {question && canEdit && (
          <Button size="sm" icon={added ? 'check' : 'plus'} onClick={addQuestion} disabled={added}>
            {added ? t('In visit questions') : t('Add to visit questions')}
          </Button>
        )}
        <Button size="sm" variant="ghost" icon="copy" onClick={copy}>
          {t('Copy')}
        </Button>
      </div>
    </article>
  );
}

export function useSuggestions(): string[] {
  const { t } = useI18n();
  const { person, me } = usePerson();
  const today = useToday(person.id);
  const self = me.people.find((p) => p.id === person.id)?.role === 'self';
  const name = person.name;
  const out: string[] = [];
  const items = today.data?.what_changed.items ?? [];
  if (today.data?.what_changed.on) out.push(self ? t('What changed in my last report?') : t("What changed in {name}'s last report?", { name }));
  for (const it of items.slice(0, 2)) {
    out.push(it.change_pct > 0 ? t('Why might {marker} be going up?', { marker: it.name }) : t('How has {marker} moved over the years?', { marker: it.name }));
  }
  const v = today.data?.visits[0];
  if (v) out.push(t('What should I ask {doctor}?', { doctor: v.provider }));
  if (out.length < 3) out.push(self ? t('Summarise my last year for a new doctor') : t("Summarise {name}'s last year for a new doctor", { name }));
  return out.slice(0, 4);
}

interface Pending {
  question: string;
  error?: string;
  notConfigured?: boolean;
}

/**
 * One conversation about one person's record. Used by the Ask page and by
 * the Ask rail; `context` says which page the question was asked from.
 */
export function Conversation({
  chatId,
  onChatId,
  context,
  contextLabel,
  initialQuestion,
  compact,
  placeholder,
  inputId,
}: {
  /** id of the question box, so ⌘J can focus it (Today's docked rail uses "q-docked") */
  inputId?: string;
  chatId?: string;
  onChatId?: (id: string) => void;
  context?: string;
  contextLabel?: string;
  initialQuestion?: string | null;
  compact?: boolean;
  placeholder?: string;
}) {
  const { t } = useI18n();
  const { person, me } = usePerson();
  const qc = useQueryClient();
  const chat = useChat(person.id, chatId);
  const settings = useSettings(me.is_admin);
  const suggestions = useSuggestions();
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [local, setLocal] = useState<ChatMessage[]>([]);
  const [help, setHelp] = useState<SupportKind | null>(null); // shown from the moment a question is sent, until its answer carries it
  const helpTurn = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const sentInitial = useRef<string | null>(null);

  // a new chat id from the server: keep the messages we already show
  useEffect(() => {
    if (chat.data) setLocal([]);
  }, [chat.data]);

  const saved = chatId ? (chat.data?.messages ?? []) : [];
  // the saved copy can arrive a moment before `local` is cleared: the same answer mustn't show twice
  const messages = [...saved, ...local.filter((m) => !saved.some((s) => s.id === m.id))];

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }, [messages.length, pending]);

  const ai = useChatAI(person.id);
  const [use, setUse] = useState<'main' | 'helper'>('main');
  const [confirming, setConfirming] = useState<{ question: string; use: 'main' | 'helper'; preview: AskPreview } | null>(null);
  const target = use === 'helper' ? ai.data?.helper : ai.data?.main;

  /** Questions to an AI outside the house wait for a look at what goes out, unless the household said not to ask. */
  const send = async (q: string) => {
    const question = q.trim();
    if (!question || (pending && !pending.error) || confirming) return;
    setHelp(null);
    const turn = ++helpTurn.current;
    void api
      .post<{ kind: SupportKind | null }>(`/people/${person.id}/chats/help`, { question })
      .then((r) => {
        if (helpTurn.current === turn) setHelp(r.kind);
      })
      .catch(() => undefined);
    const how = use;
    const needs = how === 'helper' || (!!ai.data?.main?.outside && ai.data.confirm);
    if (needs) {
      try {
        const preview = await api.post<AskPreview>(`/people/${person.id}/chats/preview`, { question, use: how });
        if (preview.confirm) {
          setConfirming({ question, use: how, preview });
          return;
        }
      } catch (e) {
        setPending({ question, error: errorMessage(e) });
        return;
      }
    }
    await deliver(question, how, false);
  };

  const deliver = async (question: string, how: 'main' | 'helper', confirmed: boolean) => {
    setDraft('');
    setUse('main'); // a one-off question is just that one
    setPending({ question });
    try {
      const out = await api.post<AskResponse>(`/people/${person.id}/chats`, {
        question,
        chat_id: chatId ?? null,
        context: context ?? null,
        use: how,
        confirmed,
      });
      setLocal((xs) => [...xs, out.question, out.message]);
      setPending(null);
      helpTurn.current++; // the answer carries the note from here
      setHelp(null);
      if (out.chat_id !== chatId) onChatId?.(out.chat_id);
      qc.invalidateQueries({ queryKey: keys.chats(person.id) });
      if (chatId) qc.invalidateQueries({ queryKey: keys.chat(person.id, chatId) });
    } catch (e) {
      if (e instanceof ApiError && e.status === 428) {
        // the household's settings changed since this page loaded: show what goes out, then send
        setPending(null);
        qc.invalidateQueries({ queryKey: keys.chatAI(person.id) });
        const preview = await api.post<AskPreview>(`/people/${person.id}/chats/preview`, { question, use: how });
        setConfirming({ question, use: how, preview });
        return;
      }
      setPending({
        question,
        error: errorMessage(e),
        notConfigured: e instanceof ApiError && e.status === 409,
      });
    }
  };

  const confirmSend = async (dontAskAgain: boolean) => {
    if (!confirming) return;
    const c = confirming;
    setConfirming(null);
    if (dontAskAgain) {
      await api.put('/settings/ai-privacy', { confirm: false }).catch(() => undefined);
      qc.invalidateQueries({ queryKey: keys.chatAI(person.id) });
      qc.invalidateQueries({ queryKey: keys.settings });
    }
    await deliver(c.question, c.use, true);
  };

  useEffect(() => {
    if (initialQuestion && sentInitial.current !== initialQuestion) {
      sentInitial.current = initialQuestion;
      void send(initialQuestion);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuestion]);

  const model = settings.data?.llm.model || messages.find((m) => m.meta.model)?.meta.model;
  const empty = !messages.length && !pending;
  const qid = inputId ?? `q-${compact ? 'rail' : 'page'}`;

  return (
    <div className={`convo ${compact ? 'convo-compact' : ''}`}>
      <div className="convo-scroll">
        <div className="scope row-wrap">
          <span className="chip chip-outline scope-chip">
            <Avatar person={person} size="sm" />
            {t('Asking about {name}', { name: person.name })}
          </span>
          {contextLabel && <span className="chip chip-accent">{t('About: {label}', { label: contextLabel })}</span>}
        </div>

        {chatId && chat.isLoading && (
          <div className="stack">
            <Skeleton h={40} w="60%" />
            <Skeleton h={120} />
          </div>
        )}

        {empty && !(chatId && chat.isLoading) && (
          <div className="convo-empty">
            <p className="muted">{t("Questions from {name}'s data. Answers cite the values they use, and every number is checked.", { name: person.name })}</p>
            <div className="suggest">
              {suggestions.map((s) => (
                <button key={s} type="button" className="suggest-btn" onClick={() => send(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) =>
          m.role === 'user' ? (
            <div key={m.id} className="msg msg-user">
              {m.content}
            </div>
          ) : (
            <AssistantMessage
              key={m.id}
              m={m}
              compact={compact}
              question={messages[i - 1]?.role === 'user' ? messages[i - 1].content : undefined}
            />
          ),
        )}

        {help && !pending && <HelpNote kind={help} self={person.role === 'self'} name={person.name} />}
        {pending && (
          <>
            <div className="msg msg-user">{pending.question}</div>
            {help && <HelpNote kind={help} self={person.role === 'self'} name={person.name} />}
            {pending.error ? (
              <div className={`banner ${pending.notConfigured ? 'banner-info' : 'banner-warn'}`} role="alert">
                <Icon name={pending.notConfigured ? 'info' : 'warn'} />
                <div className="banner-body stack-sm">
                  <span>{pending.error}</span>
                  {!help && <span className="small">{t('If something is happening now, call your local emergency number.')}</span>}
                  <div className="row-wrap">
                    {pending.notConfigured && me.is_admin ? (
                      <Link to="/settings/ai" className="btn btn-sm btn-primary">
                        {t('Connect an AI')}
                      </Link>
                    ) : pending.notConfigured ? (
                      <span className="small">{t('Ask your household admin to connect one.')}</span>
                    ) : (
                      <Button size="sm" onClick={() => send(pending.question)}>
                        {t('Try again')}
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <div className="msg msg-bot thinking" aria-live="polite">
                <span className="spinner" aria-hidden="true" />
                {t("Looking up {name}'s records…", { name: person.name })}
              </div>
            )}
          </>
        )}
        <div ref={endRef} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <label htmlFor={qid} className="sr-only">
          {t("Ask about {name}'s records", { name: person.name })}
        </label>
        <div className="composer-box">
          {ai.data?.helper && ai.data.main && (
            <div className="composer-ai">
              <Segmented
                size="sm"
                label={t('Which AI answers')}
                value={use}
                onChange={setUse}
                options={[
                  { value: 'main', label: ai.data.main.outside ? ai.data.main.provider : t('Your AI') },
                  { value: 'helper', label: t('{provider}, this question only', { provider: ai.data.helper.provider }) },
                ]}
              />
            </div>
          )}
          <textarea
            id={qid}
            ref={inputRef}
            rows={compact ? 2 : 3}
            value={draft}
            placeholder={placeholder ?? t("Ask anything about {name}'s records…", { name: person.name })}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void send(draft);
              }
            }}
          />
          <div className="spread composer-foot">
            <span className="xs muted">
              {target?.outside ? (
                <>
                  <Icon name="cloud" size={12} /> {target.provider} · {t('outside your network')} ·{' '}
                  {ai.data?.hide_identity ? t("{name}'s identity stays here", { name: person.name }) : t('names and details are sent')}
                </>
              ) : (
                <>
                  {model ? `${model} · ` : ''}
                  {t('on your network · chats are kept for {name} only', { name: person.name })}
                </>
              )}
            </span>
            <Button type="submit" variant="primary" size="sm" disabled={!draft.trim() || (!!pending && !pending.error)}>
              {use === 'helper' ? t('Ask {name}', { name: aiName(target, t) }) : t('Ask')}
            </Button>
          </div>
        </div>
      </form>
      <SendDialog
        preview={confirming?.preview ?? null}
        helper={confirming?.use === 'helper'}
        onSend={confirmSend}
        onCancel={() => setConfirming(null)}
        note={help && <HelpNote kind={help} self={person.role === 'self'} name={person.name} />}
      />
    </div>
  );
}
