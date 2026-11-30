// The emergency cards this device keeps, so a card opens with no connection: away from home, in a hospital
// basement, or when the server is down. Only the card is kept (what GET /emergency answers, and the pictures of
// any insurance card on it), never anything else of the record. Each card is one entry, its pictures inside it,
// so a copy is never half new and nothing of it can be left behind when it goes.
//
// They sit in IndexedDB, which belongs to this site in this browser alone and is never shared with anything on
// the way (the API answers with no-store, so the browser's own cache doesn't keep them either). Each entry
// carries the account it was kept for, the device remembers whose they are, and only that account's are ever
// read. Kept only while that account is signed in here and may see the card:
//  - signing out deletes them all, pictures too (forgetLocalData)
//  - so does the server saying nobody is signed in here any more, and a different account signing in
//  - a person this account no longer sees, or whose card the server refuses (403 or 404), is deleted
//  - the switch on the card's page deletes that card at once, and keeps it off on this device
// The app's own files are kept by the service worker (public/sw.js), which knows nothing about these.

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { onlineManager } from '@tanstack/react-query';
import { ApiError, api, cardInsuranceUrl } from '@/api/client';
import type { Emergency, Me, Person } from '@/api/types';

const DB = 'tabberhealth-cards';
const STORE = 'cards';
const OWNER = 'tabberhealth.offline.account';
const OFF = 'tabberhealth.offline.off';

export interface SavedCard {
  pid: string;
  /** what the app calls them, for the list of cards; the card has their full name */
  name: string;
  color: string;
  saved_at: string;
  card: Emergency;
  /** "<paper id>/<n>": the picture as a data: address, which an <img> shows with no connection */
  pictures: Record<string, string>;
}

interface Entry extends SavedCard {
  account: string;
}

const keyOf = (accountId: string, pid: string) => `${accountId}/${pid}`;
const canKeep = () => typeof window !== 'undefined' && 'indexedDB' in window;

// Bumped whenever copies are deleted, so a save that started before can't put one back.
let generation = 0;
const forgotten = new Map<string, number>();
const turn = (pid: string) => `${generation}.${forgotten.get(pid) ?? 0}`;

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* storage may be blocked */
  }
}

/** One request in its own transaction, the database closed after: nothing stays open to block a delete. */
function withStore<T>(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return new Promise<T>((ok, fail) => {
    const open = indexedDB.open(DB, 1);
    open.onupgradeneeded = () => open.result.createObjectStore(STORE);
    open.onerror = () => fail(open.error);
    open.onblocked = () => fail(new Error('blocked'));
    open.onsuccess = () => {
      const db = open.result;
      try {
        const tx = db.transaction(STORE, mode);
        const req = run(tx.objectStore(STORE));
        tx.oncomplete = () => {
          db.close();
          ok(req.result);
        };
        tx.onerror = tx.onabort = () => {
          db.close();
          fail(tx.error ?? req.error);
        };
      } catch (e) {
        db.close();
        fail(e);
      }
    };
  });
}

/** The account whose cards this device keeps. */
export const keptFor = (): string | null => read(OWNER);

function switchedOff(): string[] {
  try {
    const v = JSON.parse(read(OFF) ?? '[]');
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

/** Whether this device keeps a copy of this person's card: yes unless someone switched it off here. */
export const keepsCopy = (pid: string) => !switchedOff().includes(pid);

/** The server can't be reached, as opposed to answering no. */
export const unreachable = (e: unknown) => e instanceof ApiError && [0, 502, 503, 504].includes(e.status);

/** Every card kept on this device, for any account, and whose they were. */
export async function forgetCards(): Promise<void> {
  generation++;
  write(OWNER, null);
  write(OFF, null);
  if (!canKeep()) return;
  await withStore('readwrite', (s) => s.clear()).catch(() => undefined);
}

let adopting: Promise<void> = Promise.resolve();

/** This account is the one signed in here: anyone else's cards go first. One at a time, so two callers at
 *  the same moment don't delete each other's work. */
export function keepFor(accountId: string): Promise<void> {
  adopting = adopting.then(async () => {
    if (keptFor() === accountId) return;
    await forgetCards();
    write(OWNER, accountId);
  });
  return adopting;
}

export async function forgetCard(pid: string): Promise<void> {
  forgotten.set(pid, (forgotten.get(pid) ?? 0) + 1);
  const owner = keptFor();
  if (owner) await drop(owner, pid);
}

async function drop(accountId: string, pid: string): Promise<void> {
  if (!canKeep()) return;
  await withStore('readwrite', (s) => s.delete(keyOf(accountId, pid))).catch(() => undefined);
}

/** The switch on the card's page. Off deletes the copy at once. */
export async function setKeepsCopy(pid: string, on: boolean): Promise<void> {
  const off = switchedOff().filter((x) => x !== pid);
  write(OFF, JSON.stringify(on ? off : [...off, pid]));
  if (!on) await forgetCard(pid);
}

/**
 * Keep this card, and its insurance pictures, for when there's no connection. `fetchedAt` is when the server
 * answered with it: the copy says that, and a copy from a later answer is never replaced by an earlier one.
 */
export async function saveCard(accountId: string, person: Pick<Person, 'id' | 'name' | 'color'>, card: Emergency, fetchedAt: number): Promise<void> {
  const pid = person.id;
  const began = turn(pid);
  const stillWanted = () => began === turn(pid) && keptFor() === accountId && keepsCopy(pid);
  if (!canKeep() || !stillWanted()) return;
  const savedAt = new Date(fetchedAt).toISOString();
  const before = await savedCard(pid);
  if (before && before.saved_at >= savedAt) return;
  // Only the pictures of insurance cards still on it. One that can't be fetched now keeps the one kept before.
  const pictures: Record<string, string> = {};
  for (const i of card.insurance) {
    for (const n of i.pictures) {
      const key = `${i.id}/${n}`;
      try {
        const res = await fetch(cardInsuranceUrl(pid, i.id, n), { credentials: 'same-origin' });
        if (res.ok) pictures[key] = await dataUrl(await res.blob());
      } catch {
        /* no connection */
      }
      if (!pictures[key] && before?.pictures[key]) pictures[key] = before.pictures[key];
    }
  }
  if (!stillWanted()) return;
  const entry: Entry = { account: accountId, pid, name: person.name, color: person.color, saved_at: savedAt, card, pictures };
  try {
    await withStore('readwrite', (s) => s.put(entry, keyOf(accountId, pid)));
    if (!stillWanted()) await drop(accountId, pid); // switched off or signed out while this was being written
  } catch {
    /* storage full or blocked: the card still works online */
  }
}

/**
 * When the app opens online: every card this account may see is kept fresh, and any other goes. The server
 * names who the account sees (me.people), so a person whose access was taken away is deleted without asking.
 */
export async function refreshCards(me: Me): Promise<void> {
  if (!canKeep()) return;
  await keepFor(me.id);
  const seen = new Set(me.people.map((p) => p.id));
  for (const s of await savedCards()) if (!seen.has(s.pid)) await forgetCard(s.pid);
  for (const p of me.people) {
    if (!keepsCopy(p.id)) continue;
    try {
      // kept=1: the person's Activity says a copy was kept, not that someone opened the card
      await saveCard(me.id, p, await api.get<Emergency>(`/people/${p.id}/emergency?kept=1`), Date.now());
    } catch (e) {
      if (e instanceof ApiError && (e.status === 403 || e.status === 404)) await forgetCard(p.id);
    }
  }
}

/** The cards kept on this device for the account they were kept for, and never anyone else's. */
export async function savedCards(): Promise<SavedCard[]> {
  const owner = keptFor();
  if (!owner || !canKeep()) return [];
  try {
    const all = (await withStore('readonly', (s) => s.getAll())) as Entry[];
    return all
      .filter((e) => e.account === owner)
      .map(({ account: _, ...card }) => ({ ...card, pictures: card.pictures ?? {} }))
      .sort((a, b) => a.name.localeCompare(b.name));
  } catch {
    return [];
  }
}

export async function savedCard(pid: string): Promise<SavedCard | null> {
  return (await savedCards()).find((s) => s.pid === pid) ?? null;
}

// Kept as text, not as a blob: an <img> shows it with nothing to fetch or revoke, and Playwright's WebKit stores
// it, which it doesn't do with a blob in a browser context that keeps nothing on disk.
const dataUrl = (blob: Blob) =>
  new Promise<string>((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => fail(r.error);
    r.readAsDataURL(blob);
  });

/** A card kept on this device, read when `enabled`. `reload` reads it again. */
export function useSavedCard(pid: string, enabled: boolean) {
  const [got, setGot] = useState<{ pid: string; saved: SavedCard | null } | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    void savedCard(pid).then((saved) => live && setGot({ pid, saved }));
    return () => {
      live = false;
    };
  }, [pid, enabled, n]);
  const reload = useCallback(() => setN((x) => x + 1), []);
  const ready = !!got && got.pid === pid;
  return { ready, saved: ready ? got.saved : null, reload };
}

/** Whether this device says it has a connection, as the app's queries see it (they wait while it hasn't). */
export function useOnline(): boolean {
  return useSyncExternalStore(
    (fn) => onlineManager.subscribe(fn),
    () => onlineManager.isOnline(),
  );
}
