    // ---- pass 4: legs: bones, kneecap, ankles, toes, vessels ----
    bone(J['leg' + side], [0, 0.05, 0], [0, -1.1, 0], 0.03, 0.12); bone(J['kne' + side], [0, 0.0, 0.01], [0, -1.0, 0.01], 0.022, 0.11);
    blob(J['kne' + side], 0.07, 0, 0.02, 0.11, 1, 1.1, 0.55, legMat);                                  // kneecap
    for (const m of [-1, 1]) blob(J['foot' + side], 0.032, m * 0.058, 0.0, 0.0, 1, 1.1, 1, legMat);   // ankle bones
    for (let k = -2; k <= 2; k++) blob(J['foot' + side], 0.019 - Math.abs(k) * 0.0015, k * 0.034, -0.085, 0.37 - Math.abs(k) * 0.012, 1, 0.8, 1.2, legMat); // toes
    branchNet(J['leg' + side], BODY.thigh, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4]], life: 20, op: 0.3, seed: 40 + sx, leg: true });
    branchNet(J['kne' + side], BODY.calf, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4]], life: 18, op: 0.3, seed: 50 + sx, leg: true });
