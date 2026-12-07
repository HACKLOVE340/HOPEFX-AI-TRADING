/**
 * hub/PresenceStage.tsx — the plane.
 *
 * §1: "Begin with a clean interface centered on a professional advanced
 * holographic AI head or presence." §2: "Do not permanently display every
 * capability... the default interface remains clean."
 *
 * The first build of this put the presence inside the page chrome — sidebar,
 * header, seven tabs — which is the opposite of clean. This takes the whole
 * viewport: a plain dark plane, the core at its centre, nothing else until
 * something is asked for.
 *
 * ## What appears, appears because it was asked for
 *
 * Surfaces are placed by `hub/workspace.ts` and rendered here. The plane holds
 * none of its own: with an empty workspace there is a core and a sentence, and
 * that is the whole screen. §8's ordering — critical dominant, background quiet
 * — is the engine's decision; this reads `span` and lays out to it.
 *
 * ## Escape is always visible
 *
 * A full-screen surface with no way back is a trap. Escape closes it, and a
 * single control says so. Both are always present, never revealed on hover:
 * a way out that has to be discovered is not a way out.
 */

import React, { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Bot, Eye, Hand, Mic, Minimize2, Monitor, Send, Square, UserRound, Volume2, VolumeX, X } from 'lucide-react';

import { CommandCenter } from './presence/CommandCenter';
import { LayoutSwitch } from './presence/LayoutSwitch';
import type { PresenceLayout } from '../lib/presenceLayout';
import type { PlaneFacts } from './presence/panelField';
import { PresenceCore } from './PresenceCore';
import { PresenceReferenceCards } from './PresenceReferenceCards';
import { PresencePicture } from './PresencePicture';

// The live full-body figure is loaded on demand, so three.js stays out of the main bundle.
const LivePresence3D = lazy(() => import('./LivePresence3D'));
// The presence character (Rose, CC0 VRM; ADR 0066). The built-in figure above is its fallback.
const PresenceCharacter = lazy(() => import('./character/PresenceCharacter'));
// The moving background behind the presence. Also lazy, for the same reason.
const AIHubThreeScene = lazy(() => import('./AIHubThreeScene'));
import { useRovingFocus } from './useRovingFocus';
import { sceneFrom, type Measurement } from './sceneFrom';
import { appendPoint, pointingAt, recogniseGesture, type TrackPoint } from './gestures';
import { useHandGestures } from './useHandGestures';
import { useFrameBudget } from './useFrameBudget';
import type { SceneGraph } from './sceneGraph';
import type { Presence, PresenceChannels } from './presence';
import type { Surface } from './workspace';
import { place, type LayoutName } from './layout';
import { ASK_DOCK_LANE, releaseLane, reserveLane } from './floatingLanes';
import { positionOf, type Layer, type Position } from './spatial';
import { selectRenderer, singleProjection, type Projection, type Representation } from './projection';
import { SurfaceView } from './SurfaceView';
import { useViewportWidth } from './useViewportWidth';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';
import { motionFor } from './a11yMotion';
import { describePanel } from './panelSchema';
import { geometryFor } from './layoutStrategy';
import { CognitiveStream } from './cognitiveStream';
import { selectSource } from './visionSource';
import { usePresenceSignals } from './presenceSignals';
import { useDisplays } from './useDisplays';
import { assignSurfacesToScreens, describeDisplays } from './displays';
import { PRESENTATION_FORMS, PRESENTATION_FORM_LABEL, registerFor, type PresentationForm } from './presentationForm';

const C = {
  void: '#070c16',
  hull: 'rgba(14,23,40,.82)',
  edge: '#1e2d47',
  edge2: '#2b3d5c',
  text: 'var(--text)',
  dim: '#a7b5c9',
  quiet: '#70809a',
  core: 'var(--link)',
  bad: 'var(--failed)',
} as const;

const label: React.CSSProperties = {
  fontSize: 'var(--fs-micro)',
  fontWeight: 800,
  letterSpacing: '.14em',
  textTransform: 'uppercase',
  color: C.quiet,
};

const control: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 'var(--space-7)',
  minHeight: 42,
  padding: '0 14px',
  borderRadius: 9,
  border: `1px solid ${C.edge2}`,
  background: 'linear-gradient(160deg, rgba(24,40,66,.9), rgba(18,30,51,.9))',
  color: C.text,
  fontSize: 'var(--fs-body)',
  fontWeight: 700,
  letterSpacing: '.04em',
  cursor: 'pointer',
};

export interface PresenceStageProps {
  presence: Presence;
  /** Per-channel evidence levels for the picture's life layer (ADR 0049). */
  channels?: PresenceChannels;
  surfaces: readonly Surface[];
  /**
   * Which composition the plane wears while nothing is open.
   *
   * `stage` is the owner's face of the presence (ADR 0045, 2026-11-06): the
   * approved artwork when the caller can navigate, otherwise the core and its
   * suggestion cards. The drawn head exists only outside this composition —
   * the artwork *is* the figure, so the core draws nothing over it.
   * `command_center` — the figure in the chamber ringed by the ambient panel
   * field — held this seat from 2026-11-03 to 2026-11-06 and was reversed by
   * the owner: the panel stack was not the approved picture, and it is not to
   * be the default face again without a new owner decision.
   */
  composition?: 'stage' | 'command_center';
  /** What the hosting page measured, for the ambient field's statuses. */
  planeFacts?: PlaneFacts;
  /**
   * The operator's layout choice (stage or command center). When
   * `onLayoutChange` is given the stage draws the switch; the hosting page
   * owns persistence and the deep link.
   */
  presenceLayout?: PresenceLayout;
  onLayoutChange?: (layout: PresenceLayout) => void;
  focusedId: string | null;
  listening: boolean;
  /** performance.now() when the recogniser last heard words this turn, or null (Gate B item e). */
  lastHeardAt?: number | null;
  muted: boolean;
  sttSupported: boolean;
  microphoneStatus?: string;
  transcript: readonly { who: 'ai' | 'user'; text: string; at: number; interrupted?: boolean }[];
  /**
   * How the plane is arranged (§8). The stage does not choose it — the panel
   * does, from what was said or from what is on the plane — so that the same
   * decision is not made in two places with two different answers.
   */
  layout: LayoutName;
  /**
   * Surface ids the AI is talking about right now (§9 target highlighting,
   * §10 "what is being explained receives visual focus").
   *
   * Separate from `focusedId`, which is what the OPERATOR selected. Merging
   * them would make the AI mentioning a panel look like the operator having
   * chosen it, and closing the "focused" panel would then behave differently
   * depending on who was speaking.
   */
  spokenAbout?: readonly string[];
  /** §9 breadcrumbs: where the operator has drilled to. Root first. */
  trail?: readonly Layer[];
  onBreadcrumb?: (index: number) => void;
  /**
   * Measured positions of the rendered panels, reported upward (§9 coordinate
   * and viewport awareness).
   *
   * Measured, never derived from the grid the layout engine asked for: that
   * would be wrong the moment anything wrapped, scrolled, or folded into the
   * background stack, and wrong in the direction that has the AI pointing an
   * operator at the wrong corner of their own screen.
   */
  onPositions?: (positions: Record<string, Position>) => void;
  /**
   * The measured scene (§9), from the same pass that produces `onPositions`.
   *
   * Separate from `onPositions` because the two answer different questions and
   * one of them was being thrown away: `positionOf` reduces a rectangle to
   * which ninth of the screen it is in, which cannot answer "the panel to the
   * left of that one". The rectangles were already being read; until this,
   * nothing kept them, and `sceneGraph.ts` had no producer at all.
   */
  onScene?: (scene: SceneGraph) => void;
  /**
   * §6: which register the AI is speaking in. Named on screen, always.
   *
   * A mode that changes how much scaffolding goes round a number, without
   * saying which mode is in force, leaves an operator unable to tell whether
   * "you have used most of your room" is the whole story.
   */
  modeName?: string;
  accent?: string;
  presentationForm?: PresentationForm;
  onPresentationForm?: (form: PresentationForm) => void;
  /** §7 lip sync — a real character index or playback position, or null. */
  utterance?: string;
  speechProgress?: number | null;
  speaking?: boolean;
  /** §7: how many projections there are, where, and how large. */
  projections?: readonly Projection[];
  /** §7: what shape the presence takes for what is being discussed. */
  representation?: Representation;
  onCommand: (phrase: string) => void;
  onTalk: () => void;
  onStop: () => void;
  onToggleMute: () => void;
  onCloseSurface: (id: string) => void;
  onPinSurface: (id: string) => void;
  /** §21 drill-down: a mark inside a panel was clicked. */
  onDrillSurface?: (surface: Surface, label: string) => void;
  /** Opens one of the reference scene's named destinations. */
  onOpenPath?: (path: string) => void;
  /** Measured operator AI budget, shown only when the server returned it. */
  aiBudget?: { headroomUsd: number; ceilingUsd: number } | null;
  onExit: () => void;
}

export const PresenceStage: React.FC<PresenceStageProps> = ({
  presence, channels, surfaces, focusedId, listening, lastHeardAt = null, muted, sttSupported, microphoneStatus, transcript, layout, spokenAbout = [],
  composition = 'stage', planeFacts, presenceLayout, onLayoutChange,
  trail = [], onBreadcrumb, onPositions, modeName, accent, presentationForm = 'robot', onPresentationForm,
  utterance = '', speechProgress = null, speaking = false, onScene,
  projections, representation = 'core',
  onCommand, onTalk, onStop, onToggleMute, onCloseSurface, onPinSurface, onDrillSurface, onOpenPath, aiBudget, onExit,
}) => {
  const [typed, setTyped] = useState('');
  // The artwork composition has no permanent Ask bar — the print's bottom band
  // is the invitation ("SUMMON ANY WORKSPACE"), and summoning it opens this
  // overlay. Escape or sending closes it again.
  const [summonOpen, setSummonOpen] = useState(false);
  // Where the figure looks while a reference card is open. Null when none is.
  const [cardGaze, setCardGaze] = useState<{ x: number; y: number } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const planeRef = useRef<HTMLDivElement>(null);
  const exitRef = useRef<HTMLButtonElement>(null);

  // The stage is a full-screen takeover. Move focus into it on entry and return
  // focus to the invoking control on exit, rather than leaving keyboard users on
  // a hidden sidebar/tab underneath the overlay.
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const frame = window.requestAnimationFrame(() => exitRef.current?.focus());
    return () => {
      window.cancelAnimationFrame(frame);
      previous?.focus();
    };
  }, []);

  // Escape leaves. A full-screen surface with no way out is a trap, and the
  // keyboard route matters more than the button for anyone not using a mouse.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      const target = e.target instanceof HTMLElement ? e.target : null;
      if (target?.closest('[role="dialog"]') || target?.matches('input, textarea, select')) return;
      onExit();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onExit]);

  const submit = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault();
      const phrase = typed.trim();
      if (!phrase) return;
      onCommand(phrase);
      setTyped('');
    },
    [typed, onCommand],
  );

  const lastFew = useMemo(() => {
    const cognitive = new CognitiveStream({ limit: 200 });
    return transcript
      .map((line) => {
        if (line.who !== 'ai') return line;
        cognitive.step({ say: line.text });
        const operator = cognitive.forOperator();
        return { ...line, text: operator.lines[operator.lines.length - 1] ?? 'Working.' };
      })
      .slice(-3);
  }, [transcript]);

  // Measured, not assumed. A three-of-twelve panel is ninety pixels wide on a
  // phone: it renders, it passes a screenshot test, and nobody can read it.
  const width = useViewportWidth();
  // Refusal / reaction measurements for the face (GET /api/ai/presence/signals).
  // The stage renders only inside the Super Admin's AI Core tab.
  const face = usePresenceSignals(true);
  const reducedMotion = usePrefersReducedMotion();

  // §7 projections. The first one drives the main presence; a split adds the
  // rest as smaller companions beside it.
  const shownProjections = projections && projections.length > 0 ? projections : singleProjection();
  const primary = shownProjections[0] ?? singleProjection()[0]!;
  const anchor = primary.anchor;
  const scale = primary.scale;
  // Focus moved by a gesture. Held here rather than pushed up so the stage
  // works standalone; a parent that owns focus is followed the moment it
  // changes `focusedId`.
  const [gestureFocus, setGestureFocus] = useState<string | null>(null);
  useEffect(() => {
    setGestureFocus(null);
  }, [focusedId]);
  /**
   * The one focus the plane draws itself around.
   *
   * Everything that asks "which surface is focused" reads THIS, layout
   * included. Leaving `place()` on the raw prop gave the plane two notions of
   * focus at once: a focus layout went on enlarging the panel the operator had
   * selected while outlining the one they had just swiped to.
   */
  const shownFocus = gestureFocus ?? focusedId;
  const attentionId = spokenAbout[0] ?? shownFocus;

  const placements = useMemo(() => {
    const placed = place(surfaces, {
      layout,
      focusedId: shownFocus,
      viewport: { width },
      collapseBackground: true,
    });
    const geometry = geometryFor(
      placed.map(({ surface, span }) => ({ id: surface.id, span, priority: surface.priority })),
      { viewport: { width } },
    );
    const byId = new Map(geometry.map((item) => [item.id, item]));
    return placed.map((item) => {
      const geometryItem = byId.get(item.surface.id);
      return {
        ...item,
        span: geometryItem?.span ?? item.span,
        strategy: geometryItem?.strategy ?? 'grid',
        descriptor: describePanel(
          { kind: item.surface.kind, intent: item.surface.meaning, data: item.surface.data },
          { reducedMotion },
        ),
      };
    });
  }, [surfaces, layout, shownFocus, width, reducedMotion]);
  const visible = placements.filter((p) => p.visible);
  const shown = visible.filter((p) => !p.collapsed);
  const stacked = visible.filter((p) => p.collapsed);
  const hidden = placements.length - visible.length;
  const hasSurfaces = visible.length > 0;
  // The default Presence tab is the owner-approved 16:9 HOPEFX scene. Keep
  // the older procedural plane available for standalone tests and callers that
  // do not provide navigation, but never stack both visual systems in the app.
  const referenceArtwork = composition === 'stage' && !hasSurfaces && Boolean(onOpenPath);
  // The approved composition owns the idle plane, including the space the
  // reference artwork used to take: two idles at once is not a composition.
  const commandCenterShown = composition === 'command_center' && !hasSurfaces;
  // The ask bar renders whenever the artwork owns the plane and the operator
  // has summoned it, or whenever the surfaces view owns the plane at all.
  const askDockOpen = !referenceArtwork || summonOpen;
  const askFormRef = useRef<HTMLFormElement | null>(null);

  // The dock claims the strip it occupies, so the persistent floating
  // controls — the support launcher, the ⌘K hint — yield instead of landing
  // on it. Measured in Chromium at 1440x781 before this claim existed: the
  // launcher parked at its default bottom of 20 covered 58 of the Screen
  // button's 92 pixels (its z-index of 1200 took the clicks), and the ⌘K
  // hint covered the Ask label and the first 70px of the input. A strip
  // cannot dodge, so it claims; everything that can dodge, avoids — the same
  // registry the presence panel already reads its avoid-list from.
  useEffect(() => {
    if (!askDockOpen) {
      releaseLane(ASK_DOCK_LANE);
      return;
    }
    const el = askFormRef.current;
    if (!el) return;
    const publish = () => {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        reserveLane(ASK_DOCK_LANE, { x: r.x, y: r.y, width: r.width, height: r.height });
      }
    };
    publish();
    window.addEventListener('resize', publish);
    // The strip's height changes when a status line wraps into it; jsdom
    // suites without a stub have no ResizeObserver, and the mount publish
    // already covers them.
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(publish);
    ro?.observe(el);
    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', publish);
      releaseLane(ASK_DOCK_LANE);
    };
  }, [askDockOpen]);

  // Multi-display permission is requested only by an operator action. Once
  // measured, secondary surfaces render through React portals into real popup
  // windows positioned on the measured secondary screens. React state remains
  // owned by this stage, so callbacks and live updates stay one coherent tree.
  const { snapshot: displaySnapshot, request: requestDisplays } = useDisplays();
  const [displayWindows, setDisplayWindows] = useState<Record<string, Window>>({});
  const displayWindowsRef = useRef<Record<string, Window>>({});
  const [displayReason, setDisplayReason] = useState('');

  useEffect(() => {
    displayWindowsRef.current = displayWindows;
  }, [displayWindows]);

  const displayPlan = useMemo(
    () =>
      assignSurfacesToScreens(
        shown.map(({ surface }) => ({ id: surface.id, priority: surface.priority })),
        displaySnapshot,
      ),
    [shown, displaySnapshot],
  );

  const offloadedIds = useMemo(() => {
    const ids = new Set<string>();
    for (const [screenLabel, popup] of Object.entries(displayWindows)) {
      if (popup.closed) continue;
      for (const id of displayPlan.byScreen[screenLabel] ?? []) ids.add(id);
    }
    return ids;
  }, [displayWindows, displayPlan]);

  const mainShown = shown.filter(({ surface }) => !offloadedIds.has(surface.id));
  const spreadActive = Object.values(displayWindows).some((popup) => !popup.closed);

  const gatherDisplays = useCallback(() => {
    for (const popup of Object.values(displayWindowsRef.current)) {
      if (!popup.closed) popup.close();
    }
    displayWindowsRef.current = {};
    setDisplayWindows({});
    setDisplayReason('All surfaces are back on the primary display.');
  }, []);

  const detectDisplays = useCallback(async () => {
    const next = await requestDisplays();
    setDisplayReason(describeDisplays(next));
  }, [requestDisplays]);

  const spreadDisplays = useCallback(() => {
    if (displaySnapshot.state !== 'measured' || displaySnapshot.screens.length <= 1) {
      setDisplayReason(describeDisplays(displaySnapshot));
      return;
    }
    if (shown.length === 0) {
      setDisplayReason('Open at least one workspace surface before spreading the plane.');
      return;
    }

    const primary =
      displaySnapshot.screens.find((screen) => screen.isPrimary) ?? displaySnapshot.screens[0]!;
    const opened: Record<string, Window> = {};
    let blocked = 0;

    displaySnapshot.screens.forEach((screen, index) => {
      if (screen.label === primary.label) return;
      const assigned = displayPlan.byScreen[screen.label] ?? [];
      if (assigned.length === 0) return;

      const safeLabel = screen.label.replace(/[^a-z0-9_-]+/gi, '-').slice(0, 32);
      const name = 'hopefx-display-' + index + '-' + safeLabel;
      const features =
        'popup=yes,left=' + screen.left +
        ',top=' + screen.top +
        ',width=' + Math.max(320, screen.width) +
        ',height=' + Math.max(240, screen.height);
      const popup = window.open('', name, features);
      if (!popup) {
        blocked += 1;
        return;
      }

      popup.document.title = 'HOPEFX · ' + screen.label;
      popup.document.documentElement.style.background = C.void;
      popup.document.body.style.margin = '0';
      popup.document.body.style.background = C.void;
      popup.document.body.style.color = C.text;
      popup.document.body.setAttribute('data-hopefx-display', screen.label);

      if (!popup.document.head.querySelector('[data-hopefx-shared-style]')) {
        document.querySelectorAll('link[rel="stylesheet"], style').forEach((node) => {
          const clone = node.cloneNode(true) as Element;
          clone.setAttribute('data-hopefx-shared-style', 'true');
          popup.document.head.appendChild(clone);
        });
      }

      opened[screen.label] = popup;
    });

    if (Object.keys(opened).length === 0) {
      setDisplayReason(
        blocked > 0
          ? 'The browser blocked the secondary display window. Allow popups for this app, then try again.'
          : 'There are no secondary surfaces to place on another display.',
      );
      return;
    }

    displayWindowsRef.current = opened;
    setDisplayWindows(opened);
    setDisplayReason(
      blocked > 0
        ? 'Spread to ' + Object.keys(opened).length + ' secondary display window(s); ' + blocked + ' popup(s) were blocked.'
        : displayPlan.reason,
    );
  }, [displaySnapshot, displayPlan, shown.length]);

  // Closing a satellite manually must put its surfaces back here.
  useEffect(() => {
    if (!spreadActive) return;
    const timer = window.setInterval(() => {
      setDisplayWindows((current) => {
        const alive = Object.fromEntries(Object.entries(current).filter(([, popup]) => !popup.closed));
        return Object.keys(alive).length === Object.keys(current).length ? current : alive;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [spreadActive]);

  useEffect(
    () => () => {
      for (const popup of Object.values(displayWindowsRef.current)) {
        if (!popup.closed) popup.close();
      }
      displayWindowsRef.current = {};
    },
    [],
  );

  /**
   * §18's pointer half, given the caller it never had.
   *
   * `recogniseGesture` and `pointingAt` were written in Phase E2 and imported
   * by nothing outside their own tests — the dead control this file's own
   * docstring warns about, on the input side. `pointingAt` could not have been
   * wired then: the scene graph had no producer until `sceneFrom` landed here.
   *
   * **Only reversible actions are bound.** `gestures.ts` says a wrongly
   * recognised swipe moves a panel somebody was reading, so a swipe changes
   * FOCUS — reversible, and already reachable by clicking — and a long press
   * pins, which is a toggle with a button beside it. Nothing here closes a
   * panel, leaves the plane, or touches an order.
   */
  const sceneRef = useRef<SceneGraph | null>(null);
  const track = useRef<TrackPoint[] | null>(null);
  const trackStart = useRef(0);

  const onPlanePointerDown = useCallback((event: React.PointerEvent) => {
    trackStart.current = performance.now();
    track.current = [{ x: event.clientX, y: event.clientY, t: 0 }];
  }, []);

  const onPlanePointerMove = useCallback((event: React.PointerEvent) => {
    if (track.current === null) return;
    // Bounded. A pointer held down emits a move per frame, and `appendPoint`
    // is where the ceiling lives because that is where the recogniser says
    // what it actually reads.
    appendPoint(track.current, {
      x: event.clientX,
      y: event.clientY,
      t: performance.now() - trackStart.current,
    });
  }, []);

  /**
   * What a completed track means. Extracted so the CAMERA and the POINTER go
   * through the same rule rather than two that would eventually disagree —
   * `handGestureSource.ts` makes the same argument about its own thresholds.
   */
  const applyGesture = useCallback(
    (points: readonly TrackPoint[]) => {
      const gesture = recogniseGesture(points);
      // Null is the common case and the safe one: a movement that is not
      // clearly anything does nothing at all.
      if (gesture === null) return;
      const scene = sceneRef.current;
      if (scene === null) return;

      const first = points[0]!;
      if (gesture === 'long_press') {
        const under = pointingAt(scene, first.x, first.y);
        if (under !== null) onPinSurface(under);
        return;
      }

      const anchor = shownFocus ?? pointingAt(scene, first.x, first.y);
      if (anchor === null || !scene.ids().includes(anchor)) return;
      const direction =
        gesture === 'swipe_left'
          ? 'left'
          : gesture === 'swipe_right'
            ? 'right'
            : gesture === 'swipe_up'
              ? 'above'
              : 'below';
      const next = scene.neighbour(anchor, direction);
      // Never wraps. `resolveReference` holds the same rule: a reference that
      // wrapped would move an operator's attention to the far side of the
      // plane, which is the opposite of what they asked for.
      if (next !== null) setGestureFocus(next);
    },
    [onPinSurface, shownFocus],
  );

  const onGesture = useCallback(
    (event: React.PointerEvent) => {
      const points = track.current;
      track.current = null;
      if (points === null) return;
      appendPoint(points, { x: event.clientX, y: event.clientY, t: performance.now() - trackStart.current });
      applyGesture(points);
    },
    [applyGesture],
  );

  /**
   * §18 camera gestures. **Off by default** — owner's decision, 2026-09-09.
   *
   * A trading console that opened a webcam because a page loaded would be
   * watching an operator who never asked. `useHandGestures` opens nothing while
   * this is false, and releases every camera track the moment it goes back.
   */
  const [handsOn, setHandsOn] = useState(false);
  const openHandsCamera = useCallback(async (): Promise<MediaStream> => {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true });
    const selected = selectSource('camera', { consent: { camera: true, screen: false } });
    if (!selected.allowed) {
      for (const track of stream.getTracks()) track.stop();
      throw new Error(selected.reason || 'camera selection was refused');
    }
    return stream;
  }, []);
  const hands = useHandGestures({ enabled: handsOn, onTrack: applyGesture, openCamera: openHandsCamera });

  const [screenOn, setScreenOn] = useState(false);
  const [screenReason, setScreenReason] = useState('');
  const screenStreamRef = useRef<MediaStream | null>(null);
  const screenVideoRef = useRef<HTMLVideoElement | null>(null);

  const stopScreenShare = useCallback(() => {
    selectSource('none', { consent: { camera: false, screen: false } });
    const stream = screenStreamRef.current;
    screenStreamRef.current = null;
    if (stream) for (const track of stream.getTracks()) track.stop();
    if (screenVideoRef.current) screenVideoRef.current.srcObject = null;
    setScreenOn(false);
  }, []);

  const toggleScreenShare = useCallback(async () => {
    if (screenOn) {
      stopScreenShare();
      setScreenReason('');
      return;
    }
    const media = navigator.mediaDevices as MediaDevices & {
      getDisplayMedia?: (constraints?: { video?: boolean; audio?: boolean }) => Promise<MediaStream>;
    };
    if (!media?.getDisplayMedia) {
      setScreenReason('This browser does not expose screen capture.');
      return;
    }
    try {
      const stream = await media.getDisplayMedia({ video: true, audio: false });
      const selected = selectSource('screen', { consent: { camera: false, screen: true } });
      if (!selected.allowed) {
        for (const track of stream.getTracks()) track.stop();
        setScreenReason(selected.reason);
        return;
      }
      screenStreamRef.current = stream;
      if (screenVideoRef.current) {
        screenVideoRef.current.srcObject = stream;
        // The preview is the operator's own just-granted capture, but a refused
        // play() fires no error event — the rejected promise is the only signal
        // the stage will ever get, so it is shown, not swallowed.
        void screenVideoRef.current.play().catch((err: unknown) => {
          setScreenReason(`Screen preview refused to play (${err instanceof DOMException ? err.name : String(err)}).`);
        });
      }
      for (const track of stream.getTracks()) {
        track.addEventListener?.('ended', stopScreenShare, { once: true });
      }
      setScreenReason('');
      setScreenOn(true);
    } catch {
      setScreenReason('Screen capture was not granted.');
      setScreenOn(false);
    }
  }, [screenOn, stopScreenShare]);

  useEffect(() => {
    if (!screenOn || !screenVideoRef.current || !screenStreamRef.current) return;
    screenVideoRef.current.srcObject = screenStreamRef.current;
    void screenVideoRef.current.play().catch((err: unknown) => {
      setScreenReason(`Screen preview refused to play (${err instanceof DOMException ? err.name : String(err)}).`);
    });
  }, [screenOn]);

  useEffect(
    () => () => {
      const stream = screenStreamRef.current;
      screenStreamRef.current = null;
      if (stream) for (const track of stream.getTracks()) track.stop();
    },
    [],
  );

  /**
   * §26. What the machine can currently afford, measured rather than assumed.
   *
   * The plane is the heaviest thing this app draws — a canvas presence, a grid
   * of live panels, and a projection layer. `nextFidelity` has decided how much
   * of that to draw since Phase D1 and, until this call, was asked by nobody.
   *
   * Reduced motion is passed straight through rather than applied here:
   * `nextFidelity` owns the rule that it is a cap and not one input among
   * several, and applying it twice in two places is how the two come to
   * disagree.
   */
  const budget = useFrameBudget({ reducedMotion });
  // §27: the operator's preference and the measured fidelity are decided in one
  // place, the lower of the two. Before this, the stage read fidelity alone and
  // an operator who prefers reduced motion still got motion in the children.
  const motion = motionFor({ prefersReduced: reducedMotion, fidelity: budget.fidelity });

  // The collapsed stack is a horizontal toolbar: one tab stop, arrows within.
  // Declaring the axis matters here — the plane scrolls vertically behind it,
  // and swallowing ArrowUp would stop that scroll from a focused chip.
  const stackKeys = useRovingFocus(
    stacked.map(({ surface }) => surface.id),
    { orientation: 'horizontal' },
  );

  /**
   * Measure where the panels ended up.
   *
   * After paint, and again whenever the plane changes shape. A rect read before
   * layout is zero, and `positionOf` returns null for a zero rect rather than
   * calling it "top left" — so a too-early measurement produces no claim rather
   * than a wrong one.
   */
  useEffect(() => {
    // Always measured, even when nobody asked for the reports. §18's gestures
    // resolve through `sceneRef`, so a plane that only measured for an
    // interested parent would answer "what am I pointing at" with nothing on
    // every screen that did not happen to pass `onScene`.
    const measure = () => {
      const root = planeRef.current;
      if (!root) return;
      const viewport = root.getBoundingClientRect();
      const found: Record<string, Position> = {};
      // Document order is paint order, which is what `sceneFrom` turns into z.
      const measurements: Measurement[] = [];
      for (const el of Array.from(root.querySelectorAll('[data-surface-id]'))) {
        const id = el.getAttribute('data-surface-id');
        if (!id) continue;
        const rect = el.getBoundingClientRect();
        const position = positionOf(rect, viewport);
        if (position) found[id] = position;
        // Kept in viewport coordinates, the same frame of reference the
        // rectangles were measured in. Converting to plane-relative here would
        // put two coordinate systems in one scene the first time the plane
        // scrolls.
        measurements.push({ id, rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height } });
      }
      sceneRef.current = sceneFrom(measurements);
      onPositions?.(found);
      // No containment is declared: these are grid siblings. `sceneFrom`
      // refuses to infer it, and this is the caller that would have been
      // tempted to.
      onScene?.(sceneRef.current);
    };
    const frame = requestAnimationFrame(measure);
    window.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('resize', measure);
      window.removeEventListener('scroll', measure, true);
    };
  }, [onPositions, onScene, surfaces, layout, width, attentionId]);

  // Three.js is fetched only where WebGL exists. Without it the 2D core draws alone.
  // The 3D presence needs WebGL. selectRenderer is the one place that decides,
  // so the stage and the renderer registry cannot disagree.
  const [threeDReady] = useState(() => !selectRenderer('webgl').fellBack);
  const presenceCore = (
    <PresenceCore
      presence={presence}
      refused={face.refused}
      reactedWithinMs={face.reactedWithinMs}
      lastHeardAt={lastHeardAt}
      // The stage passed no `micOpen`, so PresenceCore's default `false`
      // overrode the listening state and the `listening` face could not show.
      micOpen={listening}
      // Defect 6 (AI_PRESENCE_ACTUAL.md): `mimicking` needs `visionLive` —
      // frames actually arriving — and the stage knew its camera state but
      // never passed it, so the mode could never fire. The hand detector's
      // status is `measured` only when it is receiving frames
      // (`HandDetector.receiving`), which is the per-frame measurement the
      // face needs; before that it is a state an operator is in, not a
      // claim that the camera is live.
      visionLive={hands.status.state === 'measured'}
      // §26. The heaviest thing on this screen is the animated canvas, so
      // it is the first thing the frame budget takes away. Anything below
      // full fidelity stops it — the presence still draws, it stops
      // moving, which is what "pause or reduce animation under load"
      // asks for. `nextFidelity` has already folded the reduced-motion
      // preference in, so it is not re-applied here.
      reducedMotion={motion.level !== 'full'}
      size={Math.round((hasSurfaces ? 220 : 300) * scale)}
      representation={representation}
      utterance={utterance}
      speechProgress={speechProgress}
      speaking={speaking}
      // §7: the head turns toward the panel being discussed. Measured
      // here, from the DOM, so an unlaid-out panel yields null and the
      // head faces forward rather than pointing at the origin.
      targetRect={(() => {
        const id = spokenAbout[0];
        if (!id || !planeRef.current) return null;
        const el = planeRef.current.querySelector(`[data-surface-id="${id}"]`);
        return el ? el.getBoundingClientRect() : null;
      })()}
    />
  );

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="AI presence"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 60,
        display: 'grid',
        gridTemplateRows: referenceArtwork ? '1fr' : 'auto 1fr auto',
        background: `
          radial-gradient(120% 80% at 50% 32%, rgba(115,167,255,.11), transparent 62%),
          radial-gradient(90% 60% at 50% 100%, rgba(66,211,146,.045), transparent 70%),
          ${C.void}`,
        color: C.text,
        overflow: 'hidden',
      }}
    >
      {/* Scanline. The one piece of pure atmosphere, kept faint enough that it
          never competes with a number. Preserves the existing hologram stage's
          texture (index.css:231) rather than inventing a new one. */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          inset: 0,
          pointerEvents: 'none',
          background: 'repeating-linear-gradient(0deg, rgba(255,255,255,.028) 0 1px, transparent 1px 3px)',
        }}
      />

      {/* Edge rail — identity and link state, pushed to the border so the middle
          stays quiet. */}
      {!referenceArtwork && <header
        style={{
          position: 'relative',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-14)',
          padding: '13px 18px',
          borderBottom: `1px solid ${C.edge}`,
          background: 'linear-gradient(180deg, rgba(16,26,44,.6), transparent)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', minWidth: 0 }}>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 800, letterSpacing: '.15em' }}>HOPEFX</span>
          {trail.length > 1 && (
            // §9 layer navigation. Rendered only when there is somewhere to go
            // back to — a breadcrumb trail of one is a label.
            <nav aria-label="Breadcrumbs" style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-5)', minWidth: 0 }}>
              {trail.map((layer, i) => (
                <React.Fragment key={`${layer.surfaceId ?? 'root'}-${i}`}>
                  {i > 0 && <span aria-hidden style={{ ...label, color: C.edge2 }}>/</span>}
                  <button
                    type="button"
                    onClick={() => onBreadcrumb?.(i)}
                    aria-current={i === trail.length - 1 ? 'page' : undefined}
                    style={{
                      border: 'none',
                      background: 'none',
                      padding: 0,
                      cursor: 'pointer',
                      fontSize: 'var(--fs-label)',
                      color: i === trail.length - 1 ? C.text : C.quiet,
                      fontWeight: i === trail.length - 1 ? 700 : 500,
                      maxWidth: 160,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {layer.label}
                  </button>
                </React.Fragment>
              ))}
            </nav>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-14)' }}>
          {modeName && (
            <span style={{ ...label, color: accent ?? C.quiet }}>
              <span>{modeName}</span>
              <span aria-hidden="true"> · {registerFor(presentationForm)}</span>
            </span>
          )}
          <div role="group" aria-label="AI presentation form" style={{ display: 'flex', gap: 'var(--space-4)', alignItems: 'center' }}>
            {PRESENTATION_FORMS.map((form) => {
              const Icon = form === 'robot' ? Bot : form === 'human' ? UserRound : Eye;
              return <button key={form} type="button" aria-label={PRESENTATION_FORM_LABEL[form]} aria-pressed={presentationForm === form} title={`${PRESENTATION_FORM_LABEL[form]} — same evidence, different register`} onClick={() => onPresentationForm?.(form)} style={{ ...control, minHeight: 32, padding: '0 8px', borderColor: presentationForm === form ? (accent ?? C.core) : C.edge2, background: presentationForm === form ? 'rgba(115,167,255,.14)' : 'transparent' }}><Icon size={13} aria-hidden /> <span style={{ display: 'none' }}>{PRESENTATION_FORM_LABEL[form]}</span></button>;
            })}
          </div>
          <span style={label}>
            {surfaces.length ? `${layout.replace('_', ' ')} · ${surfaces.length} on the plane` : 'clear'}
            {hidden > 0 && ` · ${hidden} hidden`}
          </span>
          {budget.fidelity !== 'full' && (
            // §26 with §22's honesty and §27's rule about colour: a plane that
            // degrades silently teaches an operator that the screen is just
            // slow. The level is a word, the cause is in the title, and both
            // are text rather than a dimmed animation nobody can name.
            <span
              title={budget.reason}
              style={{ ...label, color: C.bad }}
            >
              {`${budget.fidelity} fidelity`}
            </span>
          )}
          {onLayoutChange && (
            <LayoutSwitch layout={presenceLayout ?? 'stage'} onChange={onLayoutChange} />
          )}
          <button
            type="button"
            ref={exitRef}
            onClick={onExit}
            style={{ ...control, minHeight: 34, padding: '0 11px', fontSize: 'var(--fs-label)'}}
          >
            <Minimize2 size={12} aria-hidden /> Exit <kbd style={{ ...label, marginLeft: 'var(--space-2)' }}>esc</kbd>
          </button>
        </div>
      </header>}

      {referenceArtwork && onLayoutChange && (
        <LayoutSwitch
          layout={presenceLayout ?? 'stage'}
          onChange={onLayoutChange}
          style={{ position: 'absolute', zIndex: 5, top: 16, right: 110 }}
        />
      )}
      {referenceArtwork && (
        <button
          type="button"
          ref={exitRef}
          onClick={onExit}
          aria-label="Exit AI Core presence"
          title="Exit AI Core presence"
          style={{
            position: 'absolute',
            zIndex: 5,
            top: 16,
            right: 18,
            minHeight: 36,
            padding: '0 12px',
            border: `1px solid ${C.edge2}`,
            borderRadius: 8,
            background: 'rgba(8,14,24,.62)',
            color: C.text,
            cursor: 'pointer',
            backdropFilter: 'blur(8px)',
          }}
        >
          <Minimize2 size={12} aria-hidden /> Exit
        </button>
      )}

      {/* The plane. Core centred when empty; core and surfaces side by side
          once anything has been summoned. */}
      <div
        ref={planeRef}
        // §18. The plane is where a pointer gesture is made; the individual
        // panels see it by bubbling, which is what lets `pointingAt` decide
        // which one was meant rather than trusting where the event landed.
        onPointerDown={onPlanePointerDown}
        onPointerMove={onPlanePointerMove}
        onPointerUp={onGesture}
        onPointerCancel={() => {
          // A gesture the browser took away is not a gesture. Leaving the
          // points behind would let the next press finish somebody else's.
          track.current = null;
        }}
        style={{
          // A stacking context, so the moving backdrop can sit behind the content
          // and above the plane's own background.
          position: 'relative',
          isolation: 'isolate',
          display: 'grid',
          gridTemplateColumns: hasSurfaces ? 'minmax(280px, 360px) 1fr' : '1fr',
          gap: 'var(--space-22)',
          alignItems: 'center',
          padding: referenceArtwork ? 0 : (hasSurfaces ? '18px 20px' : '10px 20px'),
          minHeight: 0,
          overflow: 'hidden',
        }}
      >
        {threeDReady && !referenceArtwork && (
          <div style={{ position: 'absolute', inset: 0, zIndex: -1, pointerEvents: 'none' }}>
            <Suspense fallback={null}>
              <AIHubThreeScene mode="world" reducedMotion={motion.level !== 'full'} />
            </Suspense>
          </div>
        )}
        {referenceArtwork && (
          <div
            aria-label="HOPEFX AI Core reference scene"
            style={{
              position: 'absolute',
              inset: 0,
              zIndex: 0,
              display: 'grid',
              placeItems: 'center',
              overflow: 'hidden',
              pointerEvents: 'auto',
            }}
          >
            <div style={{ width: 'min(100%, calc(100vh * 1.7778))', maxWidth: 1536 }}>
              <PresencePicture
                presence={presence}
                channels={channels}
                aiBudget={aiBudget}
                onOpen={(path) => onOpenPath?.(path)}
                onSummon={() => setSummonOpen(true)}
              />
            </div>
          </div>
        )}
        {/* The procedural cards remain available to standalone stage callers;
            the live app uses the single reference artwork above. */}
        {!hasSurfaces && !referenceArtwork && !commandCenterShown && (
          <PresenceReferenceCards onCommand={onCommand} onTurn={setCardGaze} />
        )}
        {commandCenterShown && (
          <div
            style={{
              gridColumn: '1 / -1',
              alignSelf: 'stretch',
              minHeight: 0,
              height: '100%',
              position: 'relative',
              zIndex: 0,
            }}
          >
            <CommandCenter
              presence={presence}
              facts={planeFacts}
              reducedMotion={motion.level !== 'full'}
              utterance={utterance}
              speechProgress={speechProgress}
              speaking={speaking}
              onSummon={() => inputRef.current?.focus()}
              figureScale={scale}
            />
          </div>
        )}
        <div
          style={{
            position: 'relative',
            zIndex: referenceArtwork ? 1 : undefined,
            display: 'grid',
            justifyItems:
              anchor === 'left' ? 'start' : anchor === 'right' || anchor === 'bottom_right' ? 'end' : 'center',
            alignContent: anchor === 'top_left' ? 'start' : anchor === 'bottom_right' ? 'end' : 'center',
            gap: 'var(--space-14)',
            minWidth: 0,
            // In the artwork composition this column holds only display-only
            // overlays (the recent-conversation hull, the explainer) — and on
            // a touch viewport their boxes sit exactly over the artwork's
            // summon band: measured at 390x844, first the conversation hull
            // and then the explainer's hull intercepted every tap, so a phone
            // operator could not open the workspace from the artwork at all.
            // Neither offers touch anything (the hover titles do not exist
            // there), so the whole column passes the pointer through; the 3D
            // presence is not rendered in this composition.
            //
            // On desktop the same column is a full-row grid item stacked above
            // the artwork (zIndex 1), so its empty area swallowed clicks too:
            // measured in Chromium at 1440x900 (2026-11-09), elementFromPoint
            // at the centre of the Agents and Risk hotspots returned this
            // column, and neither button could be clicked. The column now
            // always passes the pointer through in the artwork composition;
            // its two hulls take it back on desktop so their hover titles work.
            pointerEvents: referenceArtwork ? 'none' : undefined,
          }}
        >
          {!referenceArtwork && !commandCenterShown && (threeDReady ? (
            <Suspense fallback={presenceCore}>
              <PresenceCharacter
                presence={presence}
                reducedMotion={motion.level !== 'full'}
                size={Math.round((hasSurfaces ? 220 : 300) * scale)}
                onActivate={() => inputRef.current?.focus()}
                fallback={
                  <LivePresence3D
                    presence={presence}
                    reducedMotion={motion.level !== 'full'}
                    gaze={cardGaze}
                    size={Math.round((hasSurfaces ? 220 : 300) * scale)}
                    onActivate={() => inputRef.current?.focus()}
                    fallback={presenceCore}
                  />
                }
              />
            </Suspense>
            ) : (
              presenceCore
          ))}
          {lastFew.length > 0 && (
            <ol
              aria-label="Recent conversation"
              style={{
                pointerEvents: referenceArtwork && width >= 768 ? 'auto' : undefined,
                margin: 0,
                padding: '10px 12px',
                listStyle: 'none',
                display: 'grid',
                gap: 'var(--space-4)',
                width: 'min(100%, 46ch)',
                // A conversation over the artwork needs a hull, not raw text:
                // unbounded, the operator answer painted itself across the
                // whole picture (the 2026-11-06 screenshot's wall of text).
                maxHeight: '38vh',
                overflowY: 'auto',
                background: 'rgba(10,17,30,.82)',
                border: `1px solid ${C.edge2}`,
                borderRadius: 10,
                backdropFilter: 'blur(8px)',
                WebkitBackdropFilter: 'blur(8px)',
              }}
            >
              {lastFew.map((line, i) => (
                <li
                  key={`${line.at}-${i}`}
                  data-cognitive-stream={line.who === 'ai' ? 'operator' : undefined}
                  title={line.text}
                  style={{
                    fontSize: 'var(--fs-body)',
                    color: C.dim,
                    textAlign: 'center',
                    // Presentation-only clamp: three lines in the recent list;
                    // the full text stays on hover (title) and in the
                    // accessibility tree, and long answers live in the
                    // explainer aside or the workspace chat, not over the art.
                    display: '-webkit-box',
                    WebkitLineClamp: 3,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden',
                  }}
                >
                  <span style={{ color: line.who === 'ai' ? C.core : C.quiet, fontWeight: 700 }}>
                    {line.who === 'ai' ? '' : 'You: '}
                  </span>
                  {/* The stage renders plain text: the platform reference
                      composes markdown for the chat surfaces, and the emphasis
                      markers read as litter here. */}
                  {line.text.replace(/\*\*/g, '')}
                  {line.interrupted && <em style={{ color: C.quiet }}> — interrupted</em>}
                </li>
              ))}
            </ol>
          )}
          {(speaking || utterance || spokenAbout.length > 0) && (
            <aside aria-label="Current explanation" style={{ pointerEvents: referenceArtwork && width >= 768 ? 'auto' : undefined, width: 'min(100%, 46ch)', border: `1px solid ${accent ?? C.edge2}`, borderRadius: 9, padding: '9px 11px', background: 'rgba(12,22,38,.72)', textAlign: 'left' }}>
              <div style={{ ...label, color: accent ?? C.core }}>Explaining now · {PRESENTATION_FORM_LABEL[presentationForm]}</div>
              <div style={{ color: C.text, fontSize: 'var(--fs-label)', lineHeight: 1.45, marginTop: 'var(--space-4)' }}>{utterance || 'The current measured state is being explained in the conversation.'}</div>
              <div style={{ color: C.quiet, fontSize: 'var(--fs-micro)', marginTop: 'var(--space-5)' }}>{spokenAbout.length ? `Focus target: ${spokenAbout.map((id) => surfaces.find((surface) => surface.id === id)?.meaning ?? id).join(', ')}` : 'No measured focus target yet.'}</div>
            </aside>
          )}
        </div>

        {hasSurfaces && (
          <div
            aria-label="Workspace"
            style={{
              display: 'grid',
              // minmax(0,1fr), not 1fr: a bare 1fr track has an auto minimum,
              // so a long sentence or an underscored kind (agent_activity)
              // widened the panel past the stage and the stage clipped it
              // mid-word — the 2026-11-06 screenshot cut "understood" in
              // half. The 1128 grid already used minmax; this one now agrees.
              gridTemplateColumns: 'repeat(12, minmax(0, 1fr))',
              gap: 'var(--space-12)',
              alignContent: 'start',
              maxHeight: '100%',
              overflowY: 'auto',
              paddingRight: 'var(--space-4)',
            }}
          >
            {stacked.length > 0 && (
              // §10: "background information collapses into stacks or
              // summaries." Still listed, still closable — a collapsed surface
              // the operator cannot see the name of is one they cannot get back.
              //
              // §27: one tab stop, arrows inside. A war-room workspace collapses
              // most of its surfaces here, so a tab stop each would put a dozen
              // presses between the operator and the composer below.
              <div
                role="toolbar"
                aria-orientation="horizontal"
                aria-label="Collapsed background surfaces"
                onKeyDown={stackKeys.onKeyDown}
                style={{
                  gridColumn: 'span 12',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 'var(--space-6)',
                  alignItems: 'center',
                  padding: '8px 10px',
                  borderRadius: 9,
                  border: `1px dashed ${C.edge}`,
                  background: 'rgba(12,20,35,.55)',
                }}
              >
                <span style={label}>background · {stacked.length}</span>
                {stacked.map(({ surface }) => (
                  <button
                    key={surface.id}
                    ref={stackKeys.register(surface.id)}
                    tabIndex={stackKeys.tabIndexFor(surface.id)}
                    type="button"
                    onClick={() => onPinSurface(surface.id)}
                    title="Pin to bring it back out of the stack"
                    style={{
                      minHeight: 28,
                      padding: '0 9px',
                      borderRadius: 7,
                      border: `1px solid ${C.edge}`,
                      background: 'rgba(10,17,30,.85)',
                      color: C.dim,
                      fontSize: 'var(--fs-label)',
                      cursor: 'pointer',
                    }}
                  >
                    {surface.meaning}
                  </button>
                ))}
              </div>
            )}
            {mainShown.map(({ surface, span, descriptor, strategy }) => (
              <SurfaceView
                key={surface.id}
                surface={surface}
                span={span}
                descriptor={descriptor}
                layoutStrategy={strategy}
                focused={shownFocus === surface.id}
                spokenAbout={spokenAbout.includes(surface.id)}
                onClose={() => onCloseSurface(surface.id)}
                onPin={() => onPinSurface(surface.id)}
                onDrill={onDrillSurface}
              />
            ))}
          </div>
        )}
      </div>

      {Object.entries(displayWindows).map(([screenLabel, popup]) => {
        if (popup.closed) return null;
        const ids = new Set(displayPlan.byScreen[screenLabel] ?? []);
        const onThisDisplay = shown.filter(({ surface }) => ids.has(surface.id));
        if (onThisDisplay.length === 0) return null;
        return createPortal(
          <main
            aria-label={'HOPEFX secondary display ' + screenLabel}
            style={{
              minHeight: '100vh',
              boxSizing: 'border-box',
              padding: 'var(--space-14)',
              display: 'grid',
              gridTemplateColumns: 'repeat(12, minmax(0, 1fr))',
              gap: 'var(--space-12)',
              alignContent: 'start',
              background: C.void,
              color: C.text,
            }}
          >
            <div
              style={{
                gridColumn: 'span 12',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                borderBottom: '1px solid ' + C.edge,
                paddingBottom: 'var(--space-10)',
              }}
            >
              <strong>HOPEFX · {screenLabel}</strong>
              <span style={label}>
                {onThisDisplay.length} {onThisDisplay.length === 1 ? 'surface' : 'surfaces'}
              </span>
            </div>
            {onThisDisplay.map(({ surface, descriptor, strategy }) => (
              <SurfaceView
                key={surface.id}
                surface={surface}
                span={12}
                descriptor={descriptor}
                layoutStrategy={strategy}
                focused={shownFocus === surface.id}
                spokenAbout={spokenAbout.includes(surface.id)}
                onClose={() => onCloseSurface(surface.id)}
                onPin={() => onPinSurface(surface.id)}
                onDrill={onDrillSurface}
              />
            ))}
          </main>,
          popup.document.body,
          'display-' + screenLabel,
        );
      })}

      {!referenceArtwork && screenOn && (
        <div
          aria-label="Selected screen source preview"
          style={{ padding: '0 18px 10px', borderTop: `1px solid ${C.edge}` }}
        >
          <video
            ref={screenVideoRef}
            muted
            playsInline
            aria-label="Shared screen preview"
            style={{ width: 180, maxHeight: 100, objectFit: 'contain', borderRadius: 8, border: `1px solid ${C.edge2}` }}
          />
        </div>
      )}

      {/* Ask. One line, always here, because the way to make something appear
          should never be hidden behind a menu. */}
      {askDockOpen && <form
        ref={askFormRef}
        onSubmit={(e) => { submit(e); if (referenceArtwork) setSummonOpen(false); }}
        onKeyDown={(e) => { if (referenceArtwork && e.key === 'Escape') setSummonOpen(false); }}
        style={{
          position: referenceArtwork ? 'absolute' : 'relative',
          ...(referenceArtwork ? { left: 0, right: 0, bottom: 0, zIndex: 3 } : {}),
          display: 'flex',
          gap: 'var(--space-9)',
          flexWrap: 'wrap',
          alignItems: 'center',
          padding: '14px 18px 18px',
          borderTop: `1px solid ${C.edge}`,
          background: 'linear-gradient(0deg, rgba(16,26,44,.62), transparent)',
        }}
      >
        <label id="hub-ask-label" htmlFor="hub-ask" style={{ ...label, flex: '0 0 auto' }}>
          Ask
        </label>
        <input aria-labelledby="hub-ask-label"
          id="hub-ask"
          ref={inputRef}
          autoFocus={referenceArtwork && summonOpen}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder="Show me everything affecting gold · focus on risk · simplify this"
          style={{
            flex: '1 1 320px',
            minHeight: 42,
            padding: '0 13px',
            borderRadius: 9,
            border: `1px solid ${C.edge}`,
            background: 'rgba(10,17,30,.9)',
            color: C.text,
            fontSize: 'var(--fs-body)',
            boxSizing: 'border-box',
          }}
        />
        <button type="submit" style={control} disabled={!typed.trim()}>
          <Send size="1em" aria-hidden /> Send
        </button>
        <button
          type="button"
          onClick={onTalk}
          disabled={!sttSupported}
          style={{ ...control, borderColor: listening ? C.bad : C.edge2, opacity: sttSupported ? 1 : 0.5 }}
        >
          <Mic size="1em" aria-hidden /> {listening ? 'Stop listening' : 'Talk'}
        </button>
        <button type="button" onClick={onStop} style={control}>
          <Square size={12} aria-hidden /> Stop
        </button>
        <button type="button" onClick={onToggleMute} aria-pressed={muted} style={control}>
          {muted ? <VolumeX size="1em" aria-hidden /> : <Volume2 size="1em" aria-hidden />}
          {muted ? 'Muted' : 'Aloud'}
        </button>
        <button
          type="button"
          onClick={() => setHandsOn((on) => !on)}
          aria-pressed={handsOn}
          // The status reason, verbatim. An operator whose hand gesture does
          // nothing needs to know WHICH of the four absences it is; "not
          // working" sends them to look for a fault that is not there.
          title={handsOn ? hands.status.reason || 'Reading hand position from the camera.' : 'Use the camera for hand gestures'}
          style={{ ...control, borderColor: handsOn ? C.core : C.edge2 }}
        >
          <Hand size="1em" aria-hidden /> {handsOn ? 'Hands on' : 'Hands'}
        </button>
        <button
          type="button"
          onClick={() => void detectDisplays()}
          title={displaySnapshot.reason || 'Read the browser display layout. Permission is requested only from this button.'}
          style={{ ...control, borderColor: displaySnapshot.state === 'measured' ? C.core : C.edge2 }}
        >
          <Monitor size="1em" aria-hidden />
          {displaySnapshot.state === 'measured'
            ? String(displaySnapshot.count ?? displaySnapshot.screens.length) + ' displays'
            : 'Detect displays'}
        </button>
        {displaySnapshot.state === 'measured' && (displaySnapshot.count ?? 0) > 1 && (
          <button
            type="button"
            onClick={spreadActive ? gatherDisplays : spreadDisplays}
            aria-pressed={spreadActive}
            style={{ ...control, borderColor: spreadActive ? C.core : C.edge2 }}
          >
            <Monitor size="1em" aria-hidden /> {spreadActive ? 'Gather displays' : 'Spread displays'}
          </button>
        )}
        <button
          type="button"
          onClick={() => void toggleScreenShare()}
          aria-pressed={screenOn}
          title={screenReason || (screenOn ? 'Stop sharing the selected screen.' : 'Share a screen; this permission is separate from camera access.')}
          style={{ ...control, borderColor: screenOn ? C.core : C.edge2 }}
        >
          <Monitor size="1em" aria-hidden /> {screenOn ? 'Screen on' : 'Screen'}
        </button>
        {(screenReason || displayReason || microphoneStatus) && (
          <span role="status" style={{ color: C.quiet, fontSize: 'var(--fs-label)' }}>
            {[screenReason, displayReason, microphoneStatus].filter(Boolean).join(' · ')}
          </span>
        )}
      </form>}
    </div>
  );
};

/** Re-exported so `SurfaceView` and the stage share one close affordance. */
export const CloseIcon = X;
