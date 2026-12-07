'use strict';
// Self-test for assert_helper.cjs. Run: node assert_helper.selftest.cjs
// Spawns real child processes so the exit codes are the ones a CI step would see.
const { spawnSync } = require('child_process');
const path = require('path');
const helper = JSON.stringify(path.join(__dirname, 'assert_helper.cjs'));

function run(label, body, expectedStatus) {
  const r = spawnSync(process.execPath, ['-e', `const A=require(${helper}); ${body}`], { encoding: 'utf8' });
  const ok = r.status === expectedStatus;
  console.log((ok ? 'SELFTEST OK   ' : 'SELFTEST FAIL ') + label + ': exit ' + r.status + ' (expected ' + expectedStatus + ')');
  console.log('  | ' + (r.stdout + r.stderr).trim().split('\n').join('\n  | '));
  return ok;
}

const all = [
  run('all checks pass -> 0', "A.check('a', 1===1); A.check('b', true); A.finish();", 0),
  run('one check fails -> 1', "A.check('a', true); A.check('b', 1===2, {got:1, want:2}); A.finish();", 1),
  run('no checks ran -> 1', 'A.finish();', 1),
  run('falsy values (0, null, undefined, "") fail -> 1', "A.check('zero', 0); A.check('n', null); A.finish();", 1),
  run('unhandled rejection after a pass -> 1', "A.check('a', true); Promise.reject(new Error('boom')); setTimeout(()=>A.finish(), 50);", 1),
];
if (all.every(Boolean)) { console.log('SELFTEST SUMMARY: helper exits 0 on all-pass, 1 on a failed check, 1 on zero checks.'); process.exit(0); }
console.log('SELFTEST SUMMARY: the helper does NOT behave as specified.'); process.exit(1);
