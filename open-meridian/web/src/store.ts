// What the panels share inside one desk: the instrument picked and the
// watchlist. The watchlist is kept in the person's browser (localStorage),
// keyed by the deployment's host and the person's subject, so it is there
// after a reload; nothing is saved in the deployment. A storage the browser
// blocks starts the watchlist empty, kept for the page's life only.
import { useSyncExternalStore } from 'react';
import { poll, read } from './api';
import type { Pair } from './api';
import { show } from './live';

/** Where the watchlist stands with the browser's storage:
 * - `waiting`: the person's subject not read yet;
 * - `fresh`: nothing kept for this host and person, so the desk's opening
 *   pair is watched, as on a first visit;
 * - `kept`: the list kept for them, restored;
 * - `off`: the storage is blocked, or the person unknown: nothing kept. */
type Saved = 'waiting' | 'fresh' | 'kept' | 'off';

/** The most the watchlist holds: the live channel carries 100 pairs, the
 * watched and the one charted. */
export const WATCHED_MOST = 99;
/** What is said where one more is not added. */
export const FULL = `The watchlist holds at most ${WATCHED_MOST} instruments. Remove one to add another.`;

interface State {
  picked: Pair | null;
  watched: Pair[];
  // Why the master may hold nothing to watch or chart: the plugin reads no
  // dataset. Said by a lookup that found nothing; empty otherwise.
  missing: string;
}

let state: State = { picked: null, watched: [], missing: '' };
let saved: Saved = 'waiting';
let key = '';
const listeners = new Set<() => void>();

function set(next: State): void {
  const changed = next.watched !== state.watched;
  state = next;
  if (changed) keep();
  // The live channel follows what is watched and what is charted.
  show(state.picked ? [...state.watched, state.picked] : state.watched);
  listeners.forEach((l) => l());
}

/** The storage key: the deployment's host and the person's subject. */
export function watchlistKey(host: string, subject: string): string {
  return `meridian.desk.watchlist:${host}:${subject}`;
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function isPair(value: unknown): value is Pair {
  const held = value as Partial<Pair> | null;
  return (
    !!held &&
    typeof held.label === 'string' &&
    typeof held.base === 'string' &&
    typeof (held.quote ?? '') === 'string' &&
    typeof (held.description ?? '') === 'string' &&
    (held.identifiers === undefined || Array.isArray(held.identifiers))
  );
}

function keep(): void {
  if (saved === 'waiting' || saved === 'off' || !key) return;
  try {
    storage()?.setItem(key, JSON.stringify(state.watched));
    saved = 'kept';
  } catch {
    // A full or blocked storage keeps the list for the page's life only.
  }
}

/** Reads the list kept for this host and person, once their subject is
 * known. Kept: it replaces what the page holds. Nothing kept: the opening
 * pair is watched, and the list is kept from its first change. Blocked: the
 * list starts empty, with no error. */
export function restore(host: string, subject: string): void {
  if (saved !== 'waiting') return;
  const store = storage();
  if (!subject || !store) {
    saved = 'off';
    set({ ...state, watched: [] });
    return;
  }
  key = watchlistKey(host, subject);
  let text: string | null = null;
  try {
    text = store.getItem(key);
  } catch {
    saved = 'off';
    set({ ...state, watched: [] });
    return;
  }
  if (text === null) {
    // Kept at the first change: the opening pair may not be looked up yet.
    saved = 'fresh';
    return;
  }
  let held: unknown = [];
  try {
    held = JSON.parse(text);
  } catch {
    held = [];
  }
  saved = 'kept';
  // A list kept longer than the watchlist holds is cut to what it holds.
  set({ ...state, watched: Array.isArray(held) ? held.filter(isPair).slice(0, WATCHED_MOST) : [] });
}

/** Reads who is asking, and restores their watchlist; asked again until it
 * is answered with the person, so a read that failed or was refused as the
 * page opened leaves the list kept. Opens the live channel, whatever is
 * watched. */
export function startKeeping(): void {
  show(state.picked ? [...state.watched, state.picked] : state.watched);
  poll(async () => {
    const me = await read<{ subject?: string }>('me');
    if (me.state !== 'ok') return false;
    restore(window.location.host, me.data.subject ?? '');
    return true;
  }, 30, true);
}

const watching = (pair: Pair) => state.watched.some((p) => p.label === pair.label);

const full = () => state.watched.length >= WATCHED_MOST;

/** Charts a pair, and watches it where the watchlist has room. Answers
 * whether it is watched. */
export function pick(pair: Pair): boolean {
  const add = !watching(pair) && !full();
  set({ picked: pair, watched: add ? [...state.watched, pair] : state.watched, missing: '' });
  return watching(pair);
}

/** The desk's opening pair: charted, and watched only where no list is kept
 * for the person (so a pair they removed stays removed). */
export function open(pair: Pair): void {
  if (saved === 'waiting' || saved === 'fresh') pick(pair);
  else set({ ...state, picked: pair, missing: '' });
}

/** Watches a pair without charting it. Answers whether it is watched: not
 * where the watchlist is full. */
export function watch(pair: Pair): boolean {
  if (watching(pair)) return true;
  if (full()) return false;
  set({ ...state, watched: [...state.watched, pair], missing: '' });
  return true;
}

export function sayMissing(missing: string): void {
  set({ ...state, missing });
}

export function unwatch(label: string): void {
  set({ ...state, watched: state.watched.filter((p) => p.label !== label) });
}

export function useDesk(): State {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
