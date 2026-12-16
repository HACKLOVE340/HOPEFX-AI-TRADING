/**
 * A message the page cannot use must be reported, never swallowed.
 *
 * Measured on the running deployment, then read in the source. `/nuclear` reported **`NUCLEAR WS: LIVE`**
 * while its chart, price and nuclear panels were empty. The socket really was open — and it was sending a
 * snapshot every two seconds that the page threw away:
 *
 *     server  →  {"type": "nuclear_chart_update", "data": {severity: 0, nuclear_level: 0, action: "normal", …}}
 *     client  →  const m = msg as NuclearChartState;  if (m.nuclear != null) setChartState(m)
 *
 * `data` was never unwrapped, `m.nuclear` was always `undefined`, and the `if` had no `else`: no counter, no
 * log, nothing on screen. Two seconds of real data, discarded, for as long as the page was open — under a
 * label that said LIVE.
 *
 * The rules this file holds to (`lib/nuclearProtocol.ts`):
 *   1. a frame is classified by **what it carries**, never by the `type` string it claims;
 *   2. the `data` envelope is unwrapped, because that is where the server puts the payload;
 *   3. a status snapshot is applied as a status snapshot — it must not be dressed up as a chart update;
 *   4. anything unreadable is counted, with a reason the page can show;
 *   5. `LIVE` requires data, not merely a socket.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { feedLine, readMessage, transportLabel, type FeedState } from '../features/chart-bot/lib/nuclearProtocol';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

/** The frame the endpoint was measured sending, byte for byte in shape. */
const OBSERVED_STATUS_FRAME = JSON.stringify({
  type: 'nuclear_chart_update',
  data: {
    severity: 0,
    action: 'normal',
    nuclear_level: 0,
    trading_paused: false,
    confidence: 0.0,
    explanation: 'rule-based system triggered NORMAL with 0% confidence (severity 0/10) → normal.',
    matched_terms: [],
    event_count: 0,
  },
});

const feed = (over: Partial<FeedState> = {}): FeedState => ({
  wsStatus: 'connected',
  received: 0,
  applied: 0,
  dropped: 0,
  lastDiagnosis: null,
  chartReady: false,
  connectedSince: 1_000,
  lastMessageAt: null,
  now: 1_000,
  ...over,
});

describe('reading a frame for what it is', () => {
  it('unwraps the data envelope and calls an observed status snapshot a status snapshot', () => {
    const read = readMessage(OBSERVED_STATUS_FRAME);
    expect(read.kind).toBe('status_snapshot');
    // The payload is the thing inside `data` — the level the old guard never looked at.
    expect(read.payload?.severity).toBe(0);
    expect(read.payload?.action).toBe('normal');
    // For what it is, the snapshot is complete…
    expect(read.missing).toEqual([]);
    // …and for what the chart needs, it brought none of it. Both statements are true; the page shows the second.
    expect(read.chartFieldsMissing).toEqual(['ts', 'price', 'bars']);
    expect(read.diagnosis).toMatch(/no .*bars/i);
  });

  it('still reads a flat chart snapshot, which is what the chart engine produces', () => {
    const flat = JSON.stringify({
      type: 'nuclear_chart_update',
      ts: 1_792_190_198_335,
      price: { bid: 2649.85, ask: 2650.15, mid: 2650.0, source: 'cached' },
      bars: { '1m': [], '5m': [], '1h': [] },
      nuclear: { severity: 0, action: 'normal' },
    });
    const read = readMessage(flat);
    expect(read.kind).toBe('chart_state');
    expect(read.present).toEqual(['ts', 'price', 'bars']);
    expect(read.missing).toEqual([]);
    // Nothing to explain, so it says nothing.
    expect(read.diagnosis).toBeNull();
  });

  it('names the fields an incomplete chart snapshot did not bring', () => {
    const partial = JSON.stringify({ type: 'nuclear_chart_update', bars: { '1m': [] } });
    const read = readMessage(partial);
    expect(read.kind).toBe('chart_state');
    expect(read.present).toEqual(['bars']);
    expect(read.missing).toEqual(['ts', 'price']);
    expect(read.chartFieldsMissing).toEqual(['ts', 'price']);
    expect(read.diagnosis).toMatch(/without ts, price/);
  });

  it('classifies a chart update by content, because that is the type measured lying', () => {
    const statusHiddenInChartUpdate = JSON.stringify({
      type: 'nuclear_chart_update',
      data: { severity: 9, nuclear_level: 3, action: 'nuclear_mode', trading_paused: true },
    });
    expect(readMessage(statusHiddenInChartUpdate).kind).toBe('status_snapshot');
    // An unknown type with candles in it is still a chart snapshot — content, not vocabulary.
    expect(readMessage(JSON.stringify({ type: 'chart_update', bars: { '1m': [] } })).kind).toBe('chart_state');
    const read = readMessage(JSON.stringify({ type: 'nuclear_chart_update', data: { something: 'else' } }));
    expect(read.kind).toBe('malformed');
    expect(read.diagnosis).toMatch(/unrecognised/i);
  });

  it('keeps an alert an alert, even though it carries a severity and a timestamp', () => {
    // Content-first for everything would read this as a status snapshot and lose the alert path.
    const alert = readMessage(
      JSON.stringify({ type: 'nuclear_alert', data: { severity: 9, action: 'nuclear_mode', ts: '2026-10-16T00:00:00Z' } }),
    );
    expect(alert.kind).toBe('alert');
    expect(alert.messageType).toBe('nuclear_alert');
    expect(alert.payload?.severity).toBe(9);
  });

  it('remembers the frame name it was given, since the payload is unwrapped', () => {
    const resume = readMessage(JSON.stringify({ type: 'nuclear_resume', data: { ts: '2026-10-16T00:00:00Z' } }));
    expect(resume.kind).toBe('control');
    expect(resume.messageType).toBe('nuclear_resume');
  });

  it('reports a frame it cannot parse instead of returning nothing', () => {
    for (const bad of ['not json at all', '[]', JSON.stringify(42), 42, null]) {
      const read = readMessage(bad);
      expect(read.kind).toBe('malformed');
      // The rule: never a silent drop. There is always something to say.
      expect(read.diagnosis).toBeTruthy();
    }
  });

  it('leaves handshake traffic unremarkable', () => {
    for (const type of ['connected', 'auth_ok', 'pong', 'heartbeat', 'nuclear_resume', 'error']) {
      const read = readMessage(JSON.stringify({ type }));
      expect(read.kind).toBe('control');
      expect(read.diagnosis).toBeNull();
    }
  });
});

describe('the transport label is derived from data, not from a socket', () => {
  it('refuses LIVE while nothing has arrived to show', () => {
    // This is the state the page was in: socket open, chart empty, label LIVE.
    expect(transportLabel(feed({ wsStatus: 'connected', chartReady: false })).label).toBe('WS UP · NO DATA');
    expect(transportLabel(feed({ wsStatus: 'connected', chartReady: true })).label).toBe('LIVE');
  });

  it('says which of the two is missing', () => {
    const line = feedLine(feed({ received: 7, applied: 7, connectedSince: 1_000, now: 31_000 }));
    expect(line).toMatch(/connected for 30s/i);
    expect(line).toMatch(/7 status snapshots/);
    expect(line).toMatch(/no price or candles/i);
  });

  it('does not repeat "connected" when there is nothing to report', () => {
    // A chart with data needs no caption; a quiet page is not a broken one.
    expect(feedLine(feed({ chartReady: true, received: 4, applied: 4 }))).toBeNull();
  });

  it('counts the messages it could not use and says why', () => {
    const line = feedLine(
      feed({ received: 10, applied: 9, dropped: 1, lastDiagnosis: 'A frame arrived that is not JSON (…).' }),
    );
    expect(line).toMatch(/1 of 10 messages/);
    expect(line).toMatch(/not JSON/);
  });

  it('says plainly when nothing on the page is live', () => {
    expect(feedLine(feed({ wsStatus: 'disconnected', lastMessageAt: 1_000, now: 11_000 }))).toMatch(
      /not connected, so nothing on this page is live/i,
    );
    expect(feedLine(feed({ wsStatus: 'unavailable' }))).toMatch(/did not load on the server/i);
    expect(feedLine(feed({ wsStatus: 'connecting' }))).toMatch(/Connecting/i);
  });
});

describe('the page uses the reader rather than casting the frame', () => {
  it('routes frames through readMessage and counts what it could not use', () => {
    const hook = read('features/chart-bot/hooks/useNuclearWS.ts');
    expect(hook).toMatch(/readMessage\(raw\)/);
    expect(hook).toMatch(/noteMessage\(\{ applied: true \}\)/);
    expect(hook).toMatch(/noteMessage\(\{ applied: false, diagnosis: read\.diagnosis \}\)/);
    // The exact expression that dropped every snapshot.
    expect(hook).not.toMatch(/msg as NuclearChartState/);
    // A status snapshot has its own path; it is not pushed through the chart contract.
    expect(hook).toMatch(/setStatusSnapshot/);
    const dashboard = read('features/chart-bot/components/NuclearDashboard.tsx');
    expect(dashboard).toMatch(/transportLabel\(feed\)/);
    expect(dashboard).toMatch(/feedLine\(feed\)/);
    // The old mapping, which called an open socket LIVE.
    expect(dashboard).not.toMatch(/status === 'connected'\s+\? 'LIVE'/);
  });

  it('makes the page header use the same rule as the bar, so the two cannot disagree', () => {
    // The header badge read `● LIVE` as literal text while the bar under it said `WS UP · NO DATA`.
    // Two statements about one socket, one of them true.
    const page = read('pages/NuclearDashboardPage.tsx');
    const code = page.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
    expect(code).not.toMatch(/● LIVE/);
    expect(code).toMatch(/badge=\{<LiveBadge \/>\}/);
    expect(code).toMatch(/transportLabel\(feed\)/);
    expect(code).toMatch(/feedLine\(feed\)/);
  });

  it('keeps the store able to say what arrived', () => {
    const store = read('features/chart-bot/store/nuclear-store.ts');
    for (const field of ['feedReceived', 'feedApplied', 'feedDropped', 'feedLastDiagnosis', 'feedConnectedSince']) {
      expect(store).toMatch(new RegExp(field));
    }
    expect(store).toMatch(/feedDropped: state\.feedDropped \+ \(applied \? 0 : 1\)/);
  });
});
