/**
 * Five more surfaces, one mechanism: the board is built from the answer the page already holds.
 *
 * The structural fix (F-254) made the exchange that produced a figure a level of the drill, so a
 * shallow or empty payload no longer ends the walk. This file pins the five boards that were
 * mounted on top of it — journal, research, performance, news and signals — to the three rules the
 * owner's acceptance rests on:
 *
 *   1. Every source the page reads is a door: it reaches the exchange, and through it at least five
 *      levels (four when the payload is an empty container, which is still an answer).
 *   2. The figures are the payload's. A board may not add a total the server did not send, and a
 *      read this tab defers must say so instead of rendering as a failure or as zero.
 *   3. A control acts in place: the board's reload calls the page's own refetch.
 *
 * The builders are exported from the pages precisely so this contract can be checked without a
 * browser; the browser proof then checks the same board is on the page and paints.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  markExchangeEnd,
  markExchangeStart,
  resetExchangeLedger,
} from '../hub/spatial/provenance';
import { describeAuto, drillFromAuto } from '../hub/spatial/autoScene';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { journalBoardConfig } from '../pages/TradeJournal';
import { researchBoardConfig } from '../pages/ResearchPage';
import { performanceBoardConfig } from '../pages/Performance';
import { newsBoardConfig } from '../pages/NewsSentiment';
import { signalBoardConfig } from '../pages/SocialFeed';

/** Record the read that would have produced this payload, as the instrumented client does. */
function record(endpoint: string, data: unknown, status = 200, durationMs = 40): void {
  const config = { method: 'get', url: endpoint.replace(/^\/api/, ''), baseURL: '/api' };
  markExchangeStart(config, 1_000);
  markExchangeEnd(
    config,
    { status, data, headers: { 'content-type': 'application/json', 'x-request-id': `req-${endpoint}` } },
    undefined,
    1_000 + durationMs,
  );
}

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};

const depthOf = (node: DrillNode, target: string, depth = 1): number => {
  if (node.id === target) return depth;
  for (const child of node.children ?? []) {
    const d = depthOf(child, target, depth + 1);
    if (d > 0) return d;
  }
  return 0;
};

const maxDepth = (node: DrillNode): number =>
  Math.max(1, ...(node.children ?? []).map((child) => 1 + maxDepth(child)));

/** Every label and value in the subtree, in one string — the reader's view of a walk. */
const text = (node: DrillNode): string => {
  const mine = [
    node.title,
    node.subtitle ?? '',
    ...(node.fields ?? []).map((f) => `${f.label}=${String(f.value)}`),
    ...(node.children ?? []).map(text),
  ];
  return mine.join(' | ');
};

const sourceOf = (config: AutoBoardConfig, id: string): DrillNode => {
  const root = drillFromAuto(config);
  const node = find(root, `auto:${config.id}:${id}`);
  if (!node) throw new Error(`no source ${id} on the ${config.id} board`);
  return node;
};

beforeEach(() => resetExchangeLedger());

describe('the journal board is the three answers the page already holds', () => {
  const build = () =>
    journalBoardConfig({
      trades: [],
      stats: {
        total_trades: 0, win_rate: 0, avg_pnl: 0, best_trade_pnl: 0, worst_trade_pnl: 0,
        by_tag: [], by_emotion: [], rule_deviation_count: 0,
      },
      mistakes: [],
      loading: false,
      filterTag: 'swing',
      reload: vi.fn(),
    });

  it('names the three endpoints, including the tag that was applied', () => {
    const config = build();
    expect(config.sources.map((s) => s.endpoint)).toEqual([
      '/api/journal/trades',
      '/api/journal/stats',
      '/api/journal/mistakes',
    ]);
    expect(config.sources[0]?.params).toEqual({ tag: 'swing' });
    const ladder = sourceOf(config, 'trades').fields?.find((f) => f.key === 'params');
    expect(ladder?.value).toBe('tag=swing');
  });

  it('reaches the exchange behind the statistics even though every number is zero', () => {
    record('/api/journal/stats', { total_trades: 0, win_rate: 0, by_tag: [], by_emotion: [] }, 200, 12);
    const config = build();
    const stats = sourceOf(config, 'stats');
    expect(maxDepth(stats)).toBeGreaterThanOrEqual(5);
    const exchange = find(stats, 'auto:journal:stats:ex:exchange');
    expect(exchange).not.toBeNull();
    expect(text(exchange!)).toContain('GET /api/journal/stats');
    // The zero is the payload's zero — not a placeholder the page substituted for an absence.
    expect(text(find(stats, 'auto:journal:stats:payload:tree') ?? stats)).toContain('win_rate');
  });

  it('keeps an empty list an empty answer with the exchange still under it', () => {
    record('/api/journal/trades', []);
    const trades = sourceOf(build(), 'trades');
    expect(maxDepth(trades)).toBeGreaterThanOrEqual(4);
    expect(text(trades)).toContain('0 entries');
    expect(text(trades)).toContain('GET /api/journal/trades');
  });

  it('does not claim a zero when the statistics read failed', () => {
    const config = journalBoardConfig({
      trades: [], stats: null, mistakes: [], loading: false, filterTag: '',
      reload: vi.fn(),
    });
    const stats = sourceOf(config, 'stats');
    expect(stats.kind).toBe('risk');
    expect(text(stats)).toContain('read failed');
    expect(text(stats)).toContain('statistics read did not answer');
    expect(text(stats)).not.toContain('win_rate=0');
  });

  it('reloads in place through the page’s own refetch', () => {
    const reload = vi.fn();
    const config = journalBoardConfig({
      trades: [], stats: null, mistakes: [], loading: false, filterTag: '', reload,
    });
    drillFromAuto(config).actions?.find((a) => a.id === 'auto:journal:reload')?.run();
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

describe('the research board reads notebooks and templates', () => {
  const config = () =>
    researchBoardConfig({
      notebooks: { notebooks: [], total: 0 },
      notebooksLoading: false,
      templates: {
        templates: [
          { id: 'strategy_development', title: 'Strategy Development Template' },
        ] as never,
      },
    });

  it('carries both endpoints and the count the server sent', () => {
    const c = config();
    expect(c.sources.map((s) => s.endpoint)).toEqual([
      '/api/research/notebooks',
      '/api/research/templates',
    ]);
    expect(c.sources[0]?.note).toBe('0 notebooks');
  });

  it('opens the template it was given down to its title', () => {
    record('/api/research/templates', {
      templates: [{ id: 'strategy_development', title: 'Strategy Development Template' }],
    }, 200, 31);
    const templates = sourceOf(config(), 'templates');
    expect(maxDepth(templates)).toBeGreaterThanOrEqual(5);
    expect(text(templates)).toContain('Strategy Development Template');
  });

  it('says “empty”, not “failed”, for the empty notebook list', () => {
    record('/api/research/notebooks', { notebooks: [] });
    const notebooks = sourceOf(config(), 'notebooks');
    expect(notebooks.kind).not.toBe('risk');
    expect(text(notebooks)).toContain('0 entries');
    expect(text(notebooks)).not.toContain('read failed');
  });
});

describe('the performance board separates a deferred read from a failed one', () => {
  const summary = { data: { total_trades: 0, win_rate: null, sharpe: null }, isLoading: false, isError: false };
  const equity = { data: [], isLoading: false, isError: false };

  it('marks the two tab-deferred reads as unread, with the reason, and not as failures', () => {
    const c = performanceBoardConfig({
      summary, equity,
      trades: { data: undefined, isLoading: false, isError: false },
      weekly: { data: undefined, isLoading: false, isError: false },
    });
    expect(c.sources.map((s) => s.state)).toEqual(['ready', 'ready', 'loading', 'loading']);
    expect(c.sources[2]?.note).toBe('read when the overview or trades tab opens');
    expect(c.sources[3]?.note).toBe('read when the weekly tab opens');
  });

  it('opens the weekly answer to the period the server named', () => {
    record('/api/performance/account/weekly', {
      period: 'Last 7 days', net_pnl: 0, total_trades: 0, win_rate: null, sharpe_ratio: null,
    }, 200, 55);
    const weekly = sourceOf(performanceBoardConfig({
      summary, equity,
      trades: { data: undefined, isLoading: false, isError: false },
      weekly: {
        data: { period: 'Last 7 days', net_pnl: 0, total_trades: 0, win_rate: null, sharpe_ratio: null },
        isLoading: false, isError: false,
      },
    }), 'weekly');
    expect(maxDepth(weekly)).toBeGreaterThanOrEqual(5);
    expect(text(weekly)).toContain('Last 7 days');
  });

  it('keeps null as null in the summary rather than printing a zero', () => {
    const c = performanceBoardConfig({
      summary: { data: { win_rate: null, sharpe: null }, isLoading: false, isError: false },
      equity, trades: { data: undefined, isLoading: false, isError: false },
      weekly: { data: undefined, isLoading: false, isError: false },
    });
    const node = sourceOf(c, 'summary');
    expect(text(node)).toContain('win_rate');
    expect(text(node)).not.toContain('win_rate=0');
  });
});

describe('the news board reads the score and the feed', () => {
  const sentiment = { overall_score: 0, bullish_pct: 0, bearish_pct: 0, news_count: 0 };

  it('opens the feed object to the articles it holds', () => {
    record('/api/news/feed', { articles: [], total: 0 }, 200, 18);
    const feed = sourceOf(newsBoardConfig({
      sentiment, feed: { articles: [], total: 0 }, loading: false, error: '',
    }), 'feed');
    expect(maxDepth(feed)).toBeGreaterThanOrEqual(5);
    expect(text(feed)).toContain('total');
    expect(text(feed)).toContain('articles');
  });

  it('passes the page’s own limit, not a board-invented one', () => {
    const c = newsBoardConfig({ sentiment, feed: null, loading: true, error: '' });
    expect(c.sources[1]?.params).toEqual({ limit: 50 });
    expect(c.sources.map((s) => s.state)).toEqual(['ready', 'loading']);
  });

  it('reports the failure when both reads failed, and does not invent a neutral score', () => {
    const c = newsBoardConfig({ sentiment: null, feed: null, loading: false, error: 'feed down' });
    expect(c.sources[0]?.state).toBe('error');
    expect(c.sources[0]?.error).toBe('feed down');
    expect(text(sourceOf(c, 'sentiment'))).not.toContain('overall_score=0');
  });
});

describe('the signal board reads the feed page and the publishing answer', () => {
  it('shows the page it asked for and the trader’s own publishing state', () => {
    record('/api/feed', { signals: [], page: 2 }, 200, 22);
    record('/api/feed/status/me', { opted_in: false }, 200, 9);
    const c = signalBoardConfig({
      feed: { signals: [], page: 2 }, publishing: { opted_in: false }, optedIn: false,
      loading: false, error: null, page: 2, reload: vi.fn(),
    });
    expect(c.sources[0]?.params).toEqual({ page: 2, limit: 20 });
    const feed = sourceOf(c, 'feed');
    const publishing = sourceOf(c, 'publishing');
    expect(find(feed, 'auto:social:feed:ex:exchange')).not.toBeNull();
    expect(find(publishing, 'auto:social:publishing:ex:exchange')).not.toBeNull();
    expect(text(publishing)).toContain('opted_in');
  });

  it('turns the page’s refetch into the board’s only control', () => {
    const reload = vi.fn();
    const c = signalBoardConfig({
      feed: null, publishing: null, optedIn: null, loading: true, error: null, page: 1, reload,
    });
    expect(c.sources.map((s) => s.state)).toEqual(['loading', 'loading']);
    drillFromAuto(c).actions?.find((a) => a.id === 'auto:social:reload')?.run();
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

describe('one sentence, read from the exchanges, for every board', () => {
  it('states each source’s shape and the status that produced it', () => {
    record('/api/research/templates', { templates: [{ id: 'x', title: 'x' }] }, 200, 31);
    const sentence = describeAuto(researchBoardConfig({
      notebooks: { notebooks: [], total: 0 }, notebooksLoading: false,
      templates: { templates: [{ id: 'x', title: 'x' }] as never },
    }));
    expect(sentence).toContain('Research board');
    expect(sentence).toContain('Templates object · 1 fields (200, 31 ms)');
    expect(sentence).toContain('Every group opens to the exchange that produced it.');
  });
});

describe('a source may only claim the read that matches its own state', () => {
  const deferred = (extra = {}) => performanceBoardConfig({
    summary: { data: { total_trades: 0 }, isLoading: false, isError: false },
    equity: { data: [], isLoading: false, isError: false },
    trades: { data: undefined, isLoading: false, isError: false },
    weekly: { data: undefined, isLoading: false, isError: false },
    ...extra,
  });

  it('does not hang a foreign success under a read this tab never made', () => {
    record('/api/performance/account/weekly', { period: 'Last 7 days' }, 200, 55);
    const node = sourceOf(deferred(), 'weekly');
    const exchange = find(node, 'auto:performance:weekly:ex:exchange');
    expect(exchange).not.toBeNull();
    expect(text(exchange!)).not.toContain('GET /api/performance/account/weekly');
    expect(text(exchange!)).not.toContain('200');
    // The reason belongs at the door, not only inside a body that has not arrived.
    expect(node.fields?.find((f) => f.key === 'note')?.value).toBe('read when the weekly tab opens');
  });

  it('gives a failed read the failure, not the success another page made earlier', () => {
    record('/api/research/notebooks', { notebooks: [] }, 200, 20);
    record('/api/research/notebooks', null, 500, 30);
    const node = sourceOf(researchBoardConfig({
      notebooks: undefined, notebooksLoading: false, templates: null,
    }), 'notebooks');
    const exchange = find(node, 'auto:research:notebooks:ex:exchange');
    expect(text(exchange!)).toContain('500');
    expect(text(exchange!)).not.toContain('200');
  });

  it('lets a ready source keep its success even when a later call for the same path failed', () => {
    record('/api/news/feed', { articles: [] }, 200, 18);
    record('/api/news/feed', null, 503, 40);
    const node = sourceOf(newsBoardConfig({
      sentiment: null, feed: { articles: [] }, loading: false, error: 'feed down',
    }), 'feed');
    const exchange = find(node, 'auto:news:feed:ex:exchange');
    expect(text(exchange!)).toContain('200');
    expect(text(exchange!)).not.toContain('503');
  });
});
