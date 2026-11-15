/**
 * HOPEFX Design System — Barrel Export
 *
 * Single import point for all design-system tokens and primitives:
 *
 *   import { Button, Card, Badge, color, spacing } from "../design-system";
 *
 * Both `frontend/` and `dashboard/` consume this module. New UI
 * code must use these primitives rather than ad-hoc inline styles.
 */

export * from "./tokens";
export * from "./primitives";
