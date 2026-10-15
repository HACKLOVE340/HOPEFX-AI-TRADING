#!/usr/bin/env node
// Prove the private depth guard can fail, on disposable copies only.
// node audit-2026-10/prove-braces-patch.cjs [out.json]
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const { spawnSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');
const frontend = path.join(root, 'frontend');
const load = createRequire(path.join(frontend, 'package.json'));
const installed = path.dirname(load.resolve('braces'));
const hash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const sourceFiles = ['index.js', 'package.json', ...fs.readdirSync(path.join(installed, 'lib')).filter(n => n.endsWith('.js')).map(n => `lib/${n}`)];
const hashes = () => Object.fromEntries(sourceFiles.map(n => [n, hash(path.join(installed, n))]));
const before = hashes();
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'hopefx-braces-proof-'));
const runner = `
  const braces = require(process.argv[1]);
  const method = process.argv[2], kind = process.argv[3];
  let input;
  if (kind === 'ast') {
    input = { type: 'root', nodes: [] }; let current = input;
    for (let i=0; i<7000; i++) { const next={ type:'root',nodes:[] }; current.nodes.push(next);current=next; }
    current.nodes.push({ type:'text',value:'x' });
  } else input='{'.repeat(4800)+'a,b'+'}'.repeat(4800);
  try { braces[method](input); process.stdout.write(JSON.stringify({ code:null,name:null })); }
  catch(e) { process.stdout.write(JSON.stringify({code:e.code ?? null,name:e.name,message:e.message})); }
`;
const results = [];
try {
  for (const [label, mutation, method, kind, expected] of [
    ['baseline parse', '', 'parse', 'string', 'ERR_BRACES_DEPTH'],
    ['baseline AST', '', 'compile', 'ast', 'ERR_BRACES_DEPTH'],
    ['parser check removed', 'parser', 'parse', 'string', 'accepted'],
    ['compile AST check removed', 'walkers', 'compile', 'ast', 'stack_exhausted'],
    ['expand AST check removed', 'walkers', 'expand', 'ast', 'stack_exhausted'],
    ['stringify AST check removed', 'walkers', 'stringify', 'ast', 'stack_exhausted'],
    ['depth budget made ineffective', 'budget', 'compile', 'string', 'stack_exhausted'],
  ]) {
    const copy = path.join(scratch, String(results.length)); fs.mkdirSync(copy);
    for (const name of sourceFiles) {
      const to = path.join(copy, name); fs.mkdirSync(path.dirname(to), { recursive:true }); fs.copyFileSync(path.join(installed,name),to);
    }
    const guard = path.join(copy,'lib/depth-guard.js');
    const original = fs.readFileSync(guard,'utf8'); let altered=original;
    if (mutation==='parser') altered=original.replace('exports.assertParserDepth = stackLength => checkDepth(stackLength + 1);','exports.assertParserDepth = () => {};');
    if (mutation==='walkers') altered=original+'\nexports.assertAstDepth = () => {};\n';
    if (mutation==='budget') altered=original.replace('const MAX_AST_DEPTH = 64;', 'const MAX_AST_DEPTH = 1000000;');
    if (mutation && altered===original) throw new Error(`injection did not apply: ${label}`);
    fs.writeFileSync(guard, altered);
    const child=spawnSync(process.execPath,['--stack_size=512','-e',runner,path.join(copy,'index.js'),method,kind],{
      encoding:'utf8',timeout:5000,env:{...process.env,NODE_PATH:path.join(frontend,'node_modules')},maxBuffer:1024*1024,
    });
    if (child.error || child.status!==0) throw new Error(`probe child failed: ${label}; ${child.error ?? child.stderr}`);
    const outcome=JSON.parse(child.stdout);
    const caught=expected==='ERR_BRACES_DEPTH' ? outcome.code===expected : expected==='accepted'
      ? outcome.code===null && outcome.name===null
      : outcome.name==='RangeError' && /call stack/i.test(outcome.message ?? '');
    results.push({label,mutation_applied:!!mutation,method,input_kind:kind,outcome,caught});
  }
} finally { fs.rmSync(scratch,{recursive:true,force:true}); }
const unchanged=JSON.stringify(hashes())===JSON.stringify(before);
const report={measured_at:new Date().toISOString(),node:process.version,child_stack_kb:512,
  advisory:'GHSA-vfj7-8cjw-p6xm',note:'The injected children use a deterministic bounded stack. The original 9603-character PoC also exhausted the default stack before repair.',
  installed_source_sha256:before,working_sources_unchanged:unchanged,results,
  mutations_caught:results.filter(r=>r.mutation_applied&&r.caught).length,mutations_total:results.filter(r=>r.mutation_applied).length};
const out=process.argv[2] ?? path.join(root,'audit-2026-10/evidence/f144-braces-injections.json');
fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out,JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({unchanged,mutations_caught:report.mutations_caught,mutations_total:report.mutations_total,passed:results.every(r=>r.caught)},null,2));
if(!unchanged||!results.every(r=>r.caught))process.exitCode=1;
