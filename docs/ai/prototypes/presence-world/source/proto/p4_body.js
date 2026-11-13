  // ---- pass 4: skeleton under the skin, collarbones, branching vessels ----
  { const sp = []; for (let i = 0; i < 14; i++) { const v = new THREE.Mesh(new THREE.SphereGeometry(0.03 + 0.004 * Math.min(i, 8), 8, 6), boneMat(0.16)); v.position.set(0, -0.78 + i * 0.1 + (i > 7 ? 0.0 : 0), -0.11 - (i > 8 ? 0.0 : 0.0)); v.renderOrder = 3; J.chest.add(v); }
    const pel = new THREE.Mesh(new THREE.TorusGeometry(0.28, 0.02, 6, 28), boneMat(0.14)); pel.rotation.x = Math.PI / 2; pel.scale.set(1.2, 0.7, 1); pel.position.set(0, -0.05, -0.02); pel.renderOrder = 3; J.hips.add(pel);
    for (const sx of [-1, 1]) { bone(J.chest, [sx * 0.05, 0.5, 0.17], [sx * 0.3, 0.55, 0.13], 0.014, 0.28); bone(J.chest, [sx * 0.3, 0.55, 0.13], [sx * 0.58, 0.52, 0.0], 0.014, 0.28); }
    bone(J.chest, [0, 0.5, 0.2], [0, 0.0, 0.25], 0.018, 0.2);                                  // sternum
    branchNet(J.chest, BODY.chest, { starts: [[0.42, Math.PI * 0.5, 1, 0.9], [0.42, Math.PI * 0.5, 1, -0.9], [0.42, Math.PI * 0.5, 0.2, 1], [0.42, Math.PI * 0.5, 0.2, -1], [0.42, Math.PI * 0.5, -1, 0.9], [0.42, Math.PI * 0.5, -1, -0.9], [0.42, Math.PI * 0.5, 1.2, 0], [0.42, Math.PI * 0.5, -1.2, 0]], life: 20, depth: 3, op: 0.42, seed: 5, t0: 0.02, t1: 0.98 });
    branchNet(J.chest, BODY.chest, { starts: [[0.5, Math.PI * 1.5, 1, 0.9], [0.5, Math.PI * 1.5, -1, -0.9], [0.5, Math.PI * 1.5, 0.3, 1]], life: 16, op: 0.2, seed: 6 });
    branchNet(J.spine, BODY.waist, { starts: [[0.5, Math.PI * 0.5, -1, 0.7], [0.5, Math.PI * 0.5, -1, -0.7], [0.5, Math.PI * 0.5, -1.2, 0]], life: 16, op: 0.3, seed: 8 });
    branchNet(J.hips, BODY.pelvis, { starts: [[0.7, Math.PI * 0.5, -1, 0.7], [0.7, Math.PI * 0.5, -1, -0.7]], life: 14, op: 0.26, seed: 9 }); }
