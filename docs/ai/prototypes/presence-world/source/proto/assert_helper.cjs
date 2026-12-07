'use strict';
// Shared assertion helper for the prototype's test drivers (added 2026-11-22).
//
// Why it exists: the original drivers only logged JSON, and the PASS/FAIL words in the m*_results.txt notes
// were written by hand. Nothing here could fail. With this helper a driver records named checks and ends with
// finish(), which exits 1 if any check failed OR if no check ran at all ("zero checks ran" is a failure, never a pass).
//
// Usage:
//   const A = require('./assert_helper.cjs');
//   A.check('title is shown', title === 'RISK', { title });
//   A.finish();   // prints a summary, then process.exit(0) or process.exit(1)

const results = [];

function check(name, condition, detail) {
  const ok = Boolean(condition);
  let d = '';
  if (detail !== undefined) {
    try { d = typeof detail === 'string' ? detail : JSON.stringify(detail); } catch (e) { d = String(detail); }
  }
  results.push({ name: String(name), ok, detail: d });
  console.log((ok ? 'PASS ' : 'FAIL ') + String(name) + (d && !ok ? '  -> ' + d.slice(0, 300) : ''));
  return ok;
}

function summary() {
  const failed = results.filter((r) => !r.ok);
  return { total: results.length, passed: results.length - failed.length, failed: failed.length, failedNames: failed.map((r) => r.name) };
}

function finish() {
  const s = summary();
  if (s.total === 0) {
    console.log('RESULT: FAIL (zero checks ran: a driver that asserts nothing cannot pass)');
    process.exit(1);
  }
  if (s.failed > 0) {
    console.log('RESULT: FAIL ' + s.failed + ' of ' + s.total + ' checks failed: ' + s.failedNames.join('; '));
    process.exit(1);
  }
  console.log('RESULT: PASS ' + s.passed + ' of ' + s.total + ' checks');
  process.exit(0);
}

// An exception inside a driver must not look like a pass.
process.on('unhandledRejection', (e) => {
  console.error('RESULT: FAIL (unhandled rejection) ' + (e && e.message ? e.message : e));
  process.exit(1);
});

module.exports = { check, finish, summary };
