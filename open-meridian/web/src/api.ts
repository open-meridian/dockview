// The wrapper's read routes, on the plugin's own origin. Every one is a GET;
// the desk sends no change.
//
// A read ends one of three ways, and a panel shows each apart:
// - `ok`: its data;
// - `refused`: the deployment or the wrapper declined it, said in JSON
//   (`{refused: "..."}`, or a 400's `{error: "..."}`): said as a refusal;
// - `away`: no answer -- the request failed or was not answered in
//   `TIMEOUT` milliseconds, the answer was an error status (a timeout's 504,
//   an overload's 503, a gateway's 502, a sidecar's own 401 or 403 among
//   them), or it was not JSON. The panel keeps what it shows, marks since
//   when, and asks again by itself (`poll`), no sooner than a `Retry-After`
//   it was given.
//
// The dashboard's session ending is no state of a panel: a desk that is the
// whole window leaves for sign-in (`sessionEnded`), so no window stays open
// on data that has stopped. Framed in the dashboard's page it marks the gap.

export type Answer<T> =
  | { state: 'ok'; data: T }
  | { state: 'refused'; why: string }
  | { state: 'away' };

/** Before when no read is tried again: the last `Retry-After` given. */
let notBefore = 0;
/** The longest a `Retry-After` is honoured, in seconds: the most a server of
 * the deployment's asks for. It holds every read back, the read of who is
 * asking among them, so it is kept short. */
const RETRY_AFTER_MOST = 30;
/** How long a request may go unanswered, in milliseconds: a wrapper that
 * holds the connection and says nothing is no answer. */
const TIMEOUT = 25_000;

function retryAfter(answer: Response): void {
  const seconds = Number(answer.headers.get('retry-after'));
  if (Number.isFinite(seconds) && seconds > 0) notBefore = Date.now() + Math.min(seconds, RETRY_AFTER_MOST) * 1000;
}

/** What one request came to: an answer, or the host's sign that the
 * session ended. */
type Asked<T> = Answer<T> | { state: 'sentToSignIn' };

async function request<T>(route: string, query: Record<string, string>): Promise<Asked<T>> {
  const params = new URLSearchParams(query).toString();
  const cut = new AbortController();
  // The page's own timer, so a test's clock runs it.
  const late = window.setTimeout(() => cut.abort(), TIMEOUT);
  try {
    const answer = await fetch(`/${route}${params ? `?${params}` : ''}`, {
      credentials: 'same-origin',
      headers: { accept: 'application/json' },
      redirect: 'manual',
      cache: 'no-store',
      signal: cut.signal,
    });
    // The plugin's host sends a request to sign in once its session ended:
    // a redirect, which a script cannot follow, or, to a script's request,
    // its own 401 carrying its marker (`signed_out: true`). A 401 with no
    // such marker is not the host's: a sidecar answers 401 for reasons of
    // its own (a signing key it does not hold yet), and that is no answer,
    // never a session's end.
    if (answer.type === 'opaqueredirect' || (answer.status >= 300 && answer.status < 400)) {
      return { state: 'sentToSignIn' };
    }
    if (answer.status === 401) {
      const said = (await answer.json().catch(() => null)) as { signed_out?: unknown } | null;
      if (said?.signed_out === true) return { state: 'sentToSignIn' };
      retryAfter(answer);
      return { state: 'away' };
    }
    if (!answer.ok && answer.status !== 400 && answer.status !== 403) {
      retryAfter(answer);
      return { state: 'away' };
    }
    // A refusal is said in JSON, by the wrapper. A 403 in other words is a
    // sidecar's (an assertion out of date, say): not JSON, so no answer.
    const said = (await answer.json()) as T & { refused?: string; error?: string };
    if (said.refused || said.error) return { state: 'refused', why: said.refused ?? said.error ?? '' };
    return answer.ok ? { state: 'ok', data: said } : { state: 'away' };
  } catch {
    return { state: 'away' };
  } finally {
    window.clearTimeout(late);
  }
}

/** The read of who is asking: the one that confirms a session has ended. */
const WHO = 'api/me';
/** This page has been answered since it loaded: the person was signed in. */
let answered = false;
/** This page has left for sign-in: it does so once. */
let left = false;
let confirming: Promise<boolean> | null = null;

/** The session ended, as the read of who is asking says too: one read, so a
 * single route sent elsewhere for a reason of its own sends nobody away. */
function confirmed(): Promise<boolean> {
  confirming ??= request<object>(WHO, {})
    .then((me) => me.state === 'sentToSignIn')
    .finally(() => {
      confirming = null;
    });
  return confirming;
}

/** Whether the desk is the whole window, not a frame of another page. */
function topLevel(): boolean {
  try {
    return window.top === window;
  } catch {
    return false;
  }
}

/** The dashboard's session has ended: the whole window goes to the desk's
 * own address, which the host routes through sign-in, and the person is
 * back on the desk after it. Once for a page, and only for a page that has
 * been answered: one that opens after sign-in and is still told so stays,
 * marks the gap and keeps asking, so nothing loops.
 *
 * Only where the desk is the whole window. Framed in the dashboard's page
 * it sends the window nowhere: the window is the dashboard's, and from a
 * frame the desk's own address would put the desk in place of the
 * dashboard's page. The desk marks the gap and keeps asking. A known gap:
 * the dashboard's own page is to take a framed plugin to sign-in when the
 * session ends. A desktop window is the same two cases, and the desktop
 * closes its windows at a session's end by itself, from the answers the
 * desk's requests get. */
function sessionEnded(): void {
  if (left || !answered || !topLevel()) return;
  left = true;
  window.open('/', '_top');
}

export async function ask<T>(route: string, query: Record<string, string> = {}): Promise<Answer<T>> {
  const asked = await request<T>(route, query);
  if (asked.state !== 'sentToSignIn') {
    if (asked.state !== 'away') answered = true;
    return asked;
  }
  if (route === WHO || (await confirmed())) sessionEnded();
  return { state: 'away' };
}

/** A read route of the wrapper's (`/api/...`). */
export const read = <T,>(route: string, query: Record<string, string> = {}): Promise<Answer<T>> =>
  ask<T>(`api/${route}`, query);

/** Since when a panel has had no answer; null while it is answered. */
export interface Gap {
  since: string;
}

/** A gap begun now, or the one already open. */
export function gapFrom(held: Gap | null): Gap {
  return held ?? { since: new Date().toISOString() };
}

/** The first wait before asking again after no answer; doubled each time,
 * up to the read's own period. */
const FIRST_RETRY = 2000;

/** Calls `fn` now and every `seconds`; after no answer (`fn` answers false,
 * or throws) sooner, backing off to that period. With `once`, stops at the
 * first answer. Returns what stops it. */
export function poll(fn: () => Promise<boolean>, seconds: number, once = false): () => void {
  let stopped = false;
  let timer = 0;
  let retry = FIRST_RETRY;
  const run = async () => {
    let answered = false;
    try {
      answered = await fn();
    } catch {
      answered = false;
    } finally {
      if (!stopped && !(answered && once)) {
        const wait = answered ? seconds * 1000 : Math.min(retry, seconds * 1000);
        retry = answered ? FIRST_RETRY : Math.min(retry * 2, seconds * 1000);
        timer = window.setTimeout(run, Math.max(wait, notBefore - Date.now()));
      }
    }
  };
  void run();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
  };
}

export interface Pair {
  label: string;
  base: string;
  quote: string;
  description: string;
  identifiers: string[];
}

export interface Row {
  kind: 'order' | 'placement' | 'fill';
  id: string;
  order_id: string;
  account: string;
  instrument: string;
  side: string;
  quantity: string;
  price: string;
  state: string;
  at: string;
  at_ns: number;
  last_change: string;
  sequence: number;
}

export interface Holding {
  account: string;
  instrument: string;
  side: string;
  quantity: string;
  settled: string;
  last_change: string;
}

export interface Latest {
  price?: string;
  kind?: string;
  at?: string;
  recorded_at?: string;
  dataset?: string;
  // Why the deployment declined it.
  refused?: string;
}

export interface Bar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  dataset: string;
}

export const pairQuery = (pair: Pair): Record<string, string> => ({ base: pair.base, quote: pair.quote });

/** A pair as the live channel names it, and the key of its latest price. */
export const pairName = (pair: Pair): string => `${pair.base}:${pair.quote ?? ''}`;
export const priceKey = (pair: Pair): string => `price:${pairName(pair)}`;
