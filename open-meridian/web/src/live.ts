// What the desk shows as it changes: the latest price of each pair watched
// or charted, and the positions. One live channel for the page, the
// wrapper's `/live/desk`, followed by the kit's `om-live` (served by the
// dashboard on the plugin's own origin, beside the kit's schemes): the
// wrapper keeps a view of each (`plugin.subscribe`), the lake and the book
// deliver into it while the page is open, and each change comes here. The
// page polls none of it.
//
// `om-live` reads the channel's snapshot, follows its events in order, and
// after a dropped stream opens it again by itself and reads the snapshot
// again, so the desk is current again with no reload. While it has no
// answer the desk keeps the last values and marks since when (`gap`).
//
// No answer is each of these, and none needs a reload:
// - the stream dropped, or the snapshot's read failed (`om-live` says so);
// - the stream or the snapshot's read is still opening after `OPENING`
//   milliseconds: a wrapper that holds a connection and says nothing. After
//   `GIVEN_UP` the channel is opened again, as a read is given up;
// - the read of who is asking (below) is not answered: an open stream that
//   has gone silent says nothing itself, and that read does. Once it is
//   answered again the channel is opened again.
// The channel is opened again, too, whenever the page is seen again (a tab
// shown, a laptop woken), since a stream may have died unseen meanwhile.
//
// A stream stays open as long as it is delivered to, whoever the person has
// become since it opened. So while the channel is open the desk asks who is
// asking every `WHO_EVERY` seconds, as each read of a panel asks it: a
// session that ended sends the desk to sign-in, and accounts that changed
// open the channel again, for the accounts the person may read now. The
// deployment does not end a stream with its session, so the desk asks.
//
// Where no kit is served, the snapshot is read every 15 seconds instead.
import { useSyncExternalStore } from 'react';
import { ask, gapFrom, pairName, poll, read } from './api';
import type { Gap, Holding, Pair } from './api';

/** A value of the channel, as the SDK's `pages.live_values` sends it. */
export interface Value {
  key: string;
  f: Record<string, string>;
  source: string;
  why: string;
  // The wrapper could not work this value out now (it says `f.unanswered`):
  // what is here is the last it said, kept.
  unanswered?: boolean;
}

interface Feed {
  values: ReadonlyMap<string, Value>;
  // A snapshot has been read: what is missing is not held, not unread.
  read: boolean;
  gap: Gap | null;
}

interface Delivery {
  rows?: Value[];
  removed?: string[];
}

type OmLive = HTMLElement & { start(): void; stop(): void };

const CHANNEL = 'live/desk';
/** How long the stream may be reconnecting before the gap is marked: a
 * stream an idle proxy closed is open again within a second or two. */
const RECONNECTING = 5000;
/** How long the stream or the snapshot's read may be opening before the gap
 * is marked, and before the channel is opened again. */
const OPENING = 10_000;
const GIVEN_UP = 30_000;

let feed: Feed = { values: new Map(), read: false, gap: null };
const listeners = new Set<() => void>();
let element: OmLive | null = null;
let asked: string | null = null;
let late = 0;
let stuck = 0;
/** The read of who is asking went unanswered, and has not been answered since. */
let unheard = false;
let stopReading: (() => void) | null = null;
/** How often the open channel is asked who is asking, in seconds. */
const WHO_EVERY = 60;
let stopWatching: (() => void) | null = null;
/** The accounts the person may read, as last answered; null before. */
let accounts: readonly string[] | null = null;

function set(next: Feed): void {
  feed = next;
  listeners.forEach((l) => l());
}

function waitNoLonger(): void {
  window.clearTimeout(late);
  window.clearTimeout(stuck);
  late = 0;
  stuck = 0;
}

function answered(values: ReadonlyMap<string, Value>): void {
  waitNoLonger();
  // A value the wrapper could not work out is a gap too: the last one kept.
  const unanswered = [...values.values()].some((each) => each.unanswered);
  set({ values, read: true, gap: unanswered ? gapFrom(feed.gap) : null });
}

function noAnswer(): void {
  window.clearTimeout(late);
  late = 0;
  if (!feed.gap) set({ ...feed, gap: gapFrom(feed.gap) });
}

function applied(delivery: Delivery, onto: ReadonlyMap<string, Value>): Map<string, Value> {
  const values = new Map(onto);
  for (const row of delivery.rows ?? []) {
    // Not answered now: what the desk last held for it stays, marked so.
    if (row.f.unanswered) values.set(row.key, { ...(feed.values.get(row.key) ?? { ...row, f: {}, why: '' }), unanswered: true });
    else values.set(row.key, row);
  }
  for (const key of delivery.removed ?? []) values.delete(key);
  return values;
}

function follow(live: OmLive): void {
  live.addEventListener('om-snapshot', (e) => answered(applied((e as CustomEvent).detail.data, new Map())));
  live.addEventListener('om-change', (e) => answered(applied((e as CustomEvent).detail.data, feed.values)));
  live.addEventListener('om-state', (e) => {
    const state = (e as CustomEvent).detail.state as string;
    if (state === 'offline') noAnswer();
    else if (state === 'stopped') waitNoLonger();
    else if (state === 'live') {
      // The stream is open and its snapshot read: current.
      if (feed.read && !unheard) answered(feed.values);
    } else {
      // Reconnecting, connecting or catching up: a short while is no gap.
      if (!late && !feed.gap) late = window.setTimeout(noAnswer, state === 'reconnecting' ? RECONNECTING : OPENING);
      if (state !== 'reconnecting' && !stuck) {
        stuck = window.setTimeout(() => {
          stuck = 0;
          again();
        }, GIVEN_UP);
      }
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') again();
  });
}

/** Follows the channel for these pairs; a change of pairs opens it again. */
function target(pairs: string): void {
  if (pairs === asked) return;
  asked = pairs;
  const query = `?${new URLSearchParams({ pairs }).toString()}`;
  stopReading?.();
  stopReading = null;
  if (window.customElements.get('om-live')) {
    if (!element) {
      element = document.createElement('om-live') as OmLive;
      element.setAttribute('manual', '');
      element.setAttribute('quiet', '');
      element.hidden = true;
      follow(element);
      document.body.append(element);
    }
    element.stop();
    element.setAttribute('src', `/${CHANNEL}/events${query}`);
    element.setAttribute('snapshot', `/${CHANNEL}${query}`);
    element.start();
    return;
  }
  stopReading = poll(async () => {
    const answer = await ask<Delivery>(CHANNEL, { pairs });
    if (asked !== pairs) return true;
    if (answer.state === 'ok') answered(applied(answer.data, new Map()));
    else noAnswer();
    return answer.state === 'ok';
  }, 15);
}

/** Opens the channel again as it is asked now: its stream, and its
 * snapshot read again, both for who is asking now. Where no kit is served
 * every read of the snapshot is so already. */
function again(): void {
  if (!element || asked === null) return;
  element.stop();
  element.start();
}

/** Asks who is asking while the channel is open (see the top). */
function watchWho(): void {
  stopWatching ??= poll(async () => {
    const me = await read<{ accounts?: string[] }>('me');
    if (me.state === 'away') {
      unheard = true;
      noAnswer();
      return false;
    }
    if (unheard) {
      unheard = false;
      again();
    }
    if (me.state !== 'ok') return true;
    const now = me.data.accounts ?? [];
    const changed = accounts !== null && now.join(',') !== accounts.join(',');
    if (accounts === null || changed) {
      accounts = now;
      listeners.forEach((l) => l());
    }
    if (changed) again();
    return true;
  }, WHO_EVERY);
}

/** The kit's `om-live`, once the page's module has defined it; none where
 * the dashboard serves no kit, said after three seconds. */
const kit = Promise.race([
  window.customElements.whenDefined('om-live'),
  new Promise((resolve) => window.setTimeout(resolve, 3000)),
]);

/** The pairs the desk shows: the channel follows these. */
export function show(pairs: Pair[]): void {
  const named = [...new Set(pairs.map(pairName))].sort().join(',');
  void kit.then(() => target(named));
  watchWho();
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

/** The accounts the person may read, asked while the channel is open; null
 * until answered. */
export function useAccounts(): readonly string[] | null {
  return useSyncExternalStore(subscribe, () => accounts);
}

export function useFeed(): Feed {
  return useSyncExternalStore(subscribe, () => feed);
}

/** The positions the channel holds, by account and instrument. */
export function positions(values: ReadonlyMap<string, Value>): Holding[] {
  return [...values.values()]
    .filter((each) => each.key.startsWith('position:'))
    .map((each) => each.f as unknown as Holding)
    .sort((a, b) => a.account.localeCompare(b.account) || a.instrument.localeCompare(b.instrument));
}
