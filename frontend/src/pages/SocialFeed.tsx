/**
 * Social Signal Feed — community feed of high-confidence AI signals.
 * Features: opt-in/out toggle, real-time WS signal injection, pagination,
 * reactions (thumbs up / thumbs down), comments, copy counts.
 */
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import React, { useEffect, useState, useCallback, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { socialApi } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { useStore } from '../store';
import { extractApiError, fmtPrice, fmtPctRaw, fmtTime } from '../lib/utils';
import { openAuthenticatedWebSocket } from '../lib/ws';
import { EmptyState, RelatedPages } from '../components';
import {
  Radio,
  Check,
  ThumbsUp,
  ThumbsDown,
  MessageSquare,
  ChevronUp,
  ChevronDown,
  Zap,
  Trophy,
  Users,
  Sparkles,
  BookOpen,
  LineChart,
  Lightbulb,
} from 'lucide-react';

interface FeedItem {
  signal_id: string; symbol: string; direction: 'BUY'|'SELL'; confidence: number;
  entry_price: number; pnl: number; copies: number; username: string; trader_id: string;
  thumbs_up: number; thumbs_down: number; comment_count: number; created_at: string;
  your_reaction?: 'up'|'down'|null;
}
interface Comment { comment_id: string; username: string; text: string; created_at: string; }

const PAGE_SIZE = 20;

/** The signal board: the feed page and the answer that says whether this trader publishes. */
export function signalBoardConfig({ feed, publishing, optedIn, loading, error, page, reload }: {
  feed: unknown;
  publishing: unknown;
  optedIn: boolean | null;
  loading: boolean;
  error: string | null;
  page: number;
  reload: () => void;
}): AutoBoardConfig {
  return {
    id: 'social',
    title: 'Signal board',
    sources: [
      {
        id: 'feed',
        label: 'Feed',
        endpoint: '/api/feed',
        params: { page, limit: 20 },
        state: loading || (feed === undefined && !error) ? 'loading' : error ? 'error' : 'ready',
        error: error || null,
        payload: feed,
      },
      {
        id: 'publishing',
        label: 'Publishing',
        endpoint: '/api/feed/status/me',
        state: optedIn === null ? 'loading' : 'ready',
        payload: publishing ?? (optedIn === null ? null : { opted_in: optedIn }),
      },
    ],
    reload,
  };
}

const SocialFeed: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore(s => s.user);
  const [items, setItems]           = useState<FeedItem[]>([]);
  const [loading, setLoading]       = useState(true);
  const [error, setError]           = useState<string|null>(null);
  const [page, setPage]             = useState(1);
  const [hasMore, setHasMore]       = useState(true);
  const [optedIn, setOptedIn]       = useState<boolean|null>(null);
  // The feed and opt-status answers exactly as the server sent them, so the board's numbers are the payload's.
  const [feedAnswer, setFeedAnswer] = useState<unknown>(null);
  const [optAnswer, setOptAnswer]   = useState<unknown>(null);
  const [optLoading, setOptLoading] = useState(false);
  const [expanded, setExpanded]     = useState<string|null>(null);
  const [comments, setComments]     = useState<Record<string, Comment[]>>({});
  const [commentText, setCommentText] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  // Load opt-in status
  useEffect(() => {
    let mounted = true;
    socialApi.optStatus()
      .then(r => {
        if (!mounted) return;
        const d = r.data as {opted_in?: boolean}; setOptedIn(d.opted_in ?? false); setOptAnswer(r.data ?? null);
      })
      .catch(() => { if (mounted) setOptedIn(false); });
    return () => { mounted = false; };
  }, []);

  const loadFeed = useCallback(async (pg: number, replace = false) => {
    setLoading(true); setError(null);
    try {
      const res = await socialApi.feed({ page: pg, limit: PAGE_SIZE });
      if (!mountedRef.current) return;
      setFeedAnswer(res.data ?? null);
      const d = res.data as { signals?: FeedItem[]; items?: FeedItem[] } | FeedItem[];
      const fetched: FeedItem[] = Array.isArray(d) ? d : (d.signals ?? d.items ?? []);
      setItems(prev => replace ? fetched : [...prev, ...fetched]);
      setHasMore(fetched.length === PAGE_SIZE);
    } catch (err) {
      if (!mountedRef.current) return;
      if ((err as {name?:string}).name === 'CanceledError') return;
      setError(extractApiError(err, 'Failed to load signal feed.'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => { loadFeed(1, true); }, [loadFeed]);

  const board = useMemo<AutoBoardConfig>(
    () => signalBoardConfig({ feed: feedAnswer, publishing: optAnswer, optedIn, loading, error, page, reload: () => { void loadFeed(1, true); } }),
    [feedAnswer, optAnswer, optedIn, loading, error, page, loadFeed],
  );

  // WebSocket — inject new signals in real-time
  const wsToken = useStore(s => s.token);
  useEffect(() => {
    if (!wsToken) return;
    let ws: WebSocket | null = null;
    try {
      ws = openAuthenticatedWebSocket('/ws/social-feed', wsToken);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string) as { type?: string; signal?: FeedItem };
          if (msg.type === 'new_signal' && msg.signal) {
            setItems(prev => [msg.signal!, ...prev].slice(0, 200));
          }
        } catch { /* ignore malformed frames */ }
      };
    } catch { /* WS unavailable — polling only */ }
    return () => { ws?.close(); };
  }, [wsToken]);

  const handleOptToggle = async () => {
    setOptLoading(true);
    try {
      if (optedIn) { await socialApi.optOut(); setOptedIn(false); }
      else         { await socialApi.optIn();  setOptedIn(true);  }
    } catch { /* keep current state */ }
    finally { setOptLoading(false); }
  };

  const handleReact = async (signalId: string, reaction: 'up'|'down') => {
    try {
      await socialApi.react(signalId, reaction);
      setItems(prev => prev.map(item => {
        if (item.signal_id !== signalId) return item;
        const wasUp   = item.your_reaction === 'up';
        const wasDown = item.your_reaction === 'down';
        return {
          ...item,
          your_reaction: item.your_reaction === reaction ? null : reaction,
          thumbs_up:   reaction === 'up'   ? item.thumbs_up   + (wasUp   ? -1 : 1) : item.thumbs_up   - (wasUp   ? 1 : 0),
          thumbs_down: reaction === 'down' ? item.thumbs_down + (wasDown ? -1 : 1) : item.thumbs_down - (wasDown ? 1 : 0),
        };
      }));
    } catch { /* ignore */ }
  };

  const loadComments = async (signalId: string) => {
    if (comments[signalId]) return;
    try {
      const res = await socialApi.comments(signalId);
      const d = res.data as { comments?: Comment[] } | Comment[];
      setComments(prev => ({ ...prev, [signalId]: Array.isArray(d) ? d : (d.comments ?? []) }));
    } catch { setComments(prev => ({ ...prev, [signalId]: [] })); }
  };

  const toggleExpand = (signalId: string) => {
    if (expanded === signalId) { setExpanded(null); return; }
    setExpanded(signalId);
    loadComments(signalId);
  };

  const submitComment = async (signalId: string) => {
    if (!commentText.trim()) return;
    setSubmitting(true);
    try {
      await socialApi.addComment(signalId, commentText.trim());
      setCommentText('');
      // Reload comments for this signal
      const res = await socialApi.comments(signalId);
      const d = res.data as { comments?: Comment[] } | Comment[];
      setComments(prev => ({ ...prev, [signalId]: Array.isArray(d) ? d : (d.comments ?? []) }));
      setItems(prev => prev.map(i => i.signal_id === signalId ? { ...i, comment_count: i.comment_count + 1 } : i));
    } catch { /* ignore */ }
    finally { setSubmitting(false); }
  };

  const loadMore = () => {
    const next = page + 1;
    setPage(next);
    loadFeed(next, false);
  };

  // The filter offers every traded symbol: a feed whose filter omits eleven
  // instruments silently hides the posts about them.
  const st = useTradeableSymbols();
  const SYMBOLS = React.useMemo(() => ['All', ...st.pairs], [st.pairs]);
  const [symbolFilter, setSymbolFilter] = React.useState('All');
  const [sortBy, setSortBy] = React.useState<'confidence'|'return'|'recent'>('confidence');

  const filteredItems = items.filter(item =>
    symbolFilter === 'All' || item.symbol === symbolFilter
  ).sort((a, b) => {
    if (sortBy === 'confidence') return (b.confidence ?? 0) - (a.confidence ?? 0);
    if (sortBy === 'return')     return (b.pnl ?? 0) - (a.pnl ?? 0);
    const at = new Date(a.created_at).getTime();
    const bt = new Date(b.created_at).getTime();
    return (isNaN(bt) ? 0 : bt) - (isNaN(at) ? 0 : at);
  });

  return (
    <PageShell reads={false} width="wide"
        title="Community signal feed"
        icon={Radio}
        subtitle="High-confidence AI signals shared by the community — 70% confidence and above."
        actions={
          <button
            onClick={handleOptToggle}
            disabled={optLoading || optedIn === null}
            aria-pressed={optedIn === true}
            className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-4 text-[12.5px]
                        font-semibold cursor-pointer transition-colors duration-150
                        disabled:cursor-not-allowed disabled:opacity-50
                        focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                        focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]
                        ${optedIn
                          ? 'bg-[var(--raised)] text-[var(--gain)] ring-1 ring-inset ring-emerald-500/40 hover:bg-[var(--raised)]'
                          : 'text-slate-400 ring-1 ring-inset ring-[var(--border)] hover:bg-[var(--surface-hover)] hover:text-slate-200'}`}
          >

            {optLoading
              ? 'Saving…'
              : optedIn
                ? <><Check size={14} strokeWidth={2.5} aria-hidden /> Sharing my signals</>
                : 'Share my signals'}
          </button>
        }
    >

      <PayloadWorkspace config={board} testId="signals-workspace" height={250} />

      {/* Symbol filters */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
        {SYMBOLS.map(sym => (
          <button
            key={sym}
            onClick={() => setSymbolFilter(sym)}
            style={{
              padding: '4px 12px', borderRadius: 6, border: 'none', cursor: 'pointer', fontSize: 'var(--fs-body)',
              background: symbolFilter === sym ? 'var(--link)' : 'var(--raised)',
              color: symbolFilter === sym ? 'var(--accent-ink)' : 'var(--text-dim)',
            }}
          >
            {sym}
          </button>
        ))}
        <select
          value={sortBy}
          onChange={e => setSortBy(e.target.value as typeof sortBy)}
          style={{ marginLeft: 'auto', background: 'var(--raised)', color: 'var(--text-dim)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '4px 8px', fontSize: 'var(--fs-body)'}}
        >
          <option value="confidence">Sort: Confidence</option>
          <option value="return">Sort: Return</option>
          <option value="recent">Sort: Recent</option>
        </select>
      </div>

      {error && <div style={s.errorBox}>{error}</div>}

      {filteredItems.length === 0 && !loading && !error && (
        <EmptyState
          icon={Radio}
          title={symbolFilter === 'All' ? 'No community signals yet' : `No signals for ${symbolFilter}`}
          description={
            symbolFilter === 'All'
              ? 'Signals appear here when a member shares one at 70% confidence or above. You can generate your own in the meantime.'
              : 'Clear the symbol filter to see the whole feed, or generate a signal for this instrument.'
          }
          links={[
            { label: 'Generate AI signals', href: '/ai-strategy' },
            { label: 'Open the ticket', href: '/trade' },
          ]}
        />
      )}

      <div style={s.feed}>
        {filteredItems.map(item => (
          <div key={item.signal_id} style={s.card}>
            <div style={s.cardTop}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={{ ...s.dirBadge, background: item.direction === 'BUY' ? 'var(--gain)' : 'var(--loss)', color: item.direction === 'BUY' ? 'var(--on-gain)' : 'var(--on-danger)' }}>
                  {item.direction}
                </span>
                <span style={s.symbol}>{item.symbol}</span>
                <span style={s.confidence}>{Number.isFinite(item.confidence) ? (item.confidence * 100).toFixed(0) : '—'}% conf</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>by <strong style={{ color: 'var(--text-dim)' }}>{item.username}</strong></span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{fmtTime(item.created_at)}</span>
              </div>
            </div>

            <div style={s.metrics}>
              <span style={s.metric}>Entry: <strong>${fmtPrice(item.entry_price, 4)}</strong></span>
              <span style={{ ...s.metric, color: (item.pnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                P&L: <strong>{fmtPctRaw(item.pnl, 2)}</strong>
              </span>
              <span style={s.metric}>Copies: <strong>{item.copies}</strong></span>
            </div>

            <div style={s.actions}>
              <button
                onClick={() => handleReact(item.signal_id, 'up')}
                aria-pressed={item.your_reaction === 'up'}
                aria-label={`Agree with this ${item.symbol} signal (${item.thumbs_up} so far)`}
                className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-2.5 text-[12.5px]
                            cursor-pointer transition-colors duration-150 hover:bg-emerald-500/10
                            focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500
                            ${item.your_reaction === 'up' ? 'text-emerald-400' : 'text-slate-500'}`}
              >
                <ThumbsUp size={14} strokeWidth={1.75} aria-hidden /> {item.thumbs_up}
              </button>
              <button
                onClick={() => handleReact(item.signal_id, 'down')}
                aria-pressed={item.your_reaction === 'down'}
                aria-label={`Disagree with this ${item.symbol} signal (${item.thumbs_down} so far)`}
                className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-2.5 text-[12.5px]
                            cursor-pointer transition-colors duration-150 hover:bg-red-500/10
                            focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500
                            ${item.your_reaction === 'down' ? 'text-red-400' : 'text-slate-500'}`}
              >
                <ThumbsDown size={14} strokeWidth={1.75} aria-hidden /> {item.thumbs_down}
              </button>
              <button
                onClick={() => toggleExpand(item.signal_id)}
                aria-expanded={expanded === item.signal_id}
                aria-label={`${expanded === item.signal_id ? 'Hide' : 'Show'} ${item.comment_count} comments`}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-2.5 text-[12.5px]
                           text-slate-500 cursor-pointer transition-colors duration-150
                           hover:bg-[var(--surface-hover)] hover:text-slate-300 focus-visible:outline-none
                           focus-visible:ring-2 focus-visible:ring-sky-500"
              >
                <MessageSquare size={14} strokeWidth={1.75} aria-hidden /> {item.comment_count}
                {expanded === item.signal_id
                  ? <ChevronUp size={12} strokeWidth={2.5} aria-hidden />
                  : <ChevronDown size={12} strokeWidth={2.5} aria-hidden />}
              </button>
              <button
                onClick={() => navigate('/trade', { state: { signal: { symbol: item.symbol, direction: item.direction } } })}
                aria-label={`Open a ${item.direction} ticket for ${item.symbol}`}
                className={`ml-auto inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5
                            text-[12.5px] font-bold cursor-pointer transition-colors duration-150
                            focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2
                            focus-visible:ring-offset-[var(--surface)]
                            ${item.direction === 'BUY'
                              ? 'bg-[var(--raised)] text-[var(--gain)] ring-1 ring-inset ring-emerald-500/40 hover:bg-[var(--raised)] focus-visible:ring-emerald-500'
                              : 'bg-[var(--raised)] text-[var(--loss)] ring-1 ring-inset ring-red-500/40 hover:bg-[var(--raised)] focus-visible:ring-red-500'}`}
              >
                <Zap size={13} strokeWidth={2} aria-hidden /> Trade {item.direction}
              </button>
            </div>

            {expanded === item.signal_id && (
              <div style={s.commentsSection}>
                {(comments[item.signal_id] ?? []).map(c => (
                  <div key={c.comment_id} style={s.comment}>
                    <strong style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{c.username}</strong>
                    <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginLeft: 8 }}>{fmtTime(c.created_at)}</span>
                    <p style={{ margin: '4px 0 0', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{c.text}</p>
                  </div>
                ))}
                {user && (
                  <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                    <input aria-label="Add a comment"
                      value={commentText}
                      onChange={e => setCommentText(e.target.value)}
                      onKeyDown={e => e.key === 'Enter' && !e.shiftKey && submitComment(item.signal_id)}
                      placeholder="Add a comment…"
                      style={s.commentInput}
                    />
                    <button onClick={() => submitComment(item.signal_id)} disabled={submitting || !commentText.trim()} style={s.commentBtn}>
                      {submitting ? '…' : 'Post'}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {loading && <div style={s.dim}>Loading signals…</div>}

      {!loading && hasMore && items.length > 0 && (
        <div style={{ textAlign: 'center', marginTop: 20 }}>
          <button onClick={loadMore} style={s.loadMoreBtn}>Load more</button>
        </div>
      )}

      <RelatedPages
        links={[
          { to: '/leaderboard',  label: 'Leaderboard',   hint: 'Who is performing best right now', icon: Trophy },
          { to: '/copy-trading', label: 'Copy trading',  hint: 'Follow a trader automatically',    icon: Users },
          { to: '/ai-strategy',  label: 'AI strategy',   hint: 'Generate your own signals',        icon: Sparkles },
          { to: '/journal',      label: 'Trade journal', hint: 'How signals worked out for you',   icon: BookOpen },
          { to: '/ai-chart',     label: 'Charts',        hint: 'Study a symbol before you act',    icon: LineChart },
        ]}
      />

      {optedIn !== null && (
        <div style={s.infoBanner}>
          {optedIn
            ? <><Check size={13} strokeWidth={2.5} aria-hidden className="inline mr-1.5 align-[-2px] text-emerald-400" />
                Your high-confidence signals are visible to the community. Turn sharing off to stop.</>
            : <><Lightbulb size={13} strokeWidth={1.75} aria-hidden className="inline mr-1.5 align-[-2px] text-amber-400" />
                Share your AI signals with the community to build your reputation.</>}
        </div>
      )}
    </PageShell>
  );
};

const s: Record<string, React.CSSProperties> = {
  page:           { maxWidth: 800, margin: '0 auto', padding: '24px 16px', fontFamily: 'system-ui,-apple-system,sans-serif', color: 'var(--text-strong)', background: 'var(--surface)', minHeight: '100vh' },
  header:         { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 24 },
  title:          { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 4px' },
  subtitle:       { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  toggleBtn:      { border: 'none', borderRadius: 8, cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 16px', transition: 'background 0.2s' },
  errorBox:       { background: 'rgb(var(--loss-rgb) / 0.10)', border: '1px solid var(--loss)', borderRadius: 8, padding: '10px 14px', marginBottom: 16, fontSize: 'var(--fs-body)', color: 'var(--loss)' },
  empty:          { color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 48 },
  feed:           { display: 'flex', flexDirection: 'column', gap: 12 },
  card:           { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' },
  cardTop:        { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  dirBadge:       { fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 8px', borderRadius: 4 },
  symbol:         { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' },
  confidence:     { fontSize: 'var(--fs-label)', background: 'var(--accent-soft)', color: 'var(--link)', padding: '2px 8px', borderRadius: 10 },
  metrics:        { display: 'flex', gap: 20, marginBottom: 10 },
  metric:         { fontSize: 'var(--fs-body)', color: 'var(--text-muted)' },
  actions:        { display: 'flex', gap: 8 },
  reactBtn:       { background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 6, cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px' },
  commentToggle:  { background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px', marginLeft: 'auto' },
  commentsSection:{ borderTop: '1px solid var(--border-strong)', marginTop: 12, paddingTop: 12 },
  comment:        { padding: '6px 0', borderBottom: '1px solid var(--hairline)' },
  commentInput:   { flex: 1, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '6px 10px', outline: 'none' },
  commentBtn:     { background: 'var(--link)', border: 'none', borderRadius: 6, color: 'var(--accent-ink)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 14px' },
  dim:            { color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 24 },
  loadMoreBtn:    { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '10px 28px' },
  infoBanner:     { marginTop: 24, background: 'var(--raised)', borderRadius: 8, padding: '12px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', border: '1px solid var(--border-strong)' },
};

export default SocialFeed;
