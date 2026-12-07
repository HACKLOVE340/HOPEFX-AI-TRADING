#!/bin/sh
cd /tmp/claude-0/-home-user/11bd392d-38f3-5ffa-8945-97f509b545e3/scratchpad/proto
export NODE_PATH=$(npm root -g)
R=m30_results.txt
ensure() { curl -s -o /dev/null -m 3 http://127.0.0.1:8765/proto.local.html || { (setsid nohup python3 -m http.server 8765 --bind 127.0.0.1 > srv.log 2>&1 &); sleep 1.5; }; }
for m in throttle delay zero lost noengine raf; do grep -q "^\[$m\]" $R 2>/dev/null && continue; echo "[$m] $(ensure; timeout 400 node tbug.cjs $m 2>&1 | tail -1 | cut -c1-500)" >> $R; done
grep -q "^\[nojs\]" $R 2>/dev/null || echo "[nojs] $(ensure; timeout 120 node tnojs.cjs 2>&1 | tail -1 | cut -c1-300)" >> $R
for sc in explain display build act refuse roam stop; do grep -q "^\[t2-$sc-full\]" $R 2>/dev/null && continue; echo "[t2-$sc-full] $(ensure; timeout 500 node t2.cjs $sc full 2>&1 | grep -E '^errors|Error|no console' | head -2 | tr '\n' ' ' | cut -c1-200)" >> $R; done
for f in woman man mannequin light; do grep -q "^\[form-$f\]" $R 2>/dev/null && continue; echo "[form-$f] $(ensure; timeout 500 node tform.cjs full $f 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-300)" >> $R; done
grep -q "^\[transforms-reduced\]" $R 2>/dev/null || echo "[transforms-reduced] $(ensure; timeout 500 node tx.cjs reduced 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-500)" >> $R
grep -q "^\[focus-data-2d-phone\]" $R 2>/dev/null || echo "[focus-data-2d-phone] $(ensure; timeout 400 node tlast.cjs 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-600)" >> $R
for sc in explain display build act refuse roam stop; do grep -q "^\[t2-$sc-reduced\]" $R 2>/dev/null && continue; echo "[t2-$sc-reduced] $(ensure; timeout 900 node t2.cjs $sc reduced 2>&1 | grep -E '^errors|Error|no console|actCard' | head -3 | tr '\n' ' ' | cut -c1-300)" >> $R; done
grep -q "^\[tm10-board-reduced\]" $R 2>/dev/null || { ensure; timeout 1500 node tm10.cjs board reduced > tm10_reduced.log 2>&1; echo "[tm10-board-reduced] $(tail -2 tm10_reduced.log | tr '\n' ' ' | cut -c1-600)" >> $R; }
grep -q "^\[copy\]" $R 2>/dev/null || echo "[copy] $(ensure; timeout 300 node tcopy.cjs 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-700)" >> $R
run() { tag=$1; shift; grep -q "^\[$tag\]" $R 2>/dev/null && return; ensure; out=$(timeout 1800 "$@" 2>&1 | grep -v "^\s*'" | tail -1 | cut -c1-900); echo "[$tag] $out" >> $R; }
run tm10-rooms-full node tm10.cjs rooms full
run tm10-summon-full node tm10.cjs summon full
run tm10-roster-full node tm10.cjs roster full
run tm10-help-full node tm10.cjs help full
run tm10-help-reduced node tm10.cjs help reduced
run tm20-full node tm20.cjs full
run tm20-reduced node tm20.cjs reduced
run tm23-full node tm23.cjs
run tm23-reduced node tm23.cjs reduced
run t360 node t360.cjs final
run tm24 node tm24.cjs
run tm25-leak node tm25.cjs leak
run tm25-keys node tm25.cjs keys
run tm25-sizes node tm25.cjs sizes
run tm25-contrast node tm25.cjs contrast
run tm26-full node tm26.cjs
run tm26-reduced node tm26.cjs reduced
run tm27-full node tm27.cjs
run tm27-reduced node tm27.cjs reduced
run tm28-full node tm28.cjs
run tm28-reduced node tm28.cjs reduced
run tm29 node tm29.cjs
run tm29b-full node tm29b.cjs
run tm29b-reduced node tm29b.cjs reduced
run rooms-board-1280 node trooms.cjs 1280 720 board
run rooms-room-1700 node trooms.cjs 1700 1000 room
run world-measure sh -c 'node tenv.cjs M30 && python3 measure.py env_M30.png M30 | head -1'
echo "[ALL DONE]" >> $R
