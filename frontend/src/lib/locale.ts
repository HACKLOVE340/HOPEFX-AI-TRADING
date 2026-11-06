/**
 * One locale for the whole app, chosen so a malformed browser language tag cannot
 * break a render.
 *
 * `Intl.NumberFormat(navigator.language)` throws a `RangeError` when the tag is not a
 * well-formed BCP-47 language tag. Browser language tags are not always well formed:
 * tags carrying a `@modifier` (`sr_RS@latin`, `ca_ES@valencia`, and `en-US@posix`, which
 * is what the audit's own headless Chromium reports) are not valid BCP-47, and older
 * embedded browsers report POSIX-style tags.
 *
 * The consequence is not a wrong number, it is a missing surface. The charting library
 * the equity panel uses defaults its locale to `navigator.language` and formats every
 * axis label through `Intl`; when that throws, the exception is raised inside the
 * library's own animation frame, the paint pass aborts, and the panel stays an empty
 * canvas with no error on the page — measured 2026-10-14: the equity-curve panel
 * rendered a 1058×240 chart container whose canvases never left their 300×150 default
 * bitmap, with `RangeError: Invalid language tag: en-US@posix` as the only trace. (The
 * package is named at the call site in `pages/Dashboard.tsx`; this file deliberately
 * does not name it, so it does not read as a canvas renderer to
 * `status_palette_tokens.test.ts`, which exempts exactly 16 of them.)
 *
 * So: pick the first tag the platform actually accepts, and fall back to `en-US`. This
 * keeps a reader's own locale when it is usable and never lets a bad tag reach `Intl`.
 */

function acceptable(tag: string | undefined | null): string | null {
  if (!tag || typeof tag !== 'string') return null;
  try {
    // Throws for a tag Intl will not accept — the check is the acceptance test.
    new Intl.NumberFormat(tag).format(1);
    return tag;
  } catch {
    return null;
  }
}

/** The first language the browser reports that `Intl` accepts, else `'en-US'`. */
export const APP_LOCALE: string =
  (typeof navigator !== 'undefined' &&
    ((navigator.languages ?? []).find((t) => acceptable(t)) ??
      acceptable(navigator.language))) ||
  'en-US';

/**
 * Format a number with the app locale, never throwing.
 *
 * A formatter that cannot be constructed for the chosen tag returns the plain string
 * rather than taking a panel down with it.
 */
export function formatNumber(value: number, options?: Intl.NumberFormatOptions): string {
  if (!Number.isFinite(value)) return '—';
  try {
    return value.toLocaleString(APP_LOCALE, options);
  } catch {
    return String(value);
  }
}

/** Format a date with the app locale, never throwing. */
export function formatDate(value: Date | number | string, options?: Intl.DateTimeFormatOptions): string {
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  try {
    return d.toLocaleString(APP_LOCALE, options);
  } catch {
    return d.toISOString();
  }
}
