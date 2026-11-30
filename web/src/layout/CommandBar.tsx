import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useLabs } from '@/api/hooks';
import type { Me, Person } from '@/api/types';
import { Avatar, Icon, type IconName } from '@/components/ui';
import { useUpload } from '@/components/upload/Upload';
import { useAsk } from '@/lib/ask';
import { fmtNum } from '@/lib/format';
import { canEditRole, personPath } from '@/lib/person';
import { sectionOn, sectionsOn } from '@/lib/sections';
import { statusInfo } from '@/lib/status';

interface Item {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon?: IconName;
  avatar?: Pick<Person, 'name' | 'color' | 'photo_url'>;
  keywords?: string;
  run: () => void;
}

const PAGES: { sub: string; label: string; icon: IconName; kw?: string }[] = [
  { sub: 'today', label: 'Today', icon: 'today', kw: 'home' },
  { sub: 'labs', label: 'Labs', icon: 'labs', kw: 'results tests markers blood' },
  { sub: 'medicines', label: 'Medicines', icon: 'meds', kw: 'pills supplements drugs' },
  { sub: 'body', label: 'Body', icon: 'body', kw: 'weight blood pressure vitals' },
  { sub: 'visits', label: 'Visits', icon: 'visits', kw: 'doctor appointment prep' },
  { sub: 'doctors', label: 'Doctors', icon: 'doctors', kw: 'clinic who ordered referred care team hospital' },
  { sub: 'imaging', label: 'Tests and scans', icon: 'scan', kw: 'scans x-ray xray mri ct ultrasound mammogram imaging radiology ecg ekg sleep study hearing audiogram gait foot pressure lung spirometry' },
  { sub: 'reminders', label: 'Reminders', icon: 'bell', kw: 'retest follow-up follow up due repeat' },
  { sub: 'records', label: 'Records', icon: 'records', kw: 'documents files inbox' },
  { sub: 'summary', label: 'Summary', icon: 'heart', kw: 'overview status attention discuss doctor ongoing' },
  { sub: 'timeline', label: 'Timeline', icon: 'timeline', kw: 'history' },
  { sub: 'ask', label: 'Ask', icon: 'ask', kw: 'chat ai question' },
  { sub: 'profile', label: 'Profile', icon: 'profile', kw: 'allergies conditions vaccinations' },
  { sub: 'emergency', label: 'Emergency card', icon: 'emergency', kw: 'wallet print' },
];

function score(q: string, it: Item): number {
  if (!q) return 1;
  const hay = `${it.label} ${it.keywords ?? ''}`.toLowerCase();
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.every((w) => hay.includes(w))) return 0;
  return it.label.toLowerCase().startsWith(q.toLowerCase()) ? 3 : 2;
}

/** ⌘K: jump to any marker, page or person, add things, or ask a question. */
export function CommandBar({ open, onClose, me, pid }: { open: boolean; onClose: () => void; me: Me; pid: string | null }) {
  const ref = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const nav = useNavigate();
  const upload = useUpload();
  const ask = useAsk();
  const person = me.people.find((p) => p.id === pid);
  // Emergency-only access is the card and the profile: no markers to find, nothing to add, nothing to ask.
  const emergencyOnly = person?.role === 'emergency';
  const labs = useLabs(pid && !emergencyOnly ? pid : '');

  const closedByUs = useRef(false);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      setQ('');
      setSel(0);
      d.showModal();
      requestAnimationFrame(() => input.current?.focus());
    }
    if (!open && d.open) {
      closedByUs.current = true;
      // Otherwise the field can keep focus once hidden, and the next / is typed into a closed box
      input.current?.blur();
      d.close();
    }
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const go = (to: string) => () => {
      onClose();
      nav(to);
    };
    const out: Item[] = [];
    if (pid) {
      for (const m of labs.data?.groups.flatMap((g) => g.markers) ?? []) {
        const s = statusInfo(m.status, m.latest.value, m.band);
        out.push({
          id: `m-${m.analyte}`,
          group: 'Markers',
          label: m.name,
          hint: `${fmtNum(m.latest.value)} ${m.unit ?? ''} · ${s.sym} ${s.word}`,
          icon: 'labs',
          keywords: `${m.common ?? ''} ${m.analyte}`,
          run: go(personPath(pid, `labs/${m.analyte}`)),
        });
      }
      for (const p of [...PAGES, ...sectionsOn(me)]) {
        if (emergencyOnly && p.sub !== 'profile' && p.sub !== 'emergency') continue;
        out.push({ id: `p-${p.sub}`, group: 'Go to', label: p.label, icon: p.icon, keywords: p.kw, run: go(personPath(pid, p.sub)) });
      }
    }
    // Someone who may only look is offered nothing to add: the pages wouldn't open the form for them.
    if (pid && canEditRole(person?.role)) {
      out.push(
        {
          id: 'a-upload',
          group: 'Add',
          label: 'Upload a report',
          icon: 'upload',
          keywords: 'add pdf photo scan import',
          run: () => {
            onClose();
            upload.open();
          },
        },
        { id: 'a-weight', group: 'Add', label: 'Add weight', icon: 'scale', run: go(personPath(pid, 'body?add=weight')) },
        { id: 'a-bp', group: 'Add', label: 'Add blood pressure', icon: 'heart', keywords: 'bp', run: go(personPath(pid, 'body?add=bp')) },
        { id: 'a-med', group: 'Add', label: 'Add a medicine', icon: 'meds', run: go(personPath(pid, 'medicines?add=1')) },
        { id: 'a-visit', group: 'Add', label: 'Add a visit', icon: 'visits', keywords: 'appointment', run: go(personPath(pid, 'visits?add=1')) },
        { id: 'a-symptom', group: 'Add', label: 'Note a symptom', icon: 'edit', keywords: 'journal', run: go(personPath(pid, 'body?add=journal')) },
      );
      if (sectionOn(me, 'paperwork')) {
        out.push({ id: 'a-paper', group: 'Add', label: 'Add paperwork', icon: 'folder', keywords: 'insurance card letter bill receipt form', run: go(personPath(pid, 'paperwork?add=1')) });
      }
      if (sectionOn(me, 'exercise')) {
        out.push({ id: 'a-exercise', group: 'Add', label: 'Log exercise', icon: 'activity', keywords: 'workout walk run swim', run: go(personPath(pid, 'exercise?add=1')) });
      }
    }
    for (const p of me.people) {
      out.push({
        id: `pp-${p.id}`,
        group: 'People',
        label: p.name,
        hint: p.id === pid ? 'Showing now' : 'Switch',
        avatar: p,
        keywords: p.full_name ?? '',
        run: go(personPath(p.id, 'today')),
      });
    }
    out.push({ id: 's', group: 'Go to', label: 'Settings', icon: 'settings', keywords: 'ai backup people access', run: go('/settings') });
    return out;
  }, [labs.data, pid, person?.role, emergencyOnly, me, nav, onClose, upload]);

  const filtered = useMemo(() => {
    const base = items
      .map((it) => ({ it, s: score(q.trim(), it) }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s)
      .map((x) => x.it);
    const list = q.trim() ? base.slice(0, 30) : base.filter((i) => i.group !== 'Markers').concat(base.filter((i) => i.group === 'Markers').slice(0, 6));
    if (q.trim() && pid && person && !emergencyOnly) {
      list.unshift({
        id: 'ask',
        group: 'Ask',
        label: `Ask: “${q.trim()}”`,
        hint: `about ${person.name}`,
        icon: 'ask',
        run: () => {
          onClose();
          ask.open(q.trim());
        },
      });
    }
    return list;
  }, [items, q, pid, person, emergencyOnly, ask, onClose]);

  useEffect(() => setSel(0), [q]);

  const groups: { name: string; items: { it: Item; idx: number }[] }[] = [];
  filtered.forEach((it, idx) => {
    let g = groups.find((x) => x.name === it.group);
    if (!g) groups.push((g = { name: it.group, items: [] }));
    g.items.push({ it, idx });
  });

  return (
    <dialog
      ref={ref}
      className="cmdk"
      aria-label="Command bar"
      // The browser says a dialog closed a moment after it did, by when / may have asked for it again: a close of ours
      // is already known, so only one the browser made by itself counts.
      onClose={() => {
        if (closedByUs.current) closedByUs.current = false;
        else onClose();
      }}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      <div className="cmdk-input">
        <Icon name="search" />
        <input
          ref={input}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Jump to a marker, page or person, or ask a question…"
          role="combobox"
          aria-expanded="true"
          aria-controls="cmdk-list"
          aria-activedescendant={filtered[sel] ? `cmdk-${filtered[sel].id}` : undefined}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setSel((s) => Math.min(filtered.length - 1, s + 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setSel((s) => Math.max(0, s - 1));
            } else if (e.key === 'Enter') {
              e.preventDefault();
              filtered[sel]?.run();
            }
          }}
        />
      </div>
      <div className="cmdk-list" id="cmdk-list" role="listbox" aria-label="Results">
        {groups.map((g) => (
          <div key={g.name} role="group" aria-label={g.name}>
            <div className="cmdk-group section-title">{g.name}</div>
            {g.items.map(({ it, idx }) => (
              <button
                key={it.id}
                id={`cmdk-${it.id}`}
                type="button"
                role="option"
                aria-selected={idx === sel}
                className="cmdk-item"
                onMouseMove={() => setSel(idx)}
                onClick={() => it.run()}
                tabIndex={-1}
              >
                {it.avatar ? <Avatar person={it.avatar} size="sm" /> : it.icon ? <Icon name={it.icon} size={18} /> : null}
                <span className="truncate">{it.label}</span>
                {it.hint && <span className="hint-right num">{it.hint}</span>}
              </button>
            ))}
          </div>
        ))}
        {!filtered.length && <p className="muted" style={{ padding: 16 }}>Nothing matches. Choose a person first to ask a question.</p>}
      </div>
      <div className="cmdk-foot">
        <span>
          <kbd>↑</kbd> <kbd>↓</kbd> move
        </span>
        <span>
          <kbd>Enter</kbd> open
        </span>
        <span>
          <kbd>Esc</kbd> close
        </span>
      </div>
    </dialog>
  );
}
