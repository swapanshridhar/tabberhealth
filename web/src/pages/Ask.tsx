import { useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useChat, useChats } from '@/api/hooks';
import { Avatar, Button, Dialog, Icon, IconButton, Skeleton } from '@/components/ui';
import { Conversation } from '@/components/ask/Conversation';
import { useAskDocked } from '@/lib/ask';
import { parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import './Ask.css';

function when(at: string, { time, dateShort }: Pick<ReturnType<typeof useI18n>, 'time' | 'dateShort'>): string {
  const d = parseDate(at);
  if (!d) return '';
  const today = new Date();
  return d.toDateString() === today.toDateString() ? time(d) : dateShort(d);
}

export default function Ask() {
  const i18n = useI18n();
  const { t } = i18n;
  const { chatId } = useParams();
  const [params] = useSearchParams();
  const q = params.get('q');
  const { person, to } = usePerson();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const chats = useChats(person.id);
  const chat = useChat(person.id, chatId);
  const [listOpen, setListOpen] = useState(false);
  const [confirmDel, setConfirmDel] = useState<{ id: string; title: string } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [fresh, setFresh] = useState(0);
  // a chat started on this screen keeps its component when it gets an id
  const [born, setBorn] = useState<string | null>(null);
  useAskDocked();
  const title = chatId ? (chat.data?.title ?? t('Conversation')) : t('Ask');
  useDocumentTitle(chatId ? title : t('Ask'));

  const del = async () => {
    if (!confirmDel) return;
    setDeleting(true);
    try {
      await api.del(`/people/${person.id}/chats/${confirmDel.id}`);
      qc.setQueryData(keys.chats(person.id), (d: { chats: { id: string }[] } | undefined) =>
        d ? { ...d, chats: d.chats.filter((c) => c.id !== confirmDel.id) } : d,
      );
      qc.invalidateQueries({ queryKey: keys.chats(person.id) });
      toast.show(t('Conversation deleted'));
      if (confirmDel.id === chatId) nav(to('ask'), { replace: true });
      setConfirmDel(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleting(false);
    }
  };

  const list = chats.data?.chats ?? [];

  return (
    <div className="ask-page">
      <aside className={`ask-list ${listOpen ? 'is-open' : ''}`} aria-label={t('Conversations')}>
        <div className="ask-list-head">
          <h2>{t('Conversations')}</h2>
          <IconButton icon="close" label={t('Close conversations')} className="ask-list-close" onClick={() => setListOpen(false)} />
        </div>
        <Button
          variant="primary"
          icon="plus"
          block
          onClick={() => {
            setListOpen(false);
            setFresh((n) => n + 1);
            setBorn(null);
            nav(to('ask'));
          }}
        >
          {t('New conversation')}
        </Button>
        {chats.isLoading ? (
          <div className="stack-sm" style={{ marginTop: 12 }}>
            <Skeleton h={40} />
            <Skeleton h={40} />
            <Skeleton h={40} />
          </div>
        ) : list.length ? (
          <ul className="list chat-list">
            {list.map((c) => (
              <li key={c.id} className={c.id === chatId ? 'is-current' : ''}>
                <Link to={to(`ask/${c.id}`)} className="chat-link" aria-current={c.id === chatId ? 'page' : undefined} onClick={() => setListOpen(false)}>
                  <span className="truncate">{c.title}</span>
                  <span className="xs muted">{when(c.at, i18n)}</span>
                </Link>
                <button type="button" className="icon-btn chat-del" aria-label={t('Delete “{title}”', { title: c.title })} title={t('Delete')} onClick={() => setConfirmDel(c)}>
                  <Icon name="trash" size={16} />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="small muted" style={{ padding: '12px 4px' }}>
            {t('Past conversations about {name} appear here. They stay on your server and you can delete them.', { name: person.name })}
          </p>
        )}
      </aside>
      {listOpen && <div className="ask-scrim" onClick={() => setListOpen(false)} aria-hidden="true" />}

      <section className="ask-main" aria-label={title}>
        <header className="ask-head">
          <Button size="sm" className="ask-list-btn" icon="menu" onClick={() => setListOpen(true)}>
            {t('Conversations')}
          </Button>
          <h1 className="truncate">{chatId ? title : t('Ask about {name}', { name: person.name })}</h1>
          <span className="chip chip-outline ask-scope">
            <Avatar person={person} size="sm" />
            {person.name}
          </span>
        </header>
        <div className="ask-body">
          <Conversation
            key={`${person.id}-${chatId && chatId !== born ? chatId : `new-${fresh}`}`}
            chatId={chatId}
            onChatId={(id) => {
              setBorn(id);
              nav(to(`ask/${id}`), { replace: true });
            }}
            initialQuestion={chatId ? null : q}
          />
        </div>
      </section>

      <Dialog
        open={!!confirmDel}
        onClose={() => setConfirmDel(null)}
        title={t('Delete this conversation?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmDel(null)}>
              {t('Keep it')}
            </Button>
            <Button variant="danger" onClick={del} busy={deleting}>
              {t('Delete')}
            </Button>
          </>
        }
      >
        <p>
          {t('“{title}” will be removed from {name}\'s chat history. Questions you added to visits stay.', { title: confirmDel?.title ?? '', name: person.name })}
        </p>
      </Dialog>
    </div>
  );
}
