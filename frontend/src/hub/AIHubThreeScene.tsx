import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { readToken } from './themeTokens';

export type AIHubThreeSceneProps = {
  mode: 'world' | 'chamber';
  reducedMotion?: boolean;
};

type SceneMotion = {
  tick: (elapsed: number) => void;
};

// Colours are read from the theme tokens in index.css, so the scene follows the
// obsidian palette and the light theme. Getters read at scene build, not at import,
// because the stylesheet may not be applied when this module loads. The fallback is
// used only without a document (tests, server rendering).
const tok = (name: string) => readToken(name, 'gray');
const palette = {
  get silver() { return tok('--text-dim'); },
  get pale() { return tok('--text-strong'); },
  get cyan() { return tok('--info'); },
  get violet() { return tok('--ai-model'); },
};

function makeMaterial(color: string, opacity: number, roughness = 0.48) {
  return new THREE.MeshStandardMaterial({
    color,
    metalness: 0.72,
    roughness,
    transparent: opacity < 1,
    opacity,
    depthWrite: opacity >= 1,
  });
}

function addOrbitalLine(
  parent: THREE.Object3D,
  radiusX: number,
  radiusZ: number,
  y: number,
  color: string,
  opacity: number,
  segments = 120,
) {
  const points: THREE.Vector3[] = [];
  for (let i = 0; i < segments; i += 1) {
    const angle = (i / segments) * Math.PI * 2;
    points.push(new THREE.Vector3(Math.cos(angle) * radiusX, y, Math.sin(angle) * radiusZ));
  }
  const geometry = new THREE.BufferGeometry().setFromPoints(points);
  const material = new THREE.LineBasicMaterial({ color, transparent: true, opacity, depthWrite: false });
  const line = new THREE.LineLoop(geometry, material);
  parent.add(line);
  return line;
}

function addGlowSphere(
  parent: THREE.Object3D,
  position: THREE.Vector3,
  radius: number,
  color: string,
  opacity = 0.72,
) {
  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 18, 12),
    new THREE.MeshBasicMaterial({ color, transparent: opacity < 1, opacity, depthWrite: false }),
  );
  sphere.position.copy(position);
  parent.add(sphere);
  return sphere;
}

function addArch(
  parent: THREE.Object3D,
  options: { x: number; y: number; z: number; width: number; height: number; color: string; opacity: number; depth?: number },
) {
  const { x, y, z, width, height, color, opacity } = options;
  const half = width / 2;
  const spring = height * 0.57;
  const shoulder = half * 0.82;
  const shape = new THREE.Shape();
  shape.moveTo(-half, 0);
  shape.lineTo(-half, spring);
  shape.quadraticCurveTo(-half, height, 0, height);
  shape.quadraticCurveTo(half, height, half, spring);
  shape.lineTo(half, 0);
  shape.lineTo(-half, 0);

  const opening = new THREE.Path();
  opening.moveTo(shoulder, 0);
  opening.lineTo(shoulder, spring * 0.9);
  opening.quadraticCurveTo(shoulder, height * 0.76, 0, height * 0.76);
  opening.quadraticCurveTo(-shoulder, height * 0.76, -shoulder, spring * 0.9);
  opening.lineTo(-shoulder, 0);
  opening.lineTo(shoulder, 0);
  shape.holes.push(opening);

  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: options.depth ?? 0.16,
    bevelEnabled: false,
    curveSegments: 12,
  });
  const arch = new THREE.Mesh(geometry, makeMaterial(color, opacity, 0.34));
  arch.position.set(x, y, z);
  parent.add(arch);
  return arch;
}

function addPillar(parent: THREE.Object3D, x: number, y: number, z: number, width: number, height: number, color: string, opacity: number) {
  const pillar = new THREE.Mesh(
    new THREE.BoxGeometry(width, height, width),
    makeMaterial(color, opacity, 0.38),
  );
  pillar.position.set(x, y + height / 2, z);
  parent.add(pillar);
  return pillar;
}

function addStars(parent: THREE.Object3D, count: number, spread: number, seed: number) {
  // Deterministic tiny star field: keeps the scene stable across mode changes and renders.
  let state = seed >>> 0;
  const random = () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
  const positions = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) {
    positions[i * 3] = (random() - 0.5) * spread * 2;
    positions[i * 3 + 1] = random() * spread * 0.92 + 0.15;
    positions[i * 3 + 2] = (random() - 0.5) * spread * 1.6 - 2;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const points = new THREE.Points(
    geometry,
    new THREE.PointsMaterial({
      color: palette.pale,
      size: 0.026,
      sizeAttenuation: true,
      transparent: true,
      opacity: 0.48,
      depthWrite: false,
    }),
  );
  parent.add(points);
  return points;
}

function createWorld(scene: THREE.Scene): SceneMotion {
  const drift = new THREE.Group();
  scene.add(drift);

  const floorY = -1.24;
  addOrbitalLine(drift, 7.4, 3.5, floorY, palette.silver, 0.24);
  addOrbitalLine(drift, 5.9, 2.72, floorY + 0.025, palette.cyan, 0.17);
  addOrbitalLine(drift, 4.05, 1.8, floorY + 0.045, palette.violet, 0.13);

  // A few quiet orbital markers, plus translucent planets at the scene edges.
  const nodes = [
    { x: -5.3, z: -0.9, color: palette.cyan, size: 0.075 },
    { x: 4.6, z: 0.5, color: palette.violet, size: 0.09 },
    { x: 1.4, z: 2.6, color: palette.pale, size: 0.055 },
    { x: -2.8, z: 1.3, color: palette.cyan, size: 0.05 },
  ];
  nodes.forEach((node) => {
    addGlowSphere(drift, new THREE.Vector3(node.x, floorY + 0.04, node.z), node.size, node.color, 0.88);
  });

  const planetA = new THREE.Mesh(
    new THREE.SphereGeometry(0.48, 28, 20),
    new THREE.MeshPhysicalMaterial({
      color: tok('--text-muted'), metalness: 0.28, roughness: 0.2, transmission: 0.48,
      transparent: true, opacity: 0.58, thickness: 0.8, clearcoat: 0.8, depthWrite: false,
    }),
  );
  planetA.position.set(-5.25, 1.15, -2.4);
  drift.add(planetA);
  const planetB = new THREE.Mesh(
    new THREE.SphereGeometry(0.24, 20, 16),
    new THREE.MeshPhysicalMaterial({
      color: palette.violet, metalness: 0.24, roughness: 0.2, transmission: 0.5,
      transparent: true, opacity: 0.52, thickness: 0.5, depthWrite: false,
    }),
  );
  planetB.position.set(4.9, 0.18, -2.7);
  drift.add(planetB);
  addOrbitalLine(drift, 0.7, 0.38, 1.15, palette.cyan, 0.4, 72).position.set(-5.25, 1.15, -2.4);
  addOrbitalLine(drift, 0.38, 0.22, 0.18, palette.violet, 0.35, 72).position.set(4.9, 0.18, -2.7);

  // A distant, open citadel arch: an architectural landmark, not a competing focal point.
  const citadel = new THREE.Group();
  citadel.position.set(0, -1.08, -5.2);
  citadel.scale.setScalar(0.82);
  scene.add(citadel);
  addArch(citadel, { x: 0, y: 0, z: 0, width: 3.45, height: 3.5, color: palette.silver, opacity: 0.38, depth: 0.2 });
  addPillar(citadel, -2.08, 0, 0.08, 0.38, 2.95, palette.silver, 0.39);
  addPillar(citadel, 2.08, 0, 0.08, 0.38, 2.95, palette.silver, 0.39);
  addPillar(citadel, -2.66, 0, -0.08, 0.56, 3.55, tok('--text-muted'), 0.32);
  addPillar(citadel, 2.66, 0, -0.08, 0.56, 3.55, tok('--text-muted'), 0.32);
  addOrbitalLine(citadel, 3.15, 1.05, 0.06, palette.cyan, 0.2, 96);
  addGlowSphere(citadel, new THREE.Vector3(0, 1.05, 0.2), 0.085, palette.cyan, 0.76);

  const stars = addStars(scene, 250, 10, 87231);
  return {
    tick: (elapsed) => {
      drift.rotation.y = Math.sin(elapsed * 0.12) * 0.025;
      stars.rotation.y = elapsed * 0.003;
      planetA.rotation.y = elapsed * 0.08;
      planetB.rotation.x = elapsed * 0.06;
    },
  };
}

function createChamber(scene: THREE.Scene): SceneMotion {
  const chamber = new THREE.Group();
  scene.add(chamber);

  // Layered portals and ribs create a clear, spacious interior silhouette.
  addArch(chamber, { x: 0, y: -1.12, z: -4.7, width: 8.5, height: 6.3, color: tok('--text-muted'), opacity: 0.22, depth: 0.22 });
  addArch(chamber, { x: 0, y: -1.08, z: -3.65, width: 6.7, height: 5.2, color: palette.silver, opacity: 0.31, depth: 0.18 });
  addArch(chamber, { x: 0, y: -1.04, z: -2.62, width: 4.85, height: 4.05, color: palette.cyan, opacity: 0.38, depth: 0.14 });
  addArch(chamber, { x: 0, y: -1.0, z: -1.75, width: 3.05, height: 2.95, color: palette.violet, opacity: 0.46, depth: 0.11 });

  for (const side of [-1, 1]) {
    for (let tier = 0; tier < 3; tier += 1) {
      const x = side * (3.3 + tier * 0.45);
      const z = -4.35 + tier * 0.55;
      const height = 2.25 + (2 - tier) * 0.38;
      addPillar(chamber, x, -1.12, z, 0.2, height, tier === 1 ? palette.cyan : palette.silver, 0.22 + tier * 0.055);
      addGlowSphere(chamber, new THREE.Vector3(x, height - 0.95, z + 0.14), 0.055, tier === 1 ? palette.cyan : palette.violet, 0.82);
    }
  }

  const platform = new THREE.Mesh(
    new THREE.CylinderGeometry(3.65, 4.35, 0.22, 64, 1, false),
    makeMaterial(tok('--raised'), 0.48, 0.42),
  );
  platform.position.set(0, -1.32, 0.05);
  chamber.add(platform);
  addOrbitalLine(chamber, 4.2, 2.1, -1.185, palette.cyan, 0.32, 128);
  addOrbitalLine(chamber, 3.3, 1.65, -1.17, palette.violet, 0.25, 128);
  addOrbitalLine(chamber, 1.9, 0.98, -1.155, palette.pale, 0.18, 96);

  const portal = new THREE.Mesh(
    new THREE.TorusGeometry(1.02, 0.026, 8, 96),
    new THREE.MeshBasicMaterial({ color: palette.cyan, transparent: true, opacity: 0.66, depthWrite: false }),
  );
  portal.position.set(0, 0.72, -1.48);
  chamber.add(portal);
  const portalInner = new THREE.Mesh(
    new THREE.TorusGeometry(0.78, 0.012, 6, 80),
    new THREE.MeshBasicMaterial({ color: palette.violet, transparent: true, opacity: 0.4, depthWrite: false }),
  );
  portalInner.position.copy(portal.position);
  portalInner.position.z += 0.025;
  chamber.add(portalInner);

  const stars = addStars(scene, 170, 9, 29861);
  return {
    tick: (elapsed) => {
      chamber.rotation.y = Math.sin(elapsed * 0.1) * 0.012;
      portal.rotation.z = elapsed * 0.035;
      portalInner.rotation.z = -elapsed * 0.024;
      stars.rotation.y = elapsed * 0.002;
    },
  };
}

function disposeScene(scene: THREE.Scene) {
  scene.traverse((object) => {
    const mesh = object as THREE.Object3D & {
      geometry?: THREE.BufferGeometry;
      material?: THREE.Material | THREE.Material[];
    };
    mesh.geometry?.dispose();
    const materials = mesh.material
      ? (Array.isArray(mesh.material) ? mesh.material : [mesh.material])
      : [];
    materials.forEach((material) => material.dispose());
  });
}

/** Decorative spatial layer; all interaction and accessible content belongs to the DOM overlay. */
export default function AIHubThreeScene({ mode, reducedMotion }: AIHubThreeSceneProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [systemReducedMotion, setSystemReducedMotion] = useState(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });
  const isReducedMotion = reducedMotion ?? systemReducedMotion;

  useEffect(() => {
    if (reducedMotion !== undefined || typeof window.matchMedia !== 'function') return;
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setSystemReducedMotion(query.matches);
    update();
    query.addEventListener?.('change', update);
    return () => query.removeEventListener?.('change', update);
  }, [reducedMotion]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let renderer: THREE.WebGLRenderer | undefined;
    let scene: THREE.Scene | undefined;
    let resizeObserver: ResizeObserver | undefined;
    let fallbackResize: (() => void) | undefined;
    let frameId = 0;
    let disposed = false;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: false,
        powerPreference: 'low-power',
        stencil: false,
        depth: true,
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setClearColor(0x000000, 0);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 0.84;
      renderer.domElement.setAttribute('aria-hidden', 'true');
      renderer.domElement.style.display = 'block';
      renderer.domElement.style.width = '100%';
      renderer.domElement.style.height = '100%';
      renderer.domElement.style.pointerEvents = 'none';
      host.appendChild(renderer.domElement);

      scene = new THREE.Scene();
      scene.background = null;
      scene.add(new THREE.HemisphereLight(tok('--info'), tok('--bg'), mode === 'world' ? 0.72 : 0.86));
      const keyLight = new THREE.DirectionalLight(tok('--text-strong'), 1.2);
      keyLight.position.set(-4, 7, 6);
      scene.add(keyLight);
      const cyanLight = new THREE.PointLight(palette.cyan, mode === 'world' ? 2.1 : 2.8, 14, 2);
      cyanLight.position.set(-3.2, 1.1, 1.4);
      scene.add(cyanLight);
      const violetLight = new THREE.PointLight(palette.violet, mode === 'world' ? 1.2 : 2, 12, 2);
      violetLight.position.set(3.5, 1.4, -1.8);
      scene.add(violetLight);

      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 80);
      camera.position.set(0, 2.45, 11.5);
      camera.lookAt(0, 0.45, -0.65);
      const motion = mode === 'world' ? createWorld(scene) : createChamber(scene);
      const clock = new THREE.Clock();

      const resize = () => {
        if (!renderer || !host) return;
        const width = Math.max(1, host.clientWidth);
        const height = Math.max(1, host.clientHeight);
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
        renderer.render(scene!, camera);
      };
      resize();
      if (typeof ResizeObserver !== 'undefined') {
        resizeObserver = new ResizeObserver(resize);
        resizeObserver.observe(host);
      } else {
        fallbackResize = resize;
        window.addEventListener('resize', resize);
      }

      const animate = () => {
        if (disposed || !renderer || !scene) return;
        const elapsed = clock.getElapsedTime();
        motion.tick(elapsed);
        renderer.render(scene, camera);
        frameId = window.requestAnimationFrame(animate);
      };
      if (!isReducedMotion) frameId = window.requestAnimationFrame(animate);
    } catch {
      // WebGL may be disabled, unavailable, or rejected by a constrained device.
      if (scene) disposeScene(scene);
      if (renderer) {
        renderer.dispose();
        renderer.domElement.remove();
      }
      host.replaceChildren();
      return;
    }

    return () => {
      disposed = true;
      if (frameId) window.cancelAnimationFrame(frameId);
      resizeObserver?.disconnect();
      if (fallbackResize) window.removeEventListener('resize', fallbackResize);
      if (scene) disposeScene(scene);
      renderer?.dispose();
      renderer?.domElement.remove();
    };
  }, [mode, isReducedMotion]);

  return (
    <div
      ref={hostRef}
      aria-hidden="true"
      style={{
        position: 'absolute',
        inset: 0,
        overflow: 'hidden',
        pointerEvents: 'none',
        userSelect: 'none',
      }}
    />
  );
}
