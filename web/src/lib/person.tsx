// Whose record is on screen. The person id lives in the URL (/p/:pid/...),
// so every link says whose data it is; this context hands pages the person.

import { createContext, useContext } from 'react';
import type { Me, Person } from '@/api/types';
import { forgetCards } from './offline';
import { forgetWaiting } from './share';

export interface PersonCtx {
  person: Person;
  me: Me;
  /** self or caregiver: may add and change things */
  canEdit: boolean;
  /** path inside this person's record: to('labs/ldl') → /p/<id>/labs/ldl */
  to: (sub?: string) => string;
}

export const PersonContext = createContext<PersonCtx | null>(null);

export function usePerson(): PersonCtx {
  const v = useContext(PersonContext);
  if (!v) throw new Error('usePerson outside a person route');
  return v;
}

export function useMaybePerson(): PersonCtx | null {
  return useContext(PersonContext);
}

export const personPath = (pid: string, sub = '') => `/p/${pid}${sub ? `/${sub.replace(/^\//, '')}` : ''}`;

export const canEditRole = (role: string | null | undefined) => role === 'self' || role === 'caregiver';

const LAST = 'tabberhealth.person';
export function rememberPerson(pid: string) {
  try {
    localStorage.setItem(LAST, pid);
  } catch {
    /* storage may be blocked */
  }
}
export function lastPerson(): string | null {
  try {
    return localStorage.getItem(LAST);
  } catch {
    return null;
  }
}

/** On sign-out: forget what this browser kept for the account (visit-prep
 *  notes, the last record opened, files shared but not sent yet, the emergency
 *  cards kept for no connection and their pictures), so the next
 *  person on a shared tablet doesn't see them. The theme stays: it isn't anyone's
 *  data. Wait for it before reloading the page, or the files may outlive it. */
export async function forgetLocalData(): Promise<void> {
  try {
    for (const k of Object.keys(localStorage)) {
      if (k.startsWith('tabberhealth.') && k !== 'tabberhealth.theme') localStorage.removeItem(k);
    }
  } catch {
    /* storage may be blocked */
  }
  await Promise.all([forgetWaiting(), forgetCards()]);
}
