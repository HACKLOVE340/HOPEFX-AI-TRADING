/**
 * Draws the owner's private Mixamo-derived character (owner decision
 * 2026-12-01) full-body, as in the approved reference render.
 *
 * Only measured motion: breathing and the head tilt/sweep from the same head
 * mode the drawn face uses, both zero under reduced motion. The file's own
 * animation clips are NOT played: a dance or a walk would show the presence
 * doing something it is not doing. A Mixamo rig has no visemes or expressions,
 * so this character's mouth does not move with speech; the caption says which
 * character is in use.
 */

import { useEffect, useRef, useState } from 'react';

import { chooseHeadMode, expressionFor, signalsFromPresence } from '../headModes';
import type { Presence } from '../presence';
import { FOCUS_RING, HIT_AREA } from '../a11yFocus';
import { attentionFrom, idleMotion } from '../attention';
import { idleMicroMotion } from './vrmMotion';
import { CharacterCaption } from './CharacterCaption';
import type { ResolvedCharacter } from './characterOrder';

export interface PrivateCharacterCanvasProps {
  bytes: ArrayBuffer;
  name: string;
  presence: Presence;
  reducedMotion: boolean;
  size: number;
  resolved: ResolvedCharacter;
  /** Measured: the speech bus says the platform is speaking. */
  speaking: boolean;
  onActivate?: () => void;
}

export function PrivateCharacterCanvas({ bytes, name, presence, reducedMotion, size, resolved, speaking, onActivate }: PrivateCharacterCanvasProps) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const inputs = useRef({ presence, reducedMotion, speaking });
  inputs.current = { presence, reducedMotion, speaking };
  const [failed, setFailed] = useState<string | null>(null);
  const mode = chooseHeadMode(signalsFromPresence(presence, { speaking }));

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    let disposed = false;
    let raf = 0;
    let cleanup = () => {};
    void Promise.all([import('three'), import('three/examples/jsm/loaders/GLTFLoader.js')]).then(([THREE, { GLTFLoader }]) => {
      if (disposed) return;
      new GLTFLoader().parse(bytes.slice(0), '', (gltf) => {
        if (disposed) return;
        const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
        renderer.setPixelRatio(Math.min(1.5, window.devicePixelRatio || 1));
        renderer.setSize(size, size, false);
        const scene = new THREE.Scene();
        scene.add(new THREE.HemisphereLight(0xffffff, 0x223344, 1.4));
        const key = new THREE.DirectionalLight(0xffffff, 2);
        key.position.set(1, 3, 3);
        scene.add(key);
        scene.add(gltf.scene);
        const box = new THREE.Box3().setFromObject(gltf.scene);
        const h = box.max.y - box.min.y;
        const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 100);
        camera.position.set(0, box.min.y + h * 0.55, h * 2.1);
        camera.lookAt(0, box.min.y + h * 0.5, 0);
        const head = gltf.scene.getObjectByName('mixamorigHead') ?? gltf.scene.getObjectByName('mixamorig:Head') ?? null;
        const chest = gltf.scene.getObjectByName('mixamorigSpine2') ?? gltf.scene.getObjectByName('mixamorig:Spine2') ?? null;
        const chest0 = chest ? chest.rotation.x : 0;
        const frame = () => {
          const { presence: p, reducedMotion: rm, speaking: sp } = inputs.current;
          const now = performance.now();
          const chosen = chooseHeadMode(signalsFromPresence(p, { speaking: sp }));
          const ex = expressionFor(chosen.mode, { time: now, severity: chosen.severity, reducedMotion: rm });
          if (head) { head.rotation.z = rm ? 0 : ex.tilt; head.rotation.y = rm ? 0 : ex.sweep; }
          const att = attentionFrom({ visible: document.visibilityState === 'visible', focused: typeof document.hasFocus === 'function' ? document.hasFocus() : undefined });
          const micro = idleMicroMotion(now, idleMotion(att, rm).amplitude);
          if (chest) chest.rotation.x = chest0 + micro.chestPitch;
          renderer.render(scene, camera);
          if (!rm && !disposed) raf = requestAnimationFrame(frame);
        };
        frame();
        cleanup = () => { cancelAnimationFrame(raf); renderer.dispose(); };
      }, () => setFailed('the file could not be parsed as glTF'));
    });
    return () => { disposed = true; cleanup(); };
  }, [bytes, size, reducedMotion]);

  return (
    <div className="flex flex-col items-center gap-1">
      <div style={{ width: size, height: size, position: 'relative' }} data-character="mixamo">
        <canvas ref={ref} width={size} height={size} style={{ width: size, height: size }} aria-hidden="true">{name}</canvas>
        <button
          type="button"
          onClick={() => onActivate?.()}
          aria-label={`AI presence, ${name} (owner's private file). ${mode.reason}`}
          disabled={!onActivate}
          className={`${HIT_AREA} ${FOCUS_RING} absolute inset-0 cursor-pointer disabled:cursor-default`}
          style={{ background: 'transparent', border: 0, padding: 0 }}
        >
          <span className="sr-only">{mode.reason}</span>
        </button>
      </div>
      <CharacterCaption resolved={resolved} maxWidth={size} note={failed ? `${name}: ${failed}.` : undefined} />
    </div>
  );
}

export default PrivateCharacterCanvas;
