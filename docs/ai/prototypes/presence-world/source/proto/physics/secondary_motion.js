/*
 * secondary_motion.js: secondary motion (hair, cords, loose cloth) for skinned characters.
 *
 * Our own implementation, written from a short design description (Verlet particles pinned to the animated pose,
 * fixed substeps, length lock, angle limit, simple colliders). The idea of "pose-following bone chains with damping,
 * stiffness and collision" is inspired by KawaiiPhysics (https://github.com/pafuhana1213/KawaiiPhysics, MIT):
 *   Copyright (c) 2019-2026 pafuhana1213
 * No source text was copied or translated. If a legal reviewer judges any substantial portion to be derived,
 * the MIT notice above must travel with it. The owner or a legal reviewer decides.
 *
 * No dependency except THREE, which the caller passes in.
 *
 * Per-frame order (the caller owns this): AnimationMixer.update -> aim/look/pose bone logic -> sm.update(dt) -> render.
 * Reduced motion: call sm.setEnabled(false). Bones then keep the animated pose and the module does no work.
 */

const DEG = Math.PI / 180;

/* ---------------- presets: values are fractions or per-second, independent of model scale ---------------- */
export const PRESETS = {
  pigtails: { damping: 0.10, stiffness: 0.10, stiffnessTail: 0.6, worldFollow: 0.30, gravity: 0.22, angleLimitDeg: 70, stretch: 0.02, radius: 0.012 },
  hair: { damping: 0.12, stiffness: 0.10, stiffnessTail: 0.5, worldFollow: 0.30, gravity: 0.45, angleLimitDeg: 60, stretch: 0.02, radius: 0.010 },
  tail: { damping: 0.08, stiffness: 0.06, stiffnessTail: 0.6, worldFollow: 0.35, gravity: 0.40, angleLimitDeg: 80, stretch: 0.02, radius: 0.015 },
  cord: { damping: 0.07, stiffness: 0.035, stiffnessTail: 0.7, worldFollow: 0.30, gravity: 0.9, angleLimitDeg: 90, stretch: 0.03, radius: 0.006 },
  looseCloth: { damping: 0.14, stiffness: 0.12, stiffnessTail: 0.5, worldFollow: 0.25, gravity: 0.5, angleLimitDeg: 45, stretch: 0.03, radius: 0.02 },
  ribbon: { damping: 0.06, stiffness: 0.05, stiffnessTail: 0.6, worldFollow: 0.35, gravity: 0.35, angleLimitDeg: 85, stretch: 0.02, radius: 0.008 },
};
/* name pattern -> preset. First match wins. */
export const NAME_RULES = [
  [/pig(tail)?|ponytail|braid/i, 'pigtails'], [/hair/i, 'hair'], [/tail/i, 'tail'], [/cord|cable|strap/i, 'cord'],
  [/ribbon|scarf|cape/i, 'ribbon'], [/skirt|hem|cloth/i, 'looseCloth'],
];
/* per-form: which chains to expect. 'auto' builds chains from bone names; [] means this form has no suitable bones. */
export const FORM_PRESETS = {
  woman: { chains: 'auto', colliders: 'mixamo' },
  man: { chains: [], colliders: null },        // Cesium Man has 19 joints and no loose parts
  mannequin: { chains: [], colliders: null },  // X Bot has 67 joints and no loose parts
  light: { chains: [], colliders: null },
};

/* ---------------- synthetic chain bones: for meshes whose loose parts are skinned rigidly to one bone ---------------- */
/*
 * Michelle's pigtails are 580 vertices each, skinned 100 percent to the Head bone, and her skeleton has no secondary bones.
 * addSyntheticChains() creates a short chain of bones under a parent bone and re-skins the selected vertices by distance
 * weighting along the chain axis (at most the parent bone plus two neighbouring chain bones per vertex, so the 4 skin slots suffice).
 * Call it right after the glTF is parsed, before the first mixer update and before any twin mesh is bound to the skeleton.
 *   selection: Uint8Array per vertex, 0 = untouched, k = belongs to chain k (1-based)
 *   returns { bones, chains: [{ name, bones }] } and rebinds `mesh` to a new Skeleton that includes the new bones.
 */
export function addSyntheticChains({ THREE, mesh, parentBone, selection, boneCount = 4, namePrefix = 'pig', headWeightUntil = 0.12 }) {
  mesh.updateWorldMatrix(true, true);
  const geo = mesh.geometry, pos = geo.attributes.position, si = geo.attributes.skinIndex, sw = geo.attributes.skinWeight;
  const oldSkel = mesh.skeleton, oldBones = oldSkel.bones.slice(), parentIdx = oldBones.indexOf(parentBone);
  if (parentIdx < 0) throw new Error('parent bone is not part of the mesh skeleton');
  const kinds = new Set(); for (let i = 0; i < selection.length; i++) if (selection[i]) kinds.add(selection[i]);
  const newBones = [], chains = [], v = new THREE.Vector3();
  mesh.skeleton.update();                                                  // vertex coordinates of a skinned mesh live in bind space: ask three for the skinned world position instead of using matrixWorld
  const toWorld = (i) => { mesh.getVertexPosition(i, v); return v.applyMatrix4(mesh.matrixWorld).clone(); };
  for (const k of [...kinds].sort()) {
    const ids = []; for (let i = 0; i < selection.length; i++) if (selection[i] === k) ids.push(i);
    const pts = ids.map(toWorld); const head = parentBone.getWorldPosition(new THREE.Vector3());
    let anchor = pts[0], best = Infinity; for (const p of pts) { const d = p.distanceToSquared(head); if (d < best) { best = d; anchor = p.clone(); } }
    let tip = pts[0], far = -1; for (const p of pts) { const d = p.distanceToSquared(anchor); if (d > far) { far = d; tip = p.clone(); } }
    const axis = tip.clone().sub(anchor), len = axis.length(); axis.divideScalar(len || 1);
    const bones = [], names = [];
    for (let b = 0; b < boneCount; b++) {
      const bone = new THREE.Bone(); bone.name = namePrefix + '_' + k + '_' + b; bone.userData.synthetic = true;
      const wp = anchor.clone().addScaledVector(axis, len * (b / (boneCount - 1)) * 0.96);
      (b === 0 ? parentBone : bones[b - 1]).add(bone);
      parentBone.updateWorldMatrix(true, false); if (b > 0) bones[b - 1].updateWorldMatrix(true, false);
      bone.position.copy(bone.parent.worldToLocal(wp.clone())); bone.updateMatrixWorld(true);
      bones.push(bone); names.push(bone.name);
    }
    newBones.push(...bones); chains.push({ name: namePrefix + '_' + k, bones });
    // re-skin by distance along the axis: hat functions over the chain, head share near the root
    const base = oldBones.length + newBones.length - boneCount;
    for (let n = 0; n < ids.length; n++) {
      const t = Math.min(1, Math.max(0, pts[n].clone().sub(anchor).dot(axis) / (len || 1))) * (boneCount - 1);
      const lo = Math.min(boneCount - 2, Math.floor(t)), f = t - lo;
      const hs = t < headWeightUntil * (boneCount - 1) ? 1 - t / (headWeightUntil * (boneCount - 1)) : 0;
      const wlo = (1 - f) * (1 - hs), whi = f * (1 - hs);
      const i = ids[n];
      si.setXYZW(i, parentIdx, base + lo, base + lo + 1, 0); sw.setXYZW(i, hs, wlo, whi, 0);
    }
  }
  si.needsUpdate = sw.needsUpdate = true;
  const bones = oldBones.concat(newBones); const inv = oldSkel.boneInverses.slice();
  mesh.updateWorldMatrix(true, true);
  const headM = parentBone.matrixWorld.clone().multiply(oldSkel.boneInverses[parentIdx]);   // skin matrix of the parent at bind
  for (const b of newBones) { b.updateWorldMatrix(true, false); inv.push(b.matrixWorld.clone().invert().multiply(headM)); }   // a vertex weighted only to a new bone looks the same as one on the parent at bind
  mesh.bind(new THREE.Skeleton(bones, inv), mesh.bindMatrix);
  return { bones: newBones, chains };
}

/* ---------------- the module ---------------- */
export function createSecondaryMotion({ THREE, skeleton, config = {} }) {
  const { Vector3, Quaternion, Matrix4 } = THREE;
  const cfg = Object.assign({ form: 'woman', unitsPerMeter: 1, substep: 1 / 60, maxSubsteps: 3, jumpThreshold: 0.5, teleportDistance: 0.6, teleportAngleDeg: 100, enabled: true, mapBoneName: null }, config);
  const form = FORM_PRESETS[cfg.form] || { chains: [], colliders: null };
  const G = 9.8 * cfg.unitsPerMeter;
  const user = { wind: 0, stiffness: null };                    // wind in 0..1, stiffness override (null = preset)
  const S = { frames: 0, msLast: 0, msSum: 0, msMax: 0, stretch: 0, nan: 0, jump: 0, teleports: 0, nodes: 0, chains: 0 };
  let enabled = cfg.enabled, acc = 0, time = 0, dbg = null;

  // scratch objects: nothing is allocated in update()
  const tp = new Vector3(), tq = new Quaternion(), ts = new Vector3(), d1 = new Vector3(), d2 = new Vector3(), qa = new Quaternion(), qb = new Quaternion(), qc = new Quaternion(), vv = new Vector3(), tgt = new Vector3(), wind = new Vector3(), m4 = new Matrix4(), qs = new Quaternion();

  /* ---- chains ---- */
  const chains = [];
  const bones = skeleton.bones;
  function presetFor(name) { for (const [re, p] of NAME_RULES) if (re.test(name)) return p; return 'hair'; }
  function buildChain(path, presetName) {
    const P = Object.assign({}, PRESETS[presetName]);
    const nodes = path.map((bone, i) => ({ bone, parent: i ? null : null, i, restQ: bone.quaternion.clone(), restLen: 0, pos: new Vector3(), prev: new Vector3(), pose: new Vector3(), poseQ: new Quaternion(), lastPose: new Vector3(), radius: P.radius * cfg.unitsPerMeter, ik: 0 }));
    for (let i = 1; i < nodes.length; i++) nodes[i].parent = nodes[i - 1];
    return { name: path[0].name, preset: presetName, P, nodes, synthetic: !!path[0].userData.synthetic, ready: false, lastRoot: new Vector3(), lastRootQ: new Quaternion(), length: 0 };
  }
  function autoChains() {
    const matched = new Set(); const isMatch = (b) => b.isBone && NAME_RULES.some(([re]) => re.test(b.name)) && !/^(mixamorig)?.*(Head|Neck|Spine|Hips|Arm|Hand|Leg|Foot|Toe|Shoulder)/i.test(b.name.replace(/^mixamorig:?/i, '')) || (b.userData && b.userData.synthetic);
    for (const b of bones) if (isMatch(b)) matched.add(b);
    const out = [];
    for (const b of matched) { if (matched.has(b.parent)) continue; // chain roots only
      let best = [b]; const dfs = (n, path) => { const kids = n.children.filter((c) => matched.has(c)); if (!kids.length) { if (path.length > best.length) best = path.slice(); return; } for (const k of kids) { path.push(k); dfs(k, path); path.pop(); } };
      dfs(b, [b]); if (best.length >= 2) out.push(buildChain(best, presetFor(b.name)));
    }
    return out;
  }
  if (form.chains === 'auto') chains.push(...autoChains());
  S.chains = chains.length; S.nodes = chains.reduce((a, c) => a + c.nodes.length, 0);

  /* ---- colliders: head sphere, torso capsule, shoulder spheres, found by Mixamo bone names ---- */
  const colliders = [];
  function findBone(re) { return bones.find((b) => re.test(b.name.replace(/^mixamorig:?/i, ''))); }
  if (form.colliders === 'mixamo') {
    const head = findBone(/^Head$/), top = findBone(/^HeadTop_End$/), neck = findBone(/^Neck$/), sp1 = findBone(/^Spine1$/), sp2 = findBone(/^Spine2$/), la = findBone(/^LeftArm$/), ra = findBone(/^RightArm$/);
    const w = (b) => b.getWorldPosition(new Vector3());
    if (head && top) { head.updateWorldMatrix(true, true); const hl = w(head).distanceTo(w(top)); colliders.push({ type: 'sphere', a: head, b: top, radius: hl * 0.30, k: 0.5, name: 'head' }); }
    if (sp1 && sp2 && neck) { const sl = w(sp1).distanceTo(w(neck)); colliders.push({ type: 'capsule', a: sp1, b: neck, radius: sl * 0.36, name: 'torso' }); }
    if (la) colliders.push({ type: 'sphere', a: la, b: null, radius: (head && top ? w(head).distanceTo(w(top)) : 0.2) * 0.22, name: 'shoulderL' });
    if (ra) colliders.push({ type: 'sphere', a: ra, b: null, radius: (head && top ? w(head).distanceTo(w(top)) : 0.2) * 0.22, name: 'shoulderR' });
    for (const c of colliders) { c.pa = new Vector3(); c.pb = new Vector3(); }
  }
  function updateColliders() { for (const c of colliders) { c.a.updateWorldMatrix(true, false); c.a.getWorldPosition(c.pa); if (c.b) { c.b.updateWorldMatrix(true, false); c.b.getWorldPosition(c.pb); } else c.pb.copy(c.pa); if (c.k !== undefined) c.pa.lerp(c.pb, c.k); } } // k: sphere sits part of the way along a..b
  function collide(p, r) {
    for (const c of colliders) {
      if (c.type === 'sphere') { vv.copy(p).sub(c.pa); const L = vv.length(), R = c.radius + r; if (L < R && L > 1e-6) p.copy(c.pa).addScaledVector(vv, R / L); }
      else { d1.copy(c.pb).sub(c.pa); const t = Math.max(0, Math.min(1, vv.copy(p).sub(c.pa).dot(d1) / (d1.lengthSq() || 1))); d2.copy(c.pa).addScaledVector(d1, t); vv.copy(p).sub(d2); const L = vv.length(), R = c.radius + r; if (L < R && L > 1e-6) p.copy(d2).addScaledVector(vv, R / L); }
    }
  }

  /* ---- pose sampling and state ---- */
  function samplePose(ch) {
    const n0 = ch.nodes[0].bone; n0.parent.updateWorldMatrix(true, false);
    let parentM = n0.parent.matrixWorld;
    for (const nd of ch.nodes) { nd.bone.updateMatrix(); nd.bone.matrixWorld.multiplyMatrices(parentM, nd.bone.matrix); parentM = nd.bone.matrixWorld; m4.copy(parentM).decompose(nd.pose, nd.poseQ, ts); }
  }
  function resetChain(ch) { for (const nd of ch.nodes) { nd.pos.copy(nd.pose); nd.prev.copy(nd.pose); nd.lastPose.copy(nd.pose); } ch.lastRoot.copy(ch.nodes[0].pose); ch.lastRootQ.copy(ch.nodes[0].poseQ); ch.ready = true;
    ch.length = 0; for (let i = 1; i < ch.nodes.length; i++) { ch.nodes[i].restLen = ch.nodes[i].pose.distanceTo(ch.nodes[i - 1].pose); ch.length += ch.nodes[i].restLen; } }

  function reset() { acc = 0; for (const ch of chains) { for (const nd of ch.nodes) if (ch.synthetic) nd.bone.quaternion.copy(nd.restQ); ch.ready = false; } S.teleports++; }
  function setEnabled(on) { if (on && !enabled) reset(); if (!on && enabled) for (const ch of chains) for (const nd of ch.nodes) if (ch.synthetic) nd.bone.quaternion.copy(nd.restQ); enabled = !!on; }
  function setParams(p = {}) { if (p.wind !== undefined) user.wind = Math.max(0, Math.min(1, p.wind)); if (p.stiffness !== undefined) user.stiffness = p.stiffness === null ? null : Math.max(0, Math.min(1, p.stiffness)); }

  function step(ch, h, t) {
    const P = ch.P, n = ch.nodes.length, g = G * P.gravity * h * h;
    wind.set(1, 0.15, 0.35).normalize().multiplyScalar(user.wind * G * 0.9 * h * h);
    for (let i = 1; i < n; i++) {
      const nd = ch.nodes[i], par = nd.parent, u = i / (n - 1);
      const gust = 0.65 + 0.35 * Math.sin(t * 1.9 + i * 0.7);
      vv.copy(nd.pos).sub(nd.prev).multiplyScalar(1 - P.damping); nd.prev.copy(nd.pos); nd.pos.add(vv); nd.pos.y -= g; nd.pos.addScaledVector(wind, gust);
      // spring toward the animated pose, measured from the simulated parent
      tgt.copy(nd.pose).sub(par.pose).add(i === 1 ? par.pose : par.pos); const k = (user.stiffness ?? P.stiffness) * (1 - (1 - P.stiffnessTail) * u); nd.pos.lerp(tgt, k);
      // angle limit around the animated direction
      d1.copy(nd.pose).sub(par.pose); const base = i === 1 ? par.pose : par.pos; d2.copy(nd.pos).sub(base);
      const l1 = d1.length(), l2 = d2.length();
      if (l1 > 1e-6 && l2 > 1e-6) { const cos = Math.max(-1, Math.min(1, d1.dot(d2) / (l1 * l2))), ang = Math.acos(cos), lim = P.angleLimitDeg * DEG; if (ang > lim) { qa.setFromUnitVectors(d1.divideScalar(l1), d2.divideScalar(l2)); qb.identity().slerp(qa, lim / ang); d1.multiplyScalar(l1).applyQuaternion(qb); nd.pos.copy(base).addScaledVector(d1, l2 / l1); } }
      collide(nd.pos, nd.radius);
      // length lock with a small soft stretch
      d2.copy(nd.pos).sub(base); const L = d2.length(), lo = nd.restLen * (1 - P.stretch), hi = nd.restLen * (1 + P.stretch);
      if (L > 1e-9) { const L2 = Math.max(lo, Math.min(hi, L)); nd.pos.copy(base).addScaledVector(d2, L2 / L); }
    }
  }

  function writeBack(ch) {
    const n = ch.nodes.length; ch.nodes[0].bone.parent.getWorldQuaternion(qc);        // world rotation of the chain's parent
    qs.identity();
    for (let i = 0; i < n; i++) {
      const nd = ch.nodes[i];
      if (i < n - 1) {                                                                  // swing that takes the animated segment direction to the simulated one
        const nx = ch.nodes[i + 1]; d1.copy(nx.pose).sub(nd.pose); d2.copy(nx.pos).sub(i === 0 ? nd.pose : nd.pos);
        if (d1.lengthSq() > 1e-12 && d2.lengthSq() > 1e-12) qs.setFromUnitVectors(d1.normalize(), d2.normalize()); else qs.identity();
      }                                                                                 // the tip keeps its parent's swing
      qb.copy(qs).multiply(nd.poseQ);                                                   // desired world rotation
      qa.copy(qc).invert().multiply(qb); nd.bone.quaternion.copy(qa); qc.copy(qb);      // local = inverse(parent world) * desired world
    }
    let pm = ch.nodes[0].bone.parent.matrixWorld;                                        // refresh the chain's matrices so skinning sees the result
    for (const nd of ch.nodes) { nd.bone.updateMatrix(); nd.bone.matrixWorld.multiplyMatrices(pm, nd.bone.matrix); pm = nd.bone.matrixWorld; }
  }

  function update(dt, ctx = {}) {
    if (!enabled || !chains.length) return; const t0 = performance.now(); time += dt;
    dt = Math.min(dt, 0.1); acc += dt; updateColliders();
    for (const ch of chains) {
      if (ch.synthetic) for (const nd of ch.nodes) nd.bone.quaternion.copy(nd.restQ);   // undo last frame's write: synthetic bones are not animated
      samplePose(ch);
      const r = ch.nodes[0];
      if (!ch.ready || ctx.teleport) { resetChain(ch); if (ctx.teleport) S.teleports++; continue; }
      d1.copy(r.pose).sub(ch.lastRoot); const dist = d1.length(); const rot = ch.lastRootQ.angleTo(r.poseQ);
      if (dist > cfg.teleportDistance * cfg.unitsPerMeter * 1.0 + ch.length * 0.8 || rot > cfg.teleportAngleDeg * DEG) { resetChain(ch); S.teleports++; continue; }
      for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i]; nd.pos.addScaledVector(d1, ch.P.worldFollow); nd.prev.addScaledVector(d1, ch.P.worldFollow); }
      ch.lastRoot.copy(r.pose); ch.lastRootQ.copy(r.poseQ);
    }
    let steps = 0; const h = cfg.substep;
    while (acc >= h && steps < cfg.maxSubsteps) { for (const ch of chains) if (ch.ready) step(ch, h, time); acc -= h; steps++; }
    if (steps === cfg.maxSubsteps) acc = 0;
    for (const ch of chains) {
      if (!ch.ready) continue;
      // invariants
      for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i], p = nd.pos;
        if (!(Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.z))) { S.nan++; resetChain(ch); break; }
        const base = i === 1 ? nd.parent.pose : nd.parent.pos; if (Math.abs(p.distanceTo(base) / (nd.restLen || 1) - 1) > 0.05) S.stretch++;
        if (nd.lastPose.lengthSq() && p.distanceTo(nd.lastPose) > cfg.jumpThreshold * cfg.unitsPerMeter) S.jump++; nd.lastPose.copy(p); }
      writeBack(ch);
    }
    if (dbg && dbg.group.visible) dbg.refresh();
    const ms = performance.now() - t0; S.frames++; S.msLast = ms; S.msSum += ms; if (ms > S.msMax) S.msMax = ms;
  }

  /* ---- debug overlay: chains, collider spheres, rest vs simulated ---- */
  function debug(scene) {
    const g = new THREE.Group(); g.name = 'secondaryMotionDebug'; g.renderOrder = 999; scene.add(g);
    const lines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x66ffcc, depthTest: false, transparent: true }));
    const rest = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xffaa44, depthTest: false, transparent: true, opacity: 0.6 }));
    const spheres = colliders.map((c) => { const m = new THREE.Mesh(new THREE.SphereGeometry(c.radius, 12, 8), new THREE.MeshBasicMaterial({ color: 0xff5577, wireframe: true, depthTest: false, transparent: true, opacity: 0.6 })); g.add(m); return m; });
    g.add(lines, rest); lines.frustumCulled = rest.frustumCulled = false;
    dbg = { group: g, refresh() {
      const a = [], b = []; for (const ch of chains) for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i]; const p0 = i === 1 ? nd.parent.pose : nd.parent.pos; a.push(p0.x, p0.y, p0.z, nd.pos.x, nd.pos.y, nd.pos.z); b.push(nd.parent.pose.x, nd.parent.pose.y, nd.parent.pose.z, nd.pose.x, nd.pose.y, nd.pose.z); }
      lines.geometry.setAttribute('position', new THREE.Float32BufferAttribute(a, 3)); rest.geometry.setAttribute('position', new THREE.Float32BufferAttribute(b, 3));
      colliders.forEach((c, i) => { spheres[i].position.copy(c.pa); });
    } };
    return dbg.group;
  }
  function stats() { return { enabled, chains: S.chains, nodes: S.nodes, frames: S.frames, msLast: +S.msLast.toFixed(3), msAvg: S.frames ? +(S.msSum / S.frames).toFixed(3) : 0, msMax: +S.msMax.toFixed(3), violations: { stretchOver5pct: S.stretch, nan: S.nan, jumps: S.jump }, teleports: S.teleports, chainNames: chains.map((c) => c.name + ':' + c.preset) }; }
  return { update, reset, setEnabled, setParams, debug, stats, get enabled() { return enabled; }, chains, colliders };
}
