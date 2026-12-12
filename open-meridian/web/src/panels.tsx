// The desk's panels, every one read-only: no control here places, amends,
// cancels or releases anything, and none calls a route that changes
// something (the wrapper serves none).
import { useEffect, useRef, useState } from 'react';
import { gapFrom, poll, priceKey, read } from './api';
import type { Gap, Latest, Pair, Row } from './api';
import { Away } from './away';
import { positions, useAccounts, useFeed } from './live';
import { FULL, open, pick, sayMissing, unwatch, useDesk, watch } from './store';
import { ChartView } from './chart';
import { dayAndClock } from './when';

function Refusal({ text }: { text: string }) {
  return (
    <p className="refused" role="status">
      <strong>Refused:</strong> {text}
    </p>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="empty">{text}</p>;
}

/** Text kept to one line: what does not fit is cut with an ellipsis, and
 * the whole of it is on hover. */
function OneLine({
  children,
  className = '',
  as: Tag = 'span',
  ...rest
}: {
  children: string;
  className?: string;
  as?: 'span' | 'dd';
} & Record<`data-${string}`, string>) {
  return (
    <Tag className={`line ${className}`.trim()} title={children || undefined} {...rest}>
      {children}
    </Tag>
  );
}

/** The schemes of a record's own ID, which a person is never shown (the
 * kit's rule): the platform's ID and the deployment's ID kept for life. */
const RECORD_ID_SCHEMES = new Set(['open_meridian', 'open_meridian_local']);

/** What a person reads for the instrument the desk points at, never its
 * record's ID: a pair by its two codes (`EUR in USD`); one instrument as the
 * kit names it, by its description with its ticker -- else its first other
 * identifier -- in brackets (`ProShares UltraPro QQQ (BBG000QBB0J3)`), and a
 * record with no description by that code alone. */
export function nameOf(pair: Pair): string {
  if (pair.quote) {
    const [base, quote] = pair.label.split('/');
    return quote ? `${base} in ${quote}` : pair.label;
  }
  const shown = (pair.identifiers ?? [])
    .map((each) => {
      const at = each.indexOf(':');
      return { scheme: each.slice(0, at), value: each.slice(at + 1) };
    })
    .filter((each) => each.value && !RECORD_ID_SCHEMES.has(each.scheme));
  const code = (shown.find((each) => each.scheme === 'ticker') ?? shown[0])?.value ?? '';
  const name = (pair.description ?? '').trim() || code || pair.label;
  return code && code !== name ? `${name} (${code})` : name;
}

const rowKey = (r: Row) => `${r.kind}:${r.id}`;

export function Blotter() {
  const { watched } = useDesk();
  const [rows, setRows] = useState<Row[]>([]);
  const named = useNames(
    rows.map((r) => [r.instrument, quoteOf(r.price)]),
    watched,
  );
  const accounts = useAccounts();
  const [problem, setProblem] = useState('');
  const [gap, setGap] = useState<Gap | null>(null);
  const [checked, setChecked] = useState('');
  const since = useRef('');

  // The accounts the rows were first read for. Once they change every row
  // is read again, cut to the accounts the person may read now, so none of
  // an account taken away stays.
  const cut = accounts?.join(',') ?? null;
  const first = useRef<string | null>(null);
  if (first.current === null) first.current = cut;
  const readFor = cut !== null && cut !== first.current ? cut : '';

  // Read every 10 seconds, what changed since the last read: the reporting
  // role is not delivered placements, so the blotter is not on the live
  // channel. With no answer the rows stay, and the read is tried again.
  useEffect(() => {
    since.current = '';
    let stopped = false;
    const stop = poll(async () => {
      const answer = await read<{ rows: Row[]; since: string; changed_only: boolean }>(
        'blotter',
        since.current ? { since: since.current } : {},
      );
      if (stopped) return true;
      if (answer.state === 'away') {
        setGap(gapFrom);
        return false;
      }
      setGap(null);
      if (answer.state === 'refused') {
        setProblem(answer.why);
        return true;
      }
      setProblem('');
      const { data } = answer;
      since.current = data.since;
      setRows((held) => {
        if (!data.changed_only) return data.rows;
        const merged = new Map(held.map((r) => [rowKey(r), r]));
        data.rows.forEach((r) => merged.set(rowKey(r), r));
        return [...merged.values()].sort((a, b) => b.at_ns - a.at_ns || b.sequence - a.sequence);
      });
      setChecked(new Date().toISOString().slice(11, 19) + 'Z');
      return true;
    }, 10);
    return () => {
      stopped = true;
      stop();
    };
  }, [readFor]);

  return (
    <section className="panel" data-panel="blotter">
      <header className="panel-head">
        <span className="line" title="Orders, placements and fills">
          Orders, placements and fills
        </span>
        <OneLine className="muted" data-accounts={accounts?.join(',') ?? ''}>
          {accounts === null ? '' : accounts.length ? `Accounts: ${accounts.join(', ')}` : 'No account'}
        </OneLine>
        {checked && <span className="muted line">read {checked}</span>}
      </header>
      <Away gap={gap} shown={checked ? 'last rows shown' : ''} />
      {problem ? (
        <Refusal text={problem} />
      ) : rows.length === 0 ? (
        <Empty text="No order, placement or fill on the accounts you may read." />
      ) : (
        <div className="table-wrap">
          <table className="grid">
            <thead>
              <tr>
                <th>Time</th>
                <th>Kind</th>
                <th>ID</th>
                <th>Account</th>
                <th>Instrument</th>
                <th>Side</th>
                <th className="num">Quantity</th>
                <th className="num">Price</th>
                <th>State</th>
                <th>Last change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr
                  key={rowKey(r)}
                  data-kind={r.kind}
                  data-instrument={r.instrument}
                  className="pickable"
                  title="Chart its instrument"
                  onClick={() => void chartRow(r.instrument, quoteOf(r.price), watched)}
                >
                  <td>{r.at}</td>
                  <td>{r.kind}</td>
                  <td>{r.id}</td>
                  <td>{r.account}</td>
                  <td className="instrument" title={r.instrument}>
                    {named(r.instrument, quoteOf(r.price))}
                  </td>
                  <td className={r.side.startsWith('buy') ? 'buy' : r.side ? 'sell' : ''}>{r.side}</td>
                  <td className="num">{r.quantity}</td>
                  <td className="num">{r.price}</td>
                  <td>{r.state}</td>
                  <td>{r.last_change}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Positions() {
  // From the live channel: the book's changes on the person's accounts.
  const feed = useFeed();
  const { watched } = useDesk();
  const rows = feed.read ? positions(feed.values) : null;
  const named = useNames(
    (rows ?? []).map((h) => [h.instrument, '']),
    watched,
  );
  return (
    <section className="panel" data-panel="positions">
      <header className="panel-head">
        <span>Positions</span>
      </header>
      <Away gap={feed.gap} shown={rows ? 'last positions shown' : ''} />
      {rows === null ? null : rows.length === 0 ? (
        <Empty text="No position on the accounts you may read." />
      ) : (
        <div className="table-wrap">
          <table className="grid">
            <thead>
              <tr>
                <th>Account</th>
                <th>Instrument</th>
                <th>Side</th>
                <th className="num">Trade-date quantity</th>
                <th className="num">Settled</th>
                <th>Last change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((h) => (
                <tr
                  key={`${h.account}:${h.instrument}`}
                  data-instrument={h.instrument}
                  className="pickable"
                  title="Chart its instrument"
                  onClick={() => void chartRow(h.instrument, '', watched)}
                >
                  <td>{h.account}</td>
                  <td className="instrument" title={h.instrument}>
                    {named(h.instrument, '')}
                  </td>
                  <td>{h.side}</td>
                  <td className="num">{h.quantity}</td>
                  <td className="num">{h.settled}</td>
                  <td>{h.last_change}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Looks a code, a pair, a FIGI, an ISIN, a ticker or an ID up in the
 * deployment's master, for the picker and the watchlist's add field alike:
 * the pair found, or what to say instead. */
async function lookUp(query: string, quiet = false): Promise<{ found?: Pair; said: string; unanswered?: boolean }> {
  const answer = await read<{ found: Pair | null; missing?: string }>('lookup', { q: query });
  if (answer.state === 'refused') return { said: answer.why };
  if (answer.state !== 'ok') {
    return { said: 'No answer; try again.', unanswered: true };
  }
  if (!answer.data.found) {
    const missing = answer.data.missing ?? '';
    if (!quiet) sayMissing(missing);
    return { said: `The deployment's master holds nothing for ${query.trim()}.${missing ? ` ${missing}` : ''}` };
  }
  return { found: answer.data.found, said: '' };
}

/** The currency a blotter row's price is in: its last word, a code. */
function quoteOf(price: string): string {
  const code = price.trim().split(/\s+/).pop() ?? '';
  return /^[A-Z]{3}$/.test(code) ? code : '';
}

/** The pair the watchlist holds a row's instrument in, against `quote`
 * where one is given. */
function heldPair(instrument: string, quote: string, watched: Pair[]): Pair | undefined {
  return watched.find((p) => p.base === instrument && p.quote && (!quote || p.label.endsWith(`/${quote}`)));
}

/** The pair a blotter or positions row's instrument is charted as, where
 * the watchlist holds none: for a currency, the pair of its code and
 * `quote`, or its code alone; else the instrument by its ID. `unanswered`
 * where a lookup had no answer. */
async function pairOf(instrument: string, quote: string, quiet = false): Promise<{ pair?: Pair; unanswered?: boolean }> {
  const { found, unanswered } = await lookUp(instrument, quiet);
  if (!found) return { unanswered };
  const code = codeOf(found);
  if (code) {
    const named = await lookUp(quote && quote !== code ? `${code}/${quote}` : code, quiet);
    if (named.found) return { pair: named.found };
    if (named.unanswered) return { pair: found, unanswered: true };
  }
  return { pair: found };
}

/** A currency's ISO 4217 code, from its identifiers. */
const codeOf = (pair: Pair): string | undefined =>
  pair.identifiers.find((each) => each.startsWith('iso4217:'))?.slice('iso4217:'.length);

/** Charts the instrument of a blotter or positions row, as the watchlist's
 * pick does: a pair the watchlist holds it in, else as `pairOf` finds it.
 * Nothing is placed or changed. */
async function chartRow(instrument: string, quote: string, watched: Pair[]): Promise<void> {
  const pair = heldPair(instrument, quote, watched) ?? (await pairOf(instrument, quote)).pair;
  if (pair) pick(pair);
}

/** What a row names its instrument by: the pair it charts as (EUR/USD), a
 * currency by its code, anything else as `nameOf` names it. */
function rowName(pair: Pair): string {
  if (pair.quote) return pair.label;
  return codeOf(pair) ?? nameOf(pair);
}

/** The names found for rows' instruments, by instrument and quote, kept for
 * the page's life; and when each was last asked for. */
const names = new Map<string, string>();
const asked = new Map<string, number>();
/** How long after a lookup with no answer a name is asked for again. */
const ASK_AGAIN_MS = 60_000;

/** Names each row's instrument as a click on the row charts it (`rowName`),
 * the record's ID until the name is found. A name the watchlist holds is
 * known at once; any other is looked up once, quietly. */
function useNames(rows: [string, string][], watched: Pair[]): (instrument: string, quote: string) => string {
  const [, found] = useState(0);
  const key = (instrument: string, quote: string) => `${instrument} ${quote}`;
  const wanted = [
    ...new Set(
      rows.filter(([instrument, quote]) => !heldPair(instrument, quote, watched)).map(([i, q]) => key(i, q)),
    ),
  ]
    .filter((each) => !names.has(each))
    .join('|');
  useEffect(() => {
    if (!wanted) return;
    for (const each of wanted.split('|')) {
      const last = asked.get(each);
      if (last !== undefined && Date.now() - last < ASK_AGAIN_MS) continue;
      asked.set(each, Date.now());
      const [instrument, quote] = each.split(' ');
      void pairOf(instrument, quote ?? '', true).then(({ pair, unanswered }) => {
        if (unanswered) return;
        names.set(each, pair ? rowName(pair) : instrument);
        found((n) => n + 1);
      });
    }
  }, [wanted]);
  return (instrument, quote) => {
    const held = heldPair(instrument, quote, watched);
    return held ? held.label : (names.get(key(instrument, quote)) ?? instrument);
  };
}

function Quote({ pair, active }: { pair: Pair; active: boolean }) {
  // From the live channel: the lake's latest price, as it is recorded.
  const { values, gap } = useFeed();
  const value = values.get(priceKey(pair));
  const latest: Latest | null = value ? value.f : null;
  const problem = latest?.refused ?? '';
  return (
    <tr data-pair={pair.label} className={active ? 'active' : ''} data-gap-since={gap?.since ?? ''}>
      <td className="remove">
        <button
          type="button"
          className="ghost"
          data-action="unwatch"
          aria-label={`Stop watching ${pair.label}`}
          title={`Stop watching ${pair.label}`}
          onClick={() => unwatch(pair.label)}
        >
          ×
        </button>
      </td>
      <td className="pair">
        <button type="button" className="link" title={pair.label} onClick={() => pick(pair)}>
          {pair.label}
        </button>
      </td>
      {problem ? (
        <td colSpan={3} className="fit" title={problem}>
          <Refusal text={problem} />
        </td>
      ) : latest && latest.price ? (
        <>
          <td className="num price">{latest.price}</td>
          <td className="time" data-at={latest.at} title={latest.at}>
            {dayAndClock(latest.at ?? '')}
          </td>
          <td className="muted dataset fit" title={latest.dataset}>
            {latest.dataset}
          </td>
        </>
      ) : (
        <td colSpan={3} className="muted fit">
          {value ? value.why : ''}
        </td>
      )}
    </tr>
  );
}

export function Watchlist() {
  const { watched, picked, missing } = useDesk();
  const { gap } = useFeed();
  const [asked, setAsked] = useState('');
  const [said, setSaid] = useState('');

  const add = async (query: string) => {
    if (!query.trim()) return;
    setSaid('Looking it up…');
    const { found, said: why } = await lookUp(query);
    setSaid(why);
    if (found) {
      if (watch(found)) setAsked('');
      else setSaid(FULL);
    }
  };

  return (
    <section className="panel" data-panel="watchlist">
      <header className="panel-head">
        <span>Watchlist</span>
        <span className="muted line" title="Latest price, as the lake records it">
          Latest price, as recorded
        </span>
        <form
          className="watch-add"
          onSubmit={(e) => {
            e.preventDefault();
            void add(asked);
          }}
        >
          <label htmlFor="watch-add" className="hidden-label">
            Add to the watchlist
          </label>
          <input
            id="watch-add"
            name="watch-add"
            value={asked}
            placeholder="Add: EUR/USD, a code, a FIGI, an ISIN or an ID"
            onChange={(e) => setAsked(e.target.value)}
            autoComplete="off"
          />
          <button type="submit">Add</button>
        </form>
      </header>
      {said && (
        <p className="muted said" role="status" data-said>
          {said}
        </p>
      )}
      <Away gap={gap} shown={watched.length ? 'last prices shown' : ''} />
      {watched.length === 0 ? (
        <Empty text={missing || 'Add an instrument above, or pick one, to watch it.'} />
      ) : (
        <div className="table-wrap">
          <table className="grid watch">
            <thead>
              <tr>
                <th>
                  <span className="hidden-label">Remove</span>
                </th>
                <th>Instrument</th>
                <th className="num">Price</th>
                <th>Time (UTC)</th>
                <th>Dataset</th>
              </tr>
            </thead>
            <tbody>
              {watched.map((p) => (
                <Quote key={p.label} pair={p} active={picked?.label === p.label} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Chart() {
  const { picked, missing } = useDesk();
  return (
    <section className="panel" data-panel="chart">
      {picked ? <ChartView pair={picked} /> : <Empty text={missing || 'Pick an instrument to chart it.'} />}
    </section>
  );
}

export function Picker() {
  const [asked, setAsked] = useState('');
  const [said, setSaid] = useState('');
  const { picked } = useDesk();

  const look = async (query: string) => {
    if (!query.trim()) return;
    setSaid('Looking it up…');
    const { found, said: why } = await lookUp(query);
    setSaid(why);
    // Charted either way; watched too where the watchlist has room.
    if (found && !pick(found)) setSaid(FULL);
  };

  useEffect(() => {
    // The desk opens on a pair, so its panels show something at once; looked
    // up again until it is answered.
    if (picked) return;
    return poll(async () => {
      setSaid('Looking it up…');
      const { found, said: why, unanswered } = await lookUp('EUR/USD');
      setSaid(why);
      if (found) open(found);
      return !unanswered;
    }, 30, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <section className="panel" data-panel="picker">
      <form
        className="picker"
        onSubmit={(e) => {
          e.preventDefault();
          void look(asked);
        }}
      >
        <label htmlFor="pick">Instrument</label>
        <input
          id="pick"
          name="pick"
          value={asked}
          placeholder="EUR/USD, a code, a FIGI, an ISIN, a ticker or an ID"
          onChange={(e) => setAsked(e.target.value)}
          autoComplete="off"
        />
        <button type="submit">Show</button>
      </form>
      {said && <p className="muted" role="status">{said}</p>}
      {picked && (
        <dl className="picked" data-picked={picked.label}>
          <dt>Showing</dt>
          <OneLine as="dd">{picked.label}</OneLine>
          <dt>Instrument</dt>
          <OneLine as="dd">{nameOf(picked)}</OneLine>
        </dl>
      )}
      <p className="muted small">Looked up by identifier in the deployment's master; the watchlist and the chart follow.</p>
    </section>
  );
}
