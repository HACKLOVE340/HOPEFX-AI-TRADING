/**
 * hub/usePresenceLife.ts — wires the PresenceLife engine to a canvas and the
 * real world: resize, visibility, reduced motion, theme changes, and the
 * operator's pointer.
 *
 * Division of labour: the engine (presenceLife.ts) knows how the scene
 * behaves; this hook knows the browser. It owns exactly three decisions:
 *
 *  1. Reduced motion is absolute — under `prefers-reduced-motion: reduce` the
 *     loop never starts, the canvas stays empty, and the parallax never binds.
 *     The picture and every control on it remain, static and complete.
 *  2. A hidden tab is a paused tab — the rAF keeps its place but does no work,
 *     and the clock is re-based on return so the scene does not lurch.
 *  3. The frame follows the pointer by millimetres — a `pointer: fine`
 *     convenience so the scene reads as a space and not a screenshot. It
 *     moves the whole frame (picture, canvas, controls together), so no
 *     hotspot ever drifts off its panel.
 *
 * The canvas is presentation only: `aria-hidden`, pointer-events none, and it
 * renders nothing at all when the engine has no palette or no 2D context.
 */

import { useEffect, useRef, useState } from 'react';
import type { RefObject } from 'react';
import {
  PresenceLife,
  PICTURE_SPACE,
  resolvePalette,
} from './presenceLife';
import { currentVoiceLevel } from './voiceLevel';
import { attentionFrom } from './attention';
import { attentionTransform } from './presenceLife';
import type { Presence } from './presence';
import type { PresenceChannels } from './presence';

export interface PresenceLifeBinding {
  canvasRef: RefObject<HTMLCanvasElement | null>;
  frameRef: RefObject<HTMLDivElement | null>;
  /** The artwork image — the attention lean is applied to it, not to the
   *  frame, so pointer parallax and attention compose. */
  artRef: RefObject<HTMLImageElement | null>;
  /** True only while the engine is actually animating. */
  active: boolean;
}

/** Fallback channels when a caller has none: derive the minimum honest set
 *  from the presence the derivation already computed. */
function fallbackChannels(presence: Presence): PresenceChannels {
  const alive = presence.state === 'offline' ? 0 : presence.tone === 'dead' ? 0 : 1;
  const still = presence.state === 'offline' ? 0 : 0.5;
  return {
    presence: alive,
    modelRoute: still,
    agents: still,
    risk: presence.headroomKnown ? 1 : still,
    market: still,
  };
}

const MAX_PARALLAX_X = 6;
const MAX_PARALLAX_Y = 4;

export function usePresenceLife(
  presence: Presence,
  channels: PresenceChannels | undefined,
  speaking = false,
): PresenceLifeBinding {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameRef = useRef<HTMLDivElement | null>(null);
  const artRef = useRef<HTMLImageElement | null>(null);
  /** Milliseconds of the last pointer/key input, for the measured attention
   *  (hub/attention.ts). Null until something is touched — never guessed. */
  const lastInputAt = useRef<number | null>(null);
  const engineRef = useRef<PresenceLife | null>(null);
  const pointerRef = useRef({ x: 0, y: 0, tx: 0, ty: 0 });
  const [active, setActive] = useState(false);

  // The scene, into a ref the loop reads — scene changes must not rebind
  // listeners or restart the clock.
  const sceneRef = useRef({ presence, channels, speaking });
  sceneRef.current = { presence, channels, speaking };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const reduce =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) return; // Reduced motion: the picture stays, the loop does not.

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const engine = new PresenceLife();
    engineRef.current = engine;

    const rootStyle = window.getComputedStyle(document.documentElement);
    engine.setPalette(resolvePalette(rootStyle));
    const themeObserver = new MutationObserver(() => {
      engine.setPalette(resolvePalette(window.getComputedStyle(document.documentElement)));
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class', 'data-theme'],
    });

    // Size to the frame, scale into picture space, cap the backing store.
    const resize = () => {
      const parent = canvas.parentElement;
      if (!parent) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = parent.clientWidth;
      const h = parent.clientHeight;
      if (w === 0 || h === 0) return;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform((canvas.width / PICTURE_SPACE.w), 0, 0, (canvas.height / PICTURE_SPACE.h), 0, 0);
    };
    resize();
    const resizeObserver = new ResizeObserver(resize);
    if (canvas.parentElement) resizeObserver.observe(canvas.parentElement);

    // Parallax — the whole frame moves as one, so controls stay glued.
    const fine =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(pointer: fine)').matches;
    const onPointer = (event: PointerEvent) => {
      pointerRef.current.tx = (event.clientX / window.innerWidth) * 2 - 1;
      pointerRef.current.ty = (event.clientY / window.innerHeight) * 2 - 1;
    };
    if (fine) window.addEventListener('pointermove', onPointer, { passive: true });

    // Measured attention (ADR 0053): three things the browser already knows.
    // No camera, nothing leaves the machine.
    const markInput = () => {
      lastInputAt.current = performance.now();
    };
    window.addEventListener('pointermove', markInput, { passive: true });
    window.addEventListener('pointerdown', markInput, { passive: true });
    window.addEventListener('keydown', markInput, { passive: true });

    const frameEl = frameRef.current;
    let raf = 0;
    let last = performance.now();
    const frame = (now: number) => {
      raf = window.requestAnimationFrame(frame);
      const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
      last = now;
      if (document.hidden) return;

      const { presence: p, channels: c, speaking: s } = sceneRef.current;
      const attention = attentionFrom({
        visible: document.visibilityState === 'visible',
        focused: document.hasFocus(),
        msSinceInput: lastInputAt.current === null ? undefined : now - lastInputAt.current,
      });
      engine.setScene({
        state: p.state,
        tone: p.tone,
        intensity: Math.min(1, Math.max(0, p.intensity)),
        speaking: s,
        // Polled, not subscribed: a level changes sixty times a second and
        // only pixels consume it.
        speechLevel: currentVoiceLevel(),
        channels: (c ?? fallbackChannels(p)) as unknown as Record<string, number>,
        operatorAttention: attention.state,
      });
      engine.tick(dt);
      // The artwork leans toward the newsworthy panel — applied to the image,
      // not the frame, so pointer parallax and attention compose.
      if (artRef.current) {
        artRef.current.style.transform = attentionTransform(engine.attentionLean);
      }
      engine.render(ctx as unknown as Parameters<PresenceLife['render']>[0]);

      if (fine && frameEl) {
        const pt = pointerRef.current;
        pt.x += (pt.tx - pt.x) * 0.06;
        pt.y += (pt.ty - pt.y) * 0.06;
        frameEl.style.transform = `translate3d(${(pt.x * MAX_PARALLAX_X).toFixed(2)}px, ${(pt.y * MAX_PARALLAX_Y).toFixed(2)}px, 0)`;
      }
    };
    raf = window.requestAnimationFrame(frame);
    setActive(true);

    return () => {
      window.cancelAnimationFrame(raf);
      themeObserver.disconnect();
      resizeObserver.disconnect();
      if (fine) window.removeEventListener('pointermove', onPointer);
      window.removeEventListener('pointermove', markInput);
      window.removeEventListener('pointerdown', markInput);
      window.removeEventListener('keydown', markInput);
      if (frameEl) frameEl.style.transform = '';
      engineRef.current = null;
      setActive(false);
    };
    // The loop binds once; scene updates flow through sceneRef every render.
  }, []);

  return { canvasRef,
    artRef, frameRef, active };
}
