#!/bin/sh
cd /tmp/claude-0/-home-user/11bd392d-38f3-5ffa-8945-97f509b545e3/scratchpad/proto
export NODE_PATH=$(npm root -g)
R=m8_results2.txt
ensure() { curl -s -o /dev/null -m 3 http://127.0.0.1:8765/proto.local.html || { (setsid nohup python3 -m http.server 8765 --bind 127.0.0.1 > srv.log 2>&1 &); sleep 1.5; }; }
grep -q "^\[throttle\]" $R 2>/dev/null || echo "[throttle] $(ensure; timeout 900 node tbug.cjs throttle 2>&1 | tail -3 | tr '\n' ' ' | cut -c1-700)" >> $R
grep -q "^\[t2-act-full\]" $R 2>/dev/null || echo "[t2-act-full] $(ensure; timeout 900 node t2.cjs act full 2>&1 | tail -6 | tr '\n' ' ' | cut -c1-700)" >> $R
for sc in explain display build act refuse roam stop; do grep -q "^\[t2-$sc-reduced\]" $R 2>/dev/null && continue; echo "[t2-$sc-reduced] $(ensure; timeout 900 node t2.cjs $sc reduced 2>&1 | tail -6 | tr '\n' ' ' | cut -c1-500)" >> $R; done
grep -q "^\[dept-card\]" $R 2>/dev/null || echo "[dept-card] $(ensure; timeout 900 node tdept.cjs transparency full 2>&1 | head -1 | cut -c1-700)" >> $R
echo "[ALL DONE]" >> $R
