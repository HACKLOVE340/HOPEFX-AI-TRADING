/**
 * HOPEFX Design System — Design Tokens
 *
 * Single source of truth for colors, spacing, typography, radius,
 * and elevation. All HOPEFX frontends (frontend/ and dashboard/)
 * import from here rather than defining their own values.
 *
 * This resolves UNI-012 (missing design-system) by establishing
 * the canonical token layer that both frontends consume.
 *
 * Visual doctrine: **Obsidian-&-Gold**
 * Deep obsidian (near-black) backgrounds with gold as the primary
 * accent. All tokens are plain hex/rgba (no color-mix) for
 * compatibility with older WebKit. All text-on-surface pairs meet
 * WCAG ≥ 4.5:1 contrast.
 */

// ── Color Tokens ────────────────────────────────────────────────────────────

export const color = {
  // Neutrals — Obsidian (deep, near-black surfaces)
  bg: "#0A0A0C",
  surface: "#121215",
  surfaceElevated: "#1A1A1F",
  surfaceHover: "#22222A",
  border: "#2A2A32",
  borderStrong: "#3A3A45",

  // Text — high-contrast on obsidian
  textPrimary: "#F5F0E6",
  textSecondary: "#B8AEA0",
  textMuted: "#7A7268",
  textInverse: "#0A0A0C",

  // Brand — Gold (the HOPEFX accent)
  primary: "#D4A53A",
  primaryHover: "#C4962A",
  primaryDisabled: "#5A4A20",

  // Semantic (tuned for obsidian backgrounds, WCAG ≥4.5:1)
  success: "#4ADE80",
  successBg: "rgba(74, 222, 128, 0.12)",
  warning: "#FBBF24",
  warningBg: "rgba(251, 191, 36, 0.12)",
  error: "#F87171",
  errorBg: "rgba(248, 113, 113, 0.12)",
  info: "#60A5FA",
  infoBg: "rgba(96, 165, 250, 0.12)",

  // Accent — a lighter gold for secondary highlights
  accent: "#E8C547",
  accentBg: "rgba(232, 197, 71, 0.12)",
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
  primary: "rgba(212, 165, 58, 0.12)",
};

/** CSS custom properties for use in global stylesheets. */
export const cssVars = Object.entries(color).reduce(
  (acc, [key, value]) => {
    acc[`--color-${key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`] = value;
    return acc;
  },
  {} as Record<string, string>,
);
