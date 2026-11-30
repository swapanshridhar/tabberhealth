import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTimeline } from '@/api/hooks';
import type { TimelineEvent } from '@/api/types';
import { EmptyState, ErrorState, Icon, PageHeader, SkeletonCard, type IconName } from '@/components/ui';
import { useUpload } from '@/components/upload/Upload';
import { fmtMonthLong, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import './Records.css';

type Filter = 'document' | 'medication' | 'visit' | 'journal' | 'profile';

const FILTERS: { key: Filter; label: string }[] = [
  { key: 'document', label: 'Reports' },
  { key: 'medication', label: 'Medicines' },
  { key: 'visit', label: 'Visits' },
  { key: 'journal', label: 'Journal' },
  { key: 'profile', label: 'Profile' },
];

const hiMonthLong = new Intl.DateTimeFormat('hi-IN', { month: 'long', year: 'numeric' });

const PROFILE_KINDS = new Set(['condition', 'allergy', 'vaccination', 'procedure', 'family', 'smoking', 'care_plan', 'goal', 'implant', 'contact']);

function group(t: string): Filter {
  if (t === 'document' || t === 'imaging') return 'document';
  if (t.startsWith('medication')) return 'medication';
  if (t === 'visit') return 'visit';
  if (t === 'journal') return 'journal';
  return 'profile';
}

const ICON: Record<string, IconName> = {
  document: 'records',
  imaging: 'scan',
  medication_start: 'meds',
  medication_stop: 'meds',
  visit: 'visits',
  journal: 'edit',
  condition: 'heart',
  allergy: 'warn',
  vaccination: 'shield',
  procedure: 'heart',
  family: 'users',
  smoking: 'activity',
  care_plan: 'file',
  goal: 'check',
  implant: 'heart',
  contact: 'user',
};

const KIND_WORD: Record<string, string> = {
  condition: 'Condition',
  allergy: 'Allergy',
  vaccination: 'Vaccination',
  procedure: 'Procedure',
  family: 'Family history',
  smoking: 'Smoking',
  care_plan: 'Care plan',
  goal: 'Goal',
  implant: 'Implant',
  contact: 'Contact',
};

export default function Timeline() {
  const { person, canEdit, to } = usePerson();
  const q = useTimeline(person.id);
  const upload = useUpload();
  const [on, setOn] = useState<Set<Filter>>(new Set());
  const { t, tn, dateShort, lang } = useI18n();
  useDocumentTitle(t('Timeline'));

  const events = q.data?.events ?? [];
  const shown = on.size ? events.filter((e) => on.has(group(e.type))) : events;
  const months = useMemo(() => {
    const out: { key: string; label: string; items: TimelineEvent[] }[] = [];
    for (const e of shown) {
      const key = e.date.slice(0, 7);
      let m = out[out.length - 1];
      const first = `${key}-01`;
      const d = parseDate(first);
      if (!m || m.key !== key) out.push((m = { key, label: lang === 'hi' && d ? hiMonthLong.format(d) : fmtMonthLong(first), items: [] }));
      m.items.push(e);
    }
    return out;
  }, [shown, lang]);

  const toggle = (f: Filter) =>
    setOn((cur) => {
      const n = new Set(cur);
      if (n.has(f)) n.delete(f);
      else n.add(f);
      return n;
    });

  const linkFor = (e: TimelineEvent): string | null => {
    if (e.type === 'document') return to(`review/${e.id}`);
    if (e.type === 'imaging') return to('imaging');
    if (e.type === 'visit') return to(`visits/${e.id}`);
    if (e.type.startsWith('medication')) return to('medicines');
    if (e.type === 'journal') return to('body');
    if (PROFILE_KINDS.has(e.type)) return to('profile');
    return null;
  };

  const subtitle = (e: TimelineEvent) => {
    const parts: string[] = [];
    if (KIND_WORD[e.type]) parts.push(t(KIND_WORD[e.type]));
    if (e.type === 'document') {
      if (e.subtitle) parts.push(e.subtitle === 'lab' ? t('Lab report') : e.subtitle);
      if (e.status && e.status !== 'done') parts.push(e.status === 'review' ? t('waiting for review') : e.status === 'failed' ? t('couldn’t be read') : t('being read'));
    } else if (e.subtitle) parts.push(e.subtitle);
    return parts.join(' · ');
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Timeline')}
        sub={
          events.length
            ? `${t("{name}'s health story", { name: person.name })} · ${tn(events.length, '1 event', '{n} events')}`
            : t("{name}'s health story", { name: person.name })
        }
      />

      {events.length > 0 && (
        <div className="row-wrap tl-filters" role="group" aria-label={t('Show')}>
          <button type="button" className="filter-chip" aria-pressed={!on.size} onClick={() => setOn(new Set())}>
            {t('Everything')}
          </button>
          {FILTERS.map((f) => (
            <button key={f.key} type="button" className="filter-chip" aria-pressed={on.has(f.key)} onClick={() => toggle(f.key)}>
              {t(f.label)}
            </button>
          ))}
        </div>
      )}

      {q.isLoading && (
        <div className="stack">
          <SkeletonCard lines={3} />
          <SkeletonCard lines={3} />
        </div>
      )}
      {q.error && <ErrorState error={q.error} retry={() => q.refetch()} />}
      {q.data && !events.length && (
        <EmptyState
          title={t('The timeline fills itself')}
          icon="timeline"
          action={
            canEdit && (
              <button type="button" className="btn btn-primary" onClick={() => upload.open(undefined, person.id)}>
                {t('Upload a report')}
              </button>
            )
          }
        >
          {t('Reports, visits, medicine changes, symptoms and diagnoses appear here in date order as you add them.')}
        </EmptyState>
      )}
      {q.data && events.length > 0 && !shown.length && <p className="muted">{t('Nothing of that kind yet.')}</p>}

      {months.map((m) => (
        <section key={m.key} className="tl-month" aria-label={m.label}>
          <h2>{m.label}</h2>
          <ul className="card list tl-list">
            {m.items.map((e) => {
              const href = linkFor(e);
              const inner = (
                <>
                  <span className={`tl-icon t-${e.type}`} aria-hidden="true">
                    <Icon name={ICON[e.type] ?? 'info'} size={18} />
                  </span>
                  <span className="grow stack" style={{ gap: 2 }}>
                    <span className="strong">{e.title}</span>
                    {subtitle(e) && <span className="small muted">{subtitle(e)}</span>}
                    {e.undated && <span className="xs muted">{t('No test date. Shown on the day it was added.')}</span>}
                  </span>
                  <span className="tl-date num">{dateShort(e.date)}</span>
                </>
              );
              return (
                <li key={`${e.type}-${e.id}`}>
                  {href ? (
                    <Link to={href} className="list-row tl-row">
                      {inner}
                    </Link>
                  ) : (
                    <div className="list-row tl-row">{inner}</div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
