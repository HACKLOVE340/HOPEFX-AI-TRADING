/**
 * hub/PresenceAnywhere.tsx — the presence, on every screen in the app.
 *
 * Owner request, 2026-09-07: the AI should be available on any page, able to
 * diagnose the page around it and act on it. Approved for production after
 * `presence.overlay` sat in the registry as `planned` pending that approval.
 *
 * ## It introduces no new visual language
 *
 * `PresenceCore` already draws the presence — canvas `aria-hidden`, everything
 * it expresses also written beside it. `presenceDock` already decides where a
 * floating element may sit. `pageContext` and `pageCapabilities` already decide
 * what it knows and may do. This composes them; it invents nothing, which is
 * why a whole-app overlay could be added without a redesign.
 *
 * ## The three rules it exists to keep
 *
 * **It never sits on what the operator is using.** `avoid` is passed to
 * `dockFor`, which returns a corner that collides with nothing — and when every
 * corner collides, says so instead of covering a form. One of those forms is
 * the order ticket.
 *
 * **It is never a keyboard trap.** No `aria-modal`, no focus capture. A
 * floating panel that swallows Tab makes every page behind it unusable for
 * anyone navigating by keyboard, on a platform where the page behind it places
 * trades.
 *
 * **Dismissal persists.** A presence that returns on the next route change was
 * delayed, not dismissed. It is stored, and storage that throws — Safari's
 * private mode does — is an unread dismissal rather than a page that fails to
 * render.
 *
 * ## The one thing dismissal does not silence
 *
 * An `alerting` presence still appears. Dismissing an assistant is not consent
 * to be uninformed about a kill switch, and §19's critical floor already holds
 * this rule on the notification path.
 *
 * ## Not on the AI Core page
 *
 * That plane already is the presence. Two of them on one screen is not twice
 * the presence; it is a bug that looks like a design decision.
 */

import type { FaceSignals } from './presenceSignals';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MessageSquare, X } from 'lucide-react';

import { PresenceCore } from './PresenceCore';
import { useSpeech } from './speechBus';
import type { Presence } from './presence';
import { describePage, type Landmark, type NavLike } from './pageContext';
import { pageCapabilities, type SurfaceEntry, type SurfaceState } from './pageCapabilities';
import { DISMISSED, dockFor } from './presenceDock';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';
import { liveRegions } from './a11yLiveRegion';
import type { Rect } from './spatial';

/** One key, so a stuck dismissal can be found and cleared. */
export const DISMISS_KEY = 'hopefx.presence.dismissed';

/**
 * The ring and the hit area come from `a11yFocus.ts`, not from here.
 *
 * They were declared in this file first, after both defects were found in it:
 * no focus ring at all, and a 22px dismiss control. Two files holding their own
 * copy is how the next component gets a third, so the definition moved to one
 * place and `hub_a11y_guard.test.ts` fails a second declaration of either.
 */

/** The plane that is already a presence. */
const OWNS_ITS_OWN_PRESENCE = '/ai-core';

function readDismissed(): boolean {
  try {
    return localStorage.getItem(DISMISS_KEY) === '1';
  } catch {
    // Site data blocked. An unread dismissal, never a thrown render.
    return false;
  }
}

function writeDismissed(value: boolean): void {
  try {
    if (value) localStorage.setItem(DISMISS_KEY, '1');
    else localStorage.removeItem(DISMISS_KEY);
  } catch {
    /* nothing to do: the preference simply does not survive the session */
  }
}

export interface PresenceAnywhereProps {
  pathname: string;
  nav: readonly NavLike[];
  surface: readonly SurfaceEntry[];
  presence: Presence;
  viewport: Rect;
  /** What the operator is interacting with, so the dock stays off it. */
  avoid?: readonly Rect[];
  landmarks?: readonly Landmark[];
  reducedMotion?: boolean;
  /** Set when the capability surface could not be loaded. "Nothing is exposed
   *  to me" and "I could not find out" are different sentences, and only one of
   *  them is true when the request failed. */
  surfaceReason?: string;
  /** The server response lifecycle; omitted only for direct, already-loaded callers. */
  surfaceState?: SurfaceState;
  /** Measured by hub/presenceSignals.ts; absent means nothing was measured. */
  faceSignals?: FaceSignals;
}

/* The panel's own geometry, kept here because this is the component that
   draws it. 360 was already the open width; the closed one was never declared
   and defaulted to the dock's orb, which is how a status sentence ended up
   wrapped into a 72px column. The heights are what the two states occupy, and
   they matter because the dock uses them to decide which corner is free. */
const OPEN_WIDTH = 360;
const CLOSED_WIDTH = 268;

/* Heights until the panel has been laid out once. They are a starting guess and
   nothing more: the panel's height depends on how long the status sentence for
   this page is, so a constant is wrong for most pages. Declaring 124 put the
   panel's anchor 124px off the bottom while 276px of it rendered, and 152px
   hung below the fold. The measured height replaces these on the first frame. */
const OPEN_HEIGHT_GUESS = 420;
/* Measured in Chromium at 1440x800 and 1440x1000: the collapsed panel renders
   329.8px tall at its 268px width. The old guess of 200 underplayed the real
   box by 130px, so the dock's pre-measurement frame chose corners for a panel
   a third smaller than the one that actually rendered — measured consequence:
   with the support chat open at 1440x800 the dock called top-right clear while
   the rendered panel covered ~200px of the chat. The guess exists only for the
   first frame before the ResizeObserver reports; it should not be a lie. */
const CLOSED_HEIGHT_GUESS = 330;

export function PresenceAnywhere(props: PresenceAnywhereProps): React.ReactElement | null {
  const { pathname, nav, surface, presence, viewport } = props;
  const surfaceState = props.surfaceState ?? 'visible';

  const speech = useSpeech();

  const [dismissed, setDismissed] = useState<boolean>(readDismissed);
  const [open, setOpen] = useState(false);

  const alerting = presence.state === 'alerting';

  const page = useMemo(
    () => describePage({ pathname, nav, landmarks: props.landmarks }),
    [pathname, nav, props.landmarks],
  );
  const caps = useMemo(
    () => pageCapabilities({ area: page.area, surface }),
    [page.area, surface],
  );
  // The size the panel will actually be, handed to the dock so it reserves the
  // box it draws rather than an orb it has not been since this component was
  // written. `dock.rect.width` is what the panel is laid out at, so a dock that
  // guesses small does not shrink the panel — it wraps it into a column.
  // Width is declared; height is measured. The panel's width is what the dock
  // hands back, so declaring it is the only way not to chase our own tail. Its
  // height then follows from how much text this page's status runs to, which
  // nothing here can know in advance — so read it off the element. Width does
  // not depend on height, so this settles in one frame rather than oscillating.
  const panelRef = useRef<HTMLElement | null>(null);
  const [measuredHeight, setMeasuredHeight] = useState<number | null>(null);
  useEffect(() => {
    const node = panelRef.current;
    if (node === null) return;
    const observer = new ResizeObserver(() => {
      const height = node.getBoundingClientRect().height;
      if (height > 0) setMeasuredHeight(height);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  // A state change that alters the content resets the measurement, so the
  // previous state's height is never used to place the new one.
  useEffect(() => setMeasuredHeight(null), [open]);

  const panelSize = useMemo(
    () => ({
      width: Math.min(open ? OPEN_WIDTH : CLOSED_WIDTH, viewport.width - 32),
      height: measuredHeight ?? (open ? OPEN_HEIGHT_GUESS : CLOSED_HEIGHT_GUESS),
    }),
    [open, viewport.width, measuredHeight],
  );

  const dock = useMemo(
    () =>
      dockFor({
        viewport,
        size: panelSize,
        avoid: props.avoid,
        // An alert overrides a dismissal, so the dock must not report hidden.
        state: dismissed && !alerting ? DISMISSED : 'active',
        reducedMotion: props.reducedMotion,
      }),
    [viewport, panelSize, props.avoid, dismissed, alerting, props.reducedMotion],
  );

  // The overlay owns the ASSERTIVE region only. Its `role="alert"` is what
  // §19's critical floor needs — a kill switch interrupts — and it is a
  // different level from the polite one `PresenceCore` holds, so the two do
  // not interleave. An earlier version of this component rendered a second
  // POLITE region beside PresenceCore's; the claim is what refuses that now.
  useEffect(() => {
    liveRegions.claim('assertive', 'PresenceAnywhere');
    return () => {
      liveRegions.release('assertive', 'PresenceAnywhere');
    };
  }, []);

  const close = useCallback(() => setOpen(false), []);

  /* When no corner was clear, the dock placed least-bad and something the
     operator is using sits on top of this panel's lower part (the support
     chat outranks it at z 1200 vs 40). The consumer move the dock's own
     contract promises — "shrink or step aside" — is to keep every
     interactive affordance inside the strip that survives: measured live at
     1440x800, the collapsed panel's only expander ("Ask about this page")
     rendered at the panel's bottom, underneath the chat — an operator could
     dismiss the assistant but not expand it. When occluded and collapsed,
     the expander renders in the header instead and the covered button is
     not rendered at all. Deliberately a rendering change only: the dock
     still computes against the full collapsed box, so the panel cannot
     oscillate clear/occluded by shrinking itself out of the overlap. */
  const occluded = dock.overlapping.length > 0;
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      // Escape closes the panel and does NOT dismiss: an accidental Escape
      // should not remove the assistant until the operator asks for it back.
      if (event.key === 'Escape') close();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, close]);

  if (pathname.startsWith(OWNS_ITS_OWN_PRESENCE)) return null;

  if (dismissed && !alerting) {
    return (
      <button
        type="button"
        onClick={() => {
          setDismissed(false);
          writeDismissed(false);
        }}
        className={`fixed bottom-4 right-4 z-40 rounded-full border border-white/15 bg-slate-900/90 px-3 text-xs text-[var(--text)] transition-colors hover:text-white cursor-pointer ${HIT_AREA} ${FOCUS_RING}`}
      >
        Show assistant
      </button>
    );
  }

  if (!dock.visible) return null;

  const problems = page.problems.length;
  const status = page.known
    ? `${page.label}. ${
        !page.inspected
          ? 'This page has not been inspected.'
          : problems > 0
            ? `${problems} ${problems === 1 ? 'problem' : 'problems'} on this page.`
            : 'Nothing wrong on this page.'
      }`
    : `I don't recognise this page (${page.path}).`;
  const surfaceMessage =
    props.surfaceReason ||
    (surfaceState === 'unloaded'
      ? 'The capability surface is still loading; availability is unknown.'
      : surfaceState === 'not-visible'
        ? 'The capability surface is not visible to this account.'
        : surfaceState === 'unknown'
          ? 'The capability surface is unavailable; availability is unknown.'
          : '');

  return (
    <section
      ref={panelRef}
      role="complementary"
      aria-label="HOPEFX AI assistant"
      data-corner={dock.corner}
      data-mode={dock.mode}
      style={{
        position: 'fixed',
        left: dock.rect.x,
        top: dock.rect.y,
        width: dock.rect.width,
        zIndex: 40,
        transition: dock.transition,
      }}
      className="rounded-2xl border border-white/10 bg-slate-950/90 p-3 text-[var(--text-strong)] shadow-xl backdrop-blur"
    >
      {/* The overlap disclosure is the panel's first line, collapsed included:
          a panel that sits on something the operator is using must say so at
          a glance — and from the panel's top, because that is the only part
          that survives a coverer with a higher z-order. Measured live at
          1440x800 with the support chat open: placed lower, the sentence
          rendered at y 297-369, underneath the very panel it discloses (the
          chat was the top element at the sentence's own centre). This
          sentence is also the only place the dock's report reaches the
          operator — dock.reason is computed but never rendered. */}
      {dock.overlapping.length > 0 && (
        <p className="mb-2 text-amber-300/80">
          I could not find a clear corner on this screen, so I may be covering something.
        </p>
      )}
      <div className="flex items-start gap-2">
        <PresenceCore
          presence={presence}
          size={open ? 72 : 56}
          // The head, talking, on whatever page you are on.
          //
          // Before this it was handed nothing but a `Presence`, so `mouthFor`
          // ran with `speaking=false` every frame and the mouth was painted
          // shut while the platform talked. `hub/speechBus` carries the real
          // utterance and the engine's own character index; null progress stays
          // null, because that is what makes the mouth hold a steady shape
          // rather than animate from a clock.
          utterance={speech.utterance}
          speechProgress={speech.progress}
          speaking={speech.speaking}
          // A head alone. §7's contextual transformation — the head becoming a
          // chart or a network — belongs on the AI Core plane, where a panel
          // beside it holds the real numbers. In a 56-pixel dock it would be an
          // unlabelled squiggle where a face should be.
          representation="core"
          // And a head big enough to read. The rings stay: they carry activity
          // and risk headroom, and dropping them would be a decoration removing
          // data. The head is scaled up inside them instead.
          headScale={2.2}
          refused={props.faceSignals?.refused ?? false}
          reactedWithinMs={props.faceSignals?.reactedWithinMs ?? null}
        />
        <div className="min-w-0 flex-1">
          {/* Assertive only for an alert. Everything else is polite, because a
              screen reader interrupted by "standing by" is a screen reader
              nobody leaves on. */}
          {/* PresenceCore already owns the polite live region and announces the
              presence's own reason. A second polite region here would announce
              on every navigation AND compete with it — a screen reader saying
              two things at once is one nobody leaves on. So the page line is
              plain text; the route change is already announced by the page's
              own heading.

              An ALERT is the exception and is assertive: §19's critical floor
              is that a kill switch interrupts. */}
          {alerting ? (
            <p role="alert" className="text-sm font-medium text-rose-200">
              {presence.reason}
            </p>
          ) : (
            <p className="text-xs text-[var(--text)]">{status}</p>
          )}
        </div>
        {occluded && !open && (
          <button
            type="button"
            aria-label="Open assistant"
            onClick={() => setOpen(true)}
            className={`rounded text-[var(--text-dim)] transition-colors hover:text-white cursor-pointer ${HIT_AREA} ${FOCUS_RING}`}
          >
            <MessageSquare size={14} aria-hidden="true" />
          </button>
        )}
        <button
          type="button"
          aria-label="Dismiss assistant"
          onClick={() => {
            setDismissed(true);
            writeDismissed(true);
            setOpen(false);
          }}
          className={`rounded text-[var(--text-dim)] transition-colors hover:text-white cursor-pointer ${HIT_AREA} ${FOCUS_RING}`}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>

      {!open && !occluded && (
        <button
          type="button"
          aria-label="Open assistant"
          onClick={() => setOpen(true)}
          className={`mt-2 flex w-full items-center justify-center gap-1 rounded-lg border border-white/10 px-2 text-xs text-[var(--text)] transition-colors hover:text-white cursor-pointer ${HIT_AREA} ${FOCUS_RING}`}
        >
          <MessageSquare size="1em" aria-hidden="true" /> Ask about this page
        </button>
      )}

      {open && (
        <div className="mt-3 space-y-3 text-xs">
          <div>
            <h3 className="mb-1 font-medium text-[var(--text-dim)]">What I can read here</h3>
            {surfaceState !== 'visible' || props.surfaceReason ? (
              <p className="text-amber-300/80">{surfaceMessage}</p>
            ) : caps.readable.length === 0 ? (
              <p className="text-[var(--text-dim)]">Nothing on this page is exposed to me.</p>
            ) : (
              <ul className="space-y-0.5">
                {caps.readable.map((entry) => (
                  <li key={entry.path} className="text-[var(--text)]">
                    {entry.summary || entry.path}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            {/* A separate heading, deliberately. One merged list would read as
                "the AI can do all of this", which is the misunderstanding
                pageCapabilities exists to prevent. */}
            <h3 className="mb-1 font-medium text-[var(--text-dim)]">What I can do here</h3>
            {surfaceState !== 'visible' ? (
              <p className="text-[var(--text-dim)]">Actions are unavailable until the capability surface is known.</p>
            ) : caps.requestable.length === 0 ? (
              <p className="text-[var(--text-dim)]">
                Nothing it can do here — this page is read only for me.
                {caps.unavailable.length > 0
                  ? ` ${caps.unavailable.length} action${caps.unavailable.length === 1 ? '' : 's'} exist and have no registered tool.`
                  : ''}
              </p>
            ) : (
              <ul className="space-y-0.5">
                {caps.requestable.map((entry) => (
                  <li key={entry.path} className="text-[var(--text)]">
                    {entry.summary || entry.path}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <button
            type="button"
            onClick={close}
            className={`rounded border border-white/10 px-2 text-[var(--text-dim)] transition-colors hover:text-white cursor-pointer ${HIT_AREA} ${FOCUS_RING}`}
          >
            Close
          </button>
        </div>
      )}
    </section>
  );
}
