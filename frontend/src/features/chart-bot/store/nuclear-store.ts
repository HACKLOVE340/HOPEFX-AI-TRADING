/**
 * chart-bot/store/nuclear-store.ts
 * Zustand store for nuclear dashboard state.
 * Single source of truth for all nuclear/geopolitical risk data.
 */

import { create } from 'zustand';
import { devtools } from 'zustand/middleware';
import type {
  NuclearChartState,
  NuclearState,
  NuclearRiskData,
  NuclearPriceData,
  GeopoliticalGauge,
  NuclearSignal,
  NuclearEquityPoint,
  NuclearEvent,
  PredictionPoint,
  NuclearAlertMessage,
  OHLCVBar,
} from '../types/nuclear';
import type { NuclearWsStatus } from '../hooks/useNuclearWS';

// ─── Store shape ──────────────────────────────────────────────────────────────

interface NuclearStoreState {
  // Connection
  wsStatus: NuclearWsStatus;
  lastUpdate: number | null;

  // Price
  price: NuclearPriceData | null;

  // Bars per timeframe
  bars1m: OHLCVBar[];
  bars5m: OHLCVBar[];
  bars1h: OHLCVBar[];
  activeTimeframe: '1m' | '5m' | '1h';

  // Nuclear state
  nuclear: NuclearState | null;
  activeAlert: NuclearAlertMessage | null;

  // Risk
  risk: NuclearRiskData | null;

  // Signals
  signals: NuclearSignal[];

  // Equity curve
  equityCurve: NuclearEquityPoint[];

  // Prediction path
  predictionPath: PredictionPoint[];

  // Geopolitical gauge
  gauge: GeopoliticalGauge | null;

  // Nuclear event history
  nuclearEvents: NuclearEvent[];

  // UI state
  protectedView: boolean;   // true when nuclear_mode active
  showExplainPanel: boolean;
  selectedEventIndex: number | null;

  // Feed telemetry — what actually arrived over /ws/nuclear.
  //
  // Measured on the running deployment: the endpoint sends
  // `{"type":"nuclear_chart_update","data":{severity,level,action,…}}` while the hook read `msg.nuclear` on the
  // outer envelope, so **every** message was dropped, silently, and the page still said `NUCLEAR WS: LIVE`.
  // Counting received/applied/dropped is what makes that state visible instead of invisible: the page can
  // report the mismatch rather than showing an empty box as if it were a quiet market.
  feedReceived: number;
  feedApplied: number;
  feedDropped: number;
  feedLastDiagnosis: string | null;
  feedLastAt: number | null;
  feedConnectedSince: number | null;

  // Actions
  setChartState: (state: NuclearChartState) => void;
  /** Apply the supervisor's status snapshot (severity, level, action, explanation) without implying a chart. */
  setStatusSnapshot: (status: NuclearState) => void;
  /** Record one inbound message: did it reach the store, and if not, why not. */
  noteMessage: (outcome: {
    applied: boolean;
    diagnosis?: string | null;
    at?: number;
  }) => void;
  setNuclearAlert: (alert: NuclearAlertMessage | null) => void;
  setWsStatus: (status: NuclearWsStatus) => void;
  setActiveTimeframe: (tf: '1m' | '5m' | '1h') => void;
  setShowExplainPanel: (show: boolean) => void;
  setSelectedEventIndex: (idx: number | null) => void;
  dismissAlert: () => void;
}

// ─── Store ────────────────────────────────────────────────────────────────────

export const useNuclearStore = create<NuclearStoreState>()(
  devtools(
    (set, get) => ({
      wsStatus: 'disconnected',
      lastUpdate: null,
      price: null,
      bars1m: [],
      bars5m: [],
      bars1h: [],
      activeTimeframe: '1m',
      nuclear: null,
      activeAlert: null,
      risk: null,
      signals: [],
      equityCurve: [],
      predictionPath: [],
      gauge: null,
      nuclearEvents: [],
      protectedView: false,
      showExplainPanel: false,
      selectedEventIndex: null,
      feedReceived: 0,
      feedApplied: 0,
      feedDropped: 0,
      feedLastDiagnosis: null,
      feedLastAt: null,
      feedConnectedSince: null,

      setChartState: (state) => {
        const isNuclearMode = state.nuclear?.action === 'nuclear_mode';
        set(
          {
            lastUpdate: state.ts,
            price: state.price,
            bars1m: state.bars?.['1m'] ?? get().bars1m,
            bars5m: state.bars?.['5m'] ?? get().bars5m,
            bars1h: state.bars?.['1h'] ?? get().bars1h,
            nuclear: state.nuclear,
            risk: state.risk,
            signals: state.signals ?? [],
            equityCurve: state.equity_curve ?? [],
            predictionPath: state.prediction_path ?? [],
            gauge: state.geopolitical_gauge,
            nuclearEvents: state.nuclear_events ?? [],
            protectedView: isNuclearMode,
          },
          false,
          'nuclear/setChartState',
        );
      },

      setNuclearAlert: (alert) =>
        set({ activeAlert: alert }, false, 'nuclear/setAlert'),

      /**
       * The supervisor snapshot carries the nuclear reading and nothing to draw with. It is applied on its
       * own path — never through `setChartState`, whose contract requires bars and a price — so a status-only
       * message can no longer be mistaken for a chart update, or dropped because it fails that contract.
       */
      setStatusSnapshot: (status) =>
        set(
          {
            nuclear: status,
            lastUpdate: Date.now(),
            protectedView: status.action === 'nuclear_mode' || get().protectedView,
          },
          false,
          'nuclear/setStatusSnapshot',
        ),

      noteMessage: ({ applied, diagnosis = null, at = Date.now() }) =>
        set(
          (state) => ({
            feedReceived: state.feedReceived + 1,
            feedApplied: state.feedApplied + (applied ? 1 : 0),
            feedDropped: state.feedDropped + (applied ? 0 : 1),
            feedLastDiagnosis: applied ? state.feedLastDiagnosis : diagnosis,
            feedLastAt: at,
          }),
          false,
          'nuclear/noteMessage',
        ),

      setWsStatus: (wsStatus) =>
        set(
          (state) => ({
            wsStatus,
            // When the transport came up. The page reports this age rather than implying a fresh feed.
            feedConnectedSince: wsStatus === 'connected' ? (state.feedConnectedSince ?? Date.now()) : null,
          }),
          false,
          'nuclear/setWsStatus',
        ),

      setActiveTimeframe: (activeTimeframe) =>
        set({ activeTimeframe }, false, 'nuclear/setTimeframe'),

      setShowExplainPanel: (showExplainPanel) =>
        set({ showExplainPanel }, false, 'nuclear/setExplainPanel'),

      setSelectedEventIndex: (selectedEventIndex) =>
        set({ selectedEventIndex }, false, 'nuclear/setSelectedEvent'),

      dismissAlert: () =>
        set({ activeAlert: null }, false, 'nuclear/dismissAlert'),
    }),
    { name: 'NuclearStore' },
  ),
);

// ─── Selectors ────────────────────────────────────────────────────────────────

export const selectNuclearSeverity  = (s: NuclearStoreState) => s.nuclear?.severity ?? 0;
export const selectNuclearAction    = (s: NuclearStoreState) => s.nuclear?.action ?? 'normal';
export const selectNuclearExplain   = (s: NuclearStoreState) => s.nuclear?.explanation ?? '';
export const selectAlertActive      = (s: NuclearStoreState) => s.nuclear?.alert_active ?? false;
export const selectProtectedView    = (s: NuclearStoreState) => s.protectedView;
export const selectGauge            = (s: NuclearStoreState) => s.gauge;
/**
 * How many bars the deployment holds per timeframe, as three **primitive** selectors. Read from the same
 * three arrays `selectActiveBars` switches between, so a control can never claim availability the chart does
 * not have — and returned one number at a time, because a selector that builds an object makes zustand's
 * `Object.is` comparison see a change on every read (measured: the page re-rendered itself down to two
 * controls).
 */
export const selectBarCount1m = (s: NuclearStoreState) => s.bars1m.length;
export const selectBarCount5m = (s: NuclearStoreState) => s.bars5m.length;
export const selectBarCount1h = (s: NuclearStoreState) => s.bars1h.length;

export const selectActiveBars       = (s: NuclearStoreState) => {
  switch (s.activeTimeframe) {
    case '5m': return s.bars5m;
    case '1h': return s.bars1h;
    default:   return s.bars1m;
  }
};
