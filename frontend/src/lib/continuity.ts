/**
 * State continuity — work in progress survives leaving a page and coming back,
 * a reload, and the reloads the app triggers itself.
 *
 * Standard: docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md, section S. Before
 * this, every page held its filters, selection, drafts and (for the
 * assistant) its whole conversation in component state, so all of it was
 * destroyed when the route changed.
 *
 * Three kinds of state, three homes:
 *
 *   useUrlState            filters, tab, sort, selected entity, symbol, range.
 *                          Back/forward and deep links restore it.
 *   usePersistedDraft      unsent forms and order tickets, column choices.
 *                          Lives in the existing zustand store (persisted),
 *                          keyed by user, cleared on logout.
 *   useScrollRestoration   the scroller's position for each history entry.
 *
 * What is NEVER restored as live: a money action. A draft comes back as a
 * draft; the page decides how to mark it, and nothing here submits anything.
 * Secret-shaped fields are refused at write time.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { useLocation, useNavigationType, useSearchParams } from 'react-router-dom';
import { useStore } from '../store';

// ── URL state ────────────────────────────────────────────────────────────────

/**
 * One value held in the query string. `replace` history so typing in a filter
 * does not fill the back button with one entry per keystroke. The default is
 * not written to the URL, so a clean page has a clean link.
 */
export function useUrlState(key: string, fallback: string): [string, (next: string) => void] {
  const [params, setParams] = useSearchParams();
  const value = params.get(key) ?? fallback;
  const set = useCallback((next: string) => {
    setParams((prev) => {
      const copy = new URLSearchParams(prev);
      if (next === fallback || next === '') copy.delete(key);
      else copy.set(key, next);
      return copy;
    }, { replace: true });
  }, [key, fallback, setParams]);
  return [value, set];
}

// ── Persisted drafts ─────────────────────────────────────────────────────────

/** Field names a draft may never carry. Checked recursively on every write. */
const SECRET_FIELD = /pass(word)?|secret|token|api[_-]?key|otp|totp|cvv|cvc|card[_-]?number|pin\b|idempotency/i;

export function hasSecretField(value: unknown, depth = 0): boolean {
  if (depth > 6 || value === null || typeof value !== 'object') return false;
  for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
    if (SECRET_FIELD.test(k)) return true;
    if (hasSecretField(v, depth + 1)) return true;
  }
  return false;
}

/** The store key for `scope` as the signed-in user, or null when signed out. */
export function draftKey(userId: string | number | null | undefined, scope: string): string | null {
  if (userId === null || userId === undefined || userId === '') return null;
  return `${userId}:${scope}`;
}

export interface PersistedDraft<T> {
  /** The saved draft, or `initial` when there is none. */
  value: T;
  /** True when `value` came back from storage rather than from `initial`. */
  restored: boolean;
  save: (next: T) => void;
  clear: () => void;
}

/**
 * A draft that survives navigation and reload, for the signed-in user only.
 * Signed out, it behaves like plain state that is never stored.
 */
export function usePersistedDraft<T>(scope: string, initial: T): PersistedDraft<T> {
  const userId = useStore((s) => (s.user as { id?: string | number } | null)?.id);
  const key = draftKey(userId, scope);
  const stored = useStore((s) => (key ? s.drafts[key] : undefined)) as T | undefined;
  const setDraft = useStore((s) => s.setDraft);
  const clearDraft = useStore((s) => s.clearDraft);
  const initialRef = useRef(initial);

  const save = useCallback((next: T) => {
    if (!key) return;
    if (hasSecretField(next)) {
      // A draft is plain browser storage. Refusing is the only safe answer.
      console.error(`[continuity] refused to store draft "${scope}": it carries a secret-shaped field`);
      return;
    }
    setDraft(key, next);
  }, [key, scope, setDraft]);
  const clear = useCallback(() => { if (key) clearDraft(key); }, [key, clearDraft]);

  return useMemo(() => ({
    value: stored === undefined ? initialRef.current : stored,
    restored: stored !== undefined,
    save,
    clear,
  }), [stored, save, clear]);
}

// ── Assistant conversations ──────────────────────────────────────────────────

/** Store key of one assistant conversation for the signed-in user. */
export function chatThreadKey(userId: string | number | null | undefined, profile: string, conversationId: string | null): string {
  return `${userId ?? 'anon'}:${profile}:${conversationId ?? 'default'}`;
}

// ── Scroll restoration ───────────────────────────────────────────────────────

const SCROLL_KEY = 'hopefx-scroll';
const SCROLLER = '.app-shell-scroller';

function readScrolls(): Record<string, number> {
  try { return JSON.parse(sessionStorage.getItem(SCROLL_KEY) ?? '{}') as Record<string, number>; }
  catch { return {}; }
}

/**
 * Save the app scroller's position for each history entry and restore it on
 * back/forward. A new navigation (PUSH) starts at the top. Content arrives
 * after the route renders, so restoring retries for a short while until the
 * scroller is tall enough.
 */
export function useScrollRestoration(selector: string = SCROLLER): void {
  const location = useLocation();
  const navType = useNavigationType();

  useEffect(() => {
    const el = document.querySelector(selector) as HTMLElement | null;
    if (!el) return undefined;
    const key = location.key;
    const onScroll = () => {
      const all = readScrolls();
      all[key] = el.scrollTop;
      try { sessionStorage.setItem(SCROLL_KEY, JSON.stringify(all)); } catch { /* private mode */ }
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, [location.key, selector]);

  useLayoutEffect(() => {
    const el = document.querySelector(selector) as HTMLElement | null;
    if (!el) return undefined;
    if (navType !== 'POP') { el.scrollTop = 0; return undefined; }
    const target = readScrolls()[location.key];
    if (!target) return undefined;
    let tries = 0;
    const timer = window.setInterval(() => {
      tries += 1;
      if (el.scrollHeight - el.clientHeight >= target || tries > 40) {
        el.scrollTop = target;
        window.clearInterval(timer);
      }
    }, 50);
    return () => window.clearInterval(timer);
  }, [location.key, navType, selector]);
}
