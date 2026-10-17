/**
 * Price Alert System UI.
 *
 * Create threshold alerts → notify via Discord/Telegram/email.
 * Shows active alerts list with enable/disable toggle and alert history.
 *
 * Wires to: GET    /api/alerts/
 *           POST   /api/alerts/
 *           DELETE /api/alerts/{id}
 *           POST   /api/alerts/{id}/pause
 *           POST   /api/alerts/{id}/resume
 *           GET    /api/alerts/history/triggers
 */

import { PageShell } from '../components/system/PageShell';
import { Section } from '../components';
import { AlertsWorkspace } from '../components/system/AlertsWorkspace';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { useStore, selectTriggeredAlerts, selectFeedLive } from '../store';
import { LiveFeedNotice } from '../components/ui/LiveFeedNotice';
import { extractApiError, toSlashSymbol } from '../lib/utils';
import { AlertTriangle, Bell, Eye, Pause, Play, Trash2, X, Zap } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

/** The board above listens for this; the page's own list is local state. */
const ANNOUNCE = 'hopefx:alerts-changed';
const announce = () => window.dispatchEvent(new Event(ANNOUNCE));

interface AlertCondition {
  type: string;
  threshold: number;
  threshold_2?: number;
}

interface Alert {
  id: string;
  name: string;
  symbol: string;
  conditions: AlertCondition[];
  status: 'active' | 'triggered' | 'paused' | 'expired' | 'cancelled';
  priority: string;
  /** Optional — absent on alerts created before channels existed (audit #40). */
  notification_channels?: string[];
  created_at: string;
  trigger_count: number;
}

interface AlertTrigger {
  alert_id: string;
  alert_name: string;
  triggered_at: string;
  symbol: string;
  trigger_value: number;
}

type ConditionType = 'price_above' | 'price_below' | 'price_cross_above' | 'price_cross_below' | 'rsi_overbought' | 'rsi_oversold';

// ── Helpers ───────────────────────────────────────────────────────────────────

const CONDITION_LABELS: Record<string, string> = {
  price_above:       'Price rises above',
  price_below:       'Price falls below',
  price_cross_above: 'Price crosses above',
  price_cross_below: 'Price crosses below',
  rsi_overbought:    'RSI overbought (>70)',
  rsi_oversold:      'RSI oversold (<30)',
};

const STATUS_COLOR: Record<string, string> = {
  active:    'var(--gain)',
  triggered: 'var(--warn)',
  paused:    'var(--text-dim)',
  expired:   'var(--text-muted)',
  cancelled: 'var(--text-muted)',
};

// Six compact symbols out of the seventeen traded: an alert could not be set on
// silver, platinum, the indices or the oils, and the picker said nothing about it.
// The universe is the server catalogue (compact, which is what the alert API
// stores).
const CHANNELS  = ['discord', 'telegram', 'email', 'push'];
const HISTORY_LIMIT = 50;

// ── Component ─────────────────────────────────────────────────────────────────

const PriceAlerts: React.FC = () => {
  const navigate = useNavigate();
  const tradeable = useTradeableSymbols();
  const [alerts, setAlerts]       = useState<Alert[]>([]);
  const [history, setHistory]     = useState<AlertTrigger[]>([]);
  const [loading, setLoading]     = useState(true);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [historyLoadErr, setHistoryLoadErr] = useState<string | null>(null);
  const [loadErr, setLoadErr]     = useState<string | null>(null);
  const [tab, setTab]             = useState<'active' | 'history' | 'live'>('active');
  // Live triggered alerts from WebSocket store
  const wsTriggered = useStore(selectTriggeredAlerts);
  // …and whether that socket is actually delivering. Without this the page
  // renders identically whether alerts are being watched for or not, which is
  // the one thing it exists to tell you (F1-02).
  const feedLive = useStore(selectFeedLive);
  const [showForm, setShowForm]   = useState(false);
  const [saving, setSaving]       = useState(false);
  const [error, setError]         = useState('');
  const [actionErr, setActionErr] = useState<string | null>(null);

  const [form, setForm] = useState({
    name: '',
    symbol: 'XAUUSD',
    condition_type: 'price_above' as ConditionType,
    threshold: '',
    channels: ['discord'] as string[],
    priority: 'high',
  });

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const fetchAlerts = useCallback(async () => {
    setLoadErr(null);
    setHistoryLoadErr(null);
    setHistoryLoading(true);
    try {
      const [alertsRes, histRes] = await Promise.allSettled([
        api.get<Alert[]>('/alerts/'),
        // The current endpoint supports a limit but not an offset/total. Keep
        // that contract explicit rather than pretending a local slice is a
        // complete history or a pageable result.
        api.get<AlertTrigger[]>('/alerts/history/triggers', { params: { limit: HISTORY_LIMIT } }),
      ]);
      if (!mountedRef.current) return;
      if (alertsRes.status === 'fulfilled') {
        setAlerts(alertsRes.value.data ?? []);
      } else {
        setLoadErr('Failed to load alerts. Ensure the alerts API is running.');
      }
      if (histRes.status === 'fulfilled') {
        setHistory(histRes.value.data ?? []);
        setHistoryLoaded(true);
      } else {
        setHistoryLoadErr(extractApiError(histRes.reason, 'Failed to load trigger history.'));
      }
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      if ((err as {name?:string}).name === 'CanceledError') return;
      setLoadErr(extractApiError(err, 'Failed to load alerts.'));
    } finally {
      if (mountedRef.current) {
        setLoading(false);
        setHistoryLoading(false);
      }
    }
  }, []);

  useEffect(() => { fetchAlerts(); }, [fetchAlerts]);

  const handleCreate = async () => {
    if (!form.name || !form.threshold) { setError('Name and threshold are required'); return; }
    setSaving(true);
    setError('');
    try {
      await api.post('/alerts/', {
        name: form.name,
        symbol: form.symbol,
        conditions: [{ type: form.condition_type, threshold: parseFloat(form.threshold) }],
        notification_channels: form.channels,
        priority: form.priority,
      });
      setShowForm(false);
      setForm({ name: '', symbol: 'XAUUSD', condition_type: 'price_above', threshold: '', channels: ['discord'], priority: 'high' });
      await fetchAlerts();
      announce();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Failed to create alert'));
    }
    setSaving(false);
  };

  const handleDelete = async (id: string) => {
    setActionErr(null);
    try {
      await api.delete(`/alerts/${id}`);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
      announce();
    } catch (err: unknown) {
      setActionErr(extractApiError(err, 'Failed to delete alert.'));
    }
  };

  const handleToggle = async (alert: Alert) => {
    const action = alert.status === 'paused' ? 'resume' : 'pause';
    setActionErr(null);
    try {
      await api.post(`/alerts/${alert.id}/${action}`);
      await fetchAlerts();
      announce();
    } catch (err: unknown) {
      setActionErr(extractApiError(err, `Failed to ${action} alert.`));
    }
  };

  const toggleChannel = (ch: string) => {
    setForm((f) => ({
      ...f,
      channels: f.channels.includes(ch) ? f.channels.filter((c) => c !== ch) : [...f.channels, ch],
    }));
  };

  return (
    <PageShell
      width="wide" title="Price Alerts"
      subtitle="Get notified via Discord, Telegram, or email when price conditions are met."
      actions={<><button onClick={() => setShowForm(!showForm)} style={s.createBtn}>
          {showForm ? <><X size="1em" aria-hidden="true" /> Cancel</> : '+ Create Alert'}
        </button></>}
    >


      {/* The board works in place: a rule opens to its conditions, its firings and the payload;
          pause, resume and delete act where the record is read. The form and list below stay. */}
      <Section
        title="Alert board"
        description="Every rule is a mark. Height is how often it has fired; a mark without height has never fired."
      >
        <AlertsWorkspace />
      </Section>

      {/* Create form */}
      {showForm && (
        <div style={s.card}>
          <h2 style={s.cardTitle}>New Alert</h2>
          {error && <div style={s.errorBox}>{error}</div>}

          <div style={s.formGrid}>
            <div>
              <label id="pricealerts-alert-name-label" htmlFor="pricealerts-alert-name" style={s.label}>Alert Name</label>
              <input id="pricealerts-alert-name" aria-labelledby="pricealerts-alert-name-label" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="e.g. Gold breaks 2100" style={s.input} />
            </div>
            <div>
              <label style={s.label}>Symbol</label>
              <select value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })} style={s.select}>
                {tradeable.symbols.map((r) => <option key={r.symbol} value={r.symbol}>{r.label}</option>)}
              </select>
            </div>
            <div>
              <label style={s.label}>Condition</label>
              <select value={form.condition_type} onChange={(e) => setForm({ ...form, condition_type: e.target.value as ConditionType })} style={s.select}>
                {Object.entries(CONDITION_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
            <div>
              <label id="pricealerts-price-level-label" htmlFor="pricealerts-price-level" style={s.label}>Price / Level</label>
              <input id="pricealerts-price-level" aria-labelledby="pricealerts-price-level-label" type="number" value={form.threshold} onChange={(e) => setForm({ ...form, threshold: e.target.value })}
                placeholder="e.g. 2100.00" style={s.input} />
            </div>
          </div>

          <label style={s.label}>Notification Channels</label>
          <div style={s.channelRow}>
            {CHANNELS.map((ch) => (
              <button key={ch} onClick={() => toggleChannel(ch)}
                style={{ ...s.channelBtn, ...(form.channels.includes(ch) ? s.channelBtnActive : {}) }}>
                {ch}
              </button>
            ))}
          </div>

          <label style={s.label}>Priority</label>
          <div style={s.channelRow}>
            {['low', 'medium', 'high', 'critical'].map((p) => (
              <button key={p} onClick={() => setForm({ ...form, priority: p })}
                style={{ ...s.channelBtn, ...(form.priority === p ? s.channelBtnActive : {}) }}>
                {p}
              </button>
            ))}
          </div>

          <button onClick={handleCreate} disabled={saving} style={s.saveBtn}>
            {saving ? 'Creating…' : 'Create Alert'}
          </button>
        </div>
      )}

      {/* A dead socket means no alert will reach this screen, whatever the
          list below says about being active (F1-02). */}
      <LiveFeedNotice live={feedLive} what="alert triggers" className="mb-3" />

      {/* Load / action errors */}
      {loadErr && <div style={s.errorBox}>{loadErr}</div>}
      {actionErr && <div style={{ ...s.errorBox, marginBottom: 12 }}>{actionErr}</div>}

      {/* Tabs */}
      <div style={s.tabs}>
        <button onClick={() => setTab('active')} style={{ ...s.tab, ...(tab === 'active' ? s.tabActive : {}) }}>
          Active Alerts ({alerts.filter((a) => a.status !== 'cancelled').length})
        </button>
        <button onClick={() => setTab('live')} style={{ ...s.tab, ...(tab === 'live' ? s.tabActive : {}) }}>
          Live Triggers {wsTriggered.length > 0 && (
            <span style={{ marginLeft: 6, background: 'var(--warn)', color: 'var(--on-warn)', borderRadius: 10, fontSize: 'var(--fs-micro)', padding: '1px 6px', fontWeight: 700 }}>
              {wsTriggered.length}
            </span>
          )}
        </button>
        <button onClick={() => setTab('history')} style={{ ...s.tab, ...(tab === 'history' ? s.tabActive : {}) }}>
          Trigger History
        </button>
      </div>

      {/* Active alerts */}
      {tab === 'active' && (
        loading ? <div style={s.empty}>Loading…</div> :
        alerts.length === 0 ? (
          <div style={{ ...s.empty, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
            <div style={{ fontSize: 36 }}><Bell size="1em" aria-hidden /></div>
            <div style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--text-dim)' }}>No alerts yet</div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Use the form above to create your first price alert.</div>
            <button onClick={() => navigate('/watchlist')}
              style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--warn) 14%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.4)', borderRadius: 8, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
              <Eye size="1em" aria-hidden /> Watchlist
            </button>
          </div>
        ) :
        alerts.map((alert) => (
          <div key={alert.id} style={s.alertRow}>
            <div style={{ ...s.statusDot, background: STATUS_COLOR[alert.status] ?? 'var(--text-muted)' }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{alert.name}</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2 }}>
                {alert.symbol} · {(alert.conditions ?? []).map((c) => `${CONDITION_LABELS[c.type] ?? c.type} ${c.threshold}`).join(', ')}
                {(alert.notification_channels?.length ?? 0) > 0 && <>{' · '}{alert.notification_channels!.join(', ')}</>}
              </div>
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginRight: 12 }}>
              Triggered {alert.trigger_count}×
            </div>
            <Link
              to={`/alerts/${encodeURIComponent(alert.id)}`}
              aria-label={`Inspect alert ${alert.name}`}
              className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-label)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 mr-1.5"
            >
              Inspect
            </Link>
            <button
              onClick={() => navigate('/trade', { state: { signal: { symbol: toSlashSymbol(alert.symbol) } } })}
              aria-label={`Trade ${alert.name} — opens the Trade page`}
              style={{ background: 'rgb(var(--link-rgb) / 0.12)', border: '1px solid rgb(var(--link-rgb) / 0.35)', borderRadius: 5, color: 'var(--link)', fontSize: 'var(--fs-label)', fontWeight: 700, padding: '4px 10px', cursor: 'pointer', marginRight: 6 }}
              title={`Trade ${alert.symbol}`}
            >
              <Zap size="1em" aria-hidden /> Trade
            </button>
            {/* F-35: both controls named themselves only through `title`, and the
                icon inside each is aria-hidden — so a screen reader announced two
                unnamed buttons and the census could not say what they do. */}
            <button onClick={() => handleToggle(alert)} style={s.iconBtn}
              aria-label={`${alert.status === 'paused' ? 'Resume' : 'Pause'} ${alert.name}`}
              title={alert.status === 'paused' ? 'Resume' : 'Pause'}>
              {alert.status === 'paused'
                ? <Play size="1em" aria-hidden="true" />
                : <Pause size="1em" aria-hidden="true" />}
            </button>
            <button onClick={() => handleDelete(alert.id)}
              aria-label={`Delete ${alert.name}`}
              style={{ ...s.iconBtn, color: 'var(--loss)' }} title="Delete">
              <Trash2 size="1em" aria-hidden />
            </button>
          </div>
        ))
      )}

      {/* Live WS triggers */}
      {tab === 'live' && (
        wsTriggered.length === 0
          ? (
            // Empty vs unknown, the S10-01 distinction. "No live triggers yet"
            // is a statement about the market; with the socket down it is a
            // statement about the socket, and the two read identically.
            feedLive
              ? <div style={s.empty}>No live triggers yet. Alerts fire here in real-time via WebSocket.</div>
              : (
                <div style={{ ...s.empty, color: 'var(--warn)' }} role="status" aria-live="polite">
                  <AlertTriangle size="1em" aria-hidden /> Live trigger feed is not connected. Alerts may have fired
                  without appearing here — check the Trigger History tab.
                </div>
              )
          )
          : wsTriggered.map((t) => (
            <div key={t.id} style={{ ...s.historyRow, background: 'var(--raised)', borderRadius: 8, padding: '10px 14px', marginBottom: 6 }}>
              <span style={{ color: 'var(--warn)', fontSize: 'var(--fs-value)'}}><Zap size="1em" aria-hidden /></span>
              <div style={{ flex: 1 }}>
                <span style={{ fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{t.symbol}</span>
                <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', marginLeft: 8 }}>{t.condition}</span>
                {t.message && <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginLeft: 8 }}>{t.message}</span>}
              </div>
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
                {new Date(t.triggered_at).toLocaleString()}
              </span>
              <button
                onClick={() => navigate('/trade', { state: { signal: { symbol: toSlashSymbol(t.symbol) } } })}
                style={{ background: 'color-mix(in srgb, var(--warn) 14%, var(--surface))', border: '1px solid color-mix(in srgb, var(--warn) 14%, var(--surface))', borderRadius: 5, color: 'var(--warn)', fontSize: 'var(--fs-label)', fontWeight: 800, padding: '4px 10px', cursor: 'pointer', marginLeft: 8 }}
              >
                <Zap size="1em" aria-hidden /> Trade Now
              </button>
            </div>
          ))
      )}

      {/* History */}
      {tab === 'history' && (
        <>
        {historyLoading && history.length === 0 && <div style={s.empty}>Loading trigger history…</div>}
        {historyLoadErr && <div style={s.errorBox} role="alert">{historyLoadErr}{history.length > 0 ? ' Showing the last loaded history; it may be stale.' : ''}</div>}
        {!historyLoading && !historyLoadErr && historyLoaded && history.length === 0 && <div style={s.empty}>No triggers were returned as of this check.</div>}
        {history.length > 0 && <div style={s.historyMeta} role="status">Showing up to the {HISTORY_LIMIT} most recent triggers. The current history API does not provide older-page navigation.</div>}
        {history.length > 0 && history.map((t, i) => (
          <div key={i} style={s.historyRow}>
            <span style={{ color: 'var(--warn)', fontSize: 'var(--fs-body)'}}><Zap size="1em" aria-hidden /></span>
            <div style={{ flex: 1 }}>
              <span style={{ fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{t.alert_name}</span>
              <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', marginLeft: 8 }}>
                {t.symbol} @ {t.trigger_value}
              </span>
            </div>
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
              {new Date(t.triggered_at).toLocaleString()}
            </span>
          </div>
        ))
        }
        </>
      )}
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:             { padding: 24, maxWidth: 900, margin: '0 auto' },
  header:           { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 },
  title:            { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px' },
  subtitle:         { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  createBtn:        { background: 'var(--link)', border: 'none', borderRadius: 8, color: 'var(--accent-ink)', fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer', padding: '10px 18px' },
  card:             { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 24, marginBottom: 20 },
  cardTitle:        { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 16px' },
  formGrid:         { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 16 },
  label:            { display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 6, fontWeight: 500 },
  input:            { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)', boxSizing: 'border-box' },
  select:           { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)'},
  channelRow:       { display: 'flex', gap: 8, marginBottom: 16, flexWrap: 'wrap' },
  channelBtn:       { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-muted)', cursor: 'pointer', padding: '6px 14px', fontSize: 'var(--fs-body)'},
  channelBtnActive: { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  saveBtn:          { background: 'var(--gain)', border: 'none', borderRadius: 8, color: 'var(--on-gain)', fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer', padding: '10px 24px', marginTop: 8 },
  tabs:             { display: 'flex', gap: 8, marginBottom: 16 },
  tab:              { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer', padding: '8px 16px', fontSize: 'var(--fs-body)'},
  tabActive:        { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  alertRow:         { display: 'flex', alignItems: 'center', gap: 12, background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '12px 16px', marginBottom: 8 },
  statusDot:        { width: 8, height: 8, borderRadius: '50%', flexShrink: 0 },
  iconBtn:          { background: 'transparent', border: 'none', color: 'var(--text-muted)', fontSize: 'var(--fs-value)', cursor: 'pointer', padding: '4px 6px' },
  historyRow:       { display: 'flex', alignItems: 'center', gap: 10, padding: '10px 0', borderBottom: '1px solid var(--border)' },
  historyMeta:      { color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginBottom: 12 },
  errorBox:         { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: '10px 14px', color: 'var(--loss)', fontSize: 'var(--fs-body)', marginBottom: 16 },
  empty:            { textAlign: 'center', color: 'var(--text-faint)', padding: 40 },
};

export default PriceAlerts;
