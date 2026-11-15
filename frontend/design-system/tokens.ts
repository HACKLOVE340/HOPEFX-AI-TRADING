/**
 * HOPEFX Design System — Design Tokens
 *
 * Single source of truth for colors, spacing, typography, radius,
 * and elevation. All HOPEFX frontends (frontend/ and dashboard/)
 * import from here rather than defining their own values.
 *
 * This resolves UNI-012 (missing design-system) by establishing
 * the canonical token layer that both frontends consume.
 */

// ── Color Tokens ────────────────────────────────────────────────────────────

export const color = {
  // Neutrals
  bg: "#0B0E11",
  surface: "#131722",
  surfaceElevated: "#1E2330",
  surfaceHover: "#262B39",
  border: "#2A2E39",
  borderStrong: "#3A3F4B",

  // Text
  textPrimary: "#E1E6F0",
  textSecondary: "#9CA3B4",
  textMuted: "#6B7280",
  textInverse: "#0B0E11",

  // Brand
  primary: "#5B8DEF",
  primaryHover: "#4A7DE0",
  primaryDisabled: "#3A4A6B",

  // Semantic
  success: "#22C55E",
  successBg: "rgba(34, 197, 94, 0.1)",
  warning: "#F59E0B",
  warningBg: "rgba(245, 158, 11, 0.1)",
  error: "#EF4444",
  errorBg: "rgba(239, 68, 68, 0.1)",
  info: "#3B82F6",
  infoBg: "rgba(59, 130, 246, 0.1)",

  // Accent
  accent: "#8B5CF6",
  accentBg: "rgba(139, 92, 246, 0.1)",
} as const;

// ── Spacing Scale (4px base) ────────────────────────────────────────────────

export const spacing = {
  xxs: "2px",
  xs: "4px",
  sm: "8px",
  md: "12px",
  lg: "16px",
  xl: "20px",
  xxl: "24px",
  xxxl: "32px",
  section: "48px",
} as const;

// ── Typography ──────────────────────────────────────────────────────────────

export const fontFamily = {
  sans: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
  mono: "'JetBrains Mono', 'Fira Code', 'SF Mono', monospace",
} as const;

export const fontSize = {
  xs: "11px",
  sm: "13px",
  base: "14px",
  md: "15px",
  lg: "16px",
  xl: "20px",
  xxl: "24px",
  display: "32px",
  heading: "28px",
} as const;

export const fontWeight = {
  regular: 400,
  medium: 500,
  semibold: 600,
  bold: 700,
} as const;

export const lineHeight = {
  tight: 1.2,
  normal: 1.5,
  relaxed: 1.7,
} as const;

// ── Radius ──────────────────────────────────────────────────────────────────

export const radius = {
  xs: "4px",
  sm: "6px",
  md: "8px",
  lg: "12px",
  xl: "16px",
  pill: "9999px",
} as const;

// ── Elevation ───────────────────────────────────────────────────────────────

export const elevation = {
  flat: "none",
  sm: "0 1px 2px rgba(0,0,0,0.3)",
  md: "0 4px 8px rgba(0,0,0,0.35)",
  lg: "0 8px 24px rgba(0,0,0,0.4)",
  modal: "0 16px 48px rgba(0,0,0,0.5)",
} as const;

// ── Transitions ────────────────────────────────────────────────────────────

export const transition = {
  fast: "120ms ease",
  normal: "200ms ease",
  slow: "320ms ease",
} as const;

// ── Z-Index ─────────────────────────────────────────────────────────────────

export const zIndex = {
  base: 0,
  sticky: 100,
  drawer: 200,
  modal: 300,
  toast: 400,
  overlay: 500,
} as const;

// ── Semantic Mapping ─────────────────────────────────────────────────────────

export type StatusColor = "success" | "warning" | "error" | "info" | "accent" | "primary";

export const statusColor: Record<StatusColor, string> = {
  success: color.success,
  warning: color.warning,
  error: color.error,
  info: color.info,
  accent: color.accent,
  primary: color.primary,
};

export const statusBg: Record<StatusColor, string> = {
  success: color.successBg,
  warning: color.warningBg,
  error: color.errorBg,
  info: color.infoBg,
  accent: color.accentBg,
  primary: "rgba(91, 141, 239, 0.1)",
};

/** CSS custom properties for use in global stylesheets. */
export const cssVars = Object.entries(color).reduce(
  (acc, [key, value]) => {
    acc[`--color-${key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`] = value;
    return acc;
  },
  {} as Record<string, string>,
);
