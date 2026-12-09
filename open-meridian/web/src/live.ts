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
// answer the desk keeps the last values, marks since when (`gap`), and asks
// the wrapper who is asking, to say so where the person is signed out.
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

let feed: Feed = { values: new Map(), read: false, gap: null };
const listeners = new Set<() => void>();
let element: OmLive | null = null;
let asked: string | null = null;
let late = 0;
let stopAsking: (() => void) | null = null;
let stopReading: (() => void) | null = null;

function set(next: Feed): void {
  feed = next;
  listeners.forEach((l) => l());
}

function answered(values: ReadonlyMap<string, Value>): void {
  window.clearTimeout(late);
  late = 0;
  stopAsking?.();
  stopAsking = null;
  set({ values, read: true, gap: null });
}

function noAnswer(state: 'away' | 'signedOut' = 'away'): void {
  window.clearTimeout(late);
  late = 0;
  set({ ...feed, gap: gapFrom(feed.gap, { state }) });
  // Signed out, or only away: asked now and every 30 seconds until answered.
  stopAsking ??= poll(async () => {
    const me = await read<object>('me');
    if (feed.gap) set({ ...feed, gap: gapFrom(feed.gap, me) });
    return me.state !== 'away';
  }, 30);
}

function applied(delivery: Delivery, onto: ReadonlyMap<string, Value>): Map<string, Value> {
  const values = new Map(onto);
  for (const row of delivery.rows ?? []) values.set(row.key, row);
  for (const key of delivery.removed ?? []) values.delete(key);
  return values;
}

function follow(live: OmLive): void {
  live.addEventListener('om-snapshot', (e) => answered(applied((e as CustomEvent).detail.data, new Map())));
  live.addEventListener('om-change', (e) => answered(applied((e as CustomEvent).detail.data, feed.values)));
  live.addEventListener('om-state', (e) => {
    const state = (e as CustomEvent).detail.state as string;
    if (state === 'offline') noAnswer();
    else if (state === 'reconnecting' && !late && !feed.gap) late = window.setTimeout(noAnswer, RECONNECTING);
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
    else noAnswer(answer.state === 'signedOut' ? 'signedOut' : 'away');
    return answer.state === 'ok';
  }, 15);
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
}

export function useFeed(): Feed {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => feed,
  );
}

/** The positions the channel holds, by account and instrument. */
export function positions(values: ReadonlyMap<string, Value>): Holding[] {
  return [...values.values()]
    .filter((each) => each.key.startsWith('position:'))
    .map((each) => each.f as unknown as Holding)
    .sort((a, b) => a.account.localeCompare(b.account) || a.instrument.localeCompare(b.instrument));
}
