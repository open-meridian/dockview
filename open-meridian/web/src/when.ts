// Moments as the desk's panels show them, in UTC, shorter than ISO 8601 so a
// row stays on one line: no year, and no seconds.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function parsed(iso: string): Date | null {
  const at = new Date(iso);
  return iso && !Number.isNaN(at.getTime()) ? at : null;
}

const two = (n: number) => String(n).padStart(2, '0');

/** "30 Nov". */
export function day(iso: string): string {
  const at = parsed(iso);
  return at ? `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]}` : iso;
}

/** "16:11Z". */
export function clock(iso: string): string {
  const at = parsed(iso);
  return at ? `${two(at.getUTCHours())}:${two(at.getUTCMinutes())}Z` : iso;
}

/** "20 Nov 16:00Z": a watchlist row's time. */
export function dayAndClock(iso: string): string {
  return parsed(iso) ? `${day(iso)} ${clock(iso)}` : iso;
}

/** "16:11Z" today (UTC), "20 Nov 16:00Z" on another day. */
export function since(iso: string, now: Date = new Date()): string {
  const at = parsed(iso);
  if (!at) return iso;
  return at.toISOString().slice(0, 10) === now.toISOString().slice(0, 10) ? clock(iso) : dayAndClock(iso);
}
