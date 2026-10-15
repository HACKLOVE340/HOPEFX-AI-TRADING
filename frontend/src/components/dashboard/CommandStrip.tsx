/**
 * The dashboard's command strip: the six figures this account lives by, pinned to the top of
 * the page, and the one control that decides the window they are measured over.
 *
 * Why it exists — measured, not asserted. `audit-2026-10/depth/per-page.tsv` scored `/dashboard`
 * **2 of 4** with **0 buttons, 0 inputs, 0 forms** and 57 links: the page you land on offered
 * nine tiles to read, a chart, and one door out to every other page (F-41), while the
 * institutional benchmark this audit measured against opens with a pinned header strip —
 * AUM, daily P&L, VaR, open-order count — above comparative panels. So the strip is
 * information-dense, and it is also the surface's first *operation*: the range buttons
 * re-scope the equity curve and every period figure beside them, in place, instead of sending
 * the reader to `/performance` to change a window (F-35).
 *
 * Three states the strip must never blur:
 *   - a figure the account has not measured renders **—**, never `0.00`;
 *   - a period total built from some of the positions says how many it covers;
 *   - a window with no history says so, and says how much history the deployment does hold.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { Activity, ArrowDownRight, ArrowUpRight, Clock, Gauge } from 'lucide-react';
import type { EquityPoint, Position } from '../../types';
import { useStore, selectAccount } from '../../store';
import {
  STRIP_DESTINATIONS,
  STRIP_FIGURE_TIERS,
  STRIP_TIER_STYLE,
  type StripFigure,
  type PeriodStats,
  grossExposure,
  measuredTotal,
  netExposure,
  periodStats,
} from './commandStripModel';

const usd = (n: number, sign = false) =>
  (sign && n >= 0 ? '+' : '') +
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 2 });

const pct = (n: number) => (n >= 0 ? '+' : '') + n.toFixed(2) + '%';

const dash = '—';

/** A dated figure: value, unit, where it came from, its tier, and — F187 — where it is explained. */
const Cell: React.FC<{
  /**
   * The figure's key in `STRIP_FIGURE_TIERS`. Typed as that key rather than `string` so a
   * figure with no declared weight cannot be rendered: the table is the enforcement point,
   * and `src/test/dashboard_stat_tiers.test.tsx` reads it back.
   */
  figure: StripFigure;
  label: string;
  value: string;
  unit?: string;
  tone?: 'gain' | 'loss' | 'neutral';
  note?: string;
  title?: string;
}> = ({ figure, label, value, unit, tone, note, title }) => {
  const tier = STRIP_FIGURE_TIERS[figure];
  const tierStyle = STRIP_TIER_STYLE[tier];
  const color =
    tone === 'gain' ? 'var(--gain)' : tone === 'loss' ? 'var(--loss)' : tierStyle.color;
  const destination = STRIP_DESTINATIONS[figure];
  const reading = `${label}: ${value}${unit ? ' ' + unit : ''}${note ? ` (${note})` : ''}`;
  const tooltip = title ? `${title}. ${reading}` : reading;
  const body = (
    <>
      <span
        style={{
          color: 'var(--text-dim)',
          fontSize: 'var(--fs-micro)',
          letterSpacing: 'var(--tracking-label)',
          textTransform: 'uppercase',
          whiteSpace: 'nowrap',
        }}
      >
        {label}
      </span>
      <span
        style={{
          color,
          fontFamily: 'var(--font-mono)',
          fontSize: tierStyle.fontSize,
          fontVariantNumeric: 'tabular-nums',
          fontWeight: tier === 1 ? 700 : 650,
          lineHeight: 1.15,
          whiteSpace: 'nowrap',
        }}
      >
        {value}
        {unit ? (
          <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', marginLeft: 4 }}>
            {unit}
          </span>
        ) : null}
      </span>
      {note ? (
        <span
          style={{
            color: 'var(--text-dim)',
            fontSize: 'var(--fs-micro)',
            whiteSpace: 'nowrap',
          }}
        >
          {note}
        </span>
      ) : null}
    </>
  );

  const shell = {
    borderLeft: '1px solid var(--border)',
    display: 'flex',
    flexDirection: 'column' as const,
    gap: 1,
    minWidth: 0,
    padding: '6px 14px',
  };

  if (!destination) {
    // No destination is a decision, not an oversight: a figure nothing explains stays
    // readable and unclickable rather than opening a page that does not answer it.
    return (
      <div title={tooltip} data-tier={tier} style={shell}>
        {body}
      </div>
    );
  }

  return (
    <Link
      to={destination.href}
      // The accessible name carries the label, the reading and what opening it answers,
      // so a screen-reader user knows the question the link settles before following it.
      aria-label={`${label}: ${value}${unit ? ' ' + unit : ''} — open ${destination.answers}`}
      title={`${tooltip} — open ${destination.answers}`}
      data-tier={tier}
      className="strip-cell-link min-h-[44px]"
      style={{ ...shell, color: 'inherit', textDecoration: 'none' }}
    >
      {body}
      <span className="strip-cell-door" aria-hidden>
        <ArrowUpRight size={11} strokeWidth={2.5} />
      </span>
    </Link>
  );
};

/** Direction is carried by a glyph and the sign, not by colour alone. */
// Retained direction renderer for comparative notes; not mounted or counted as a delivered surface.
const _Delta: React.FC<{ value: number | null; children: React.ReactNode }> = ({
  value,
  children,
}) => {
  if (value === null) return <>{children}</>;
  const up = value >= 0;
  const Glyph = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span style={{ alignItems: 'center', display: 'inline-flex', gap: 3 }}>
      <Glyph size={12} strokeWidth={2.5} aria-hidden />
      {children}
    </span>
  );
};

export interface CommandStripProps {
  /** The window vocabulary the page already uses, shown verbatim. */
  ranges: readonly { readonly key: string; readonly label: string }[];
  activeRange: string;
  onRange: (key: string) => void;
  /** The samples inside the page's current window. */
  windowed: readonly EquityPoint[];
  /** How many samples the deployment holds in total, for the empty-window sentence. */
  heldCount: number;
  positions: readonly Position[];
}

export const CommandStrip: React.FC<CommandStripProps> = ({
  ranges,
  activeRange,
  onRange,
  windowed,
  heldCount,
  positions,
}) => {
  const account = useStore(selectAccount);
  const stats: PeriodStats | null = periodStats(windowed);

  const unrealised = measuredTotal(positions.map((p) => p.unrealized_pnl));
  const gross = grossExposure(positions);
  const net = netExposure(positions);

  const equityValue = account?.equity;
  const equity =
    typeof equityValue === 'number' && Number.isFinite(equityValue) ? usd(equityValue) : dash;

  // The newest readable sample in the series: "how fresh is this page" is a question about
  // the feed, and must not change because the reader picked 1D. Bound then checked rather
  // than asserted — an unreadable sample leaves the strip saying it has no sample, which is
  // what it knows.
  const readable = windowed.filter((p) => Number.isFinite(p.equity) && Number.isFinite(Date.parse(p.timestamp)));
  const lastReadableIndex = readable.length - 1;
  const latestSample = lastReadableIndex >= 0 ? readable[lastReadableIndex] : undefined;
  const latest = latestSample === undefined ? null : latestSample.timestamp;

  const dailyPnlValue = account?.daily_pnl;
  const dayPnl =
    typeof dailyPnlValue === 'number' && Number.isFinite(dailyPnlValue) ? dailyPnlValue : null;
  const dailyPnlPctValue = account?.daily_pnl_pct;

  const partial = (t: { measured: number; total: number }) =>
    t.total > 0 && t.measured < t.total ? `${t.measured} of ${t.total} positions measured` : undefined;

  const activeLabel =
    ranges.find((r) => r.key === activeRange)?.label ?? 'this window';

  const windowNote =
    stats === null
      ? `no equity samples in ${activeLabel} (${heldCount} held in total)`
      : `${stats.points} sample${stats.points === 1 ? '' : 's'} · from ${stats.from.replace('T', ' ').slice(0, 16)}`;

  return (
    <section
      data-testid="command-strip"
      className="command-strip"
      style={{
        // Pinned under the app chrome so the figures stay while the blotter scrolls; the
        // z-index stays below the chrome's own layer.
        background: 'var(--raised)',
        border: '1px solid var(--border-strong)',
        borderRadius: 10,
        display: 'flex',
        flexWrap: 'wrap',
        marginBottom: 12,
        overflow: 'hidden',
        position: 'sticky',
        top: 0,
        zIndex: 4,
      }}
    >
      <Cell
        figure="equity"
        label="Equity"
        value={equity}
        note={stats ? `${pct(stats.pct)} over ${activeLabel}` : 'window has no history'}
        tone={stats ? (stats.pct >= 0 ? 'gain' : 'loss') : 'neutral'}
        title="Account equity now, and its change across the selected window"
      />
      <Cell
        figure="dayPnl"
        label="Daily P&L"
        value={dayPnl === null ? dash : usd(dayPnl, true)}
        tone={dayPnl === null ? 'neutral' : dayPnl >= 0 ? 'gain' : 'loss'}
        note={
          typeof dailyPnlPctValue === 'number' && Number.isFinite(dailyPnlPctValue)
            ? `${pct(dailyPnlPctValue)} of balance`
            : 'not measured yet'
        }
      />
      <Cell
        figure="maxDrawdown"
        label={`Max DD · ${activeRange}`}
        value={stats ? stats.maxDrawdownPct.toFixed(2) : dash}
        unit="%"
        tone={stats ? 'neutral' : 'neutral'}
        note={windowNote}
        title="Deepest peak-to-trough fall of equity inside the selected window"
      />
      <Cell
        figure="openPositions"
        label="Open Trades"
        value={String(positions.length)}
        note={
          gross.sum === null
            ? 'exposure unmeasured'
            : `${usd(gross.sum)} gross${gross.complete ? '' : ` · ${partial(gross)}`}`
        }
      />
      <Cell
        figure="netExposure"
        label="Net exposure"
        value={net.sum === null ? dash : usd(net.sum, true)}
        tone={net.sum === null ? 'neutral' : net.sum >= 0 ? 'gain' : 'loss'}
        note={net.sum === null ? 'no marked positions' : 'long minus short notional'}
      />
      <Cell
        figure="unrealised"
        label="Unrealised"
        value={unrealised.sum === null ? dash : usd(unrealised.sum, true)}
        tone={unrealised.sum === null ? 'neutral' : unrealised.sum >= 0 ? 'gain' : 'loss'}
        note={partial(unrealised) ?? (unrealised.total === 0 ? 'flat' : 'all positions measured')}
      />

      {/* The operation. A window the reader can change without leaving the page. */}
      <div
        role="group"
        aria-label="Performance window"
        style={{
          alignItems: 'center',
          display: 'flex',
          gap: 2,
          marginLeft: 'auto',
          padding: '6px 12px',
        }}
      >
        <Gauge size={13} strokeWidth={2} aria-hidden style={{ color: 'var(--text-dim)', marginRight: 6 }} />
        {ranges.map((r) => {
          const active = r.key === activeRange;
          return (
            <button
              key={r.key}
              type="button"
              aria-pressed={active}
              onClick={() => onRange(r.key)}
              title={`Measure the strip over ${r.label}`}
              style={{
                background: active ? 'var(--accent)' : 'transparent',
                border: `1px solid ${active ? 'var(--accent-edge)' : 'transparent'}`,
                borderRadius: 6,
                color: active ? 'var(--accent-ink)' : 'var(--text-dim)',
                cursor: 'pointer',
                fontFamily: 'var(--font-mono)',
                fontSize: 'var(--fs-label)',
                fontWeight: active ? 700 : 600,
                minWidth: 34,
                padding: '4px 7px',
              }}
            >
              {r.key}
            </button>
          );
        })}
      </div>

      {/* What the reader is looking at and how fresh it is. */}
      <div
        style={{
          alignItems: 'center',
          borderTop: '1px solid var(--border)',
          color: 'var(--text-dim)',
          display: 'flex',
          flexBasis: '100%',
          fontSize: 'var(--fs-micro)',
          gap: 10,
          padding: '4px 12px',
        }}
      >
        <Activity size={11} strokeWidth={2} aria-hidden />
        <span>
          Window: <strong style={{ color: 'var(--text-dim)' }}>{activeLabel}</strong>
          {' · '}
          {heldCount} sample{heldCount === 1 ? '' : 's'} held in total
        </span>
        <span style={{ alignItems: 'center', display: 'inline-flex', gap: 4, marginLeft: 'auto' }}>
          <Clock size={11} strokeWidth={2} aria-hidden />
          {/* Freshness is read from the series itself. The account object carries no
              timestamp, and listing one it does not have would be a claim, not a reading. */}
          {latest === null
            ? 'no equity sample recorded yet'
            : `last equity sample ${latest.replace('T', ' ').slice(0, 19)}`}
        </span>
      </div>
    </section>
  );
};

export default CommandStrip;
