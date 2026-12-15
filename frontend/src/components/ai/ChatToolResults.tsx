/**
 * What the chat assistant looked up this turn, rendered under its answer.
 *
 * Each entry is a read-only lookup the server made AS THE USER through the
 * platform's own endpoint (`ai/assistant/agentic.py`): the chart, the risk
 * snapshot, the balance. Showing the data — not only the model's sentence
 * about it — lets the user check the answer against the numbers it was given.
 *
 * Two rules from this codebase's money paths: a lookup that failed or was
 * refused shows its reason and NO numbers; a chart states the date of its last
 * bar and says when it is stale, because committed history is months old.
 */
import React from 'react';
import { GenUICard, cardFor } from '../chat/core/genui/GenUICard';

export interface ChatToolOutcome {
  tool: string;
  ok: boolean;
  data?: Record<string, unknown> | null;
  error?: string | null;
  /** The server-built ui/1.0 card (ai/generative_ui). Re-validated before it is drawn. */
  ui?: unknown;
  /** "selector" when the deterministic selector ran it before the model answered. */
  source?: string;
}

const LABELS: Record<string, string> = {
  'assistant.market_chart': 'Chart',
  'assistant.risk_status': 'Risk snapshot',
  'assistant.account_balance': 'Account balance',
  'assistant.platform_status': 'Platform status',
  'assistant.recent_incidents': 'Recent incidents',
  'assistant.internal_research': 'Research',
  'assistant.model_health': 'Prediction model',
  'assistant.trade_history': 'Recent trades',
  'assistant.equity_curve': 'Equity curve',
};

const num = (v: unknown, digits = 2): string =>
  typeof v === 'number' && Number.isFinite(v)
    ? v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: digits })
    : '—';

function reasonText(data: Record<string, unknown> | null | undefined, fallback?: string | null): string {
  const r = data?.reason;
  if (typeof r === 'string' && r) return r;
  if (r && typeof r === 'object') {
    const o = r as { message?: unknown; error?: unknown; detail?: unknown };
    for (const v of [o.message, o.detail, o.error]) if (typeof v === 'string' && v) return v;
  }
  return fallback || 'This lookup did not return a result.';
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 'var(--sp-3)', rowGap: 'var(--sp-1)', margin: 0 }}>
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt style={{ color: 'var(--text-faint)' }}>{k}</dt>
          <dd style={{ margin: 0, color: 'var(--text)', fontVariantNumeric: 'tabular-nums' }}>{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

function Sparkline({ closes, label }: { closes: number[]; label: string }) {
  if (closes.length < 2) return null;
  const w = 240;
  const h = 56;
  const lo = Math.min(...closes);
  const hi = Math.max(...closes);
  const span = hi - lo || 1;
  const points = closes
    .map((c, i) => `${((i / (closes.length - 1)) * w).toFixed(1)},${(h - ((c - lo) / span) * h).toFixed(1)}`)
    .join(' ');
  const up = (closes[closes.length - 1] ?? 0) >= (closes[0] ?? 0);
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      // Sized in CSS, not attributes: global svg rules override `height=`.
      style={{ display: 'block', width: '100%', height: '3.5em', marginBottom: 'var(--sp-2)' }}
    >
      <polyline points={points} fill="none" stroke={up ? 'var(--gain)' : 'var(--loss)'} strokeWidth="1.5" />
    </svg>
  );
}

function Body({ outcome }: { outcome: ChatToolOutcome }) {
  const data = outcome.data ?? {};
  if (!outcome.ok) {
    return <p role="status" style={{ margin: 0, color: 'var(--warn)' }}>{reasonText(data, outcome.error)}</p>;
  }
  if (outcome.tool === 'assistant.market_chart') {
    const s = (data.summary ?? {}) as Record<string, unknown>;
    const bars = Array.isArray(data.bars) ? (data.bars as { close?: number }[]) : [];
    const closes = bars.map(b => Number(b.close)).filter(Number.isFinite);
    const asOf = typeof s.as_of === 'string' ? s.as_of.slice(0, 10) : '—';
    const change = typeof s.change_pct === 'number' ? `${s.change_pct >= 0 ? '+' : ''}${num(s.change_pct, 2)}%` : '—';
    return (
      <>
        <Sparkline closes={closes} label={`${String(s.symbol ?? '')} ${String(s.timeframe ?? '')} closes, last ${num(s.last_close)}, ${change} over ${closes.length} bars`} />
        <Rows rows={[
          ['Last close', num(s.last_close)],
          ['Change', change],
          ['High / low', `${num(s.high)} / ${num(s.low)}`],
          ['Last bar', asOf],
        ]} />
        {s.stale === true && (
          <p role="status" style={{ margin: 'var(--sp-1) 0 0', color: 'var(--warn)' }}>
            Stale: the last bar is from {asOf}, not today. This is not a live price.
          </p>
        )}
      </>
    );
  }
  if (outcome.tool === 'assistant.risk_status') {
    const r = (data.result ?? {}) as Record<string, unknown>;
    return (
      <Rows rows={[
        ['Equity', num(r.equity)],
        ['Balance', num(r.balance)],
        ['Daily P&L', num(r.daily_pnl)],
        ['Max drawdown', `${num(r.max_drawdown)}%`],
        ['Open positions', num(r.open_positions, 0)],
        ['Open risk', `${num(r.open_risk_pct)}%`],
        ['Kill switch', r.kill_switch ? 'ON' : 'off'],
      ]} />
    );
  }
  if (outcome.tool === 'assistant.account_balance') {
    const r = (data.result ?? {}) as Record<string, unknown>;
    const agree = r.sources_agree === true ? 'yes' : r.sources_agree === false ? 'NO — see Billing' : 'not compared';
    return (
      <Rows rows={[
        ['Balance', `${num(r.balance)} ${String(r.currency ?? '')}`.trim()],
        ['Source', String(r.source ?? 'unknown')],
        ['Sources agree', agree],
        // The wallet ledger is authoritative (ADR 0028); an account it holds no
        // rows for is shown from the legacy source and labelled rather than
        // presented as a ledger figure. Saying so here is what stops the label
        // from existing only in the API response.
        ['Needs reconciliation', r.needs_reconciliation === true ? 'yes — shown from the legacy source' : 'no'],
      ]} />
    );
  }
  if (outcome.tool === 'assistant.platform_status') {
    const r = (data.result ?? data) as Record<string, unknown>;
    return (
      <Rows rows={[
        ['Status', String(r.overall ?? r.status ?? 'unknown')],
        ['Healthy', r.healthy === true ? 'yes' : r.healthy === false ? 'no' : '—'],
      ]} />
    );
  }
  if (outcome.tool === 'assistant.recent_incidents') {
    const r = (data.result ?? data) as Record<string, unknown>;
    const items = Array.isArray(r.incidents) ? r.incidents : Array.isArray(r.items) ? r.items : [];
    return <Rows rows={[['Incidents', num(items.length, 0)]]} />;
  }
  if (outcome.tool === 'assistant.internal_research') {
    const r = (data.result ?? data) as Record<string, unknown>;
    return (
      <Rows rows={[
        ['Topic', String(r.topic ?? r.title ?? '—')],
        ['Sources', num(Array.isArray(r.sources) ? r.sources.length : r.source_count, 0)],
      ]} />
    );
  }
  if (outcome.tool === 'assistant.model_health') {
    const r = (data.result ?? data) as Record<string, unknown>;
    return (
      <Rows rows={[
        ['Status', String(r.status ?? r.overall ?? 'unknown')],
        ['Fallback rate', typeof r.fallback_rate === 'number' ? `${num(r.fallback_rate * 100)}%` : '—'],
      ]} />
    );
  }
  if (outcome.tool === 'assistant.trade_history') {
    const r = (data.result ?? data) as Record<string, unknown>;
    const trades = Array.isArray(r.trades) ? r.trades : Array.isArray(r.items) ? r.items : [];
    return <Rows rows={[['Trades', num(trades.length, 0)]]} />;
  }
  if (outcome.tool === 'assistant.equity_curve') {
    const r = (data.result ?? data) as Record<string, unknown>;
    const pts = Array.isArray(r.points) ? (r.points as { equity?: number; v?: number }[]) : [];
    const vals = pts.map(p => Number(p.equity ?? p.v)).filter(Number.isFinite);
    return (
      <>
        <Sparkline closes={vals} label={`Equity curve over ${vals.length} points`} />
        <Rows rows={[['Points', num(vals.length, 0)], ['Latest', vals.length ? num(vals[vals.length - 1]) : '—']]} />
      </>
    );
  }
  return null;
}

/** The saved turn these outcomes belong to; with it, a card can be pinned. */
export interface ChatToolPinContext { conversationId: string; messageId: string }

const ChatToolResults: React.FC<{ tools?: ChatToolOutcome[]; pin?: ChatToolPinContext }> = ({ tools, pin }) => {
  if (!tools || tools.length === 0) return null;
  return (
    <div style={{ display: 'grid', gap: 'var(--sp-2)', marginTop: 'var(--sp-2)' }}>
      {tools.map((t, i) => {
        // A valid registered card replaces the plain summary; anything else keeps it.
        const card = cardFor(t);
        if (card) return <GenUICard key={`${card.id}-${i}`} card={card} pinTarget={pin ? { ...pin, toolIndex: i } : undefined} />;
        const label = LABELS[t.tool] ?? t.tool;
        const s = (t.data?.summary ?? {}) as Record<string, unknown>;
        const name = `Looked up: ${label}${s.symbol ? ` ${String(s.symbol)}` : ''}`;
        const endpoint = typeof t.data?.endpoint === 'string' ? t.data.endpoint : undefined;
        return (
          <section
            key={`${t.tool}-${i}`}
            aria-label={name}
            style={{
              border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 'var(--sp-2)',
              fontSize: 'var(--fs-label)', whiteSpace: 'normal', background: 'var(--surface)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 'var(--sp-2)', marginBottom: 'var(--sp-1)' }}>
              <strong style={{ color: 'var(--text)' }}>{name}</strong>
              {endpoint && (
                <span
                  title={`GET ${endpoint}`}
                  style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                >
                  GET {endpoint}
                </span>
              )}
            </div>
            <Body outcome={t} />
          </section>
        );
      })}
    </div>
  );
};

export default ChatToolResults;
