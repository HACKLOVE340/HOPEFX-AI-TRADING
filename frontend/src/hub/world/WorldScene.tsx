/**
 * hub/world/WorldScene.tsx — the presence world's 3D chamber.
 *
 * A ring floor, a central dais and one room per drawable department, placed by
 * `worldLayout.ts` (which is where the logic is, and where it is tested; jsdom
 * has no WebGL). Colours are read from `index.css` tokens at load, because a
 * canvas is not the cascade. Reduced motion stops the render loop: the scene is
 * drawn once and does not turn.
 *
 * Decoration only: it is `aria-hidden` in its parent, and every fact it draws is
 * in the text equivalent beside it. Loaded lazily so three.js stays out of the
 * main bundle.
 */

import { useEffect, useMemo, useRef } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { AdditiveBlending, BufferAttribute, BufferGeometry, CanvasTexture, DoubleSide, PlaneGeometry, SRGBColorSpace, type Group } from 'three';

import { readToken } from '../themeTokens';
import { panelSlots, type WorldRoom } from './worldLayout';
import type { PanelView } from './worldPanels';

// Used only where no document exists (tests, server rendering).
const NO_DOCUMENT_FALLBACK = 'white';

interface Palette {
  holo: string;
  bright: string;
  mid: string;
  deep: string;
  particle: string;
  dim: string;
}

function palette(): Palette {
  return {
    holo: readToken('--holo', NO_DOCUMENT_FALLBACK),
    bright: readToken('--holo-bright', NO_DOCUMENT_FALLBACK),
    mid: readToken('--hologram-mid', NO_DOCUMENT_FALLBACK),
    deep: readToken('--hologram-deep', NO_DOCUMENT_FALLBACK),
    particle: readToken('--hologram-particle', NO_DOCUMENT_FALLBACK),
    dim: readToken('--text-muted', NO_DOCUMENT_FALLBACK),
  };
}

/** A fixed, seeded star field: decoration, not data, so it never changes. */
function starGeometry(count: number): BufferGeometry {
  let seed = 20261130;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const pos = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) {
    const r = 18 + rand() * 14;
    const t = rand() * Math.PI * 2;
    const y = rand() * 14 - 2;
    pos[i * 3] = Math.cos(t) * r;
    pos[i * 3 + 1] = y;
    pos[i * 3 + 2] = Math.sin(t) * r;
  }
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(pos, 3));
  return g;
}

function Floor({ c }: { c: Palette }) {
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <circleGeometry args={[11, 96]} />
        <meshStandardMaterial color={c.deep} roughness={0.9} metalness={0.1} />
      </mesh>
      {[1.6, 2.4, 4.2, 6, 8, 10].map((r, i) => (
        <mesh key={r} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01 + i * 0.001, 0]}>
          <ringGeometry args={[r - 0.025, r + 0.025, 128]} />
          <meshBasicMaterial color={i === 3 ? c.bright : c.mid} transparent opacity={i === 3 ? 0.8 : 0.45} side={DoubleSide} blending={AdditiveBlending} />
        </mesh>
      ))}
      <mesh position={[0, 0.06, 0]}>
        <cylinderGeometry args={[1.5, 1.6, 0.12, 64]} />
        <meshStandardMaterial color={c.deep} emissive={c.mid} emissiveIntensity={0.35} />
      </mesh>
    </group>
  );
}

/** A department drawn as a small house, as in the reference: walls, pitched roof, lit door, sign. */
function Room({ room, c }: { room: WorldRoom; c: Palette }) {
  const [x, z] = room.position;
  return (
    <group position={[x, 0, z]} rotation={[0, room.facing, 0]} scale={0.62}>
      <mesh position={[0, 0.05, 0]}>
        <boxGeometry args={[1.9, 0.1, 1.5]} />
        <meshStandardMaterial color={c.deep} emissive={c.mid} emissiveIntensity={0.25} />
      </mesh>
      <mesh position={[0, 0.6, 0]}>
        <boxGeometry args={[1.4, 1.0, 1.1]} />
        <meshStandardMaterial color={c.deep} emissive={c.mid} emissiveIntensity={0.3} roughness={0.6} />
      </mesh>
      <mesh position={[0, 1.38, 0]} rotation={[0, Math.PI / 4, 0]}>
        <coneGeometry args={[1.12, 0.6, 4]} />
        <meshStandardMaterial color={c.mid} emissive={c.mid} emissiveIntensity={0.35} roughness={0.5} />
      </mesh>
      <mesh position={[0, 0.42, 0.56]}>
        <planeGeometry args={[0.34, 0.62]} />
        <meshBasicMaterial color={c.bright} transparent opacity={0.9} side={DoubleSide} />
      </mesh>
      {[-0.42, 0.42].map((wx) => (
        <mesh key={wx} position={[wx, 0.72, 0.56]}>
          <planeGeometry args={[0.24, 0.22]} />
          <meshBasicMaterial color={c.holo} transparent opacity={0.7} side={DoubleSide} />
        </mesh>
      ))}
    </group>
  );
}

const STATE_WORD: Record<string, string> = { live: 'LIVE', stale: 'STALE', unmeasured: 'UNMEASURED', unavailable: 'UNAVAILABLE', denied: 'DENIED' };

/** Draw a panel's measured title, state and text onto a canvas texture. */
function panelTexture(v: PanelView, c: Palette): CanvasTexture | null {
  if (typeof document === 'undefined') return null;
  const cv = document.createElement('canvas');
  cv.width = 512;
  cv.height = 320;
  const g = cv.getContext('2d');
  if (!g) return null;
  g.clearRect(0, 0, cv.width, cv.height);
  g.fillStyle = c.bright;
  g.font = '600 34px system-ui, sans-serif';
  g.fillText(v.title.toUpperCase(), 28, 58);
  g.fillStyle = v.state === 'live' ? c.particle : c.dim;
  g.font = '500 22px system-ui, sans-serif';
  g.fillText(STATE_WORD[v.state] ?? v.state.toUpperCase(), 28, 98);
  g.fillStyle = c.holo;
  g.font = '400 24px system-ui, sans-serif';
  const words = v.text.split(/\s+/);
  let line = '';
  let y = 148;
  for (const w of words) {
    const next = line ? `${line} ${w}` : w;
    if (g.measureText(next).width > cv.width - 56) {
      g.fillText(line, 28, y);
      y += 32;
      line = w;
      if (y > cv.height - 20) break;
    } else line = next;
  }
  if (line && y <= cv.height - 20) g.fillText(line, 28, y);
  const t = new CanvasTexture(cv);
  t.colorSpace = SRGBColorSpace;
  return t;
}

/** A glass panel on its own floor ring: the reference's five panels. */
function GlassPanel({ view, c, slot }: { view: PanelView; c: Palette; slot: ReturnType<typeof panelSlots>[number] }) {
  const tex = useMemo(() => panelTexture(view, c), [view, c]);
  useEffect(() => () => tex?.dispose(), [tex]);
  const [x, y, z] = slot.position;
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]}>
        <ringGeometry args={[slot.ring - 0.02, slot.ring + 0.02, 128]} />
        <meshBasicMaterial color={c.mid} transparent opacity={0.5} side={DoubleSide} blending={AdditiveBlending} />
      </mesh>
      <group position={[x, y, z]} rotation={[slot.tilt, slot.facing, 0]}>
        <mesh>
          <planeGeometry args={[1.9, 1.2]} />
          <meshStandardMaterial color={c.deep} transparent opacity={0.35} emissive={c.mid} emissiveIntensity={0.15} side={DoubleSide} />
        </mesh>
        <lineSegments position={[0, 0, 0.002]}>
          <edgesGeometry args={[new PlaneGeometry(1.9, 1.2)]} />
          <lineBasicMaterial color={c.bright} transparent opacity={0.7} />
        </lineSegments>
        {tex && (
          <mesh position={[0, 0, 0.004]}>
            <planeGeometry args={[1.8, 1.125]} />
            <meshBasicMaterial map={tex} transparent side={DoubleSide} />
          </mesh>
        )}
      </group>
    </group>
  );
}

function World({ rooms, reducedMotion, panels, yaw }: { rooms: WorldRoom[]; reducedMotion: boolean; panels: PanelView[]; yaw: number }) {
  const c = useMemo(palette, []);
  const stars = useMemo(() => starGeometry(900), []);
  const slots = useMemo(() => panelSlots(), []);
  const turn = useRef<Group>(null);
  const rings = useRef<Group>(null);
  const { invalidate } = useThree();
  // Look-around: the operator's chosen yaw. Eased with full motion, applied at
  // once under reduced motion (one frame per change). The scene no longer turns
  // on its own: a world that drifts while being read is what made cards jitter.
  useEffect(() => {
    if (reducedMotion && turn.current) {
      turn.current.rotation.y = yaw;
      invalidate();
    }
  }, [yaw, reducedMotion, invalidate]);
  useFrame((_, dt) => {
    if (reducedMotion || !turn.current) return;
    if (rings.current) rings.current.rotation.y += dt * 0.03;
    const r = turn.current.rotation;
    r.y += (yaw - r.y) * Math.min(1, dt * 6);
  });
  return (
    <>
      <ambientLight intensity={0.35} />
      <pointLight position={[0, 6, 0]} intensity={30} color={c.particle} />
      <pointLight position={[0, 2, 6]} intensity={12} color={c.holo} />
      <points geometry={stars}>
        <pointsMaterial color={c.particle} size={0.06} sizeAttenuation transparent opacity={0.8} />
      </points>
      <group ref={turn}>
        <group ref={rings}><Floor c={c} /></group>
        {rooms.map((r) => <Room key={r.key} room={r} c={c} />)}
        {slots.map((slot) => {
          const v = panels.find((p) => p.id === slot.id);
          return v ? <GlassPanel key={slot.id} view={v} c={c} slot={slot} /> : null;
        })}
      </group>
    </>
  );
}

export interface WorldSceneProps {
  rooms: WorldRoom[];
  reducedMotion: boolean;
  /** The five reference panels, measured (the same text as the text equivalent). */
  panels: PanelView[];
  /** Look-around yaw in radians; 0 is the front view. */
  yaw: number;
}

export default function WorldScene({ rooms, reducedMotion, panels, yaw }: WorldSceneProps) {
  return (
    <Canvas
      style={{ position: 'absolute', inset: 0 }}
      frameloop={reducedMotion ? 'demand' : 'always'}
      dpr={[1, 1.5]}
      camera={{ position: [0, 3.4, 10.5], fov: 46 }}
      onCreated={({ camera }) => camera.lookAt(0, 0.4, 0)}
      gl={{ alpha: true, antialias: true }}
    >
      <World rooms={rooms} reducedMotion={reducedMotion} panels={panels} yaw={yaw} />
    </Canvas>
  );
}
