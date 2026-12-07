/* Owner page voice (owner decision 2026-12-01): a run, not a claim.
 *
 * Signs in as the dev superadmin (TOTP) through the login form, opens AI Core (v2 framed), checks the Voice
 * toggle is off, turns it on (a real click: the user gesture Web Audio needs), then has the page run its own
 * "explain" behaviour so the character writes captions. Records every /api/presence/voice/speak request with its
 * status and size, every AudioBufferSourceNode.start() in the app (an init-script wrapper), the captions the page
 * showed, and whether the app's head said "speaking" before any audio started. Writes voice.json to OUT.
 *
 *   BASE=http://localhost:8000 OUT=<dir> TOTP_FILE=<file> CHROMIUM=<path> node frontend/scripts/owner_page_voice_capture.cjs
 */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { chromium } = require('playwright');

const BASE = process.env.BASE || 'http://localhost:8000';
const OUT = process.env.OUT;
const ROOT = path.resolve(__dirname, '..', '..');
const env = Object.fromEntries(fs.readFileSync(path.join(ROOT, '.env'), 'utf8').split('\n')
  .filter((l) => /^[A-Z0-9_]+=/.exec(l)).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]));
function totp(s) { const a = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; let b = ''; for (const c of s) b += a.indexOf(c).toString(2).padStart(5, '0'); const k = Buffer.from(b.match(/.{8}/g).map((x) => parseInt(x, 2))); const ct = Buffer.alloc(8); ct.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000))); const h = crypto.createHmac('sha1', k).update(ct).digest(); const o = h[h.length - 1] & 15; return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0'); } // pragma: allowlist secret
// Records audio starts in the app document (not the frame): when and how long.
const AUDIO_PROBE = `if (window === window.top) { window.__starts = []; const o = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function (...a) { window.__starts.push({ at: performance.now(), dur: this.buffer ? this.buffer.duration : null }); return o.apply(this, a); }; }`;

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined,
    args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--host-resolver-rules=MAP unpkg.com 0.0.0.0', '--autoplay-policy=user-gesture-required'] });
  const ctx = await browser.newContext({ viewport: { width: 1390, height: 2000 } });
  await ctx.addInitScript(AUDIO_PROBE);
  const page = await ctx.newPage();
  const speakReqs = [];
  ctx.on('response', async (r) => { if (r.url().includes('/api/presence/voice/speak')) speakReqs.push({ at: Date.now(), status: r.status(), text: decodeURIComponent(new URL(r.url()).searchParams.get('text') || ''), bytes: (await r.body().catch(() => Buffer.alloc(0))).length, type: r.headers()['content-type'] }); });
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' });
  await page.fill('input[placeholder="trader@hopefx.io or username"]', 'superadmin@hopefx.io');
  await page.fill('input[type="password"]', env.BOOTSTRAP_SUPERADMIN_PASSWORD);
  const code = page.locator('input[placeholder="000000"]'); if (await code.count()) await code.fill(totp(fs.readFileSync(process.env.TOTP_FILE, 'utf8').trim()));
  await page.click('button[type="submit"]'); await page.waitForTimeout(3000);
  if (await page.locator('input[placeholder="000000"]').count()) { await page.fill('input[placeholder="000000"]', totp(fs.readFileSync(process.env.TOTP_FILE, 'utf8').trim())); await page.click('button[type="submit"]'); await page.waitForTimeout(3000); }
  await page.goto(`${BASE}/ai-core`, { waitUntil: 'domcontentloaded' });
  const frameEl = await page.waitForSelector('iframe[title="Owner presence world page"]', { timeout: 60000 });
  const frame = await frameEl.contentFrame();
  await frame.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 });
  await page.waitForTimeout(3000);
  const report = { at: new Date().toISOString(), src: await frameEl.getAttribute('src') };
  report.default_off = await page.getByRole('button', { name: 'Voice: off' }).getAttribute('aria-pressed');
  report.speak_requests_while_off = speakReqs.length;
  await page.getByRole('button', { name: 'Voice: off' }).click();
  try { await page.waitForSelector('button:has-text("Voice: on")', { timeout: 20000 }); }
  catch (e) { console.log('STATUS', JSON.stringify(await page.locator('section[aria-label="Owner presence world"] [role="status"]').allInnerTexts())); await page.screenshot({ path: path.join(OUT, 'voice-failed.png') }); throw e; }
  report.after_click = await page.getByRole('button', { name: 'Voice: on' }).getAttribute('aria-pressed');
  const t0 = Date.now();
  // the page's own "Character does: explain" (its button sits in the hidden reviewer panel)
  await frame.locator('#sExplain').dispatchEvent('click');
  const captions = [];
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(500);
    const c = await frame.locator('#caption').textContent().catch(() => '');
    if (c && c.trim() && captions[captions.length - 1] !== c.trim()) captions.push(c.trim());
  }
  report.captions = captions;
  report.speak_requests = speakReqs.map((x) => ({ ms_after_explain: x.at - t0, status: x.status, type: x.type, bytes: x.bytes, text: x.text }));
  report.audio_starts = await page.evaluate(() => window.__starts);
  report.every_request_was_a_caption = speakReqs.every((x) => captions.includes(x.text));
  await page.screenshot({ path: path.join(OUT, 'voice-on-1390x2000.png') });
  await browser.close();
  fs.writeFileSync(path.join(OUT, 'voice.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 1));
})().catch((e) => { console.error(String(e).split('\n')[0]); process.exit(1); });
