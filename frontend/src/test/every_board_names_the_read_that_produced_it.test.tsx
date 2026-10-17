/**
 * Each board on a page must describe the reads that page actually makes, and nothing else.
 *
 * These are the pure builders, so the contract is testable without a browser: the endpoint, the
 * state, and — where the page holds no payload — the reason. A board that invents a source or
 * turns a deferred read into an empty answer is a false record, which is worse than no board.
 */
import { describe, expect, it } from 'vitest';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import { journalBoardConfig } from '../pages/TradeJournal';
import { newsBoardConfig } from '../pages/NewsSentiment';
import { performanceBoardConfig } from '../pages/Performance';
import { researchBoardConfig } from '../pages/ResearchPage';
import { signalBoardConfig } from '../pages/SocialFeed';

const endpoints = (config: AutoBoardConfig) => config.sources.map((s) => s.endpoint);
const stateOf = (config: AutoBoardConfig, id: string) => config.sources.find((s) => s.id === id)?.state;
const noteOf = (config: AutoBoardConfig, id: string) => config.sources.find((s) => s.id === id)?.note;

describe('the journal board', () => {
  it('names the three reads the page makes', () => {
    const config = journalBoardConfig({
      trades: [], stats: null, mistakes: [], loading: true, filterTag: 'all', reload: () => {},
    });
    expect(endpoints(config)).toEqual([
      '/api/journal/trades',
      '/api/journal/stats',
      '/api/journal/mistakes',
    ]);
    expect(stateOf(config, 'stats')).toBe('loading');
    expect(stateOf(config, 'trades')).toBe('loading');
  });

  it('does not call a failed statistics read an empty one', () => {
    const config = journalBoardConfig({
      trades: [], stats: null, mistakes: [], loading: false, filterTag: 'all', reload: () => {},
    });
    expect(stateOf(config, 'stats')).toBe('error');
    expect(config.sources[1]?.payload).toBeUndefined();
  });

  it('passes the page’s own reload through', () => {
    let calls = 0;
    const config = journalBoardConfig({
      trades: [], stats: null, mistakes: [], loading: false, filterTag: 'all', reload: () => { calls += 1; },
    });
    config.reload?.();
    expect(calls).toBe(1);
  });
});

describe('the research board', () => {
  it('separates a notebook list that is still reading from an empty one', () => {
    const loading = researchBoardConfig({ notebooks: undefined, notebooksLoading: true, templates: null });
    expect(stateOf(loading, 'notebooks')).toBe('loading');
    const held = researchBoardConfig({ notebooks: { notebooks: [], total: 0 }, notebooksLoading: false, templates: null });
    expect(stateOf(held, 'notebooks')).toBe('ready');
    expect(held.sources[0]?.payload).toEqual({ notebooks: [], total: 0 });
  });

  it('names the template library', () => {
    const config = researchBoardConfig({ notebooks: null, notebooksLoading: false, templates: { templates: [] } });
    expect(endpoints(config)).toContain('/api/research/templates');
    expect(stateOf(config, 'templates')).toBe('ready');
  });
});

describe('the performance board', () => {
  const q = <T,>(data: T | undefined) => ({ data, isLoading: false, isError: false });
  const failed = { data: undefined, isLoading: false, isError: true };

  it('marks a tab that has not been opened as a deferred read, with the reason', () => {
    const config = performanceBoardConfig({
      summary: q({ win_rate: null }), equity: q([]), trades: failed, weekly: q(undefined),
    });
    expect(stateOf(config, 'weekly')).toBe('loading');
    expect(noteOf(config, 'weekly')).toContain('read when the weekly tab opens');
    expect(noteOf(config, 'trades')).toBeNull();
    expect(stateOf(config, 'trades')).toBe('error');
  });

  it('keeps a null win rate a value, not a missing read', () => {
    const config = performanceBoardConfig({
      summary: q({ win_rate: null, total_trades: 0 }), equity: q([]), trades: q([]), weekly: q(undefined),
    });
    expect(stateOf(config, 'summary')).toBe('ready');
    expect(config.sources[0]?.payload).toMatchObject({ win_rate: null });
  });
});

describe('the news board', () => {
  it('treats an empty page of articles as the answer it is', () => {
    const config = newsBoardConfig({
      sentiment: { symbol: 'XAUUSD', overall_score: 0 } as never,
      feed: { articles: [], total: 0 }, loading: false, error: '',
    });
    expect(stateOf(config, 'feed')).toBe('ready');
    expect(stateOf(config, 'sentiment')).toBe('ready');
  });

  it('reports a failed sentiment read as a failure, never as a neutral score', () => {
    const config = newsBoardConfig({ sentiment: null, feed: undefined, loading: false, error: 'sentiment read failed' });
    expect(stateOf(config, 'sentiment')).toBe('error');
    expect(config.sources[0]?.error).toContain('sentiment read failed');
  });
});

describe('the signal board', () => {
  it('keeps “publishing off” an answer and “not asked” a question', () => {
    const off = signalBoardConfig({
      feed: { signals: [], count: 0 }, publishing: { opted_in: false }, optedIn: false,
      loading: false, error: null, page: 2, reload: () => {},
    });
    expect(stateOf(off, 'publishing')).toBe('ready');
    const unasked = signalBoardConfig({
      feed: undefined, publishing: undefined, optedIn: null,
      loading: false, error: null, page: 1, reload: () => {},
    });
    expect(stateOf(unasked, 'publishing')).toBe('loading');
    expect(stateOf(unasked, 'feed')).toBe('loading');
  });

  it('shows the page the feed was asked for', () => {
    const config = signalBoardConfig({
      feed: { signals: [] }, publishing: null, optedIn: null,
      loading: false, error: null, page: 3, reload: () => {},
    });
    expect(config.sources[0]?.params).toMatchObject({ page: 3 });
  });
});
