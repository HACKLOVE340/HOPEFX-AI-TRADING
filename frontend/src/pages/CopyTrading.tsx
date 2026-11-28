/**
 * Copy Trading Marketplace — browse top traders, allocate capital, start copying.
 *
 * Wires to: GET  /api/leaderboard
 *           POST /api/social/copy/{trader_id}
 *           GET  /api/social/copy/active
 *           DELETE /api/social/copy/{trader_id}
 */

import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { copyTradingApi } from '../hooks/useApi';
import { extractApiError, fmtPrice, fmtPnl, fmtPctRaw } from '../lib/utils';
import { ActionBanner } from '../components/ActionBanner';
import { AlertTriangle, ClipboardList, Search, Square, Trophy, Users } from 'lucide-react';
import { provenanceOf } from '../lib/performanceProvenance';
import { GENERAL_RISK_WARNING } from '../lib/riskDisclosure';
import { FigureUnavailable, ProvenanceTag } from '../components/PerformanceProvenance';
// ── Types ─────────────────────────────────────────────────────────────────────

interface Leader {
  id: string;
  name: string;
  return_3m: number;
  sharpe: number;
  /** `null` when the API sent none: an absent drawdown is not a 0% drawdown. */
  max_dd: number | null;
  followers: number;
  // These are not yet returned by GET /leaderboard — normalized with safe
  // defaults on load so cards and allocation math never render NaN/undefined.
  aum: number;
  /** Performance fee %. `null` when the API did not return one — NOT zero.
   *  Defaulting it to 0 quoted "$0.00 estimated monthly fee" over real capital
   *  on a screen whose purpose is deciding how much to allocate. */
  fee: number | null;
  win_rate: number;
  trades_per_week: number;
  avg_trade_duration: string;
  /** T0-05: provenance of the figures ('paper' today), or null when not known. */
  source: string | null;
}

const MIN_ALLOCATION = 1000;
const MAX_ALLOCATION = 100000;

/** Keep the typed value inside the same range the slider offers. */
const clampAllocation = (n: number): number =>
  Number.isFinite(n) ? Math.min(MAX_ALLOCATION, Math.max(MIN_ALLOCATION, Math.round(n))) : MIN_ALLOCATION;

function normalizeLeader(l: Partial<Leader> & { id: string; name: string }): Leader {
  return {
    id: l.id,
    name: l.name,
    return_3m: l.return_3m ?? 0,
    sharpe: l.sharpe ?? 0,
    max_dd: l.max_dd ?? null,
    followers: l.followers ?? 0,
    aum: l.aum ?? 0,
    fee: l.fee ?? null,
    win_rate: l.win_rate ?? 0,
    trades_per_week: l.trades_per_week ?? 0,
    avg_trade_duration: l.avg_trade_duration ?? '—',
    source: l.source ?? null,
  };
}

interface ActiveSession {
  trader_id: string;
  trader_name: string;
  allocation_amount: number;
  unrealised_pnl: number | null;
  realised_pnl: number | null;
  started_at: string;
  status: string;
}



// ── Leader card ───────────────────────────────────────────────────────────────

const LeaderCard: React.FC<{
  leader: Leader;
  selected: boolean;
  onSelect: () => void;
}> = ({ leader, selected, onSelect }) => (
  <div
    onClick={onSelect}
    style={{
      ...s.leaderCard,
      border: `1px solid ${selected ? 'var(--warn)' : 'var(--border-strong)'}`,
      boxShadow: selected ? '0 0 0 1px var(--warn)' : 'none',
      cursor: 'pointer',
    }}
  >
    <div style={s.leaderTop}>
      <div>
        <div style={s.leaderName}>{leader.name}</div>
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
          <Users size="1em" aria-hidden /> {leader.followers.toLocaleString()} followers
        </div>
      </div>
      <div style={{ textAlign: 'right' }}>
        {/* Sign and colour both from the number: a trader down 12% used to be
            shown as a green "+-12%" at the top of their card. */}
        {provenanceOf(leader.source) ? (
          <>
            <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: leader.return_3m >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
              {fmtPctRaw(leader.return_3m, 1)}
            </div>
            <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>3M Return</div>
            <ProvenanceTag source={provenanceOf(leader.source)!} />
          </>
        ) : (
          <FigureUnavailable />
        )}
      </div>
    </div>

    {provenanceOf(leader.source) && <div style={s.metricsRow}>
      <div style={s.metric}>
        <div style={s.metricVal}>{leader.sharpe}</div>
        <div style={s.metricLbl}>Sharpe</div>
      </div>
      <div style={s.metric}>
        <div style={{ ...s.metricVal, color: 'var(--loss)' }}>{leader.max_dd != null ? `-${Math.abs(leader.max_dd)}%` : '—'}</div>
        <div style={s.metricLbl}>Max DD</div>
      </div>
      <div style={s.metric}>
        <div style={s.metricVal}>{leader.win_rate}%</div>
        <div style={s.metricLbl}>Win Rate</div>
      </div>
    </div>}

    <div style={s.leaderFooter}>
      <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
        AUM: <strong>${(leader.aum / 1_000_000).toFixed(2)}M</strong>
      </span>
      <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
        Fee: <strong>{leader.fee != null ? `${leader.fee}%` : 'not published'}</strong>
      </span>
    </div>
  </div>
);

// ── Main component ────────────────────────────────────────────────────────────

const CopyTrading: React.FC = () => {
  const navigate = useNavigate();
  const [leaders, setLeaders]           = useState<Leader[]>([]);
  const [loading, setLoading]           = useState(true);
  const [loadErr, setLoadErr]           = useState('');
  const [selected, setSelected]         = useState<string | null>(null);
  const [allocation, setAllocation]     = useState(10000);
  const [sortBy, setSortBy]             = useState<'return' | 'sharpe' | 'followers'>('return');
  const [copying, setCopying]           = useState(false);
  const [copyMsg, setCopyMsg]           = useState('');
  // Explicit, not inferred from the text. This banner used to test
  // copyMsg.startsWith('Failed'), so any failure phrased differently rendered
  // green next to the capital the user had just allocated.
  const [copyOk, setCopyOk]             = useState(true);
  const [sessions, setSessions]         = useState<ActiveSession[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [stoppingId, setStoppingId]     = useState<string | null>(null);
  const [updatingId, setUpdatingId]     = useState<string | null>(null);
  const [editAlloc, setEditAlloc]       = useState<Record<string, number>>({});
  const [activeTab, setActiveTab]       = useState<'browse' | 'active'>('browse');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const loadLeaders = useCallback(async () => {
    setLoading(true);
    try {
      const r = await copyTradingApi.leaders();
      if (!mountedRef.current) return;
      const d = r.data as Leader[] | { traders?: Leader[]; leaderboard?: Leader[] };
      const raw = Array.isArray(d) ? d : (d.traders ?? d.leaderboard ?? []);
      setLeaders(raw.map(normalizeLeader));
      setLoadErr('');
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      if ((err as {name?:string}).name === 'CanceledError') return;
      setLoadErr(extractApiError(err, 'Failed to load traders. Please try again.'));
      setLeaders([]);
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  const loadSessions = useCallback(async () => {
    setSessionsLoading(true);
    try {
      const r = await copyTradingApi.activeSessions();
      if (!mountedRef.current) return;
      const d = r.data as ActiveSession[] | { sessions?: ActiveSession[] };
      setSessions(Array.isArray(d) ? d : (d.sessions ?? []));
    } catch {
      if (!mountedRef.current) return;
      setSessions([]);
    }
    finally { if (mountedRef.current) setSessionsLoading(false); }
  }, []);

  useEffect(() => { loadLeaders(); loadSessions(); }, [loadLeaders, loadSessions]);

  const sorted = [...leaders].sort((a, b) => {
    if (sortBy === 'return')    return b.return_3m - a.return_3m;
    if (sortBy === 'sharpe')    return b.sharpe - a.sharpe;
    if (sortBy === 'followers') return b.followers - a.followers;
    return 0;
  });

  const selectedLeader = leaders.find((l) => l.id === selected);

  const handleStartCopy = async () => {
    if (!selected) return;

    // Allocating capital to another trader is not an undoable click. Name the
    // amount, the trader, and the drawdown they have historically taken.
    // T0-05: a drawdown is quoted only when its source is stated and the API sent one.
    const ddKnown = selectedLeader != null && provenanceOf(selectedLeader.source) != null && selectedLeader.max_dd != null;
    const ddPct = ddKnown ? Math.abs(selectedLeader!.max_dd as number) : 0;
    const worstCase = Number.isFinite(allocation * ddPct / 100)
      ? `$${(allocation * ddPct / 100).toFixed(0)}`
      : 'an unknown amount';
    const ok = window.confirm(
      `Allocate $${allocation.toLocaleString()} to ${selectedLeader?.name ?? 'this trader'}?\n\n` +
      (ddKnown
        ? `Their worst historical drawdown is ${ddPct.toFixed(1)}%, which on this allocation would be ${worstCase}.\n\n`
        : 'Their historical drawdown is not available: its source is not recorded.\n\n') +
      'Your account will begin mirroring their trades immediately.'
    );
    if (!ok) return;

    setCopying(true);
    setCopyMsg('');
    try {
      await copyTradingApi.startCopy(selected, { allocation_amount: allocation });
      setCopyOk(true);
      setCopyMsg(`Now copying ${selectedLeader?.name}. Allocation: $${allocation.toLocaleString()}`);
      setSelected(null);
      await loadSessions();
      setActiveTab('active');
    } catch (e: unknown) {
      // extractApiError reads the server's `detail`; the raw Error message is
      // usually just "Request failed with status code 400".
      setCopyOk(false);
      setCopyMsg(extractApiError(e, 'Could not start copying. No capital has been allocated.'));
    }
    setCopying(false);
  };

  const handleStopCopy = async (traderId: string) => {
    setStoppingId(traderId);
    try {
      await copyTradingApi.stopCopy(traderId);
      await loadSessions();
      setCopyOk(true);
      setCopyMsg('Stopped copying.');
    } catch (e: unknown) {
      // Not "non-fatal": if this failed, the account is still mirroring their
      // trades while the user believes it has stopped.
      setCopyOk(false);
      setCopyMsg(extractApiError(e, 'Could not stop copying — your account may still be mirroring this trader.'));
    }
    finally { setStoppingId(null); }
  };

  const handleUpdateAllocation = async (traderId: string) => {
    const amount = editAlloc[traderId];
    if (!amount || amount <= 0) return;
    setUpdatingId(traderId);
    try {
      await copyTradingApi.updateAllocation(traderId, amount);
      await loadSessions();
      setEditAlloc(prev => { const n = { ...prev }; delete n[traderId]; return n; });
      setCopyOk(true);
      setCopyMsg('Allocation updated.');
    } catch (e: unknown) {
      // The input clears on success, so silence here read as "applied".
      setCopyOk(false);
      setCopyMsg(extractApiError(e, 'Could not update the allocation — it is unchanged.'));
    }
    finally { setUpdatingId(null); }
  };

  const estimatedMonthlyFee =
    selectedLeader && selectedLeader.fee != null
      ? `$${(allocation * (selectedLeader.fee / 100) / 12).toFixed(2)}`
      : 'Not published';

  return (
    <PageShell
      width="wide" title="Copy Trading Marketplace"
      subtitle="Mirror top traders automatically. Allocate capital and start earning."
      actions={<><div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
          {(['browse', 'active'] as const).map(t => (
            <button key={t} onClick={() => setActiveTab(t)} style={{
              ...s.tabBtn,
              ...(activeTab === t ? s.tabBtnActive : {}),
            }}>
              {t === 'browse' ? <><Search size="1em" aria-hidden="true" /> Browse Traders</> : <><ClipboardList size="1em" aria-hidden="true" /> Active Sessions ({sessions.length})</>}
            </button>
          ))}
          <div style={{ width: 1, height: 24, background: 'var(--surface-hover)' }} />
          <button
            onClick={() => navigate('/leaderboard')}
            style={{ background: 'color-mix(in srgb, var(--warn) 10%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.3)', borderRadius: 7, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '7px 14px', cursor: 'pointer' }}
          >
            <Trophy size="1em" aria-hidden /> Leaderboard
          </button>
        </div></>}
    >
      {/* T0-05 (owner decision 2026-11-27): capital-at-risk notice. INTERIM: this is
          the existing general risk warning from the Terms and Risk Disclosure page,
          shown until counsel approves wording for this page. Do not write new legal
          wording here. */}
      <div role="note" aria-label="Capital at risk" style={{ border: '1px solid var(--border-strong)', borderRadius: 'var(--radius-sm, 4px)', padding: 'var(--space-12)', marginBottom: 'var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', whiteSpace: 'pre-line' }}>
        <AlertTriangle size="1em" aria-hidden /> {GENERAL_RISK_WARNING}
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-8)' }}>
          Interim notice, pending counsel-approved wording.
        </div>
      </div>


      {/* ── Active Sessions Tab ── */}
      {activeTab === 'active' && (
        <div>
          {/* Stop and Update act from this tab, so their outcome has to be
              visible here — the allocation card's banner is not on screen. */}
          {copyMsg && (
            <div style={{ marginBottom: 'var(--space-12)' }}>
              <ActionBanner message={copyMsg} ok={copyOk} onDismiss={() => setCopyMsg('')} />
            </div>
          )}
          {sessionsLoading && <p style={{ color: 'var(--text-muted)' }}>Loading sessions…</p>}
          {!sessionsLoading && sessions.length === 0 && (
            <div style={{ textAlign: 'center', color: 'var(--text-faint)', padding: 'var(--space-48)' }}>
              <div style={{ marginBottom: 'var(--space-12)' }}><ClipboardList size={32} aria-hidden /></div>
              <div style={{ fontSize: 'var(--fs-value)', color: 'var(--text-dim)', marginBottom: 'var(--space-8)' }}>No active copy sessions</div>
              <div style={{ fontSize: 'var(--fs-body)', marginBottom: 'var(--space-20)' }}>Browse top traders and start copying to see your sessions here.</div>
              <button
                onClick={() => setActiveTab('browse')}
                style={{ background: 'var(--link)', border: 'none', borderRadius: 8, color: 'var(--accent-ink)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '10px 24px' }}
              >
                <Search size="1em" aria-hidden /> Browse Traders
              </button>
            </div>
          )}
          {sessions.map(sess => {
            const totalPnl = (sess.unrealised_pnl ?? 0) + (sess.realised_pnl ?? 0);
            return (
              <div key={sess.trader_id} style={{ ...s.allocationCard, marginBottom: 'var(--space-12)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div>
                    <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>{sess.trader_name}</div>
                    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
                      Started {new Date(sess.started_at).toLocaleDateString()} ·{' '}
                      <span style={{ color: sess.status === 'active' ? 'var(--gain)' : 'var(--warn)' }}>{sess.status}</span>
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: (totalPnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                      {fmtPnl(totalPnl)}
                    </div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Total P&L</div>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 'var(--space-12)', margin: '16px 0' }}>
                  <div style={s.sessMetric}>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Allocation</div>
                    <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>${fmtPrice(sess.allocation_amount)}</div>
                  </div>
                  <div style={s.sessMetric}>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Unrealised P&L</div>
                    <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: (sess.unrealised_pnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                      {sess.unrealised_pnl != null ? `${sess.unrealised_pnl >= 0 ? '+' : ''}$${sess.unrealised_pnl.toFixed(2)}` : '—'}
                    </div>
                  </div>
                  <div style={s.sessMetric}>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Realised P&L</div>
                    <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: (sess.realised_pnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                      {sess.realised_pnl != null ? `${sess.realised_pnl >= 0 ? '+' : ''}$${sess.realised_pnl.toFixed(2)}` : '—'}
                    </div>
                  </div>
                </div>

                {/* Allocation update */}
                <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-12)' }}>
                  <input aria-label="New allocation"
                    type="number"
                    placeholder="New allocation…"
                    value={editAlloc[sess.trader_id] ?? ''}
                    onChange={e => setEditAlloc(prev => ({ ...prev, [sess.trader_id]: Number(e.target.value) }))}
                    style={{ ...s.input, width: 160 }}
                  />
                  <button
                    onClick={() => handleUpdateAllocation(sess.trader_id)}
                    disabled={updatingId === sess.trader_id}
                    style={{ ...s.copyBtn, padding: '8px 14px', fontSize: 'var(--fs-body)', background: 'var(--link)' }}
                  >
                    {updatingId === sess.trader_id ? 'Updating…' : 'Update Allocation'}
                  </button>
                </div>

                <button
                  onClick={() => handleStopCopy(sess.trader_id)}
                  disabled={stoppingId === sess.trader_id}
                  style={{ background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 16px' }}
                >
                  {stoppingId === sess.trader_id ? 'Stopping…' : <><Square size="1em" aria-hidden="true" /> Stop Copying</>}
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* ── Browse Tab ── */}
      {activeTab === 'browse' && (
      <>
      {/* Sort controls */}
      <div style={{ display: 'flex', gap: 'var(--space-8)', marginBottom: 'var(--space-16)' }}>
        <select value={sortBy} onChange={(e) => setSortBy(e.target.value as typeof sortBy)} style={s.select}>
          <option value="return">Sort by Return</option>
          <option value="sharpe">Sort by Sharpe</option>
          <option value="followers">Sort by Followers</option>
        </select>
      </div>
      {/* Leader cards */}
      {loading ? (
        <p style={{ color: 'var(--text-muted)', padding: '40px 0' }}>Loading traders…</p>
      ) : loadErr ? (
        <p style={{ color: 'var(--loss)', padding: '40px 0' }}><AlertTriangle size="1em" aria-hidden /> {loadErr}</p>
      ) : leaders.length === 0 ? (
        <p style={{ color: 'var(--text-muted)', padding: '40px 0' }}>No traders available yet. Check back soon.</p>
      ) : (
        <div style={s.grid}>
          {sorted.map((leader) => (
            <LeaderCard
              key={leader.id}
              leader={leader}
              selected={selected === leader.id}
              onSelect={() => setSelected(leader.id === selected ? null : leader.id)}
            />
          ))}
        </div>
      )}

      {/* Allocation panel */}
      {selected && selectedLeader && (
        <div style={s.allocationCard}>
          <h3 style={s.cardTitle}>Start Copying — {selectedLeader.name}</h3>

          <div style={s.allocationGrid}>
            <div>
              <label id="copytrading-allocation-label" style={s.label}>Allocation Amount</label>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-12)' }}>
                <input
                  type="range"
                  aria-labelledby="copytrading-allocation-label"
                  min={1000}
                  max={100000}
                  step={1000}
                  value={allocation}
                  onChange={(e) => setAllocation(Number(e.target.value))}
                  style={{ flex: 1 }}
                />
                {/* The slider was bounded 1k–100k; the number box next to it was
                    not, so any figure could be typed straight past the range. */}
                <input
                  type="number"
                  aria-labelledby="copytrading-allocation-label"
                  min={MIN_ALLOCATION}
                  max={MAX_ALLOCATION}
                  step={1000}
                  value={allocation}
                  onChange={(e) => setAllocation(clampAllocation(Number(e.target.value)))}
                  style={{ ...s.input, width: 120 }}
                />
              </div>
            </div>

            <div style={s.summaryBox}>
              <div style={s.summaryRow}>
                <span style={s.summaryLabel}>Estimated Monthly Fee</span>
                <span style={s.summaryVal}>{estimatedMonthlyFee}</span>
              </div>
              <div style={s.summaryRow}>
                <span style={s.summaryLabel}>Max Drawdown Stop</span>
                <span style={{ ...s.summaryVal, color: 'var(--loss)' }}>
                  {/* T0-05: no figure from an absent or unlabelled drawdown */}
                  {selectedLeader.max_dd != null && provenanceOf(selectedLeader.source) ? `$${(allocation * Math.abs(selectedLeader.max_dd) / 100).toFixed(0)}` : 'Not available'}
                </span>
              </div>
              <div style={s.summaryRow}>
                <span style={s.summaryLabel}>Trades / Week</span>
                <span style={s.summaryVal}>{selectedLeader.trades_per_week}</span>
              </div>
              <div style={s.summaryRow}>
                <span style={s.summaryLabel}>Avg Trade Duration</span>
                <span style={s.summaryVal}>{selectedLeader.avg_trade_duration}</span>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-16)', marginTop: 'var(--space-16)' }}>
            <button
              onClick={handleStartCopy}
              disabled={copying}
              style={{ ...s.copyBtn, opacity: copying ? 0.6 : 1 }}
            >
              {copying ? 'Starting…' : 'Start Copy Trading'}
            </button>
            <button onClick={() => setSelected(null)} style={s.cancelBtn}>Cancel</button>
          </div>

          {copyMsg && (
            <div style={{
              marginTop: 'var(--space-12)', fontSize: 'var(--fs-body)',
              color: copyOk ? 'var(--gain)' : 'var(--loss)',
            }}>
              {copyMsg}
            </div>
          )}
        </div>
      )}
      </>
      )}
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:          { padding: 'var(--space-24)', maxWidth: 1100, margin: '0 auto' },
  header:        { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-24)' },
  title:         { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 },
  select:        { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)'},
  grid:          { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 'var(--space-16)', marginBottom: 'var(--space-24)' },
  leaderCard:    { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 'var(--space-16)', transition: 'border-color 0.15s' },
  leaderTop:     { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--space-16)' },
  leaderName:    { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' },
  metricsRow:    { display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 'var(--space-8)', marginBottom: 'var(--space-16)' },
  metric:        { textAlign: 'center' },
  metricVal:     { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' },
  metricLbl:     { fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-2)' },
  leaderFooter:  { display: 'flex', justifyContent: 'space-between', paddingTop: 'var(--space-12)', borderTop: '1px solid var(--border-strong)' },
  allocationCard:{ background: 'var(--raised)', border: '1px solid rgb(var(--warn-rgb) / 0.33)', borderRadius: 12, padding: 'var(--space-24)' },
  cardTitle:     { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 20px' },
  allocationGrid:{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-24)' },
  label:         { display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 'var(--space-8)' },
  input:         { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)'},
  summaryBox:    { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: 'var(--space-16)' },
  summaryRow:    { display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-10)' },
  summaryLabel:  { fontSize: 'var(--fs-body)', color: 'var(--text-muted)' },
  summaryVal:    { fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' },
  copyBtn:       { background: 'var(--warn)', border: 'none', borderRadius: 8, color: 'var(--on-warn)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', padding: '12px 24px' },
  cancelBtn:     { background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', cursor: 'pointer', padding: '12px 20px' },
  tabBtn:        { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 16px' },
  tabBtnActive:  { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  sessMetric:    { background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 14px' },
};

export default CopyTrading;
