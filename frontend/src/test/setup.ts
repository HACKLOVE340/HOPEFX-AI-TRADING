import '@testing-library/jest-dom';
import { configure } from '@testing-library/dom';

// Increase waitFor timeout to 3 s — the default 1 s is too tight for
// async React state updates in jsdom under CI load.
configure({ asyncUtilTimeout: 3000 });

// NOTE: Do NOT add a global vi.mock for useApi here.
// - hooks.test.ts needs the REAL api object to test its configuration.
// - pages.test.tsx defines its own vi.mock with the correct resolved values.
// Individual test files that need a mock should define it themselves.

// Mock lightweight-charts (canvas not available in jsdom)
vi.mock('lightweight-charts', () => ({
  createChart: vi.fn(() => {
    const series = () => ({
      setData: vi.fn(),
      update: vi.fn(),
      applyOptions: vi.fn(),
      createPriceLine: vi.fn(() => ({ applyOptions: vi.fn() })),
      removePriceLine: vi.fn(),
      priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
      markers: vi.fn(),
      setMarkers: vi.fn(),
      dataByIndex: vi.fn(),
    });
    const chart = {
      addSeries: vi.fn(series),
      // legacy v4 API surface still used by some pages
      addHistogramSeries: vi.fn(series),
      addLineSeries: vi.fn(series),
      addAreaSeries: vi.fn(series),
      addCandlestickSeries: vi.fn(series),
      addBarSeries: vi.fn(series),
      addBaselineSeries: vi.fn(series),
      removeSeries: vi.fn(),
      timeScale: vi.fn(() => ({
        fitContent: vi.fn(),
        scrollToRealTime: vi.fn(),
        setVisibleRange: vi.fn(),
        getVisibleRange: vi.fn(() => null),
        subscribeVisibleTimeRangeChange: vi.fn(),
        unsubscribeVisibleTimeRangeChange: vi.fn(),
        applyOptions: vi.fn(),
      })),
      priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
      subscribeCrosshairMove: vi.fn(),
      unsubscribeCrosshairMove: vi.fn(),
      subscribeClick: vi.fn(),
      unsubscribeClick: vi.fn(),
      applyOptions: vi.fn(),
      remove: vi.fn(),
      resize: vi.fn(),
      chartOptions: vi.fn(() => ({})),
      series: vi.fn(() => []),
    };
    return chart;
  }),
  AreaSeries:        { type: 'Area' },
  LineSeries:        { type: 'Line' },
  CandlestickSeries: { type: 'Candlestick' },
  HistogramSeries:   { type: 'Histogram' },
  BarSeries:         { type: 'Bar' },
  BaselineSeries:    { type: 'Baseline' },
  ColorType: { Solid: 'solid', VerticalGradient: 'gradient' },
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2, LargeDashed: 3, SparseDotted: 4 },
  CrosshairMode: { Normal: 0, Magnet: 1, Hidden: 2 },
  PriceScaleMode: { Normal: 0, Logarithmic: 1, Percentage: 2, IndexedTo100: 3 },
  isBusinessDay: vi.fn(() => false),
  isUTCTimestamp: vi.fn(() => true),
  createSeriesMarkers: vi.fn(() => ({ setMarkers: vi.fn(), setData: vi.fn(), detach: vi.fn() })),
}));

// Mock ResizeObserver
(globalThis as typeof globalThis & { ResizeObserver: unknown }).ResizeObserver = class ResizeObserver {
  observe()    { /* noop */ }
  unobserve()  { /* noop */ }
  disconnect() { /* noop */ }
};

// Mock matchMedia — jsdom does not implement it, and AppShell's
// useMediaQuery('(max-width: 767px)') crashes the whole shell without it
// (the live page sweep renders the real <App/>, so this must exist).
if (typeof window !== 'undefined' && !window.matchMedia) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => { /* noop — deprecated API some libs still call */ },
      removeListener: () => { /* noop */ },
      addEventListener: () => { /* noop */ },
      removeEventListener: () => { /* noop */ },
      dispatchEvent: () => false,
    }),
  });
}

// jsdom has no scrollIntoView — the AI chat surfaces call it on every
// message list change, which crashed the whole page under the live sweep.
if (typeof Element !== 'undefined' && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView() { /* noop */ };
}

// jsdom has no IntersectionObserver — LandingPage's reveal-on-scroll motion
// uses it. A never-firing observer is the honest jsdom equivalent: content
// stays in its pre-reveal state, which is still rendered and measurable.
if (typeof globalThis.IntersectionObserver === 'undefined') {
  (globalThis as typeof globalThis & { IntersectionObserver: unknown }).IntersectionObserver = class IntersectionObserver {
    root = null;
    rootMargin = '';
    thresholds: readonly number[] = [];
    constructor(_cb: IntersectionObserverCallback, _opts?: IntersectionObserverInit) { /* noop */ }
    observe()    { /* noop */ }
    unobserve()  { /* noop */ }
    disconnect() { /* noop */ }
    takeRecords(): IntersectionObserverEntry[] { return []; }
  };
}

// Mock WebSocket
// After open, immediately delivers a 'connected' message (no auth_required)
// so useWebSocket transitions to 'connected' status synchronously within
// a single timer tick — matching what hooks.test.ts expects after
// vi.advanceTimersByTime(50).
class MockWebSocket {
  static CONNECTING = 0;
  static OPEN       = 1;
  static CLOSING    = 2;
  static CLOSED     = 3;

  readyState = MockWebSocket.CONNECTING;
  onopen:    ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror:   ((e: Event) => void) | null = null;
  onclose:   ((e: CloseEvent) => void) | null = null;

  constructor(public url: string) {
    setTimeout(() => {
      this.readyState = MockWebSocket.OPEN;
      this.onopen?.(new Event('open'));
      // Deliver 'connected' without auth_required so the hook subscribes
      // and sets wsStatus = 'connected' immediately.
      this.onmessage?.(
        new MessageEvent('message', {
          data: JSON.stringify({ type: 'connected', auth_required: false }),
        })
      );
    }, 0);
  }

  send(_data: string) { /* noop */ }
  close() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.(new CloseEvent('close'));
  }
}

(globalThis as typeof globalThis & { WebSocket: unknown }).WebSocket = MockWebSocket as unknown as typeof WebSocket;

// Suppress console.error noise in tests
const originalError = console.error;
beforeAll(() => {
  console.error = (...args: unknown[]) => {
    const msg = String(args[0] ?? '');
    if (
      msg.includes('Warning: ReactDOM.render') ||
      msg.includes('act(') ||
      msg.includes('Not implemented')
    ) return;
    originalError(...args);
  };
});
afterAll(() => { console.error = originalError; });
