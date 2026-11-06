/**
 * components/panels/MacroCalendar.tsx
 * Macro economic calendar with gold impact scoring.
 * Shows upcoming events, impact level, gold impact score, surprise %.
 */

import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore } from '../../store';
import { Panel } from '../ui/Panel';
import { Badge } from '../ui/Badge';
import { impactColor, fmtDateTime, cn } from '../../lib/utils';
import type { MacroEvent } from '../../types';

// ── Impact score bar ──────────────────────────────────────────────────────────

function ImpactBar({ score, impact }: { score: number; impact: string }) {
  const color = impactColor(impact);
  return (
    <div className="flex items-center gap-1.5">
      <div className="w-12 h-1 bg-[var(--border)] rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-300"
          style={{ width: `${score * 100}%`, backgroundColor: color }}
        />
      </div>
      <span className="font-mono tabular-nums text-[10px]" style={{ color }}>
        {(score * 100).toFixed(0)}
      </span>
    </div>
  );
}

// ── Event row ─────────────────────────────────────────────────────────────────

function EventRow({ event, onPlanTrade }: { event: MacroEvent; onPlanTrade?: () => void }) {
  const now       = Date.now();
  const eventTime = new Date(event.scheduled_at).getTime();
  const isPast    = eventTime < now;
  const isImminent = !isPast && eventTime - now < 30 * 60 * 1000; // within 30 min

  const impactVariant =
    event.impact === 'high'   ? 'high' :
    event.impact === 'medium' ? 'medium' :
    event.impact === 'low'    ? 'low' : 'default';

  const hasSurprise = event.surprise_pct != null;
  const surpriseColor =
    hasSurprise && event.surprise_pct! > 0  ? 'var(--bull)' :
    hasSurprise && event.surprise_pct! < 0  ? 'var(--bear)' : 'var(--warn)';

  return (
    <div
      className={cn(
        'flex flex-col gap-1.5 py-2.5 px-4 border-b border-[var(--border)] last:border-0 transition-colors',
        // F-123: dimming a row to 50% dims its TEXT to 50% — the past-event
        // rows measured 2.42:1 in light (a --loss value at half opacity on
        // white). A row that has happened is recessed by its ground instead,
        // and every ink keeps the ratio it was chosen for (>=4.8 both themes).
        isPast      && 'bg-[color-mix(in_srgb,var(--text-muted)_5%,var(--surface))]',
        // F-123: `bg-warn` is a solid fill, and it landed under the row's own
        // inks — the time on its ground (1.00:1), the event name
        // (1.70), the country and 'Gold Impact' (1.71). An emphasis wash
        // belongs on the surface, and 8% keeps every ink the row uses above
        // 4.5 (measured: text 13.1, dim 7.0, muted 4.8, faint 4.5 in dark;
        // 14.4 / 6.9 / 5.6 / 5.0 in light). border-l-warn replaces the last
        // hardcoded color on the panel.
        isImminent  && 'bg-[color-mix(in_srgb,var(--warn)_6%,var(--surface))] border-l-2 border-l-warn',
      )}
    >
      {/* Top row: time + impact badge */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              'font-mono tabular-nums text-[10px]',
              isImminent ? 'text-warn font-semibold' : 'text-[var(--text-muted)]',
            )}
          >
            {fmtDateTime(event.scheduled_at)}
          </span>
          <span className="text-[9px] text-[var(--text-faint)] uppercase">{event.country}</span>
        </div>
        <div className="flex items-center gap-2">
          {!isPast && event.impact === 'high' && onPlanTrade && (
            <button
              onClick={onPlanTrade}
              className="text-[9px] font-bold px-1.5 py-0.5 rounded"
              // 6%, not 12%: the veil gate cannot see this element's parent from the
              // line, so it holds it to the conservative page-ground cap for --warn.
              style={{ background: 'color-mix(in srgb, var(--warn) 6%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.3)', color: 'var(--warn)', cursor: 'pointer' }}
            >
              <Zap size={10} aria-hidden style={{ verticalAlign: '-1px' }} /> Plan
            </button>
          )}
          <Badge variant={impactVariant} dot>{event.impact}</Badge>
        </div>
      </div>

      {/* Event name */}
      <p className="text-[11px] text-[var(--text-strong)] font-medium leading-snug">{event.name}</p>

      {/* Bottom row: gold impact + forecast/actual */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-[9px] text-[var(--text-muted)] uppercase tracking-wider">Gold Impact</span>
          <ImpactBar score={event.gold_impact_score} impact={event.impact} />
        </div>

        <div className="flex items-center gap-3 text-[10px] font-mono">
          {event.forecast != null && (
            <span className="text-[var(--text-muted)]">
              F: <span className="text-[var(--text)]">{event.forecast}</span>
            </span>
          )}
          {event.actual != null && (
            <span className="text-[var(--text-muted)]">
              A: <span className="text-[var(--text-strong)] font-semibold">{event.actual}</span>
            </span>
          )}
          {hasSurprise && (
            <span style={{ color: surpriseColor }} className="font-semibold">
              {event.surprise_pct! >= 0 ? '+' : ''}{event.surprise_pct!.toFixed(1)}%
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function MacroCalendar() {
  const navigate = useNavigate();
  const macro = useStore((s) => s.macro);

  const events      = macro?.upcoming_events ?? [];
  const isBlackout  = macro?.is_blackout ?? false;
  const impactScore = macro?.impact_score ?? 0;

  const headerRight = (
    <div className="flex items-center gap-3">
      {isBlackout && (
        <span className="text-[10px] font-semibold text-loss uppercase tracking-wider animate-pulse">
          <AlertTriangle size={11} aria-hidden style={{ verticalAlign: '-1px' }} /> BLACKOUT
        </span>
      )}
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-[var(--text-muted)] uppercase tracking-wider">Impact</span>
        <span
          className="font-mono tabular-nums text-xs font-semibold"
          style={{ color: impactColor(impactScore > 0.6 ? 'high' : impactScore > 0.3 ? 'medium' : 'low') }}
        >
          {(impactScore * 100).toFixed(0)}
        </span>
      </div>
    </div>
  );

  return (
    <Panel title="Macro Calendar" headerRight={headerRight} noPad bodyClass="p-0">
      <div className="flex flex-col h-full overflow-y-auto scrollbar-terminal">
        {/* Blackout banner */}
        {isBlackout && (
          <div className="flex items-center gap-2 px-4 py-2 bg-[var(--loss)] border-b border-[var(--loss)]">
            <span className="text-[10px] text-[var(--on-danger)] font-semibold">
              Trading blackout window active — high-impact event imminent
            </span>
          </div>
        )}

        {/* Macro features strip */}
        {macro?.macro_features && Object.keys(macro.macro_features).length > 0 && (
          <div className="flex items-center gap-4 px-4 py-2 border-b border-[var(--border)] overflow-x-auto scrollbar-terminal">
            {Object.entries(macro.macro_features)
              .filter(([, v]) => v != null)
              .slice(0, 6)
              .map(([key, val]) => (
                <div key={key} className="flex flex-col items-center shrink-0">
                  <span className="text-[9px] text-[var(--text-muted)] uppercase tracking-wider">
                    {key.replace('macro_', '').replace(/_/g, ' ')}
                  </span>
                  <span className="font-mono tabular-nums text-[11px] text-[var(--text)]">
                    {typeof val === 'number' ? val.toFixed(3) : String(val)}
                  </span>
                </div>
              ))}
          </div>
        )}

        {/* Events list */}
        {events.length === 0 ? (
          <div className="flex items-center justify-center h-24 text-[var(--text-muted)] text-xs">
            No upcoming events in next 24h
          </div>
        ) : (
          events.map((e) => (
            <EventRow key={`${e.scheduled_at}-${e.name}`} event={e} onPlanTrade={() => navigate('/trade')} />
          ))
        )}
      </div>
    </Panel>
  );
}

// ── Guarded export (ErrorBoundary + Suspense) ─────────────────────────────────
import { withPanelGuard } from '../ui/withPanelGuard';
import { AlertTriangle, Zap } from 'lucide-react';
export const MacroCalendarGuarded = withPanelGuard(MacroCalendar, 'Macro Calendar', 4);
