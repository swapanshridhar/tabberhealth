// The optional sections a household admin switches on in Settings (backend: sections.py). Off, a section is
// hidden everywhere: the menus, the search box, Today and simple mode. Nothing in it is deleted.

import type { Me, SectionKey } from '@/api/types';
import type { IconName } from '@/components/ui';

export interface OptionalSection {
  key: SectionKey;
  /** its page under /p/:pid/ */
  sub: string;
  label: string;
  icon: IconName;
  /** a few words, for More */
  hint: string;
  /** what it's for, one line, for Settings */
  about: string;
  /** words the search box finds it by */
  kw: string;
}

export const OPTIONAL_SECTIONS: OptionalSection[] = [
  {
    key: 'paperwork',
    sub: 'paperwork',
    label: 'Paperwork',
    icon: 'folder',
    hint: 'Insurance cards, letters, bills and forms',
    about:
      'Insurance cards, letters from doctors, referrals, bills and receipts, and forms, kept where you can find them. They’re never sent to an AI.',
    kw: 'insurance card letter referral bill receipt hsa fsa prescription vaccination certificate form documents papers',
  },
  {
    key: 'exercise',
    sub: 'exercise',
    label: 'Exercise',
    icon: 'activity',
    hint: 'Walks, runs, swims and the week’s minutes',
    about: 'A simple log of walks, runs, swims and other exercise, with each week’s minutes.',
    kw: 'workout walk run cycle swim strength yoga sport activity fitness minutes',
  },
];

export const sectionOn = (me: Pick<Me, 'sections'>, key: SectionKey) => (me.sections ?? []).includes(key);

/** The switched-on sections, in order. */
export const sectionsOn = (me: Pick<Me, 'sections'>) => OPTIONAL_SECTIONS.filter((s) => sectionOn(me, s.key));
