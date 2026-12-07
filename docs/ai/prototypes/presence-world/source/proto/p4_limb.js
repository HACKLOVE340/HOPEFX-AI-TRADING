    // ---- pass 4: limbs: bones, tendons, branching vessels, knuckles, nails ----
    bone(J['arm' + side], [0, 0.1, 0], [0, -0.74, 0], 0.024, 0.15); bone(J['elb' + side], [0.012, 0.0, 0], [0.012, -0.72, 0], 0.016, 0.14); bone(J['elb' + side], [-0.02, 0.0, 0.01], [-0.02, -0.72, 0.01], 0.012, 0.12);
    branchNet(J['arm' + side], BODY.uarm, { starts: [[0.1, Math.PI * 0.5, 1, 0.5], [0.1, Math.PI * 1.5, 1, -0.5], [0.1, 0, 1, 0.3]], life: 16, op: 0.34, seed: 20 + sx });
    branchNet(J['elb' + side], BODY.farm, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4], [0.05, Math.PI, 1, 0.3]], life: 15, op: 0.34, seed: 30 + sx });
    for (const dth of [-0.35, 0, 0.35]) { J['elb' + side].add(new THREE.Line(surfaceLine(BODY.farm, Math.PI * 0.5 + dth, 0, 1.035, 0.4, 1, 24), lineMat('#e8ecff', 0.45))); hd.add(new THREE.Line(surfaceLine(BODY.palm, Math.PI * 0.5 + dth * 0.8, 0, 1.05, 0, 0.9, 12), lineMat('#e8ecff', 0.4))); }
    for (const [x] of fo) blob(hd, 0.02, x * (sx < 0 ? -1 : 1), -0.268, -0.018, 1.1, 0.9, 0.9, softMat);   // knuckles
    blob(hd, 0.045, -sx * 0.045, -0.1, 0.03, 1, 1.5, 0.6, softMat);                                   // thenar pad
