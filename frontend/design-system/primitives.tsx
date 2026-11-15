/**
 * HOPEFX Design System — UI Primitives
 *
 * Reusable, styled components built on the token layer in `tokens.ts`.
 * Both `frontend/` and `dashboard/` import these instead of defining
 * their own button/card/badge styles.
 *
 * This resolves UNI-001 (frontend duplication) by providing the
 * single component vocabulary that all HOPEFX frontends consume.
 */

import React from "react";
import { color, radius, spacing, fontSize, fontWeight, fontFamily, elevation, transition, statusColor, statusBg, type StatusColor } from "./tokens";

// ── Button ──────────────────────────────────────────────────────────────────

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "ghost" | "subtle";
  size?: "sm" | "md" | "lg";
}

export const Button: React.FC<ButtonProps> = ({
  variant = "primary",
  size = "md",
  className = "",
  children,
  ...rest
}) => {
  const sizes = {
    sm: { padding: `${spacing.xs} ${spacing.sm}`, fontSize: fontSize.sm },
    md: { padding: `${spacing.sm} ${spacing.lg}`, fontSize: fontSize.base },
    lg: { padding: `${spacing.md} ${spacing.xl}`, fontSize: fontSize.md },
  };
  const variants = {
    primary: { background: color.primary, color: color.textInverse, border: "none" },
    secondary: { background: color.surfaceElevated, color: color.textPrimary, border: color.border },
    danger: { background: color.error, color: color.textInverse, border: "none" },
    ghost: { background: "transparent", color: color.textPrimary, border: "none" },
    subtle: { background: color.surfaceHover, color: color.textPrimary, border: "none" },
  };
  const s = { ...sizes[size], ...variants[variant] };
  return (
    <button
      className={className}
      style={{
        padding: s.padding,
        fontSize: s.fontSize,
        background: s.background,
        color: s.color,
        border: s.border,
        borderRadius: radius.sm,
        fontWeight: fontWeight.medium,
        cursor: "pointer",
        transition: transition.fast,
        border: s.border || `1px solid ${color.border}`,
      }}
      {...rest}
    >
      {children}
    </button>
  );
};

// ── Card ─────────────────────────────────────────────────────────────────────

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  elevated?: boolean;
  interactive?: boolean;
}

export const Card: React.FC<CardProps> = ({
  elevated = false,
  interactive = false,
  className = "",
  children,
  ...rest
}) => (
  <div
    className={className}
    style={{
      background: color.surface,
      border: `1px solid ${color.border}`,
      borderRadius: radius.md,
      padding: spacing.lg,
      boxShadow: elevated ? elevation.md : elevation.flat,
      cursor: interactive ? "pointer" : "default",
      transition: interactive ? transition.fast : "none",
    }}
    onMouseEnter={interactive ? (e) => (e.currentTarget.style.borderColor = color.primary) : undefined}
    onMouseLeave={interactive ? (e) => (e.currentTarget.style.borderColor = color.border) : undefined}
    {...rest}
  >
    {children}
  </div>
);

// ── Badge ────────────────────────────────────────────────────────────────────

export interface BadgeProps {
  status?: StatusColor;
  label: string;
  size?: "sm" | "md";
}

export const Badge: React.FC<BadgeProps> = ({ status = "info", label, size = "sm" }) => {
  const padding = size === "sm" ? `${spacing.xxs} ${spacing.sm}` : `${spacing.xs} ${spacing.md}`;
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: spacing.xs,
        padding,
        borderRadius: radius.pill,
        fontSize: size === "sm" ? fontSize.xs : fontSize.sm,
        fontWeight: fontWeight.medium,
        background: statusBg[status],
        color: statusColor[status],
        border: `1px solid ${statusColor[status]}33`,
      }}
    >
      {label}
    </span>
  );
};

// ── StatCard ────────────────────────────────────────────────────────────────

export interface StatCardProps {
  label: string;
  value: React.ReactNode;
  icon?: React.ReactNode;
  status?: StatusColor;
}

export const StatCard: React.FC<StatCardProps> = ({ label, value, icon, status = "info" }) => (
  <Card>
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: spacing.sm }}>
      <span style={{ color: color.textSecondary, fontSize: fontSize.sm }}>{label}</span>
      {icon && <span style={{ color: statusColor[status] }}>{icon}</span>}
    </div>
    <div style={{ fontSize: fontSize.xxl, fontWeight: fontWeight.bold, color: color.textPrimary }}>
      {value}
    </div>
  </Card>
);

// ── SectionHeader ────────────────────────────────────────────────────────────

export interface SectionHeaderProps {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}

export const SectionHeader: React.FC<SectionHeaderProps> = ({ title, subtitle, actions }) => (
  <div
    style={{
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      marginBottom: spacing.lg,
      paddingBottom: spacing.md,
      borderBottom: `1px solid ${color.border}`,
    }}
  >
    <div>
      <h2 style={{ margin: 0, fontSize: fontSize.xl, fontWeight: fontWeight.semibold, color: color.textPrimary }}>
        {title}
      </h2>
      {subtitle && (
        <p style={{ margin: `${spacing.xs} 0 0`, fontSize: fontSize.sm, color: color.textSecondary }}>
          {subtitle}
        </p>
      )}
    </div>
    {actions && <div style={{ display: "flex", gap: spacing.sm, alignItems: "center" }}>{actions}</div>}
  </div>
);

// ── Spinner ──────────────────────────────────────────────────────────────────

export interface SpinnerProps {
  size?: number;
  label?: string;
}

export const Spinner: React.FC<SpinnerProps> = ({ size = 16, label }) => (
  <span style={{ display: "inline-flex", alignItems: "center", gap: spacing.xs }}>
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      style={{
        animation: "hs-spin 0.8s linear infinite",
        color: color.primary,
      }}
    >
      <circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="30 70" />
    </svg>
    {label && <span style={{ fontSize: fontSize.sm, color: color.textSecondary }}>{label}</span>}
    <style>{`@keyframes hs-spin { to { transform: rotate(360deg); } }`}</style>
  </span>
);

// ── Input ───────────────────────────────────────────────────────────────────

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export const Input: React.FC<InputProps> = ({ invalid = false, className = "", ...rest }) => (
  <input
    className={className}
    style={{
      background: color.surfaceElevated,
      border: `1px solid ${invalid ? color.error : color.border}`,
      borderRadius: radius.sm,
      padding: `${spacing.sm} ${spacing.md}`,
      fontSize: fontSize.base,
      color: color.textPrimary,
      fontFamily: fontFamily.sans,
      transition: transition.fast,
      width: "100%",
    }}
    {...rest}
  />
);

// ── Modal ───────────────────────────────────────────────────────────────────

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

export const Modal: React.FC<ModalProps> = ({ open, onClose, title, children, footer }) => {
  if (!open) return null;
  return (
    <div
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(0,0,0,0.6)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 300,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: color.surface,
          border: `1px solid ${color.border}`,
          borderRadius: radius.lg,
          padding: spacing.xl,
          minWidth: 400,
          maxWidth: 640,
          boxShadow: elevation.modal,
        }}
      >
        <h3 style={{ margin: `0 0 ${spacing.md}`, fontSize: fontSize.lg, fontWeight: fontWeight.semibold }}>
          {title}
        </h3>
        <div>{children}</div>
        {footer && (
          <div style={{ marginTop: spacing.lg, display: "flex", gap: spacing.sm, justifyContent: "flex-end" }}>
            {footer}
          </div>
        )}
      </div>
    </div>
  );
};

// ── EmptyState ──────────────────────────────────────────────────────────────

export interface EmptyStateProps {
  icon?: React.ReactNode;
  title: string;
  description?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ icon, title, description }) => (
  <div style={{ textAlign: "center", padding: spacing.xxxl, color: color.textMuted }}>
    {icon && <div style={{ marginBottom: spacing.md }}>{icon}</div>}
    <p style={{ fontSize: fontSize.md, fontWeight: fontWeight.medium, margin: 0 }}>{title}</p>
    {description && (
      <p style={{ fontSize: fontSize.sm, margin: `${spacing.xs} 0 0` }}>{description}</p>
    )}
  </div>
);
