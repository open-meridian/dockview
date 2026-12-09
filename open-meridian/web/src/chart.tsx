// The price chart: OpenAlgo Charts' base engine, fed by our own adapter from
// the wrapper's bar routes. Not used of it: its data feeds, its CDN build,
// its symbol search, its widget tier (with its browser-saved drawings and
// layouts) and its trade tier (with its order hooks). Its corner branding and
// watermark are off; it is themed from the kit's tokens. It follows its
// container's size itself.
//
// The pair's latest price (the watchlist's read) is drawn as a horizontal
// line over the bars, labelled with its value, dataset and time; the bars and
// the latest price are never blended into one series. Where they come from
// different datasets, the header names both.
//
// The latest price comes over the desk's live channel (live.ts). The bars
// are read, every 30 seconds: a view keeps one bar for each dataset and
// instrument whatever its length, so it cannot feed a chart of one length.
// With no answer the chart keeps its bars, marks since when, and reads
// again by itself.
import { useEffect, useRef, useState } from 'react';
import { createChart, darkTheme, lightTheme } from 'openalgo-charts';
import type { Chart as Engine, ChartTheme, PriceLine } from 'openalgo-charts';
import { gapFrom, pairQuery, poll, priceKey, read } from './api';
import type { Answer, Bar, Gap, Latest, Pair } from './api';
import { Away } from './away';
import { useFeed } from './live';
import { day, since } from './when';

/** A kit token's value on the page, or the fallback. */
function token(name: string, fallback: string, at: Element = document.documentElement): string {
  const value = getComputedStyle(at).getPropertyValue(name).trim();
  return value || fallback;
}

/** The chart's colours from the kit's tokens, over the engine's own theme
 * for the person's light or dark mode. */
export function kitTheme(at: Element): ChartTheme {
  const dark = window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false;
  const base = dark ? darkTheme : lightTheme;
  const up = token('--buy', base.upColor, at);
  const down = token('--sell', base.downColor, at);
  return {
    ...base,
    background: token('--card', base.background, at),
    grid: token('--line-soft', base.grid, at),
    axisText: token('--ink-soft', base.axisText, at),
    axisLine: token('--line', base.axisLine, at),
    paneSeparator: token('--line', base.paneSeparator, at),
    crosshair: token('--ink-faint', base.crosshair, at),
    upColor: up,
    downColor: down,
    wickUpColor: up,
    wickDownColor: down,
    lineColor: token('--accent', base.lineColor, at),
    lastPriceUp: up,
    lastPriceDown: down,
    buy: up,
    sell: down,
  };
}

/** Our feed adapter: the wrapper's bars, as the engine takes them. */
export const barsFor = (pair: Pair, interval: string): Promise<Answer<{ bars: Bar[] }>> =>
  read<{ bars: Bar[] }>('bars', { ...pairQuery(pair), interval });

/** What the header says of the bars and the latest price: both datasets
 * where they differ, one where they are the same. */
export function sources(last: Bar | null, latest: Latest | null, now: Date = new Date()): string {
  const lastTime = last ? new Date(last.time * 1000).toISOString().replace('.000Z', 'Z') : '';
  const bars = last ? `Last bar ${lastTime}, close ${last.close} (${last.dataset})` : '';
  if (!latest?.price) return bars;
  const at = since(latest.at ?? '', now);
  if (last && latest.dataset !== last.dataset) {
    return `bars: ${last.dataset} to ${day(lastTime)} · latest: ${latest.dataset} ${latest.price} at ${at}`;
  }
  return [bars, `latest ${latest.price} at ${at}`].filter(Boolean).join(' · ');
}

const utcDay = (): string => new Date().toISOString().slice(0, 10);

/** Today's date in UTC, looked at every minute: a time said without its
 * date ("16:00Z") is said with it once the day has turned. */
function useUtcDay(): string {
  const [today, setToday] = useState(utcDay);
  useEffect(() => {
    const timer = window.setInterval(() => setToday(utcDay()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  return today;
}

export function ChartView({ pair }: { pair: Pair }) {
  const holder = useRef<HTMLDivElement>(null);
  const engine = useRef<Engine | null>(null);
  const [intervals, setIntervals] = useState<string[] | null>(null);
  const [interval, setInterval] = useState('');
  const [problem, setProblem] = useState('');
  const [gap, setGap] = useState<Gap | null>(null);
  const [last, setLast] = useState<Bar | null>(null);
  const line = useRef<PriceLine | null>(null);
  const feed = useFeed();
  const value = feed.values.get(priceKey(pair));
  const latest: Latest | null = value?.f.price ? value.f : null;
  const today = useUtcDay();

  useEffect(() => {
    setIntervals(null);
    setProblem('');
    setGap(null);
    setLast(null);
    // Asked again every 30 seconds while no length is held, as the bars are
    // read again: a lake that has just asked a data plugin for them holds
    // them once it answers. Asked again sooner after no answer.
    const stop = poll(async () => {
      const answer = await read<{ intervals: string[] }>('intervals', pairQuery(pair));
      if (answer.state === 'away') {
        setGap(gapFrom);
        return false;
      }
      setGap(null);
      if (answer.state === 'refused') {
        setProblem(answer.why);
        setIntervals([]);
        return true;
      }
      const held = answer.data.intervals;
      setProblem('');
      setIntervals(held);
      setInterval((now) => (held.includes(now) ? now : (held.at(-1) ?? '')));
      if (held.length) stop();
      return true;
    }, 30);
    return stop;
  }, [pair.label]);

  useEffect(() => {
    const el = holder.current;
    if (!el || !interval) return;
    const chart = createChart(el, {
      theme: kitTheme(el),
      branding: false,
      watermark: false,
      timezone: 'UTC',
    });
    engine.current = chart;
    const series = chart.addSeries('candlestick');
    line.current = null;
    let drawn = '';
    const stop = poll(async () => {
      const answer = await barsFor(pair, interval);
      if (answer.state === 'away') {
        // The bars drawn stay drawn.
        setGap(gapFrom);
        return false;
      }
      setGap(null);
      if (answer.state === 'refused') {
        setProblem(answer.why);
        return true;
      }
      setProblem('');
      const bars = answer.data.bars ?? [];
      const said = JSON.stringify(bars);
      if (said !== drawn) {
        drawn = said;
        series.setData(bars.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })));
        setLast(bars.at(-1) ?? null);
        chart.fitContent();
      }
      return true;
    }, 30);
    return () => {
      stop();
      chart.destroy();
      engine.current = null;
      line.current = null;
    };
  }, [pair.label, interval]);

  // The latest price as its own line, never a point of the bars' series;
  // moved as the live channel says a later one.
  useEffect(() => {
    const el = holder.current;
    const on = engine.current;
    if (!el || !on) return;
    const price = latest?.price ? Number(latest.price) : NaN;
    if (!latest || !Number.isFinite(price)) {
      if (line.current) on.removePrimitive(line.current);
      line.current = null;
      return;
    }
    // Drawn again when the day turns, so its time is said with its date.
    const label = `${latest.price} · ${latest.dataset ?? ''} · ${since(latest.at ?? '')}`;
    if (line.current) {
      line.current.setOptions({ price, label });
    } else {
      line.current = on.addPriceLine({
        id: 'latest',
        price,
        label,
        color: token('--accent', kitTheme(el).lineColor, el),
        lineStyle: 'dashed',
      });
    }
  }, [pair.label, interval, latest?.price, latest?.at, latest?.dataset, today]);

  const at = since(latest?.at ?? '');
  const away = gap ?? feed.gap;
  const lastTime = last ? new Date(last.time * 1000).toISOString().replace('.000Z', 'Z') : '';
  const drawn = latest?.price && interval && !problem ? latest.price : '';
  return (
    <div
      className="chart"
      data-chart={pair.label}
      data-latest-line={drawn}
      data-latest-at={drawn ? at : ''}
      data-gap-since={away?.since ?? ''}
    >
      <header className="panel-head">
        <span>{pair.label}</span>
        <span className="intervals">
          {(intervals ?? []).map((each) => (
            <button
              key={each}
              type="button"
              className={each === interval ? 'on' : ''}
              aria-pressed={each === interval}
              onClick={() => setInterval(each)}
            >
              {each}
            </button>
          ))}
        </span>
        <span
          className="muted"
          data-last-bar={lastTime}
          data-bars-dataset={last?.dataset ?? ''}
          data-latest-dataset={latest?.dataset ?? ''}
        >
          {sources(last, latest)}
        </span>
      </header>
      <Away gap={away} shown={last ? 'last bars shown' : ''} />
      {problem ? (
        <p className="refused" role="status">
          <strong>Refused:</strong> {problem}
        </p>
      ) : intervals !== null && intervals.length === 0 ? (
        <p className="empty">The lake holds no bars of {pair.label} at any length.</p>
      ) : null}
      <div className="chart-canvas" ref={holder} hidden={!!problem || !interval} />
    </div>
  );
}
