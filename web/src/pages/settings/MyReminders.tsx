import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { MyReminders as State } from '@/api/types';
import { Button, Field, Skeleton, Switch } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';

// ntfy's own rule for a topic name, checked here too so a typo is said before anything is sent.
const TOPIC = /^[-_A-Za-z0-9]{1,64}$/;
const BAD_TOPIC = 'A topic name is up to 64 letters, digits, dashes (-) and underscores (_), with no spaces.';

/** Reminders on this login's own phone: a topic on the household's ntfy server, and whose reminders go there.
 *  Someone else's need them to allow it too, in their record's sharing settings, so a switch may be on and still
 *  waiting; that's said under it. */
export function MyReminders() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: keys.myReminders, queryFn: () => api.get<State>('/me/reminders') });
  const [topic, setTopic] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tested, setTested] = useState<string | null>(null);
  const { t } = useI18n();
  useEffect(() => {
    if (q.data) setTopic(q.data.topic);
  }, [q.data?.topic]); // eslint-disable-line react-hooks/exhaustive-deps

  const valid = () => {
    if (topic.trim() && !TOPIC.test(topic.trim())) {
      setError(t(BAD_TOPIC));
      return false;
    }
    setError(null);
    return true;
  };
  const save = async () => {
    if (!valid()) return;
    setBusy(true);
    try {
      qc.setQueryData(keys.myReminders, await api.put<State>('/me/reminders/topic', { topic: topic.trim() }));
      toast.show(topic.trim() ? t('Topic saved') : t('Your own topic is off'));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const test = async () => {
    setTested(null);
    if (!valid()) return;
    try {
      const out = await api.post<{ ok: boolean }>('/me/reminders/test', { topic: topic.trim() });
      setTested(
        out.ok
          ? t('✓ Sent. It should be on your phone in a moment, if the ntfy app is subscribed to this topic.')
          : t('The ntfy server didn’t take it. Ask your household admin to check it’s running.'),
      );
    } catch (e) {
      setTested(errorMessage(e));
    }
  };
  const turn = async (pid: string, on: boolean) => {
    qc.setQueryData<State>(keys.myReminders, (d) => (d ? { ...d, people: d.people.map((p) => (p.person_id === pid ? { ...p, on } : p)) } : d));
    try {
      qc.setQueryData(keys.myReminders, await api.put<State>(`/me/reminders/people/${pid}`, { on }));
    } catch (e) {
      toast.error(errorMessage(e));
      qc.invalidateQueries({ queryKey: keys.myReminders });
    }
  };

  const d = q.data;
  return (
    <section className="card card-pad stack" aria-labelledby="my-reminders">
      <div className="stack-sm">
        <h3 id="my-reminders">{t('Reminders on your phone')}</h3>
        <p className="small muted">
          {t(
            'Medicine and check-in reminders, and a note when reports are ready, can come to your own phone through the free ntfy app, besides the household’s. Your own come without your name; anyone else’s say whose they are.',
          )}
        </p>
      </div>
      {!d ? (
        <Skeleton h={52} />
      ) : !d.server ? (
        <p className="small">
          {t(
            'Not available yet: your household has no ntfy address. Once a household admin sets one in Settings → Notifications, you can add your own topic here.',
          )}
        </p>
      ) : (
        <>
          <form
            className="stack-sm"
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            <Field
              label={t('Your ntfy topic')}
              hint={t(
                'A topic on your household’s ntfy server, {server}. Subscribe to it in the ntfy app. Anyone who knows the name can read it, so make it hard to guess. Leave it empty to stop.',
                { server: d.server },
              )}
            >
              <input
                className="input"
                value={topic}
                maxLength={64}
                placeholder={t('for example {topic}', { topic: 'sam-reminders-k7q2' })}
                autoCapitalize="off"
                autoCorrect="off"
                spellCheck={false}
                autoComplete="off"
                onChange={(e) => setTopic(e.target.value)}
              />
            </Field>
            {error && (
              <p className="error-text" role="alert">
                {error}
              </p>
            )}
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <Button type="submit" busy={busy} disabled={topic.trim() === d.topic}>
                {t('Save topic')}
              </Button>
              <Button variant="ghost" onClick={test} disabled={!topic.trim()}>
                {t('Send a test message')}
              </Button>
            </div>
            {tested && (
              <p className="small" role="status">
                {tested}
              </p>
            )}
          </form>
          {d.people.length > 0 && (
            <div className="stack-sm" role="group" aria-labelledby="send-me-theirs">
              <span className="label" id="send-me-theirs">
                {t('Send me their reminders')}
              </span>
              {!d.topic && <span className="small muted">{t('Nothing is sent until you save a topic.')}</span>}
              {d.people.map((p) => (
                <Switch
                  key={p.person_id}
                  checked={p.on}
                  onChange={(on) => void turn(p.person_id, on)}
                  label={p.own ? t('{name} (you)', { name: p.name }) : p.name}
                  hint={
                    p.own
                      ? t('Your own reminders, without your name.')
                      : p.allowed
                        ? t('Named, as the household’s are.')
                        : p.on
                          ? t('Waiting to be allowed: {name}, or whoever looks after {name}’s record, chooses under People and access.', { name: p.name })
                          : t('Named, as the household’s are, once {name}, or whoever looks after their record, allows it too.', { name: p.name })
                  }

                />
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
