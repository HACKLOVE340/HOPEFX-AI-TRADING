/**
 * presence-dock-proof.mjs — the assistant on every page, asked for real.
 *
 * The overlay used to draw the procedural mesh head while `/ai-core` drew the owner-approved PNG,
 * and its only conversation control was labelled "Ask about this page" while opening a list. This
 * proof measures the repaired surface in a browser:
 *
 *   D0  ⌘/Ctrl+J calls the dock up on a page that never mounted it open
 *   D1  the dock renders the approved Library artwork — an <img> whose source is the shipped PNG
 *   D2  the summoned panel already shows the question field (no second control to press)
 *   D3  a question is sent to the chat route carrying this page as hub_context
 *   D4  the outcome is stated: an answer with its provider, or a refusal with the server's reason —
 *       never an empty success
 *   D5  the page never navigated
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node presence-dock-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000", OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  for (const n of ["al2023.tar.br", "al2023.br"]) {
    const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url);
    if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; }
  }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (n, ok, d) => { results.push({ name: n, ok, detail: d }); console.log(`${ok ? "PASS" : "FAIL"}  ${n} — ${d}`); };
mkdirSync(OUT, { recursive: true });

let ready = false;
for (let i = 0; i < 90; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/journal/stats`);
    if (r.status === 401 || r.status === 200) { ready = true; break; }
  } catch { /* starting */ }
  await sleep(1000);
}
if (!ready) { console.error("the API never left startup"); process.exit(2); }

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1400 });
const pageErrors = [];
page.on("pageerror", (e) => { pageErrors.push(e.message); console.log("PAGEERROR:", e.message); });

const posts = [];
page.on("request", (r) => {
  try {
    const path = new URL(r.url()).pathname;
    // The dock streams, so the turn is `/api/chat/stream`; the non-streaming path is accepted too
    // because the component falls back to it where the runtime lacks the stream.
    if (r.method() === "POST" && (path === "/api/chat/stream" || path === "/api/chat")) {
      posts.push({ path, body: JSON.parse(r.postData() || "{}") });
    }
  } catch { /* not json */ }
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 20000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 2 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 2 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 40000 }).catch(() => {}), page.click('button[type="submit"]')]);
await page.evaluate(async () => {
  const regs = await navigator.serviceWorker?.getRegistrations?.() ?? [];
  await Promise.all(regs.map((r) => r.unregister()));
  await Promise.all((await caches.keys()).map((k) => caches.delete(k)));
});

const opened = `${BASE}/wallet`;
await page.goto(opened, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(2500);
// The dock is down until called — that is deliberate, it would otherwise hold a canvas on every
// page for nothing. It is called the way an operator calls it: ⌘/Ctrl+J (the palette offers the
// same action by name).
await page.keyboard.down("Control");
await page.keyboard.press("j");
await page.keyboard.up("Control");
await page.waitForSelector("section[aria-label='HOPEFX AI assistant']", { timeout: 20000 });
await sleep(1200);

// D1: the approved artwork, and not the procedural canvas, inside the dock.
const artwork = await page.evaluate(() => {
  const dock = document.querySelector("section[aria-label='HOPEFX AI assistant']");
  const img = dock?.querySelector("img[src*='library-gold-head']");
  const canvas = dock?.querySelector("canvas");
  return { img: img?.getAttribute("src") ?? null, canvas: Boolean(canvas) };
});
check("D1", Boolean(artwork.img) && !artwork.canvas,
  `dock draws the approved head — img=${(artwork.img ?? "none").split("/").slice(-2).join("/")}, procedural canvas=${artwork.canvas}`);

// D2: the summoned panel is already on the question field.
const hasForm = await page.evaluate(() => Boolean(document.querySelector("[data-testid='presence-ask-input']")));
const focused = await page.evaluate(() => document.activeElement?.id === 'presence-question');
const dockPresent = await page.evaluate(() => Boolean(document.querySelector("section[aria-label='HOPEFX AI assistant']")));
check("D2", hasForm, `the summoned panel shows the question field — dock=${dockPresent}, form=${hasForm}, focused=${focused}`);

// D3–D4: send one question and read the outcome.
let outcome = "no form";
let detail = "";
if (hasForm) {
  await page.type("[data-testid='presence-ask-input']", "What is on this page, and what can you read here?", { delay: 2 });
  await page.click("[data-testid='presence-ask-submit']");
  const deadline = Date.now() + 150_000;
  while (Date.now() < deadline) {
    const state = await page.evaluate(() => ({
      answer: document.querySelector("[data-testid='presence-ask-answer']")?.textContent?.trim() ?? "",
      status: document.querySelector("[data-testid='presence-ask-status']")?.textContent?.trim() ?? "",
    }));
    if (state.answer) { outcome = "answered"; detail = state.answer.replace(/\s+/g, " ").slice(0, 160); break; }
    if (state.status) { outcome = "refused"; detail = state.status.replace(/\s+/g, " ").slice(0, 160); break; }
    await sleep(1000);
  }
  if (!detail) { outcome = "timeout"; detail = "no answer and no refusal within 150 s"; }
}
const first = posts[0]?.body ?? {};
const contextOk = posts.length > 0 && first.hub_context?.page?.label
  && typeof first.message === "string" && first.message.length > 0;
check("D3", contextOk,
  `${posts[0]?.path ?? "no chat request"} carried the page — ${posts.length} request(s), hub_context.page="${first.hub_context?.page?.label ?? "none"}", session=${first.session_id ?? "none"}`);
check("D4", outcome === "answered" || outcome === "refused",
  `the outcome is stated — ${outcome}: ${detail || "(empty)"}`);
check("D5", page.url() === opened, `the page never navigated — ${new URL(page.url()).pathname}`);
await page.screenshot({ path: `${OUT}/presence-dock.png` });

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (pageErrors.length) console.log(`page errors: ${pageErrors.length}`);
await browser.close();
process.exit(failed.length ? 1 : 0);
