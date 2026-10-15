/**
 * chart-bot/utils/design-tokens.ts
 * Institutional-grade design system — single source of truth for all
 * colors, typography, spacing, and animation constants used across
 * the AI Chart Bot module.
 */

// ─── Color Palette ────────────────────────────────────────────────────────────

export const COLORS = {
  // Backgrounds — themed surface roles. F-111: these were the "deep
  // institutional blacks" (surface/overlay/border/divider were literals), so
  // the panels stayed dark under the light theme's ink: the register measured
  // 2.86:1 on /ai-chart and 1.1:1 on /nuclear. Owner decision 2026-10-15:
  // the palette follows the theme — a dark-in-both-themes look belongs to a
  // declared [data-surface="ai"] scope, never to a literal. Canvas call sites
  // resolve these through lib/tokenColor's resolvePaint (a canvas cannot read
  // var()); DOM/SVG call sites use them as-is.
  bg: {
    void:    'var(--sunken)',   // absolute darkest — chart canvas
    base:    'var(--sunken)',   // primary app background
    surface: 'var(--surface)',   // card surfaces
    elevated:'var(--raised)',   // elevated panels
    overlay: 'var(--surface-hover)',   // hover/active states
    border:  'var(--border)',   // subtle borders
    divider: 'var(--border-strong)',   // dividers
  },

  // Neon signal accents — themed signal roles (F-111: the neon literals were
  // the palette's identity; the theme's signal roles carry it in both themes)
  neon: {
    cyan:    'var(--info)',     // primary accent / buy signals (F-111: was the QUEUE token --q-mine, whose light value measured 2.93–3.21:1 on this palette's own dark grounds)
    blue:    'var(--link)',   // secondary accent
    purple:  'var(--accent)',   // AI/ML indicators
    gold:    'var(--accent)',   // XAUUSD gold accent — the theme's brand gold
    amber:   'var(--warn)',   // warnings
    lime:    'var(--bull)',   // strong bullish
  },

  // P&L — crystal clear (F-111: themed; the light theme's gain/loss are the
  // dark readable greens/reds, the dark theme's the bright ones)
  profit: {
    strong:  'var(--gain)',   // strong profit
    base:    'var(--gain)',   // standard profit
    muted:   'var(--bull)',   // muted profit — the theme's second green
    bg:      'rgb(var(--gain-rgb) / .10)',   // profit background
    border:  'rgb(var(--gain-rgb) / .35)',   // profit border
  },
  loss: {
    strong:  'var(--bear)',   // strong loss — the theme's hottest red
    base:    'var(--loss)',   // standard loss
    muted:   'var(--loss)',   // muted loss
    bg:      'rgb(var(--loss-rgb) / .10)',   // loss background
    border:  'rgb(var(--loss-rgb) / .35)',   // loss border
  },

  // Signal confidence spectrum
  confidence: {
    high:    'var(--gain)',   // ≥80%
    medium:  'var(--warn)',   // 50–79%
    low:     'var(--loss)',   // <50%
  },

  // Sentiment spectrum
  sentiment: {
    veryBullish: 'var(--gain)',
    bullish:     'var(--bull)',
    neutral:     'var(--text-muted)',
    bearish:     'var(--loss)',
    veryBearish: 'var(--bear)',
  },

  // Text hierarchy — the theme's four-step ink ramp. F-111: the literals here
  // (#f0f6ff/#8ba3c7/#7893b9) were light inks that measured 1.1:1 on the light
  // theme's own panel grounds.
  text: {
    primary:   'var(--text)',   // primary content
    secondary: 'var(--text-dim)',   // secondary labels
    muted:     'var(--text-muted)',   // muted / disabled (F-115 measured the old literal ramp failing on this palette's own grounds)
    accent:    'var(--info)',     // accent text (F-111: was --q-mine — see `neon.cyan`)
    gold:      'var(--link)',   // gold price text — the theme's readable gold ink
  },

  // Chart-specific — consumed by lightweight-charts through resolvePaint at
  // the call sites (CoreChart, AIOverlays); the triplet-with-alpha form is the
  // theme's declared tint mechanism.
  chart: {
    candleUp:      'var(--gain)',
    candleDown:    'var(--loss)',
    wickUp:        'var(--gain)',
    wickDown:      'var(--loss)',
    volume:        'rgb(var(--info-rgb) / .35)',
    volumeBuy:     'rgb(var(--gain-rgb) / .25)',
    volumeSell:    'rgb(var(--loss-rgb) / .25)',
    grid:          'var(--border)',
    crosshair:     'var(--border-strong)',
    bidLine:       'var(--bull)',
    askLine:       'var(--bear)',
    spread:        'rgb(var(--warn-rgb) / .08)',
    trendlineUp:   'var(--info)',   // F-111: was --q-mine
    trendlineDown: 'var(--accent)',
    support:       'var(--bull)',
    resistance:    'var(--bear)',
    pivot:         'var(--warn)',
    pattern:       'var(--accent-soft)',
  },

  // Risk heatmap
  risk: {
    low:      'var(--gain)',
    moderate: 'var(--warn)',
    high:     'var(--loss)',
    critical: 'var(--bear)',
    bg:       'rgb(var(--loss-rgb) / .08)',
  },
} as const;

// ─── Typography ───────────────────────────────────────────────────────────────

export const TYPOGRAPHY = {
  fontFamily: {
    mono:    '"JetBrains Mono", "Fira Code", "Cascadia Code", monospace',
    sans:    '"Inter", "SF Pro Display", system-ui, sans-serif',
    display: '"Inter", "SF Pro Display", system-ui, sans-serif',
  },
  fontSize: {
    '2xs': '10px',
    xs:    '11px',
    sm:    '12px',
    base:  '13px',
    md:    '14px',
    lg:    '15px',
    xl:    '16px',
    '2xl': '18px',
    '3xl': '20px',
    '4xl': '24px',
    '5xl': '28px',
  },
  fontWeight: {
    normal:   400,
    medium:   500,
    semibold: 600,
    bold:     700,
    black:    900,
  },
  letterSpacing: {
    tight:  '-0.02em',
    normal: '0',
    wide:   '0.04em',
    wider:  '0.08em',
    widest: '0.12em',
  },
  lineHeight: {
    tight:  1.2,
    normal: 1.5,
    loose:  1.8,
  },
} as const;

// ─── Spacing ──────────────────────────────────────────────────────────────────

export const SPACING = {
  0:   '0px',
  1:   '2px',
  2:   '4px',
  3:   '6px',
  4:   '8px',
  5:   '10px',
  6:   '12px',
  7:   '14px',
  8:   '16px',
  10:  '20px',
  12:  '24px',
  16:  '32px',
  20:  '40px',
  24:  '48px',
} as const;

// ─── Border Radius ────────────────────────────────────────────────────────────

export const RADIUS = {
  sm:   '4px',
  md:   '6px',
  lg:   '8px',
  xl:   '12px',
  '2xl':'16px',
  full: '9999px',
} as const;

// ─── Shadows / Glows ──────────────────────────────────────────────────────────

export const SHADOWS = {
  // F-111: the drop shadows and rings were navy literals from the old dark
  // palette; they now read the theme's ground/border triplets, and the glows
  // read the signal roles' triplets (accent has no triplet — color-mix is the
  // cascade-side equivalent).
  card:       '0 1px 3px rgb(var(--bg-rgb) / .6), 0 0 0 1px var(--border)',
  elevated:   '0 4px 16px rgb(var(--bg-rgb) / .8), 0 0 0 1px var(--border)',
  glow: {
    cyan:   '0 0 20px rgb(var(--info-rgb) / .3), 0 0 40px rgb(var(--info-rgb) / .1)',
    green:  '0 0 20px rgb(var(--gain-rgb) / .3), 0 0 40px rgb(var(--gain-rgb) / .1)',
    red:    '0 0 20px rgb(var(--loss-rgb) / .3), 0 0 40px rgb(var(--loss-rgb) / .1)',
    gold:   '0 0 20px rgb(var(--warn-rgb) / .3), 0 0 40px rgb(var(--warn-rgb) / .1)',
    purple: '0 0 20px color-mix(in srgb, var(--accent) 30%, transparent), 0 0 40px color-mix(in srgb, var(--accent) 10%, transparent)',
  },
} as const;

// ─── Animation ────────────────────────────────────────────────────────────────

export const ANIMATION = {
  duration: {
    instant: '50ms',
    fast:    '100ms',
    normal:  '200ms',
    slow:    '350ms',
    slower:  '500ms',
  },
  easing: {
    sharp:   'cubic-bezier(0.4, 0, 0.6, 1)',
    smooth:  'cubic-bezier(0.4, 0, 0.2, 1)',
    spring:  'cubic-bezier(0.34, 1.56, 0.64, 1)',
    linear:  'linear',
  },
} as const;

// ─── Z-Index ──────────────────────────────────────────────────────────────────

export const Z = {
  base:    0,
  chart:   10,
  overlay: 20,
  panel:   30,
  tooltip: 40,
  modal:   50,
  toast:   60,
} as const;

// ─── Chart Dimensions ─────────────────────────────────────────────────────────

export const CHART_DIMS = {
  mainHeight:       520,
  volumeHeight:     100,
  equityCurveHeight:200,
  microHeight:      160,
  panelMinWidth:    320,
  sidebarWidth:     340,
  signalFeedWidth:  300,
} as const;

// ─── Utility: confidence → color ─────────────────────────────────────────────

export function confidenceColor(confidence: number): string {
  if (confidence >= 0.8) return COLORS.confidence.high;
  if (confidence >= 0.5) return COLORS.confidence.medium;
  return COLORS.confidence.low;
}

export function pnlColor(value: number): string {
  return value >= 0 ? COLORS.profit.base : COLORS.loss.base;
}

export function sentimentColor(score: number): string {
  if (score >= 0.5)  return COLORS.sentiment.veryBullish;
  if (score >= 0.15) return COLORS.sentiment.bullish;
  if (score >= -0.15)return COLORS.sentiment.neutral;
  if (score >= -0.5) return COLORS.sentiment.bearish;
  return COLORS.sentiment.veryBearish;
}

export function riskColor(score: number): string {
  if (score < 25)  return COLORS.risk.low;
  if (score < 50)  return COLORS.risk.moderate;
  if (score < 75)  return COLORS.risk.high;
  return COLORS.risk.critical;
}

// ─── CSS custom properties injection ─────────────────────────────────────────

export const CSS_VARS = `
  :root {
    --cb-bg-void:    ${COLORS.bg.void};
    --cb-bg-base:    ${COLORS.bg.base};
    --cb-bg-surface: ${COLORS.bg.surface};
    --cb-bg-elevated:${COLORS.bg.elevated};
    --cb-neon-cyan:  ${COLORS.neon.cyan};
    --cb-neon-gold:  ${COLORS.neon.gold};
    --cb-profit:     ${COLORS.profit.base};
    --cb-loss:       ${COLORS.loss.base};
    --cb-text:       ${COLORS.text.primary};
    --cb-text-muted: ${COLORS.text.muted};
    --cb-border:     ${COLORS.bg.border};
    --cb-font-mono:  ${TYPOGRAPHY.fontFamily.mono};
    --cb-font-sans:  ${TYPOGRAPHY.fontFamily.sans};
  }
`;
