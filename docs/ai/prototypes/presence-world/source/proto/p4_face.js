  // ---- pass 4: a real face made of light (still indistinct and gender-neutral, but clearly a face) ----
  { const fz = headFrontZ; const irisTex = irisTexture(); J.head.userData.irises = [];
    const eyeY = 0.365;
    for (const sx of [-1, 1]) {
      const ex = sx * 0.094, ez = fz(eyeY);
      blob(J.head, 0.054, ex, eyeY, ez - 0.014, 1.2, 0.7, 0.55, dark);                    // recessed eye socket (dark occluder reads as a hollow)
      const iris = new THREE.Mesh(new THREE.PlaneGeometry(0.07, 0.07), new THREE.MeshBasicMaterial({ map: irisTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.9 }));
      iris.position.set(ex, eyeY - 0.002, ez + 0.016); J.head.add(iris); J.head.userData.irises.push(iris);
      const lid = (y0, amp, op) => { const pts = []; for (let i = 0; i <= 18; i++) { const u = (i / 18) * 2 - 1; const yy = eyeY + y0 + amp * (1 - u * u); pts.push(V(ex + u * 0.062, yy, fz(yy) + 0.012 - Math.abs(u) * 0.01)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat('#dfe6ff', op))); };
      lid(0.006, 0.026, 0.55); lid(-0.012, -0.012, 0.3);                                  // upper lid with crease, lower lid
      const bw = []; for (let i = 0; i <= 14; i++) { const u = i / 14; const yy = eyeY + 0.052 + 0.014 * Math.sin(u * Math.PI) - 0.01 * u; bw.push(V(ex + sx * (u * 0.08 - 0.04), yy, fz(yy) + 0.008)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(bw), lineMat('#c9d3ff', 0.4))); // brow arch
      blob(J.head, 0.032, sx * 0.045, 0.2, fz(0.2) + 0.012, 1.1, 0.8, 0.8, softMat);       // alar wing of the nose
      blob(J.head, 0.014, sx * 0.022, 0.178, fz(0.18) + 0.034, 1, 1.4, 0.8, dark);         // nostril
      blob(J.head, 0.058, sx * 0.16, 0.235, fz(0.235) - 0.07, 1, 0.8, 0.5, softMat);      // cheekbone / zygoma
      const jaw = []; for (let i = 0; i <= 18; i++) { const u = i / 18; const yy = 0.17 - u * 0.17; const th = sx > 0 ? (0.05 + u * 1.45) : (Math.PI - 0.05 - u * 1.45); jaw.push(surfPt(BODY.head, tOfY(BODY.head, yy), th, 1.02)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(jaw), lineMat('#dfe6ff', 0.38))); // jawline
      const ear = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.006, 6, 18, Math.PI * 1.5), addMat('#c9d3ff', 0.5)); ear.position.set(sx * 0.274, 0.24, -0.02); ear.rotation.set(0, Math.PI / 2, sx * 0.4); J.head.add(ear); // ear rim
      const nl = []; for (let i = 0; i <= 8; i++) { const u = i / 8; nl.push(V(sx * (0.008 + 0.006 * u), 0.168 - u * 0.065, fz(0.12) + 0.03 + 0.004 * u)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(nl), lineMat('#dfe6ff', 0.3))); // philtrum
    }
    blob(J.head, 0.03, 0, 0.215, fz(0.21) + 0.04, 0.9, 1.1, 1, softMat);                    // nose tip
    for (let k = 0; k < 6; k++) blob(J.head, 0.02 - k * 0.001, 0, 0.255 + k * 0.012, fz(0.255 + k * 0.012) + 0.008, 0.55, 1, 0.6, softMat); // nose bridge
    blob(J.head, 0.05, 0, 0.108, fz(0.108) + 0.012, 1.55, 0.42, 0.62, softMat);              // upper lip
    blob(J.head, 0.05, 0, 0.074, fz(0.074) + 0.01, 1.35, 0.5, 0.62, softMat);                // lower lip
    const mouth = []; for (let i = 0; i <= 12; i++) { const u = i / 12 * 2 - 1; mouth.push(V(u * 0.058, 0.092 - Math.abs(u) * 0.006, fz(0.092) + 0.024 - Math.abs(u) * 0.012)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(mouth), lineMat('#e8ecff', 0.45)));
    // skull and jaw seen faintly through the scalp
    const skull = new THREE.Mesh(new THREE.SphereGeometry(0.235, 18, 14), boneMat(0.07)); skull.position.set(0, 0.36, -0.03); skull.scale.set(0.95, 1.05, 1.05); skull.renderOrder = 3; J.head.add(skull);
    bone(J.head, [-0.15, 0.08, 0.02], [0, 0.0, 0.17], 0.01, 0.14); bone(J.head, [0.15, 0.08, 0.02], [0, 0.0, 0.17], 0.01, 0.14);
    // vessels across scalp and face
    branchNet(J.head, BODY.head, { starts: [[0.1, Math.PI * 0.5, 1, 0.5], [0.1, Math.PI * 0.5, 1, -0.5], [0.15, 0.4, 1, 0.3], [0.15, Math.PI - 0.4, 1, -0.3], [0.5, Math.PI * 0.5, 1, 0.6], [0.5, Math.PI * 0.5, 1, -0.6]], life: 12, op: 0.3, seed: 11, t0: 0.05, t1: 0.95 });
  }
