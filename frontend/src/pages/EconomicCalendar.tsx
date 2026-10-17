/**
 * Economic Calendar page.
 *
 * Shows upcoming high-impact events (NFP, CPI, FOMC) with:
 * - Countdown timers
 * - Impact ratings (red/amber/green)
 * - Auto-pause trading toggle
 * - MacroCalendar panel (data-layer events with gold impact scores)
 *
 * Wires to:
 *   GET  /api/calendar/upcoming        — CalendarEvent[]
 *   GET  /api/calendar/high-impact     — CalendarEvent[]
 *   GET  /api/calendar/auto-pause      — AutoPauseConfig
 *   POST /api/calendar/auto-pause      — AutoPauseConfig
 *   GET  /api/data-layer/macro         — MacroResponse (via useMacro hook)
 */

import { AlertTriangle, BarChart3, Calendar, CalendarDays, Pause, Play, Zap } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { calendarApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { useMacro } from '../hooks/useOrchestratorData';
import { useStore, selectMacro } from '../store';
import { MacroCalendar } from '../components/panels/MacroCalendar';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { StatusDot } from '../components/ui/StatusDot';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';

// ── Types ─────────────────────────────────────────────────────────────────────

interface CalendarEvent {
  title:          string;
  event_type:     string;
  importance:     'low' | 'medium' | 'high' | 'critical';
  scheduled_time: string;
  country:        string;
  currency:       string | null;
  forecast:       number | null;
  previous:       number | null;
  actual:         number | null;
  minutes_until:  number;
  is_high_impact: boolean;
}

interface AutoPauseConfig {
  enabled:        boolean;
  minutes_before: number;
  min_importance: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const IMPORTANCE_COLOR: Record<string, string> = {
  critical: 'var(--loss)',
  high:     'var(--warn)',
  medium:   'var(--warn)',
  low:      'var(--gain)',
};

// The coloured dot that used to prefix each of these restated IMPORTANCE_COLOR
// above, and was the ONLY severity signal in the row: the label rendered at
// `var(--text-muted)` regardless. The colour now reaches the whole word, which
// is both more legible and able to follow the theme — a glyph's colour is fixed
// by the font.
const IMPORTANCE_LABEL: Record<string, string> = {
  critical: 'Critical',
  high:     'High',
  medium:   'Medium',
  low:      'Low',
};

// Country CODE, not a flag. Lucide ships no flags, and a regional-indicator
// pair already renders as bare letters on Windows — so the letters are what a
// good share of users see anyway, and they render identically everywhere.
// The full name rides along as the accessible name, which the emoji could not
// carry: a badge reading "EU" is announced "European Union".
const COUNTRY_NAME: Record<string, string> = {
  US: 'United States', EU: 'European Union', UK: 'United Kingdom',
  JP: 'Japan',         CA: 'Canada',         AU: 'Australia',
  NZ: 'New Zealand',   CH: 'Switzerland',    CN: 'China',
};

/**
 * Minutes until an event, computed now.
 *
 * The API's `minutes_until` is a snapshot from the moment of the fetch. The page
 * re-renders every 30 s, but re-rendering a constant changes nothing — the
 * countdown sat on whatever it said when the data arrived, so "3m" could still
 * read "3m" an hour after the release. Deriving it from `scheduled_time` makes
 * the re-render meaningful. Falls back to the server's value if the timestamp
 * is unparseable.
 */
function minutesUntil(ev: { scheduled_time: string; minutes_until: number }): number {
  const at = Date.parse(ev.scheduled_time);
  if (!Number.isFinite(at)) return ev.minutes_until;
  return Math.round((at - Date.now()) / 60_000);
}

function formatCountdown(minutes: number): string {
  if (minutes <= 0) return 'Now';
  if (minutes < 60) return `${minutes}m`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h < 24) return m > 0 ? `${h}h ${m}m` : `${h}h`;
  const d = Math.floor(h / 24);
  const rh = h % 24;
  return rh > 0 ? `${d}d ${rh}h` : `${d}d`;
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
}

// ── Event Row ─────────────────────────────────────────────────────────────────

const EventRow: React.FC<{ event: CalendarEvent; onPlanTrade?: () => void }> = ({ event: ev, onPlanTrade }) => {
  const color = IMPORTANCE_COLOR[ev.importance] ?? 'var(--text-muted)';
  const country = ev.country || 'GLOBAL';
  const mins  = minutesUntil(ev);
  const isHighImpact = ev.importance === 'high' || ev.importance === 'critical';

  return (
    <div style={{ ...s.eventRow, borderLeft: `3px solid ${color}` }}>
      <div style={s.eventTime}>
        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{formatTime(ev.scheduled_time)}</div>
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 2 }}>{formatCountdown(mins)}</div>
      </div>

      <div style={s.eventMain}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={s.countryBadge} aria-label={COUNTRY_NAME[country] ?? country}>{country}</span>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{ev.title}</span>
          {ev.currency && <span style={s.currencyBadge}>{ev.currency}</span>}
        </div>
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2 }}>
          <span style={{ color, fontWeight: 600 }}>{IMPORTANCE_LABEL[ev.importance]}</span>
          {mins <= 60 && mins > 0 && (
            <span style={{ color: 'var(--warn)', marginLeft: 8 }}><AlertTriangle size="1em" aria-hidden /> Approaching</span>
          )}
        </div>
      </div>

      <div style={s.eventData}>
        {ev.forecast !== null && (
          <div style={s.dataItem}>
            <span style={s.dataLabel}>Forecast</span>
            <span style={s.dataValue}>{ev.forecast}</span>
          </div>
        )}
        {ev.previous !== null && (
          <div style={s.dataItem}>
            <span style={s.dataLabel}>Previous</span>
            <span style={s.dataValue}>{ev.previous}</span>
          </div>
        )}
        {ev.actual !== null && (
          <div style={s.dataItem}>
            <span style={s.dataLabel}>Actual</span>
            {/* Direction vs forecast, not a verdict. Green-for-higher assumed
                every indicator is bullish when it rises, which is wrong for
                unemployment, jobless claims and most inflation prints — the
                page was calling a bad number good. Whether a beat is bullish
                depends on the indicator, so show the comparison and leave the
                reading to the trader. */}
            <span
              style={{ ...s.dataValue, color: 'var(--text-strong)' }}
              title={
                ev.forecast === null
                  ? undefined
                  : ev.actual > ev.forecast
                    ? `Above forecast (${ev.forecast})`
                    : ev.actual < ev.forecast
                      ? `Below forecast (${ev.forecast})`
                      : `In line with forecast (${ev.forecast})`
              }
            >
              {ev.actual}
              {ev.forecast !== null && ev.actual !== ev.forecast && (
                <span style={{ color: 'var(--text-dim)', marginLeft: 4, fontSize: 'var(--fs-label)'}}>
                  {ev.actual > ev.forecast ? '▲' : '▼'}
                </span>
              )}
            </span>
          </div>
        )}
        {isHighImpact && onPlanTrade && (
          <button
            onClick={onPlanTrade}
            style={{
              padding: '3px 10px', borderRadius: 4, cursor: 'pointer',
              background: 'rgb(var(--info-rgb) / 0.1)', border: '1px solid rgb(var(--info-rgb) / 0.3)',
              color: 'var(--link)', fontSize: 'var(--fs-micro)', fontWeight: 700, fontFamily: 'inherit',
              whiteSpace: 'nowrap',
            }}
            title="Navigate to Trade page to plan a trade around this event"
          >
            <Zap size="1em" aria-hidden /> Plan Trade
          </button>
        )}
      </div>
    </div>
  );
};

// ── Main component ────────────────────────────────────────────────────────────

type Tab = 'calendar' | 'macro';

const EconomicCalendar: React.FC = () => {
  const navigate = useNavigate();
  const [tab, setTab]               = useState<Tab>('calendar');
  const [events, setEvents]         = useState<CalendarEvent[]>([]);
  const [loading, setLoading]       = useState(true);
  const [fetchErr, setFetchErr]     = useState<string | null>(null);
  const [filter, setFilter]         = useState<'all' | 'high'>('all');
  const [autoPause, setAutoPause]   = useState<AutoPauseConfig>({ enabled: false, minutes_before: 30, min_importance: 'high' });
  const [pauseErr, setPauseErr]     = useState<string | null>(null);
  const [savingPause, setSavingPause] = useState(false);
  const [, setTick]                 = useState(0);

  // Data-layer macro events (via TanStack Query + Zustand)
  useMacro();
  const macro = useStore(selectMacro);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const fetchEvents = useCallback(async () => {
    setLoading(true);
    setFetchErr(null);
    try {
      const res = filter === 'high'
        ? await calendarApi.highImpact()
        : await calendarApi.upcoming(168);
      if (!mountedRef.current) return;
      const raw = res.data as CalendarEvent[] | { events?: CalendarEvent[] };
      setEvents(Array.isArray(raw) ? raw : (raw.events ?? []));
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      setEvents([]);
      setFetchErr(extractApiError(err, 'Failed to load calendar events.'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [filter]);


  const fetchAutoPause = useCallback(async () => {
    try {
      const res = await calendarApi.autoPause();
      if (!mountedRef.current) return;
      setAutoPause(res.data);
    } catch {
      // Auto-pause config is optional — silently default to disabled
    }
  }, []);

  useEffect(() => { fetchEvents(); }, [fetchEvents]);
  useEffect(() => { fetchAutoPause(); }, [fetchAutoPause]);

  // The board reads the same `events` this page renders and the auto-pause configuration the
  // header shows — one request each, one answer, two views.
  const board = useMemo<AutoBoardConfig>(() => ({
    id: 'calendar',
    title: 'Calendar board',
    subtitle: filter === 'high' ? 'high-impact window' : 'next 168 hours',
    sources: [
      {
        id: 'events',
        label: filter === 'high' ? 'High impact' : 'Upcoming',
        endpoint: filter === 'high' ? '/api/calendar/high-impact' : '/api/calendar/upcoming',
        params: filter === 'high' ? undefined : { hours: 168 },
        state: loading ? 'loading' : fetchErr ? 'error' : 'ready',
        error: fetchErr,
        payload: events,
      },
      {
        id: 'auto-pause',
        label: 'Auto-pause',
        endpoint: '/api/calendar/auto-pause',
        state: 'ready',
        payload: autoPause,
        note: autoPause.enabled
          ? `pauses ${autoPause.minutes_before} min before ${autoPause.min_importance}+ events`
          : 'off — no automatic pause is armed',
      },
    ],
    reload: () => { void fetchEvents(); void fetchAutoPause(); },
  }), [events, loading, fetchErr, filter, fetchEvents, autoPause, fetchAutoPause]);

  // Refresh countdown every 30s
  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), 30_000);
    return () => clearInterval(id);
  }, []);

  const handleToggleAutoPause = async () => {
    setSavingPause(true);
    setPauseErr(null);
    const next = { ...autoPause, enabled: !autoPause.enabled };
    try {
      const res = await calendarApi.setAutoPause(next);
      setAutoPause(res.data);
    } catch (err: unknown) {
      setPauseErr(extractApiError(err, 'Failed to update auto-pause setting.'));
    } finally {
      setSavingPause(false);
    }
  };

  // Group events by date
  const grouped = events.reduce<Record<string, CalendarEvent[]>>((acc, ev) => {
    const date = formatDate(ev.scheduled_time);
    if (!acc[date]) acc[date] = [];
    acc[date].push(ev);
    return acc;
  }, {});

  return (
    <PageShell reads={false}
      width="wide"
      icon={CalendarDays}
      title="Economic Calendar"
      subtitle="Upcoming market-moving events. Red = high impact on gold/USD."
      actions={<>{/* Auto-pause toggle */}
        <div style={s.autoPauseCard}>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 4 }}>Auto-pause trading</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button
              onClick={handleToggleAutoPause}
              disabled={savingPause}
              aria-pressed={autoPause.enabled}
              aria-label={autoPause.enabled ? 'Auto-pause is on — turn it off' : 'Auto-pause is off — turn it on'}
              style={{
                ...s.toggleBtn,
                background: autoPause.enabled ? 'color-mix(in srgb, var(--gain) 12%, var(--surface))' : 'var(--surface-hover)',
                color:      autoPause.enabled ? 'var(--gain)' : 'var(--text-dim)',
                opacity:    savingPause ? 0.6 : 1,
              }}
            >
              {autoPause.enabled
                ? <><Pause size="1em" aria-hidden /> ON</>
                : <><Play size="1em" aria-hidden /> OFF</>}
            </button>
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
              {autoPause.enabled
                ? `Pauses ${autoPause.minutes_before}min before ${autoPause.min_importance}+ events`
                : 'Enable to auto-pause before high-impact events'}
            </span>
          </div>
          {pauseErr && (
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', marginTop: 6 }}>{pauseErr}</div>
          )}
        </div></>}
    >
      {/* Header */}

      <PayloadWorkspace config={board} testId="calendar-workspace" height={260} />

      {/* Blackout banner */}
      {macro?.is_blackout && (
        <div style={{
          background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8,
          padding: '10px 16px', marginBottom: 16,
          display: 'flex', alignItems: 'center', gap: 10,
          color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 600,
        }}>
          <StatusDot status="error" /> Trading Blackout Active — high-impact event imminent. Order submission is paused.
          {macro.impact_score != null && (
            <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-body)', fontWeight: 400, color: 'var(--loss)' }}>
              Impact score: {(macro.impact_score * 100).toFixed(0)}%
            </span>
          )}
        </div>
      )}

      {/* Tab bar */}
      <div style={s.tabs}>
        {(['calendar', 'macro'] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            style={{ ...s.tab, ...(tab === t ? s.tabActive : {}) }}
          >
            {t === 'calendar'
              ? <><Calendar size="1em" aria-hidden /> Calendar</>
              : <><BarChart3 size="1em" aria-hidden /> Macro Data Layer</>}
          </button>
        ))}
      </div>

      {/* ── Calendar tab ──────────────────────────────────────────────────── */}
      {tab === 'calendar' && (
        <>
          {/* Filter tabs */}
          <div style={{ ...s.tabs, marginBottom: 16 }}>
            {(['all', 'high'] as const).map((f) => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                style={{ ...s.tab, ...(filter === f ? s.tabActive : {}) }}
              >
                {f === 'all' ? 'All Events (7 days)' : <><StatusDot status="error" /> High Impact Only</>}
              </button>
            ))}
          </div>

          {loading ? (
            <PanelSkeleton rows={5} />
          ) : fetchErr ? (
            <div style={s.errorBox}>{fetchErr}</div>
          ) : events.length === 0 ? (
            <div style={{ ...s.empty, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
              <div style={{ fontSize: 36 }}><Calendar size="1em" aria-hidden /></div>
              <div style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--text-dim)' }}>No events found</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Try adjusting your filters or check back later.</div>
              <button onClick={() => navigate('/trade')}
                style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.4)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
                <Zap size="1em" aria-hidden /> Go to Trade
              </button>
            </div>
          ) : (
            Object.entries(grouped).map(([date, dayEvents]) => (
              <div key={date} style={s.dayGroup}>
                <div style={s.dayHeader}>{date}</div>
                {dayEvents.map((ev, i) => (
                  <EventRow key={i} event={ev} onPlanTrade={() => navigate('/trade')} />
                ))}
              </div>
            ))
          )}
        </>
      )}

      {/* ── Macro data layer tab ───────────────────────────────────────────── */}
      {tab === 'macro' && (
        <div style={{ maxWidth: 700 }}>
          <MacroCalendar />
        </div>
      )}
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:          { padding: 24, maxWidth: 960, margin: '0 auto' },
  header:        { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20, flexWrap: 'wrap', gap: 16 },
  title:         { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px' },
  subtitle:      { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  autoPauseCard: { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '12px 16px', minWidth: 260 },
  toggleBtn:     { border: 'none', borderRadius: 6, cursor: 'pointer', padding: '6px 14px', fontWeight: 700, fontSize: 'var(--fs-body)'},
  tabs:          { display: 'flex', gap: 8, marginBottom: 20 },
  tab:           { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer', padding: '8px 16px', fontSize: 'var(--fs-body)'},
  tabActive:     { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  dayGroup:      { marginBottom: 24 },
  dayHeader:     { fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 8, paddingBottom: 6, borderBottom: '1px solid var(--border)' },
  eventRow:      { display: 'flex', alignItems: 'center', gap: 16, background: 'var(--raised)', borderRadius: 8, padding: '12px 16px', marginBottom: 6 },
  eventTime:     { minWidth: 60, textAlign: 'center' },
  eventMain:     { flex: 1 },
  eventData:     { display: 'flex', gap: 16 },
  dataItem:      { display: 'flex', flexDirection: 'column', alignItems: 'center', minWidth: 60 },
  dataLabel:     { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: 0.5 },
  dataValue:     { fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)', marginTop: 2 },
  currencyBadge: { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, color: 'var(--text-dim)', fontSize: 'var(--fs-label)', padding: '1px 6px' },
  countryBadge:  { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontWeight: 700, letterSpacing: 0.5, padding: '1px 6px' },
  empty:         { textAlign: 'center', color: 'var(--text-faint)', padding: 40 },
  errorBox:      { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: '10px 14px', color: 'var(--loss)', fontSize: 'var(--fs-body)', marginBottom: 16 },
};

export default EconomicCalendar;
