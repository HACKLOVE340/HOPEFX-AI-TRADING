/**
 * The presence as Rose, the CC0 VRM character (owner choice 2026-11-30; ADR 0066).
 *
 * The built-in figure stays the fallback, and whenever it is shown the reason is
 * shown with it: no WebGL, Rose not fetched to this host, the bytes not the
 * pinned file, the file's own licence not CC0, or a parse failure.
 *
 * The face is driven by `vrmFace.ts` from the same measurements as the drawn
 * head: the head mode chosen by `chooseHeadMode`, the blink clock, and the speech
 * bus. Nothing here sets a mood of its own.
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { VRM } from '@pixiv/three-vrm';

import { blinkAt, chooseHeadMode, expressionFor, signalsFromPresence } from '../headModes';
import type { Presence } from '../presence';
import { useSpeech, currentSpeech } from '../speechBus';
import { webglAvailable } from '../themeTokens';
import { chooseCharacter } from './vrmCharacter';
import { FOCUS_RING, HIT_AREA } from '../a11yFocus';
import { loadRose } from './loadRose';
import { ROSE } from './roseAsset';
import { describeCharacter, loadPrivateCharacterBytes, resolveCharacter, type Availability } from './characterOrder';
import { PrivateCharacterCanvas } from './PrivateCharacterCanvas';
import { vrmExpressionWeights, VRM_EMOTIONS, VRM_VISEMES } from './vrmFace';
import { easeTurn, idleMicroMotion, smoothVisemes, speakerTurn, type SpeakerPosition, type VisemeWeights } from './vrmMotion';
import { attentionFrom, idleMotion } from '../attention';

export interface PresenceCharacterProps {
  presence: Presence;
  reducedMotion: boolean;
  size: number;
  /** The built-in figure, drawn whenever Rose cannot be. */
  fallback: ReactNode;
  onActivate?: () => void;
  /** Override WebGL detection (tests). */
  webgl?: boolean;
  /**
   * Where the person speaking is, measured by a consented sensor. Nothing
   * produces this yet; without it Rose faces front (`vrmMotion.speakerTurn`).
   */
  speaker?: SpeakerPosition | null;
}

type State = { status: 'loading' } | { status: 'ready'; vrm: VRM } | { status: 'failed'; reason: string };

export function PresenceCharacter({ presence, reducedMotion, size, fallback, onActivate, webgl, speaker = null }: PresenceCharacterProps) {
  const [canDraw] = useState(() => webgl ?? webglAvailable());
  const [state, setState] = useState<State>({ status: 'loading' });
  // Owner decision 2026-12-01: the owner's private Mixamo-derived file first,
  // Rose second, the built-in figure last (characterOrder.ts).
  const [priv, setPriv] = useState<{ avail: Availability; bytes?: ArrayBuffer; name?: string }>({ avail: null });
  const speech = useSpeech();

  useEffect(() => {
    if (!canDraw) return;
    let live = true;
    void loadPrivateCharacterBytes().then((r) => {
      if (!live) return;
      setPriv(r.ok ? { avail: { ok: true }, bytes: r.value, name: r.name } : { avail: { ok: false, reason: r.reason } });
    });
    void loadRose().then((r) => {
      if (!live) return;
      setState(r.ok ? { status: 'ready', vrm: r.value } : { status: 'failed', reason: r.reason });
    });
    return () => {
      live = false;
    };
  }, [canDraw]);

  const choice = chooseCharacter({
    webgl: canDraw,
    asset: state.status === 'ready' ? { ok: true, licence: 'CC0-1.0' } : state.status === 'failed' ? { ok: false, reason: state.reason } : null,
  });

  const resolved = resolveCharacter({
    mixamo: priv.avail,
    rose: state.status === 'loading' ? null : state.status === 'ready' && choice.renderer === 'vrm' ? { ok: true } : { ok: false, reason: choice.reason },
  });

  if (canDraw && resolved.id === 'mixamo' && priv.bytes) {
    return (
      <PrivateCharacterCanvas
        bytes={priv.bytes}
        name={priv.name ?? 'private character'}
        presence={presence}
        reducedMotion={reducedMotion}
        size={size}
        onActivate={onActivate}
        caption={describeCharacter(resolved)}
        speaking={speech.speaking}
      />
    );
  }

  if (state.status !== 'ready' || choice.renderer !== 'vrm') {
    const reason = !canDraw ? choice.reason : resolved.id === 'loading' ? resolved.label : describeCharacter(resolved);
    return (
      <div className="flex flex-col items-center gap-1">
        {fallback}
        <p className="text-dim text-center" style={{ fontSize: 'var(--fs-caption)', maxWidth: size }} role="status">
          {reason}
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center gap-1">
    <RoseCanvas
      vrm={state.vrm}
      presence={presence}
      reducedMotion={reducedMotion}
      size={size}
      onActivate={onActivate}
      speaking={speech.speaking}
      speaker={speaker}
    />
      <p className="text-dim text-center" style={{ fontSize: 'var(--fs-caption)', maxWidth: size }} role="status">
        {describeCharacter(resolved)}
      </p>
    </div>
  );
}

interface CanvasProps {
  vrm: VRM;
  presence: Presence;
  reducedMotion: boolean;
  size: number;
  speaking: boolean;
  speaker: SpeakerPosition | null;
  onActivate?: () => void;
}

function RoseCanvas({ vrm, presence, reducedMotion, size, speaking, speaker, onActivate }: CanvasProps) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const inputs = useRef({ presence, reducedMotion, speaking, speaker });
  inputs.current = { presence, reducedMotion, speaking, speaker };
  const [mode, setMode] = useState(() => chooseHeadMode(signalsFromPresence(presence, { speaking })));

  useEffect(() => {
    setMode(chooseHeadMode(signalsFromPresence(presence, { speaking })));
  }, [presence, speaking]);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    let raf = 0;
    let disposed = false;
    let cleanup = () => {};
    void import('three').then((THREE) => {
      if (disposed) return;
      const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
      renderer.setPixelRatio(Math.min(1.5, window.devicePixelRatio || 1));
      renderer.setSize(size, size, false);
      const scene = new THREE.Scene();
      scene.add(new THREE.AmbientLight(0xffffff, 0.9));
      const key = new THREE.DirectionalLight(0xffffff, 2.2);
      key.position.set(1, 2, 3);
      scene.add(key);
      scene.add(vrm.scene);
      const box = new THREE.Box3().setFromObject(vrm.scene);
      const h = box.max.y - box.min.y;
      const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 50);
      // Head and shoulders: the face is what carries the measurements.
      const headY = box.min.y + h * 0.88;
      camera.position.set(0, headY, h * 0.75);
      camera.lookAt(0, headY - h * 0.02, 0);
      const head = vrm.humanoid?.getNormalizedBoneNode('head') ?? null;
      const chest = vrm.humanoid?.getNormalizedBoneNode('chest') ?? null;
      const eyes = (['leftEye', 'rightEye'] as const).map((b) => vrm.humanoid?.getNormalizedBoneNode(b) ?? null);
      const clock = new THREE.Clock();
      let mouth: VisemeWeights = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
      const turned = { yaw: 0, pitch: 0 };

      const frame = () => {
        const { presence: p, reducedMotion: rm, speaking: sp, speaker: who } = inputs.current;
        const now = performance.now();
        const chosen = chooseHeadMode(signalsFromPresence(p, { speaking: sp }));
        const expression = expressionFor(chosen.mode, { time: now, severity: chosen.severity, reducedMotion: rm });
        const weights = vrmExpressionWeights({
          mode: chosen.mode,
          expression,
          blink: blinkAt(now, rm),
          speech: currentSpeech(),
        });
        const dt = clock.getDelta();
        // The mouth's target is the speech-bus frame; smoothing only times it.
        // Under reduced motion there is one frame per input change, so the
        // target is applied as-is rather than eased over frames that never come.
        mouth = smoothVisemes(rm ? weights : mouth, weights, rm ? 0 : dt * 1000);
        Object.assign(weights, mouth);
        const em = vrm.expressionManager;
        if (em) {
          for (const k of [...VRM_VISEMES, ...VRM_EMOTIONS, 'blink'] as const) em.setValue(k, weights[k]);
        }
        // Turn toward the speaker only from a fresh measured position while
        // the microphone is open; otherwise ease back to front.
        const turn = speakerTurn({ listening: p.state === 'listening', speaker: who, nowMs: now, reducedMotion: rm });
        turned.yaw = rm ? 0 : easeTurn(turned.yaw, turn.yaw, dt * 1000);
        turned.pitch = rm ? 0 : easeTurn(turned.pitch, turn.pitch, dt * 1000);
        if (head) {
          head.rotation.z = expression.tilt;
          head.rotation.y = expression.sweep + turned.yaw;
          head.rotation.x = turned.pitch;
        }
        // Breathing and saccades, scaled by measured attention; exactly zero
        // under reduced motion (idleMotion's floor) and when the tab is away.
        const attention = attentionFrom({
          visible: typeof document === 'undefined' ? undefined : document.visibilityState === 'visible',
          focused: typeof document === 'undefined' || typeof document.hasFocus !== 'function' ? undefined : document.hasFocus(),
        });
        const micro = idleMicroMotion(now, idleMotion(attention, rm).amplitude);
        if (chest) chest.rotation.x = micro.chestPitch;
        if (vrm.lookAt) {
          // The VRM's own look-at applier owns the eyes and would overwrite
          // bone rotations on update; it takes degrees.
          vrm.lookAt.autoUpdate = false;
          vrm.lookAt.yaw = (micro.eyeYaw * 180) / Math.PI;
          vrm.lookAt.pitch = (micro.eyePitch * 180) / Math.PI;
        } else {
          for (const eye of eyes) {
            if (!eye) continue;
            eye.rotation.y = micro.eyeYaw;
            eye.rotation.x = micro.eyePitch;
          }
        }
        vrm.update(dt);
        renderer.render(scene, camera);
        if (!rm && !disposed) raf = requestAnimationFrame(frame);
      };
      frame();
      cleanup = () => {
        cancelAnimationFrame(raf);
        scene.remove(vrm.scene);
        renderer.dispose();
      };
    });
    return () => {
      disposed = true;
      cleanup();
    };
    // Re-run when motion preference or size changes; presence updates flow through the ref.
  }, [vrm, size, reducedMotion]);

  return (
    <div style={{ width: size, height: size, position: 'relative' }} data-character="rose">
      <canvas ref={ref} width={size} height={size} style={{ width: size, height: size }} aria-hidden="true">{ROSE.name}</canvas>
      <button
        type="button"
        onClick={() => onActivate?.()}
        aria-label={`AI presence, ${ROSE.name} (CC0, ${ROSE.author}). ${mode.reason}`}
        disabled={!onActivate}
        className={`${HIT_AREA} ${FOCUS_RING} absolute inset-0 cursor-pointer disabled:cursor-default`}
        style={{ background: 'transparent', border: 0, padding: 0 }}
      >
        <span className="sr-only">{mode.reason}</span>
      </button>
    </div>
  );
}

export default PresenceCharacter;
