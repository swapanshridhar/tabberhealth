import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { keys, useProblems } from '@/api/hooks';
import type { Me, Problem } from '@/api/types';
import { Button, Chip, Icon, Skeleton } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

/**
 * Problems with the install, newest first, each with what to do. Kept in
 * TabberHealth (no health data or names in them) and resolved by themselves when
 * things work again.
 */
export function ProblemsCard({ me }: { me: Me }) {
  const { t } = useI18n();
  const q = useProblems();
  const qc = useQueryClient();
  const all = q.data?.problems ?? [];
  const open = all.filter((p) => !p.resolved_at);
  const earlier = all.filter((p) => p.resolved_at);
  const dealt = async (kind: string) => {
    await api.post(`/problems/${kind}/resolve`);
    qc.invalidateQueries({ queryKey: keys.problems });
    qc.invalidateQueries({ queryKey: keys.me });
  };
  return (
    <section className="card card-pad stack" aria-labelledby="problems-title">
      <div className="spread">
        <h3 id="problems-title">{t('Problems')}</h3>
        <a className="btn btn-sm" href="/api/diagnostics" download>
          <Icon name="file" size={16} /> {t('Download diagnostics')}
        </a>
      </div>
      {q.isLoading ? (
        <Skeleton h={60} />
      ) : open.length ? (
        <ul className="problem-list">
          {open.map((p) => (
            <ProblemRow key={p.id} p={p} me={me} onDealt={() => dealt(p.kind)} />
          ))}
        </ul>
      ) : (
        <p className="row" style={{ gap: 8 }}>
          <Chip tone="ok">✓ {t('No problems')}</Chip>
          <span className="small muted">{t('Backups, the AI, reminders and report reading are all working.')}</span>
        </p>
      )}
      {earlier.length > 0 && (
        <details className="disclosure">
          <summary>{t('Fixed in the last 30 days ({n})', { n: earlier.length })}</summary>
          <ul className="problem-list">
            {earlier.map((p) => (
              <ProblemRow key={p.id} p={p} me={me} />
            ))}
          </ul>
        </details>
      )}
      <p className="xs muted">
        {t(
          'Problems never include health data or names. The diagnostics file describes how TabberHealth is set up and what went wrong, with no names, emails, addresses or keys, so it’s safe to attach to a bug report.',
        )}
      </p>
    </section>
  );
}

function ProblemRow({ p, me, onDealt }: { p: Problem; me: Me; onDealt?: () => void }) {
  const { t, dateTime } = useI18n();
  const canOpen = p.person_id && me.people.some((x) => x.id === p.person_id);
  return (
    <li className={`problem ${p.resolved_at ? 'is-fixed' : ''}`}>
      <Icon name={p.resolved_at ? 'check' : 'warn'} size={18} />
      <div className="stack-sm grow" style={{ gap: 2 }}>
        <strong>{p.title}</strong>
        <span>{p.message}</span>
        {!p.resolved_at && <span className="small">{p.fix}</span>}
        <span className="xs muted">
          {p.count > 1 ? t('{n} times, last {when}', { n: p.count, when: dateTime(p.last_at) }) : dateTime(p.last_at)}
          {p.resolved_at ? ` · ${t('working again since {when}', { when: dateTime(p.resolved_at) })}` : ''}
        </span>
      </div>
      {!p.resolved_at && (
        <div className="row-wrap" style={{ alignSelf: 'center' }}>
          {canOpen && (
            <Link className="btn btn-sm" to={`/p/${p.person_id}/records`}>
              {t('Open records')}
            </Link>
          )}
          {onDealt && (
            <Button size="sm" variant="ghost" onClick={onDealt}>
              {t('Mark as dealt with')}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}
