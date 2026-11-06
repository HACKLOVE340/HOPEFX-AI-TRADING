/**
 * hub/LivePresence3D.tsx — the live, full-body 3D presence.
 *
 * A jointed figure, built from primitives: pelvis, legs, torso, neck, head,
 * two arms with elbows and hands. Each frame `poseFor` turns the derived
 * presence state into joint angles, and this file only applies them. The
 * figure never decides its own mood: `presence.ts` does, from real inputs.
 *
 * ## Accessible and operable without the pointer
 *
 * The canvas is decoration to a screen reader and to a keyboard. So the
 * figure sits beside a real button, labelled with the presence's reason, and
 * that button does the same thing a click on the figure does.
 *
 * ## Falls back when it cannot draw
 *
 * Without WebGL the caller's `fallback` renders instead (the 2D core), so the
 * presence never disappears. Reduced motion stops the render loop: the figure
 * is drawn once, in its gesture pose, and does not animate.
 *
 * Loaded lazily from `PresenceStage`, so three.js is not in the main bundle.
 */

import { useRef, useState, type ReactNode } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import type { Group, Mesh, MeshStandardMaterial } from 'three';

import type { Presence, PresenceTone } from './presence';
import { poseFor, type BodyPose } from './presencePose';
import { readToken, webglAvailable } from './themeTokens';

export interface LivePresence3DProps {
  presence: Presence;
  reducedMotion: boolean;
  size: number;
  /** Runs on a click of the figure or Enter on its button. */
  onActivate?: () => void;
  /** Drawn when WebGL cannot run. */
  fallback?: ReactNode;
  /** Where the figure looks instead of the pointer, in -1..1. Set while a reference card is open. */
  gaze?: { x: number; y: number } | null;
}

/** Tone → theme token. The figure takes its colour from the tone, never the state. */
const TONE_TOKEN: Record<PresenceTone, string> = {
  ok: '--bull',
  info: '--link',
  warn: '--accent',
  bad: '--bear',
  dead: '--text-muted',
};

// Used only where no document exists (tests, server rendering). Every browser
// has the tokens, so this value is never what a user sees.
const NO_DOCUMENT_FALLBACK = 'white';

function toneColour(tone: PresenceTone): string {
  return readToken(TONE_TOKEN[tone], NO_DOCUMENT_FALLBACK);
}

/** The joints, each a Three.js group, updated in place every frame. */
interface ArmJoints {
  shoulder: Group | null;
  elbow: Group | null;
}

interface Rig {
  spine: Group | null;
  head: Group | null;
  arms: { left: ArmJoints; right: ArmJoints };
  torso: Mesh | null;
  /** The luminous core on the chest. It carries the glow the pose drives. */
  core: Mesh | null;
}

const emptyArm = (): ArmJoints => ({ shoulder: null, elbow: null });

const SIDES = [
  { side: 'left' as const, x: -0.32 },
  { side: 'right' as const, x: 0.32 },
];

function applyPose(rig: Rig, pose: BodyPose): void {
  if (rig.spine) rig.spine.rotation.x = pose.torsoLean;
  if (rig.torso) rig.torso.scale.set(pose.breath, 1, pose.breath);
  if (rig.head) {
    rig.head.rotation.y = pose.headYaw;
    rig.head.rotation.x = pose.headPitch;
  }
  // Forward lift is a negative rotation about x for a limb hanging down.
  for (const side of ['left', 'right'] as const) {
    const arm = rig.arms[side];
    const angles = pose[side];
    if (arm.shoulder) arm.shoulder.rotation.x = -angles.shoulder;
    if (arm.elbow) arm.elbow.rotation.x = -angles.elbow;
  }
  if (rig.core) {
    const material = rig.core.material as MeshStandardMaterial;
    material.emissiveIntensity = 0.4 + pose.glow * 2.2;
  }
}

interface FigureProps {
  presence: Presence;
  reducedMotion: boolean;
  gaze?: { x: number; y: number } | null;
}

function Figure({ presence, reducedMotion, gaze }: FigureProps) {
  const rig = useRef<Rig>({
    spine: null, head: null, torso: null, core: null,
    arms: { left: emptyArm(), right: emptyArm() },
  });
  // The latest presence, read inside the frame loop without re-rendering.
  const latest = useRef({ presence, reducedMotion, gaze });
  latest.current = { presence, reducedMotion, gaze };

  // The body is the presence's own hue (blue-indigo, from tokens). The state tone
  // is a separate status light, so a state change never recolours the presence.
  const colour = readToken('--presence-hue', NO_DOCUMENT_FALLBACK);
  const coreColour = readToken('--presence-hue-hi', NO_DOCUMENT_FALLBACK);
  const statusLight = toneColour(presence.tone);

  useFrame((state) => {
    const { presence: now, reducedMotion: still, gaze: target } = latest.current;
    const pose = poseFor(now.state, now.intensity, state.clock.elapsedTime, {
      reducedMotion: still,
      gazeX: target ? target.x : state.pointer.x,
      gazeY: target ? target.y : state.pointer.y,
    });
    applyPose(rig.current, pose);
  });

  const body = { color: colour, roughness: 0.42, metalness: 0.35,
    emissive: colour, emissiveIntensity: 0.22 };

  return (
    <group position={[0, -0.95, 0]}>
      {/* Pelvis and legs. */}
      <group position={[0, 0.95, 0]}>
        <mesh position={[0, 0.02, 0]}>
          <capsuleGeometry args={[0.17, 0.12, 6, 12]} />
          <meshStandardMaterial {...body} />
        </mesh>
        {[-0.1, 0.1].map((x) => (
          <group key={x} position={[x, -0.05, 0]}>
            <mesh position={[0, -0.3, 0]}>
              <capsuleGeometry args={[0.09, 0.45, 6, 10]} />
              <meshStandardMaterial {...body} />
            </mesh>
            <mesh position={[0, -0.78, 0]}>
              <capsuleGeometry args={[0.08, 0.42, 6, 10]} />
              <meshStandardMaterial {...body} />
            </mesh>
            <mesh position={[0, -1.02, 0.07]}>
              <boxGeometry args={[0.16, 0.08, 0.3]} />
              <meshStandardMaterial {...body} />
            </mesh>
          </group>
        ))}

        {/* Torso, neck, head. The spine pivots at the waist. */}
        <group ref={(g) => { rig.current.spine = g; }} position={[0, 0.1, 0]}>
          <mesh ref={(m) => { rig.current.torso = m; }} position={[0, 0.3, 0]}>
            <capsuleGeometry args={[0.21, 0.4, 8, 14]} />
            <meshStandardMaterial {...body} />
          </mesh>
          {/* Chest core, the luminous centre of the reference picture. */}
          <mesh ref={(m) => { rig.current.core = m; }} position={[0, 0.34, 0.2]}>
            <sphereGeometry args={[0.07, 16, 12]} />
            <meshStandardMaterial color={coreColour} emissive={coreColour} emissiveIntensity={0.6} />
          </mesh>
          <group position={[0, 0.6, 0]}>
            <group ref={(g) => { rig.current.head = g; }}>
              <mesh position={[0, 0.15, 0]}>
                <sphereGeometry args={[0.19, 24, 18]} />
                <meshStandardMaterial {...body} />
              </mesh>
              {/* Status light on the crown: the state tone, as a small lamp. */}
              <mesh position={[0, 0.42, 0]}>
                <sphereGeometry args={[0.03, 10, 8]} />
                <meshStandardMaterial color={statusLight} emissive={statusLight} emissiveIntensity={1.2} />
              </mesh>
            </group>
          </group>

          {/* Arms: each shoulder and elbow is a joint. */}
          {SIDES.map(({ side, x }) => (
            <group
              key={side}
              position={[x, 0.48, 0]}
              ref={(g) => { rig.current.arms[side].shoulder = g; }}
            >
              <mesh position={[0, -0.2, 0]}>
                <capsuleGeometry args={[0.07, 0.3, 6, 10]} />
                <meshStandardMaterial {...body} />
              </mesh>
              <group position={[0, -0.42, 0]} ref={(g) => { rig.current.arms[side].elbow = g; }}>
                <mesh position={[0, -0.16, 0]}>
                  <capsuleGeometry args={[0.06, 0.28, 6, 10]} />
                  <meshStandardMaterial {...body} />
                </mesh>
                <mesh position={[0, -0.34, 0]}>
                  <sphereGeometry args={[0.08, 12, 10]} />
                  <meshStandardMaterial {...body} />
                </mesh>
              </group>
            </group>
          ))}
        </group>
      </group>
    </group>
  );
}

export function LivePresence3D({ presence, reducedMotion, size, onActivate, fallback, gaze }: LivePresence3DProps) {
  const [canDraw] = useState(() => webglAvailable());
  if (!canDraw) return <>{fallback ?? null}</>;

  return (
    <div
      className="live-presence-3d"
      style={{ width: size, height: size, position: 'relative' }}
    >
      <Canvas
        // Reduced motion draws one frame and stops. Otherwise it draws each frame.
        frameloop={reducedMotion ? 'demand' : 'always'}
        dpr={[1, 1.5]}
        camera={{ position: [0, 0.4, 4.2], fov: 34 }}
        gl={{ alpha: true, antialias: true }}
      >
        <ambientLight intensity={0.6} />
        <directionalLight position={[2, 3, 4]} intensity={1.2} />
        <Figure presence={presence} reducedMotion={reducedMotion} gaze={gaze} />
      </Canvas>
      {/* The accessible control. Enter and Space do what a click does. */}
      <button
        type="button"
        onClick={() => onActivate?.()}
        aria-label={`AI presence. ${presence.reason}`}
        disabled={!onActivate}
        style={{
          position: 'absolute', inset: 0, background: 'transparent', border: 0,
          cursor: onActivate ? 'pointer' : 'default', padding: 0,
        }}
      >
        <span className="sr-only" style={{ position: 'absolute', left: -9999 }}>{presence.reason}</span>
      </button>
    </div>
  );
}

export default LivePresence3D;
