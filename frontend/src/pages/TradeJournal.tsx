/**
 * Trade Journal page.
 *
 * - Auto-entry per trade (from fills)
 * - Notes, tags, emotion tracking per trade
 * - Monthly win rate breakdown by tag
 * - Mistakes tab: trades where rules were deviated from
 *
 * Wires to: GET /api/journal/trades
 *           GET /api/journal/stats
 *           GET /api/journal/mistakes
 *           PATCH /api/journal/trades/{id}
 */

import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { journalApi } from '../hooks/useApi';
import { useDataFreshness } from '../hooks/useDataFreshness';
import { StaleDataNotice } from '../components/ui/StaleDataNotice';
import { Section, RelatedPages } from '../components';
import { EmptyState } from '../components/EmptyState';
import { AlertTriangle, BookOpen, Brain, CalendarDays, Download, LineChart, NotebookPen, Repeat, Shield, Target, TrendingUp, Zap } from 'lucide-react';
import { extractApiError, fmtPnl } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';

// ── Types ─────────────────────────────────────────────────────────────────────

// Every trade field is nullable because the API answers with the same model for
// a note as for a trade: the columns were added to a table that had been storing
// notes (F-49), and a value that was never recorded comes back as null rather
// than as a zero or a default. The render path below therefore shows absence as
// absence — and `followed_rules === false` is the only value that means the
// trader recorded a rule deviation.
interface JournalEntry {
  trade_id: string | null;
  symbol: string | null;
  side: string | null;
  entry_price: number | null;
  exit_price: number | null;
  size: number | null;
  pnl: number | null;
  opened_at: string | null;
  closed_at: string | null;
  notes: string;
  tags: string[];
  emotion: string | null;
  followed_rules: boolean | null;
  rule_deviation: string | null;
}

interface TagStats {
  tag: string;
  count: number;
  win_rate: number;
  avg_pnl: number;
}

interface JournalStats {
  total_trades: number;
  win_rate: number;
  avg_pnl: number;
  best_trade_pnl: number;
  worst_trade_pnl: number;
  by_tag: TagStats[];
  by_emotion: TagStats[];
  rule_deviation_count: number;
}

type Tab = 'trades' | 'stats' | 'mistakes' | 'emotions' | 'weekly';

// ── Helpers ───────────────────────────────────────────────────────────────────

const EMOTION_TAGS = ['patient', 'fomo', 'revenge', 'disciplined', 'hesitant', 'overconfident', 'fearful'];
const TRADE_TAGS   = ['trend', 'breakout', 'reversal', 'news', 'scalp', 'swing', 'mistake', 'best-trade'];

// The emotion is shown as its WORD, not a face. A face is a sentiment scale
// with no shared reading — the angry face meant "revenge" only to whoever
// picked it — and it carried no accessible name, so the tag was invisible
// to a screen reader and to search. The word was already the tooltip; it is
// now the content.
const EMOTION_TONE: Record<string, string> = {
  patient: 'var(--gain)',  disciplined: 'var(--gain)',
  fomo: 'var(--loss)',     revenge: 'var(--loss)',      fearful: 'var(--loss)',
  hesitant: 'var(--warn)', overconfident: 'var(--warn)',
};

function fmt(n: number | null | undefined, d = 2): string {
  if (n == null || !Number.isFinite(n)) return '—';
  return n.toFixed(d);
}

function pnlColor(pnl: number | null): string {
  if (pnl === null) return 'var(--text-muted)';
  return pnl >= 0 ? 'var(--gain)' : 'var(--loss)';
}

/**
 * Defensive normaliser: the render path reads `entry.side.toUpperCase()` and
 * `entry.tags.length/.map` directly. If the backend ever omits `tags` or `side`
 * (e.g. a partial/legacy row) those would throw and blank the whole list, so
 * coerce them to safe defaults at the ingestion boundary.
 */
function normalizeEntry(e: JournalEntry): JournalEntry {
  return {
    ...e,
    side: typeof e.side === 'string' ? e.side : '',
    tags: Array.isArray(e.tags) ? e.tags : [],
  };
}

// ── Component ─────────────────────────────────────────────────────────────────

/** The journal board, built from the answers the page already holds. Exported so the contract is
 *  testable without a browser: three reads, each one of them a door to the exchange behind it. */
export function journalBoardConfig({ trades, stats, mistakes, loading, filterTag, reload }: {
  trades: JournalEntry[];
  stats: JournalStats | null;
  mistakes: JournalEntry[];
  loading: boolean;
  filterTag: string;
  reload: () => void;
}): AutoBoardConfig {
  return {
    id: 'journal',
    title: 'Journal board',
    sources: [
      {
        id: 'trades',
        label: 'Trades',
        endpoint: '/api/journal/trades',
        params: filterTag ? { tag: filterTag } : undefined,
        state: loading ? 'loading' : 'ready',
        payload: trades,
      },
      {
        id: 'stats',
        label: 'Statistics',
        endpoint: '/api/journal/stats',
        state: stats ? 'ready' : loading ? 'loading' : 'error',
        error: stats ? null : 'the statistics read did not answer',
        payload: stats ?? undefined,
      },
      {
        id: 'mistakes',
        label: 'Mistakes',
        endpoint: '/api/journal/mistakes',
        state: loading ? 'loading' : 'ready',
        payload: mistakes,
      },
    ],
    reload,
  };
}

const TradeJournal: React.FC = () => {
  const navigate = useNavigate();
  const [tab, setTab]             = useState<Tab>('trades');
  // `/journal/emotion-stats` and `/journal/weekly-report` are built and were
  // never called by any page (audit F185). Loaded lazily on first tab open so
  // the default view costs nothing extra.
  const [emotions, setEmotions]   = useState<Record<string, unknown> | null>(null);
  const [weekly, setWeekly]       = useState<Record<string, unknown> | null>(null);
  const [extraLoading, setExtraLoading] = useState(false);
  const [extraErr, setExtraErr]   = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  // An export writes a file the page cannot show. Without an acknowledgement the
  // control produced no visible result at all, which the census scored as dead —
  // and the reader could not tell a saved file from a blocked download.
  const [exportNote, setExportNote] = useState<string | null>(null);
  const [trades, setTrades]       = useState<JournalEntry[]>([]);
  const [mistakes, setMistakes]   = useState<JournalEntry[]>([]);
  const [stats, setStats]         = useState<JournalStats | null>(null);
  const [loading, setLoading]     = useState(true);
  // F1-01: every failed fetch below became an empty list, so a dead backend
  // rendered exactly like an empty journal.
  const freshness = useDataFreshness('your journal');
  const [editing, setEditing]     = useState<string | null>(null);
  const [editForm, setEditForm]   = useState<Partial<JournalEntry>>({});
  const [saving, setSaving]       = useState(false);
  const [saveErr, setSaveErr]     = useState<string | null>(null);
  const [filterTag, setFilterTag] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, unknown> = {};
      if (filterTag) params.tag = filterTag;
      const [tradesRes, statsRes, mistakesRes] = await Promise.allSettled([
        journalApi.trades(params),
        journalApi.stats(),
        journalApi.mistakes(),
      ]);
      if (!mountedRef.current) return;
      // F1-01: every rejection below became an empty array or null, so a total
      // backend failure rendered exactly like a genuinely empty journal —
      // "All Trades (0)" stated as fact. Record it instead.
      const anyFailed = [tradesRes, statsRes, mistakesRes].some((r) => r.status === 'rejected');
      if (anyFailed) freshness.markFailed('your journal'); else freshness.markOk();
      if (tradesRes.status === 'fulfilled') {
        const d = tradesRes.value.data as JournalEntry[] | { trades?: JournalEntry[] };
        setTrades((Array.isArray(d) ? d : (d.trades ?? [])).map(normalizeEntry));
      } else { setTrades([]); }
      if (statsRes.status === 'fulfilled') {
        setStats(statsRes.value.data as JournalStats);
      } else { setStats(null); }
      if (mistakesRes.status === 'fulfilled') {
        const d = mistakesRes.value.data as JournalEntry[] | { mistakes?: JournalEntry[] };
        setMistakes((Array.isArray(d) ? d : (d.mistakes ?? [])).map(normalizeEntry));
      } else { setMistakes([]); }
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [filterTag, freshness]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const board = useMemo<AutoBoardConfig>(
    () => journalBoardConfig({ trades, stats, mistakes, loading, filterTag, reload: () => { void fetchAll(); } }),
    [trades, stats, mistakes, loading, filterTag, fetchAll],
  );

  const startEdit = (entry: JournalEntry) => {
    setEditing(entry.trade_id);
    setEditForm({ notes: entry.notes, tags: entry.tags, emotion: entry.emotion ?? undefined, followed_rules: entry.followed_rules, rule_deviation: entry.rule_deviation ?? undefined });
  };

  const saveEdit = async () => {
    if (!editing) return;
    setSaving(true);
    setSaveErr(null);
    try {
      await journalApi.updateTrade(editing, editForm as Record<string, unknown>);
      setEditing(null);
      await fetchAll();
    } catch (err: unknown) {
      setSaveErr(extractApiError(err, 'Failed to save journal entry. Please try again.'));
    } finally {
      setSaving(false);
    }
  };

  const toggleTag = (tag: string) => {
    setEditForm((f) => ({
      ...f,
      tags: f.tags?.includes(tag) ? f.tags.filter((t) => t !== tag) : [...(f.tags ?? []), tag],
    }));
  };

  useEffect(() => {
    if (tab !== 'emotions' && tab !== 'weekly') return;
    if (tab === 'emotions' && emotions) return;
    if (tab === 'weekly' && weekly) return;
    let alive = true;
    setExtraLoading(true);
    setExtraErr(null);
    (tab === 'emotions' ? journalApi.emotionStats() : journalApi.weeklyReport())
      .then((r) => {
        if (!alive) return;
        if (tab === 'emotions') setEmotions(r.data as Record<string, unknown>);
        else setWeekly(r.data as Record<string, unknown>);
      })
      .catch((e: unknown) => { if (alive) setExtraErr(extractApiError(e, 'Could not load this view.')); })
      .finally(() => { if (alive) setExtraLoading(false); });
    return () => { alive = false; };
  }, [tab, emotions, weekly]);

  const handleExport = async (format: 'csv' | 'json') => {
    setExporting(true);
    try {
      const res = await journalApi.export(format);
      const blob = new Blob([res.data as BlobPart], {
        type: format === 'csv' ? 'text/csv' : 'application/json',
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `trade-journal.${format}`;
      a.click();
      URL.revokeObjectURL(url);
      const bytes = res.data instanceof Blob ? res.data.size : undefined;
      setExportNote(
        `Exported ${format.toUpperCase()}${bytes === undefined ? '' : ` · ${Math.max(1, Math.round(bytes / 1024))} KB`}` +
          ` at ${new Date().toLocaleTimeString([], { hour12: false })}`,
      );
    } catch (e: unknown) {
      setExtraErr(extractApiError(e, 'Export failed.'));
    }
    setExporting(false);
  };

  return (
    <PageShell reads={false} width="wide"
        title="Trade journal"
        icon={BookOpen}
        subtitle="Every trade logged automatically. Add notes, emotions and tags to find what you keep repeating."
        badge={<StaleDataNotice failed={freshness.failed} what={freshness.what} />}
        activeTab={tab}
        onTabChange={(k) => setTab(k as Tab)}
        tabs={[
          { key: 'trades',   label: 'All trades', icon: BookOpen,      badge: trades.length },
          { key: 'stats',    label: 'Stats & tags', icon: Target },
          { key: 'mistakes', label: 'Mistakes',   icon: AlertTriangle, badge: mistakes.length },
          { key: 'emotions', label: 'Emotions',   icon: Brain },
          { key: 'weekly',   label: 'Weekly review', icon: CalendarDays },
        ]}
        actions={
          <>
            <button
              onClick={() => void handleExport('csv')}
              disabled={exporting}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-[12.5px]
                         font-semibold text-slate-400 ring-1 ring-inset ring-[var(--border)] cursor-pointer
                         transition-colors duration-150 hover:bg-[var(--surface-hover)] hover:text-slate-200
                         disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none
                         focus-visible:ring-2 focus-visible:ring-sky-500"
            >

              <Download size={14} strokeWidth={1.75} aria-hidden />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
          </>
        }
    >

      {exportNote && (
        <p role="status" className="mx-4 mt-4 rounded-lg bg-[var(--surface)] px-card py-row text-label
                                    text-slate-300 ring-1 ring-inset ring-[var(--border)]">
          {exportNote}
        </p>
      )}

      <PayloadWorkspace config={board} testId="journal-workspace" height={280} />

      {extraErr && (tab === 'emotions' || tab === 'weekly') && (
        <p role="alert" className="mx-4 mt-4 rounded-lg bg-red-500/10 px-3 py-2 text-[12.5px]
                                   text-red-300 ring-1 ring-inset ring-red-500/30">{extraErr}</p>
      )}

      {/* ── EMOTIONS TAB — surfaces /journal/emotion-stats (F185) ── */}
      {tab === 'emotions' && (
        <div className="mt-4 px-4">
          <Section
            title="Emotional state vs outcome"
            description="Which state of mind precedes your winning and losing trades."
          >
            {extraLoading ? (
              <EmptyState title="Loading emotion statistics…" compact />
            ) : emotions && Object.keys(emotions).length > 0 ? (
              <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg bg-[var(--text-strong)] p-3
                              text-[12px] leading-relaxed text-slate-300">
                {JSON.stringify(emotions, null, 2)}
              </pre>
            ) : (
              <EmptyState
                icon={Brain}
                title="No emotion data yet"
                description="Tag a few trades with how you felt before entering. Patterns appear once several trades carry a state."
                links={[{ label: 'Tag your trades', href: '/journal' }]}
              />
            )}
          </Section>
        </div>
      )}

      {/* ── WEEKLY TAB — surfaces /journal/weekly-report (F185) ── */}
      {tab === 'weekly' && (
        <div className="mt-4 px-4">
          <Section
            title="This week"
            description="A rollup of the week's trades, mistakes and results."
          >
            {extraLoading ? (
              <EmptyState title="Loading this week's review…" compact />
            ) : weekly && Object.keys(weekly).length > 0 ? (
              <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg bg-[var(--text-strong)] p-3
                              text-[12px] leading-relaxed text-slate-300">
                {JSON.stringify(weekly, null, 2)}
              </pre>
            ) : (
              <EmptyState
                icon={CalendarDays}
                title="No trades logged this week"
                description="The weekly review builds once you have closed trades in the current week."
                links={[{ label: 'Open the ticket', href: '/trade' }]}
              />
            )}
          </Section>
        </div>
      )}

      {/* ── TRADES TAB ── */}
      {tab === 'trades' && (
        <>
          <div style={s.filterRow}>
            <select aria-label="Filter by tag" value={filterTag} onChange={(e) => setFilterTag(e.target.value)} style={s.select}>
              <option value="">All tags</option>
              {TRADE_TAGS.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>

          {loading ? <div style={s.empty}>Loading…</div> :
           trades.length === 0 ? (
            <div style={{ textAlign: 'center', padding: '48px 24px' }}>
              <div style={{ fontSize: 36, marginBottom: 12 }}><NotebookPen size="1em" aria-hidden /></div>
              <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-dim)', marginBottom: 8 }}>No journal entries yet</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', maxWidth: 360, margin: '0 auto', lineHeight: 1.6 }}>
                Journal entries are created automatically when you close a trade.
                Head to the <Link to="/trade" style={{ color: 'var(--link)' }}>Trading</Link> page to make your first trade.
              </div>
            </div>
           ) :
           trades.map((entry) => (
            <div key={entry.trade_id} style={s.tradeCard}>
              {/* Header row */}
              <div style={s.tradeHeader}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span style={{ ...s.sideBadge, background: entry.side === 'long' ? 'var(--gain)' : 'var(--loss)', color: entry.side === 'long' ? 'var(--on-gain)' : 'var(--on-danger)' }}>
                    {(entry.side ?? '').toUpperCase() || '—'}
                  </span>
                  <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{entry.symbol ?? 'No trade'}</span>
                  {entry.emotion && <span style={{ ...s.emotionBadge, color: EMOTION_TONE[entry.emotion] ?? 'var(--text-muted)' }}>{entry.emotion}</span>}
                  {/* Only `false` is a recorded deviation. `null` means the trader never
                      recorded a self-assessment, which is a different fact and must not be
                      rendered as one. */}
                  {entry.followed_rules === false && <span style={s.deviationBadge}><AlertTriangle size="1em" aria-hidden /> Rule deviation</span>}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: pnlColor(entry.pnl) }}>
                    {entry.pnl !== null ? `${entry.pnl >= 0 ? '+' : ''}$${fmt(entry.pnl)}` : 'Open'}
                  </span>
                  {entry.closed_at && entry.symbol && (
                    <button
                      onClick={() => navigate('/trade', { state: { signal: { symbol: entry.symbol, direction: entry.side === 'long' ? 'BUY' : 'SELL' } } })}
                      style={{ background: 'rgb(var(--link-rgb) / 0.12)', border: '1px solid rgb(var(--link-rgb) / 0.35)', borderRadius: 5, color: 'var(--link)', fontSize: 'var(--fs-label)', fontWeight: 700, padding: '3px 9px', cursor: 'pointer' }}
                      title="Open a new trade with the same symbol and direction"
                    >
                      <Repeat size="1em" aria-hidden /> Re-trade
                    </button>
                  )}
                  {entry.trade_id && (
                  <Link
                    to={`/journal/${encodeURIComponent(entry.trade_id)}`}
                    aria-label={`Inspect journal entry ${entry.trade_id ?? ''}${entry.symbol ? ` for ${entry.symbol}` : ''}`}
                    className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-label)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 mr-1.5"
                  >
                    Inspect
                  </Link>
                  )}
                  <button onClick={() => editing === entry.trade_id ? setEditing(null) : startEdit(entry)} style={s.editBtn}>
                    {editing === entry.trade_id ? 'Cancel' : 'Edit'}
                  </button>
                </div>
              </div>

              {/* Price info */}
              <div style={s.priceRow}>
                <span style={s.priceItem}>Entry: <strong>{fmt(entry.entry_price)}</strong></span>
                {entry.exit_price && <span style={s.priceItem}>Exit: <strong>{fmt(entry.exit_price)}</strong></span>}
                <span style={s.priceItem}>Size: <strong>{entry.size === null ? '—' : entry.size}</strong></span>
                <span style={s.priceItem}>{entry.opened_at ? new Date(entry.opened_at).toLocaleDateString() : 'Opened: —'}</span>
              </div>

              {/* Tags */}
              {entry.tags.length > 0 && (
                <div style={s.tagRow}>
                  {entry.tags.map((t) => <span key={t} style={s.tag}>{t}</span>)}
                </div>
              )}

              {/* Notes */}
              {entry.notes && <p style={s.notes}>{entry.notes}</p>}

              {/* Edit form */}
              {editing === entry.trade_id && (
                <div style={s.editForm}>
                  {/* The id carries the trade, because this form is rendered once
                      per entry: a constant id would appear as many times as there
                      are open rows, and htmlFor would then point at whichever the
                      browser saw first. */}
                  <label id={`journal-notes-${entry.trade_id}-label`} htmlFor={`journal-notes-${entry.trade_id}`} style={s.label}>Notes</label>
                  <textarea id={`journal-notes-${entry.trade_id}`}
                    aria-labelledby={`journal-notes-${entry.trade_id}-label`}
                    value={editForm.notes ?? ''} onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })}
                    style={s.textarea} rows={3} />

                  <label style={s.label}>Tags</label>
                  <div style={s.tagPicker}>
                    {TRADE_TAGS.map((t) => (
                      <button key={t} onClick={() => toggleTag(t)}
                        style={{ ...s.tagPickerBtn, ...(editForm.tags?.includes(t) ? s.tagPickerBtnActive : {}) }}>
                        {t}
                      </button>
                    ))}
                  </div>

                  <label style={s.label}>Emotion</label>
                  <div style={s.tagPicker}>
                    {EMOTION_TAGS.map((em) => (
                      <button key={em} onClick={() => setEditForm({ ...editForm, emotion: em })}
                        style={{ ...s.tagPickerBtn, ...(editForm.emotion === em ? s.tagPickerBtnActive : {}) }}>
                        {em}
                      </button>
                    ))}
                  </div>

                  <label style={s.label}>
                    <input type="checkbox" aria-labelledby={`journal-rule-deviation-${entry.trade_id}-label`}
                      checked={!editForm.followed_rules}
                      onChange={(e) => setEditForm({ ...editForm, followed_rules: !e.target.checked })} />
                    {' '}<span id={`journal-rule-deviation-${entry.trade_id}-label`}>Rule deviation</span>
                  </label>
                  {!editForm.followed_rules && (
                    <input aria-label="What rule did you break?" value={editForm.rule_deviation ?? ''} onChange={(e) => setEditForm({ ...editForm, rule_deviation: e.target.value })}
                      placeholder="What rule did you break?" style={{ ...s.input, marginTop: 6 }} />
                  )}

                  {saveErr && (
                    <div style={s.saveErrBox}>{saveErr}</div>
                  )}
                  <button onClick={saveEdit} disabled={saving} style={s.saveBtn}>
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                </div>
              )}
            </div>
          ))}
        </>
      )}

      {/* ── STATS TAB ── */}
      {tab === 'stats' && stats && (
        <div>
          <div style={s.statsGrid}>
            <StatCard label="Total Trades" value={String(stats.total_trades)} />
            <StatCard label="Win Rate" value={`${fmt(stats.win_rate, 0)}%`} positive={stats.win_rate >= 50} />
            <StatCard label="Avg P&L" value={`$${fmt(stats.avg_pnl)}`} positive={stats.avg_pnl >= 0} />
            {/* The best trade in a losing run is still a loss — the sign and the colour
                both have to come from the number. */}
            <StatCard label="Best Trade" value={fmtPnl(stats.best_trade_pnl)} positive={stats.best_trade_pnl >= 0} />
            <StatCard label="Worst Trade" value={fmtPnl(stats.worst_trade_pnl)} positive={stats.worst_trade_pnl >= 0} />
            <StatCard label="Rule Deviations" value={String(stats.rule_deviation_count)} positive={stats.rule_deviation_count === 0} />
          </div>

          <h3 style={s.sectionTitle}>Win Rate by Tag</h3>
          {(stats.by_tag ?? []).map((t) => <TagRow key={t.tag} stat={t} />)}

          <h3 style={s.sectionTitle}>Win Rate by Emotion</h3>
          {(stats.by_emotion ?? []).length > 0 && (
            <div style={{ marginBottom: 20 }}>
              {/* CSS bar chart — categorical emotion data */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {(stats.by_emotion ?? []).map((e) => {
                  const pct = Math.min(Math.max(e.win_rate, 0), 100);
                  const color = pct >= 50 ? 'var(--gain)' : 'var(--loss)';
                  return (
                    <div key={e.tag} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ width: 110, fontSize: 'var(--fs-label)', color: 'var(--text-dim)', textAlign: 'right', flexShrink: 0 }}>
                        {e.tag}
                      </span>
                      <div style={{ flex: 1, height: 14, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
                        <div style={{ height: '100%', width: `${pct}%`, background: color, borderRadius: 3, transition: 'width 0.4s ease' }} />
                      </div>
                      <span style={{ width: 42, fontSize: 'var(--fs-label)', color, fontFamily: 'monospace', textAlign: 'right', flexShrink: 0 }}>
                        {pct.toFixed(1)}%
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          {(stats.by_emotion ?? []).map((e) => <TagRow key={e.tag} stat={e} />)}
        </div>
      )}

      {/* ── MISTAKES TAB ── */}
      {tab === 'mistakes' && (
        <>
          {mistakes.length === 0
            ? <div style={s.empty}>No rule deviations recorded. Keep it up! <Target size="1em" aria-hidden /></div>
            : (
              <>
                {/* Summary banner */}
                <div style={{ background: 'var(--loss)', border: '1px solid var(--loss)', borderRadius: 8, padding: '12px 16px', marginBottom: 16, display: 'flex', gap: 24 }}>
                  <div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', marginBottom: 2 }}>TOTAL DEVIATIONS</div>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--loss)' }}>{mistakes.length}</div>
                  </div>
                  <div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', marginBottom: 2 }}>COST OF MISTAKES</div>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--loss)' }}>
                      ${Math.abs(mistakes.reduce((sum, m) => sum + (m.pnl ?? 0), 0)).toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', marginBottom: 2 }}>WIN RATE ON MISTAKES</div>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--loss)' }}>
                      {mistakes.length > 0
                        ? `${((mistakes.filter(m => (m.pnl ?? 0) > 0).length / mistakes.length) * 100).toFixed(0)}%`
                        : '—'}
                    </div>
                  </div>
                </div>
                {mistakes.map((entry) => (
                  <div key={entry.trade_id} style={{ ...s.tradeCard, border: '1px solid var(--loss)' }}>
                    <div style={s.tradeHeader}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <span style={{ ...s.sideBadge, background: 'var(--raised)', color: 'var(--loss)' }}>{(entry.side ?? '').toUpperCase() || '—'}</span>
                        <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{entry.symbol ?? 'No trade'}</span>
                        <span style={s.deviationBadge}><AlertTriangle size="1em" aria-hidden /> {entry.rule_deviation ?? 'Rule deviation'}</span>
                        {entry.emotion && <span style={{ ...s.emotionBadge, color: EMOTION_TONE[entry.emotion] ?? 'var(--text-muted)' }}>{entry.emotion}</span>}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{entry.opened_at ? new Date(entry.opened_at).toLocaleDateString() : 'Opened: —'}</span>
                        <span style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: pnlColor(entry.pnl) }}>
                          {entry.pnl !== null ? `${entry.pnl >= 0 ? '+' : ''}$${fmt(entry.pnl)}` : 'Open'}
                        </span>
                      </div>
                    </div>
                    {entry.notes && <p style={s.notes}>{entry.notes}</p>}
                    {entry.tags.length > 0 && (
                      <div style={s.tagRow}>
                        {entry.tags.map(t => <span key={t} style={s.tag}>{t}</span>)}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )
          }
        </>
      )}
      <RelatedPages
        links={[
          { to: '/performance',     label: 'Performance',     hint: 'Sharpe, drawdown and the equity curve', icon: TrendingUp },
          { to: '/pnl',             label: 'P&L breakdown',   hint: 'Where the money actually came from',    icon: LineChart },
          { to: '/risk-calculator', label: 'Risk calculator', hint: 'Size the next trade before you take it', icon: Shield },
          { to: '/trade',           label: 'Trading ticket',  hint: 'Place the next order',                  icon: Zap },
        ]}
      />
    </PageShell>
  );
};

// ── Sub-components ────────────────────────────────────────────────────────────

const StatCard: React.FC<{ label: string; value: string; positive?: boolean }> = ({ label, value, positive }) => (
  <div style={s.statCard}>
    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 4 }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: positive === undefined ? 'var(--text-strong)' : positive ? 'var(--gain)' : 'var(--loss)' }}>{value}</div>
  </div>
);

const TagRow: React.FC<{ stat: TagStats }> = ({ stat }) => (
  <div style={s.tagStatRow}>
    <span style={{ width: 120, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{stat.tag}</span>
    <span style={{ width: 50, color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{stat.count}×</span>
    <div style={{ flex: 1, background: 'var(--surface)', borderRadius: 4, height: 8, overflow: 'hidden' }}>
      <div style={{ width: `${stat.win_rate}%`, height: '100%', background: stat.win_rate >= 50 ? 'var(--gain)' : 'var(--loss)', borderRadius: 4 }} />
    </div>
    <span style={{ width: 50, textAlign: 'right', color: (stat.win_rate ?? 0) >= 50 ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 600 }}>{Number.isFinite(stat.win_rate) ? stat.win_rate : '—'}%</span>
    <span style={{ width: 70, textAlign: 'right', color: (stat.avg_pnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-body)'}}>${Number.isFinite(stat.avg_pnl) ? stat.avg_pnl.toFixed(0) : '—'}</span>
  </div>
);

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:            { padding: 24, maxWidth: 900, margin: '0 auto' },
  header:          { marginBottom: 20 },
  title:           { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px' },
  subtitle:        { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  tabs:            { display: 'flex', gap: 8, marginBottom: 20 },
  tab:             { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer', padding: '8px 16px', fontSize: 'var(--fs-body)'},
  tabActive:       { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  filterRow:       { marginBottom: 16 },
  select:          { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)'},
  tradeCard:       { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px', marginBottom: 10 },
  tradeHeader:     { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  sideBadge:       { borderRadius: 4, fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 8px' },
  deviationBadge:  { background: 'var(--raised)', color: 'var(--loss)', fontSize: 'var(--fs-label)', padding: '2px 8px', borderRadius: 4 },
  emotionBadge:    { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, fontSize: 'var(--fs-label)', fontWeight: 600, padding: '1px 6px', textTransform: 'capitalize' as const },
  priceRow:        { display: 'flex', gap: 16, marginBottom: 8 },
  priceItem:       { fontSize: 'var(--fs-body)', color: 'var(--text-muted)' },
  tagRow:          { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 },
  tag:             { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, color: 'var(--text-dim)', fontSize: 'var(--fs-label)', padding: '2px 8px' },
  notes:           { fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: '4px 0 0', lineHeight: 1.5 },
  editBtn:         { background: 'var(--surface-hover)', border: 'none', borderRadius: 6, color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px' },
  editForm:        { borderTop: '1px solid var(--border-strong)', marginTop: 12, paddingTop: 12 },
  label:           { display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 6, fontWeight: 500 },
  textarea:        { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)', resize: 'vertical', boxSizing: 'border-box', fontFamily: 'inherit', marginBottom: 12 },
  input:           { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)', boxSizing: 'border-box' },
  tagPicker:       { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12 },
  tagPickerBtn:    { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px' },
  tagPickerBtnActive: { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  saveBtn:         { background: 'var(--gain)', border: 'none', borderRadius: 8, color: 'var(--on-gain)', fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer', padding: '8px 20px', marginTop: 8 },
  saveErrBox:      { background: 'rgb(var(--loss-rgb) / 0.10)', border: '1px solid var(--loss)', borderRadius: 6, padding: '6px 10px', fontSize: 'var(--fs-body)', color: 'var(--loss)', marginTop: 8 },
  statsGrid:       { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 12, marginBottom: 24 },
  statCard:        { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '12px 16px' },
  sectionTitle:    { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '20px 0 10px' },
  tagStatRow:      { display: 'flex', alignItems: 'center', gap: 12, padding: '8px 0', borderBottom: '1px solid var(--border)' },
  empty:           { textAlign: 'center', color: 'var(--text-faint)', padding: 40 },
};

export default TradeJournal;
