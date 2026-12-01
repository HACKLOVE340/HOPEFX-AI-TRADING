/**
 * hub/stage/OwnerPageStage.tsx — the Stage layout: the owner's own presence
 * world page, exactly as the owner built it (owner instruction 2026-12-01).
 *
 * This is a loader, not a scene. It does three things and nothing else:
 *  1. registers `/api/presence/world/sw.js`, scoped to `/api/presence/world/`,
 *     which answers the page's `https://unpkg.com/three@0.186.1/...` imports from
 *     the local copy (the page's bytes are never edited);
 *  2. waits until that worker is ACTIVE — `navigator.serviceWorker.ready` would
 *     never resolve here, because this document is outside the worker's scope;
 *  3. then frames `/api/presence/world/page` (superadmin only; the server checks
 *     the sha256 pin) in a sandboxed same-origin iframe.
 * Owner correction 2026-12-01 (ADR 0066): the page IS the whole presence page.
 * It has its own layouts and controls, so nothing is drawn around it but one
 * exit, "Back to AI Core" plus Esc (owner decision 2026-12-01). If it cannot load — no WebGL, no worker (the page would
 * then fetch three from the network), or a refused route — no frame is drawn,
 * the reason is said, and the old presence components are the fallback. Why this design, and what it does
 * not isolate: docs/ai/presence/STAGING_THE_OWNER_PAGE.md.
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

import { webglAvailable } from '../themeTokens';

export const OWNER_PAGE_SCOPE = '/api/presence/world/';
export const OWNER_PAGE_WORKER = '/api/presence/world/sw.js';
/** The owner's page exactly as built (sha256 e8a5b386...): the default fallback. */
export const OWNER_PAGE_ORIGINAL_URL = '/api/presence/world/page';
/** The newest pinned version built from the owner's source (owner decision 2026-12-01). */
export const OWNER_PAGE_URL = '/api/presence/world/page?v=2026-12-01-real-data';
const ACTIVATION_TIMEOUT_MS = 15_000;

type Phase = { kind: 'starting' } | { kind: 'ready' } | { kind: 'failed'; reason: string };

interface WorkerLike {
  state: string;
  addEventListener: (type: 'statechange', fn: () => void) => void;
  removeEventListener: (type: 'statechange', fn: () => void) => void;
}
interface RegistrationLike { active?: WorkerLike | null; installing?: WorkerLike | null; waiting?: WorkerLike | null }

function untilActive(reg: RegistrationLike): Promise<void> {
  const worker = reg.installing ?? reg.waiting ?? reg.active;
  if (!worker) return Promise.reject(new Error('no worker'));
  if (worker.state === 'activated') return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { worker.removeEventListener('statechange', on); reject(new Error('timeout')); }, ACTIVATION_TIMEOUT_MS);
    function on() {
      if (worker!.state === 'activated') { clearTimeout(timer); worker!.removeEventListener('statechange', on); resolve(); }
      else if (worker!.state === 'redundant') { clearTimeout(timer); worker!.removeEventListener('statechange', on); reject(new Error('redundant')); }
    }
    worker.addEventListener('statechange', on);
  });
}

interface FrameDoc { contentType?: string; getElementById: (id: string) => { hidden?: boolean } | null }
interface FrameWin { navigator?: { serviceWorker?: { controller?: unknown } }; __protoBooted?: boolean }

/**
 * Is what the frame loaded the owner page, served locally? `null` means yes;
 * otherwise the reason it is not. A refused route (403, 404 parts missing, 409
 * wrong pin) answers JSON; a frame the worker does not control would fetch
 * three from unpkg; and the page shows its own reload button when three could
 * not load (e.g. the local copy answered 503).
 */
export function judgeFrame(doc: FrameDoc | null, win: FrameWin | null): string | null {
  if (!doc || !win) return 'The owner page route refused (or its frame cannot be read), so it is not shown.';
  if (doc.contentType !== 'text/html') return 'The owner page route refused (not the pinned page, missing, or not permitted), so it is not shown.';
  if (!win.navigator?.serviceWorker?.controller) return 'The owner page is not served locally (no worker controls it), so it is not shown.';
  // A booted page always wins: its watchdog shows the reload button at 15 s on
  // a slow machine even when the page then finishes booting.
  if (win.__protoBooted) return null;
  const reload = doc.getElementById('plReload');
  if (reload && reload.hidden === false) return 'The owner page could not load its 3D engine from this host, so it is not shown.';
  return null;
}

const WATCH_MS = 2_000;
const WATCH_LIMIT_MS = 180_000;

export function OwnerPageStage({
  fallback,
  webgl,
  onExit,
  original,
}: {
  /** The old presence, shown only when the owner page cannot load. */
  fallback: ReactNode;
  /** Test seam: override WebGL detection. */
  webgl?: boolean;
  /** Leaves the full-window page (owner decision 2026-12-01: one exit, plus Esc). */
  onExit?: () => void;
  /** `?page=original`: open the owner's original page first. */
  original?: boolean;
}) {
  const [phase, setPhase] = useState<Phase>({ kind: 'starting' });
  const hasWebgl = webgl ?? webglAvailable();
  const frameRef = useRef<HTMLIFrameElement>(null);
  // New version first, then the owner's original; only when both fail does the old presence show.
  const candidates = original ? [OWNER_PAGE_ORIGINAL_URL] : [OWNER_PAGE_URL, OWNER_PAGE_ORIGINAL_URL];
  const [attempt, setAttempt] = useState(0);
  const attemptRef = useRef(0);
  attemptRef.current = attempt;

  // Judge the frame once it loads, then until the page boots: a refusal or a
  // page that cannot start must not cover the app; the old presence shows.
  const exitRef = useRef(onExit);
  exitRef.current = onExit;
  // Esc leaves only when nothing else claims it: not already handled, not typed
  // into a field (the app's own palette), not inside a dialog.
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    const t = e.target as Element | null;
    if (t && typeof t.closest === 'function' && t.closest('input, textarea, select, [contenteditable="true"], [role="dialog"], dialog')) return;
    exitRef.current?.();
  };

  // Esc leaves from the app document only. Inside the page Esc already closes
  // the page's own palette, cards, incident view, room interior and map, so a
  // key pressed there is left to the page; the button is the way out from there.
  useEffect(() => {
    if (phase.kind !== 'ready') return undefined;
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [phase.kind]);

  const onFrameLoad = () => {
    const started = Date.now();
    const look = () => {
      const f = frameRef.current;
      if (!f) return;
      let doc: FrameDoc | null = null;
      let win: FrameWin | null = null;
      try { doc = f.contentDocument as unknown as FrameDoc | null; win = f.contentWindow as unknown as FrameWin | null; } catch { /* unreadable */ }
      const reason = judgeFrame(doc, win);
      if (reason) {
        if (attemptRef.current < candidates.length - 1) { setAttempt(attemptRef.current + 1); return; }
        setPhase({ kind: 'failed', reason: `${reason} The presence below is the fallback.` }); return;
      }
      if (win?.__protoBooted || Date.now() - started > WATCH_LIMIT_MS) return;
      window.setTimeout(look, WATCH_MS);
    };
    look();
  };

  useEffect(() => {
    let live = true;
    if (!hasWebgl) {
      setPhase({ kind: 'failed', reason: 'This browser has no WebGL, so the owner presence world cannot be drawn; the presence below is the fallback.' });
      return undefined;
    }
    const sw = typeof navigator !== 'undefined'
      ? (navigator as Navigator & { serviceWorker?: { register: (u: string, o: { scope: string }) => Promise<RegistrationLike> } }).serviceWorker
      : undefined;
    if (!sw || typeof sw.register !== 'function') {
      setPhase({ kind: 'failed', reason: 'This browser has no service workers, so three.js cannot be served locally; the owner page is not loaded from the network.' });
      return undefined;
    }
    sw.register(OWNER_PAGE_WORKER, { scope: OWNER_PAGE_SCOPE })
      .then(untilActive)
      .then(() => { if (live) setPhase({ kind: 'ready' }); })
      .catch(() => {
        if (live) setPhase({ kind: 'failed', reason: 'The local three.js worker could not start (superadmin only), so the owner page is not loaded.' });
      });
    return () => { live = false; };
  }, [hasWebgl]);

  // While the owner page is shown it is the whole page: the app behind it must
  // not keep a scrollbar, or the frame is narrower than the viewport.
  useEffect(() => {
    if (phase.kind === 'failed') return undefined;
    const root = document.documentElement;
    const before = { overflow: root.style.overflow, gutter: root.style.scrollbarGutter };
    root.style.overflow = 'hidden';
    root.style.scrollbarGutter = 'auto'; // index.css reserves a stable gutter on <html>
    return () => { root.style.overflow = before.overflow; root.style.scrollbarGutter = before.gutter; };
  }, [phase.kind]);

  if (phase.kind === 'failed') {
    return (
      <>
        <p role="status" className="text-dim">{phase.reason}</p>
        {fallback}
      </>
    );
  }
  // Portalled to <body>, so no app-shell ancestor can size the fixed box.
  return createPortal(
    <section
      aria-label="Owner presence world"
      style={{ position: 'fixed', inset: 0, zIndex: 'calc(var(--z-support) + 1)' as unknown as number, background: 'var(--bg)' }}
    >
      {phase.kind === 'ready'
        ? (
          <iframe
            ref={frameRef}
            onLoad={onFrameLoad}
            title="Owner presence world page"
            key={candidates[attempt]}
            src={candidates[attempt]}
            sandbox="allow-scripts allow-same-origin"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', border: 0 }}
          />
        )
        : <p role="status" className="text-dim" style={{ padding: 'var(--space-12)' }}>Loading the owner presence world…</p>}
      {onExit && (
        <button
          type="button"
          onClick={onExit}
          aria-keyshortcuts="Escape"
          title="Back to AI Core (Esc)"
          style={{
            position: 'absolute', right: 'var(--space-12)', bottom: 'var(--space-12)', zIndex: 1,
            minHeight: 32, padding: '0 var(--space-12)', borderRadius: 'var(--r-md)',
            border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)',
            fontSize: 'var(--fs-label)', cursor: 'pointer',
          }}
        >
          Back to AI Core
        </button>
      )}
    </section>,
    document.body,
  );
}

export default OwnerPageStage;
