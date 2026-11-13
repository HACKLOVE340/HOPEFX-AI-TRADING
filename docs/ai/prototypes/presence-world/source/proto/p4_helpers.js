/* ---- pass 4 helpers: face placement, branching capillary networks, bones seen through skin ---- */
function headFrontZ(y) { let best = 1e9, z = 0.28; const keys = BODY.head; for (let i = 0; i <= 160; i++) { const [yy, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, (i / 160) * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); z = cz + rz; } } return z; }
function headWidth(y) { let best = 1e9, w = 0.25; const keys = BODY.head; for (let i = 0; i <= 160; i++) { const [yy, rx] = sampleKeys(keys, (i / 160) * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); w = rx; } } return w; }
function tOfY(keys, y) { let best = 1e9, tt = 0; for (let i = 0; i <= 200; i++) { const s = i / 200; const [yy] = sampleKeys(keys, s * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); tt = s; } } return tt; }
const rngSeed = (seed) => { let x = seed >>> 0; return () => ((x = (Math.imul(x, 1664525) + 1013904223) >>> 0) / 4294967296); };
function surfPt(keys, t, theta, lift = 1.012) { const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, clamp(t, 0, 1) * (keys.length - 1)); return V(cx + Math.cos(theta) * rx * lift, y, cz + Math.sin(theta) * rz * lift); }
/* branching vessels that crawl over the loft surface: start points grow, wander and fork (deterministic) */
function branchNet(parent, keys, { starts, depth = 3, life = 16, op = 0.4, color = COL.hi, seed = 1, step = 0.045, t0 = 0, t1 = 1, leg = false, aspect = 2.4 }) {
  const R = rngSeed(seed); const pos = [];
  const grow = (t, th, dT, dH, d, n) => {
    let p = surfPt(keys, t, th);
    for (let i = 0; i < n; i++) {
      dT += (R() - 0.5) * 0.7; dH += (R() - 0.5) * 0.7; const m = Math.hypot(dT, dH) || 1;
      const nt = clamp(t + (dT / m) * step * 0.5, t0, t1), nth = th + (dH / m) * step * aspect; const q = surfPt(keys, nt, nth);
      pos.push(p.x, p.y, p.z, q.x, q.y, q.z); p = q; t = nt; th = nth;
      if (d > 0 && R() < 0.2) grow(t, th, dT * 0.4 + (R() - 0.5) * 1.4, dH * -0.5 + (R() - 0.5) * 1.4, d - 1, Math.floor(n * 0.62));
    }
  };
  for (const [t, th, dT, dH] of starts) grow(t, th, dT, dH, depth, life);
  const ln = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)), lineMat(color, op));
  parent.add(ln); if (leg) legLines.push([ln, op]); return ln;
}
const boneMats = [];
function boneMat(op) { const m = new THREE.MeshBasicMaterial({ color: '#b8c4ff', transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false }); boneMats.push(m); return m; }
function bone(parent, a, b, r, op = 0.16) {
  const d = V(b[0] - a[0], b[1] - a[1], b[2] - a[2]); const len = d.length();
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 0.8, len, 8), boneMat(op)); m.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
  m.quaternion.setFromUnitVectors(V(0, 1, 0), d.normalize()); m.renderOrder = 3; parent.add(m);
  for (const e of [a, b]) { const k = new THREE.Mesh(new THREE.SphereGeometry(r * 1.7, 10, 8), boneMat(op)); k.position.set(e[0], e[1], e[2]); k.renderOrder = 3; parent.add(k); }
}
function irisTexture() { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'); const gr = g.createRadialGradient(32, 32, 0, 32, 32, 30); gr.addColorStop(0, 'rgba(20,16,60,0.9)'); gr.addColorStop(0.2, 'rgba(60,50,150,0.9)'); gr.addColorStop(0.55, 'rgba(190,200,255,1)'); gr.addColorStop(0.85, 'rgba(120,140,255,0.8)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fillRect(0, 0, 64, 64); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; }
