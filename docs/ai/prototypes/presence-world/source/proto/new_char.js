/* ---- procedural loft: rings of elliptical cross-section along an axis, Catmull-Rom interpolated ---- */
const crs = (a, b, c, d, t) => 0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t * t * t);
function sampleKeys(keys, s) {
  const K = keys.length; const i = Math.min(K - 2, Math.max(0, Math.floor(s))); const f = s - i; const p = (j) => keys[clamp(j, 0, K - 1)];
  const a = p(i - 1), b = p(i), c = p(i + 1), d = p(i + 2);
  return b.map((_, m) => crs(a[m] ?? 0, b[m] ?? 0, c[m] ?? 0, d[m] ?? 0, f));
}
function loft(keys, rings = 44, segs = 30) {
  const pos = [], idx = []; const flip = keys[keys.length - 1][0] > keys[0][0];
  for (let r = 0; r < rings; r++) {
    const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, (r / (rings - 1)) * (keys.length - 1));
    for (let s = 0; s < segs; s++) { const a = (s / segs) * Math.PI * 2; pos.push(cx + Math.cos(a) * rx, y, cz + Math.sin(a) * rz); }
  }
  for (let r = 0; r < rings - 1; r++) for (let s = 0; s < segs; s++) {
    const a = r * segs + s, b = r * segs + ((s + 1) % segs), c = (r + 1) * segs + s, d = (r + 1) * segs + ((s + 1) % segs);
    if (flip) idx.push(a, c, b, b, c, d); else idx.push(a, b, c, b, d, c);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals(); return g;
}
function surfaceLine(keys, theta, twist = 0, lift = 1.012, t0 = 0, t1 = 1, n = 48) {
  const pts = [];
  for (let i = 0; i <= n; i++) { const t = t0 + (t1 - t0) * (i / n); const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, t * (keys.length - 1)); const a = theta + twist * (i / n); pts.push(V(cx + Math.cos(a) * rx * lift, y, cz + Math.sin(a) * rz * lift)); }
  return new THREE.BufferGeometry().setFromPoints(pts);
}
const BODY = {
  pelvis: [[-0.46, .28, .2, 0, 0], [-0.32, .39, .25, 0, -.01], [-0.1, .41, .265, 0, -.015], [0.12, .37, .24, 0, -.01], [0.32, .31, .21, 0, 0]],
  waist: [[-0.06, .32, .215, 0, 0], [0.1, .285, .2, 0, .005], [0.3, .32, .22, 0, .01], [0.5, .40, .25, 0, .01]],
  chest: [[-0.08, .40, .25, 0, .01], [0.12, .46, .28, 0, .02], [0.38, .50, .29, 0, .025], [0.57, .52, .26, 0, 0], [0.68, .40, .21, 0, -.01], [0.76, .19, .16, 0, -.01], [0.84, .125, .125, 0, 0]],
  neck: [[-0.08, .135, .13], [0.05, .115, .115], [0.16, .12, .12]],
  head: [[-0.1, .12, .13, 0, 0], [0.0, .15, .17, 0, .01], [0.07, .18, .21, 0, .03], [0.17, .235, .25, 0, .02], [0.3, .265, .285, 0, 0], [0.45, .275, .305, 0, -.02], [0.57, .24, .28, 0, -.03], [0.64, .16, .2, 0, -.03], [0.68, .06, .09, 0, -.03]],
  uarm: [[.16, .15, .15], [.07, .19, .19], [-.08, .185, .185], [-.28, .155, .17, 0, .012], [-.5, .125, .13], [-.7, .1, .105], [-.8, .095, .095]],
  farm: [[.06, .095, .1], [-.05, .108, .112], [-.22, .105, .1], [-.45, .082, .076], [-.65, .058, .052], [-.77, .05, .04]],
  palm: [[.02, .045, .03], [-.04, .07, .034], [-.16, .082, .03], [-.27, .078, .026]],
  thigh: [[.14, .2, .21, 0, -.005], [-.12, .21, .215], [-.45, .185, .195, 0, .012], [-.8, .145, .15], [-1.05, .115, .118], [-1.15, .1, .1]],
  calf: [[.06, .105, .11], [-.12, .115, .12, 0, -.012], [-.35, .103, .105], [-.65, .075, .078], [-.92, .058, .062], [-1.02, .056, .058]],
};
const SKIN_V = 'varying vec3 vN; varying vec3 vV; varying vec3 vW; varying vec3 vP; void main(){ vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; vW=(modelMatrix*vec4(position,1.)).xyz; vP=position; gl_Position=projectionMatrix*mv; }';
const SKIN_F = 'uniform float uTime; uniform vec3 uA; uniform vec3 uB; uniform vec3 uCore; uniform float uAmp; varying vec3 vN; varying vec3 vV; varying vec3 vW; varying vec3 vP;'
  + 'float h3(vec3 p){ return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453); }'
  + 'float vn(vec3 p){ vec3 i=floor(p); vec3 f=fract(p); f=f*f*(3.-2.*f); return mix(mix(mix(h3(i),h3(i+vec3(1,0,0)),f.x),mix(h3(i+vec3(0,1,0)),h3(i+vec3(1,1,0)),f.x),f.y),mix(mix(h3(i+vec3(0,0,1)),h3(i+vec3(1,0,1)),f.x),mix(h3(i+vec3(0,1,1)),h3(i+vec3(1,1,1)),f.x),f.y),f.z); }'
  + 'void main(){ vec3 n=normalize(vN); vec3 v=normalize(vV); float ndv=abs(dot(n,v)); float f=pow(1.-ndv,2.2);'
  + ' float vein=pow(1.-abs(vn(vP*7.+vec3(0.,uTime*0.2,0.))*2.-1.),14.)+0.6*pow(1.-abs(vn(vP*15.)*2.-1.),18.);'
  + ' float d=distance(vW,uCore); float core=exp(-d*d*1.4); float band=0.5+0.5*sin(vW.y*16.-uTime*1.6);'
  + ' float fill=0.07+0.14*(1.-ndv); vec3 col=mix(uA*0.6,uB,clamp(f*1.2+0.2*band,0.,1.)); col+=vec3(0.5,0.38,1.)*core*1.5+uB*vein*0.8;'
  + ' float a=(f*0.95+fill+vein*0.3+core*0.45+0.05*band*f)*uAmp; gl_FragColor=vec4(col*a*1.35,a); }';
function buildCharacter() {
  figUniforms.uCore = { value: V(0, 3.3, 0.2) };
  const mat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: figUniforms, vertexShader: SKIN_V, fragmentShader: SKIN_F });
  legUniforms.uCore = figUniforms.uCore;
  const legMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: legUniforms, vertexShader: SKIN_V, fragmentShader: SKIN_F });
  const dark = new THREE.MeshBasicMaterial({ color: 0x080c26 }); // inner occluder so panels behind do not show through the body
  const joint = (parent, name, x, y, z) => { const g = new THREE.Group(); g.position.set(x, y, z); parent.add(g); J[name] = g; return g; };
  const body = (parent, key, { leg = false, shell = true, rings = 44, lines = 0, twist = 1.2, op = 0.3, artery = null } = {}) => {
    const keys = BODY[key]; const g = loft(keys, rings);
    if (shell) { const d = new THREE.Mesh(g, dark); d.scale.set(0.9, 1, 0.9); parent.add(d); }
    parent.add(new THREE.Mesh(g, leg ? legMat : mat));
    for (let k = 0; k < lines; k++) { const ln = new THREE.Line(surfaceLine(keys, (k / lines) * Math.PI * 2, twist), lineMat(k % 3 ? COL.hi : '#dfe6ff', op)); parent.add(ln); if (leg) legLines.push([ln, op]); }
    if (artery !== null) { const ln = new THREE.Line(surfaceLine(keys, artery, 0.15, 1.02), lineMat('#ffffff', 0.55)); parent.add(ln); if (leg) legLines.push([ln, 0.55]); }
    return keys;
  };
  const blob = (parent, r, x, y, z, sx, sy, sz, m = mat) => { const o = new THREE.Mesh(new THREE.SphereGeometry(r, 18, 14), m); o.position.set(x, y, z); o.scale.set(sx, sy, sz); parent.add(o); return o; };

  joint(char, 'hips', 0, 2.3, 0); body(J.hips, 'pelvis', { lines: 6, twist: 0.9 });
  joint(J.hips, 'spine', 0, 0.3, 0); body(J.spine, 'waist', { lines: 6, twist: 0.8 });
  joint(J.spine, 'chest', 0, 0.45, 0); body(J.chest, 'chest', { lines: 12, twist: 1.0, op: 0.34, artery: Math.PI * 0.5 });
  joint(J.chest, 'neck', 0, 0.75, 0); body(J.neck, 'neck', { lines: 3, shell: false, rings: 14 });
  joint(J.neck, 'head', 0, 0.12, 0); body(J.head, 'head', { lines: 7, twist: 0.9, op: 0.28, rings: 46 });
  // face: smooth and featureless, with only the planes of a human head (brow, nose bridge, cheek, chin)
  blob(J.head, 0.07, 0, 0.395, 0.272, 3.1, 0.5, 1.0); blob(J.head, 0.05, 0, 0.27, 0.31, 0.55, 1.7, 1.0);
  blob(J.head, 0.06, 0.15, 0.2, 0.2, 1.0, 0.8, 0.8); blob(J.head, 0.06, -0.15, 0.2, 0.2, 1.0, 0.8, 0.8); blob(J.head, 0.07, 0, 0.03, 0.2, 1.3, 0.8, 0.9);
  // deltoid and trapezius volume so the shoulder line reads as a human one
  blob(J.chest, 0.17, 0.59, 0.54, 0, 1, 1, 1); blob(J.chest, 0.17, -0.59, 0.54, 0, 1, 1, 1);
  // pectorals
  blob(J.chest, 0.2, 0.2, 0.3, 0.19, 1.15, 0.85, 0.5); blob(J.chest, 0.2, -0.2, 0.3, 0.19, 1.15, 0.85, 0.5);
  // faint inner skeleton: ribs, spine, clavicles
  for (let i = 0; i < 6; i++) { const rb = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.006, 6, 40), addMat(COL.hi, 0.2)); rb.rotation.x = Math.PI / 2; rb.position.y = 0.04 + i * 0.09; rb.scale.set(1.15 + 0.03 * i, 0.8, 1); J.chest.add(rb); }
  J.chest.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, -0.8, -0.1), V(0, -0.2, -0.12), V(0, 0.6, -0.1)]), lineMat(COL.hi, 0.22)));
  for (const s of [-1, 1]) J.chest.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, 0.5, 0.16), V(s * 0.3, 0.55, 0.12), V(s * 0.56, 0.54, 0)]), lineMat(COL.hi, 0.3)));

  for (const [side, sx] of [['N', -1], ['P', 1]]) {
    joint(J.chest, 'arm' + side, sx * 0.58, 0.55, 0); body(J['arm' + side], 'uarm', { lines: 5, twist: 1.2, artery: Math.PI * (sx < 0 ? 0.1 : 0.9) });
    joint(J['arm' + side], 'elb' + side, 0, -0.75, 0); blob(J['elb' + side], 0.1, 0, 0, 0, 1, 1, 1); body(J['elb' + side], 'farm', { lines: 4, twist: 1.2, artery: Math.PI * 0.5 });
    const hd = joint(J['elb' + side], 'hand' + side, 0, -0.74, 0); body(hd, 'palm', { shell: false, rings: 14, lines: 0 }); hd.rotation.x = -0.9;
    // five separate tapered fingers, slightly curled, palms open
    const finger = (x, len, rad, curl, spread, thumb = false) => {
      const f0 = new THREE.Group(); f0.position.set(x, thumb ? -0.08 : -0.27, thumb ? 0.025 : 0); f0.rotation.z = spread; f0.rotation.x = curl * 0.4; hd.add(f0);
      let par = f0, r = rad; const segN = thumb ? 2 : 3;
      for (let k = 0; k < segN; k++) {
        const l = len * (k === 0 ? 0.45 : k === 1 ? 0.3 : 0.25) * (thumb ? 1.25 : 1); const cyl = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 0.86, l, 8), mat); cyl.position.y = -l / 2; par.add(cyl);
        const nx = new THREE.Group(); nx.position.y = -l; nx.rotation.x = curl * (0.5 + 0.35 * k); par.add(nx); blob(nx, r * 0.9, 0, 0, 0, 1, 1, 1); par = nx; r *= 0.86;
      }
    };
    const fo = [[-0.06, 0.2, 0.017, 0.35, -0.08], [-0.02, 0.23, 0.0175, 0.35, -0.02], [0.02, 0.215, 0.017, 0.35, 0.03], [0.06, 0.17, 0.015, 0.4, 0.08]];
    for (const [x, l, r, c, sp] of fo) finger(x * (sx < 0 ? -1 : 1), l, r, c, sp);
    const th = new THREE.Group(); th.position.set(-sx * 0.075, -0.1, 0.03); th.rotation.z = -sx * 0.7; th.rotation.x = 0.2; hd.add(th); const tcyl = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.017, 0.15, 8), mat); tcyl.position.y = -0.075; th.add(tcyl);
    const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hi), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    g.scale.set(0.9, 0.9, 1); J['hand' + side].add(g); J['glow' + side] = g;
    // legs: translucent, they strengthen only while the figure walks
    joint(J.hips, 'leg' + side, sx * 0.2, -0.05, 0); body(J['leg' + side], 'thigh', { leg: true, shell: false, lines: 5, twist: 1.0, op: 0.4, artery: Math.PI * 0.5 });
    joint(J['leg' + side], 'kne' + side, 0, -1.1, 0); body(J['kne' + side], 'calf', { leg: true, shell: false, lines: 4, twist: 1.0, op: 0.4 });
    joint(J['kne' + side], 'foot' + side, 0, -1.0, 0);
    blob(J['foot' + side], 0.075, 0, -0.04, -0.03, 1, 1, 1.2, legMat); blob(J['foot' + side], 0.075, 0, -0.07, 0.12, 1, 0.65, 2.6, legMat); blob(J['foot' + side], 0.07, 0, -0.08, 0.28, 1.1, 0.5, 1, legMat);
  }
  // column of light the body dissolves into, and wisps
  const colMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color(COL.hue) }, uK: { value: 1 } },
    vertexShader: 'varying float vH; void main(){ vH=(position.y+1.2)/2.4; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; uniform float uK; varying float vH; void main(){ float a=(0.1+0.55*pow(1.-vH,1.5))*uK; gl_FragColor=vec4(mix(uC,vec3(1.),0.35*(1.-vH))*a*1.6,a); }' });
  const column = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.75, 2.4, 40, 1, true), colMat); column.position.y = 1.2; char.add(column); char.userData.column = colMat;
  const wisps = new THREE.Group();
  for (let k = 0; k < 14; k++) { const pts = []; const ph = (k / 14) * Math.PI * 2; for (let i = 0; i <= 30; i++) { const t = i / 30; const rr = 0.18 + 0.5 * (1 - t) + 0.08 * Math.sin(t * 9 + k); pts.push(V(Math.cos(ph + t * 4) * rr, 0.05 + t * 2.15, Math.sin(ph + t * 4) * rr)); } wisps.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 2 ? COL.hi : '#dfe6ff', 0.28))); }
  char.add(wisps); char.userData.wisps = wisps;
  // heart core and glow at the sternum
  const core = new THREE.Mesh(new THREE.SphereGeometry(0.1, 24, 16), new THREE.MeshBasicMaterial({ color: '#d7dcff' }));
  core.position.set(0, 0.28, 0.22); J.chest.add(core); char.userData.core = core;
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hue), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.9 }));
  glow.scale.set(1.5, 1.5, 1); glow.position.copy(core.position).add(V(0, 0, 0.12)); J.chest.add(glow); char.userData.glow = glow;
  // flow lines around the whole figure, orbit rings at chest and hip height
  const lines = new THREE.Group();
  for (let k = 0; k < 10; k++) { const pts = []; const phase = (k / 10) * Math.PI * 2; const turns = 1.4 + (k % 5) * 0.3; for (let i = 0; i <= 90; i++) { const t = i / 90; const y = 0.2 + t * 4.0; const b = 0.5 + 0.2 * Math.sin(t * Math.PI) + 0.1 * Math.sin(t * 9 + k); const a = phase + t * Math.PI * 2 * turns; pts.push(V(Math.cos(a) * b * 1.25, y, Math.sin(a) * b * 0.8)); } lines.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 3 ? COL.hue : COL.hi, 0.1))); }
  char.add(lines); char.userData.lines = lines;
  const halo = new THREE.Mesh(new THREE.TorusGeometry(0.82, 0.014, 8, 120), addMat(COL.hi, 0.7)); halo.position.set(0, 4.3, -0.3); char.add(halo); char.userData.halo = halo;
  for (const [r, op] of [[1.1, 0.35], [1.45, 0.2]]) { const h2 = new THREE.Mesh(new THREE.TorusGeometry(r, 0.01, 8, 120), addMat(COL.hi, op)); h2.position.set(0, 4.3, -0.35); char.add(h2); }
  // particles drifting off the figure
  const NP = 240; const pp = new Float32Array(NP * 3); char.userData.pseed = [];
  for (let i = 0; i < NP; i++) { const a = Math.random() * 6.283, r = 0.3 + Math.random() * 0.9; pp[i * 3] = Math.cos(a) * r; pp[i * 3 + 1] = Math.random() * 4.6; pp[i * 3 + 2] = Math.sin(a) * r * 0.7; char.userData.pseed.push(0.15 + Math.random() * 0.4); }
  const motes = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(pp, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.05, transparent: true, opacity: 0.75, blending: THREE.AdditiveBlending, depthWrite: false })); char.add(motes); char.userData.motes = motes;
  for (let i = 0; i < 2; i++) {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(), V(0, 1, 0)]), lineMat(COL.hi, 0.9)); l.visible = false; l.frustumCulled = false; world.add(l); beams.push(l);
  }
  world.add(char);
}
