// What a panel says while it has no answer: it keeps what it shows, and
// says since when, or that the person is signed out with the way back in.
// The desk asks again by itself; nothing here needs a reload.
import type { Gap } from './api';

/** "16:11:05Z": the gap's start, in UTC as every time on the desk. */
export const sinceClock = (gap: Gap): string => `${gap.since.slice(11, 19)}Z`;

/** What a gap says in a line: `shown` names what is still on screen. */
export function gapText(gap: Gap, shown = ''): string {
  if (gap.signedOut) return 'Signed out.';
  return `No answer since ${sinceClock(gap)}${shown ? `; ${shown}` : ''}.`;
}

/** The way to sign in again: the desk's own address, a plain navigation of
 * the whole window, which the host routes through sign-in. Every sign-in is
 * a fresh one: nothing here says the session is resumed. */
export function SignIn() {
  return (
    <a href="/" target="_top" data-action="sign-in">
      Sign in again
    </a>
  );
}

export function Away({ gap, shown = '' }: { gap: Gap | null; shown?: string }) {
  if (!gap) return null;
  return (
    <p className="away" role="status" data-gap-since={gap.since} data-signed-out={gap.signedOut ? 'yes' : undefined}>
      {gapText(gap, shown)}
      {gap.signedOut && (
        <>
          {' '}
          <SignIn />; the desk keeps trying.
        </>
      )}
    </p>
  );
}
