// What a panel says while it has no answer: it keeps what it shows, and
// says since when. The desk asks again by itself; nothing here needs a
// reload. A session that ended is not said apart: a desk that is the whole
// window leaves for sign-in, and one framed in the dashboard's page says
// this until the dashboard's page takes it there (api.ts).
import type { Gap } from './api';

/** "16:11:05Z": the gap's start, in UTC as every time on the desk. */
export const sinceClock = (gap: Gap): string => `${gap.since.slice(11, 19)}Z`;

/** What a gap says in a line: `shown` names what is still on screen. */
export function gapText(gap: Gap, shown = ''): string {
  return `No answer since ${sinceClock(gap)}${shown ? `; ${shown}` : ''}.`;
}

export function Away({ gap, shown = '' }: { gap: Gap | null; shown?: string }) {
  if (!gap) return null;
  return (
    <p className="away" role="status" data-gap-since={gap.since}>
      {gapText(gap, shown)}
    </p>
  );
}
