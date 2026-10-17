/**
 * /superadmin — the URL serves the master-control dashboard, in place.
 *
 * The route used to be `<Navigate to="/master-control" replace />`. It is the address Login,
 * NotFound and four in-app links send a superadmin to, so the URL they arrived at was rewritten
 * before the first paint and the census could not measure the page at all (F-249).
 *
 *   A1 /superadmin renders the same surface as /master-control — same heading, same section count
 *   A2 the URL stays /superadmin after load and after the page settles (no replace)
 *   A3 a control acts on the page: the Users section opens at ?section=users, path unchanged
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node superadmin-in-place-proof.mjs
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

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1200 });
page.on("dialog", (d) => d.accept());
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

const readSurface = () => page.evaluate(() => ({
  path: location.pathname,
  search: location.search,
  h1: document.querySelector("h1")?.innerText.trim() ?? "",
  sections: (document.body.innerText.match(/(\d+) sections/) || [])[1] ?? "",
  usersTab: Array.from(document.querySelectorAll("button")).some((b) => (b.textContent || "").trim() === "Users"),
}));

await page.goto(`${BASE}/master-control`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("h1", { timeout: 20000 });
await sleep(2500);
const master = await readSurface();

await page.goto(`${BASE}/superadmin`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("h1", { timeout: 20000 });
await sleep(2500);
const admin = await readSurface();

check("A1 /superadmin renders the same surface as /master-control",
  admin.h1 === master.h1 && admin.h1.length > 0 && admin.sections === master.sections && admin.usersTab,
  `h1 "${master.h1}" vs "${admin.h1}"; sections ${master.sections || "—"} vs ${admin.sections || "—"}; Users tab ${admin.usersTab}`);

check("A2 the URL stays /superadmin — no replace, no bounce",
  admin.path === "/superadmin",
  `landed ${admin.path}${admin.search}; ${admin.path === "/superadmin" ? "no redirect" : "REDIRECTED"}`);

const clicked = await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === "Users");
  if (!btn) return false;
  btn.click();
  return true;
});
await sleep(1200);
const after = await readSurface();
const body = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
check("A3 a control acts in place: the Users section opens, path unchanged",
  clicked && after.path === "/superadmin" && /section=users/.test(after.search) &&
    /User management & roles|Users/i.test(body) && after.h1 === admin.h1,
  `clicked ${clicked} · ${after.path}${after.search} · heading "${after.h1}"`);

await sleep(1200);
const settled = await page.evaluate(() => location.pathname);
check("A4 it is still /superadmin after the section settles",
  settled === "/superadmin", `after 1.2 s: ${settled}`);

await page.screenshot({ path: `${OUT}/superadmin-in-place.png` });
const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/superadmin-in-place.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), master, admin, after, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/superadmin-in-place.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
