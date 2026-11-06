// Disposable diagnostic probe (delete after the run).
// Prints, for one failing element on a route, the resolved value of the ink
// token at each level of the chain — the point is to find WHICH ancestor
// re-declares `--text-strong` / `--accent` / `--text-dim` to a ground colour.
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8000";
const ROUTE = process.env.ROUTE || "/landing";
const THEME = process.env.FORCE_THEME || "light";
const NEEDLE = process.env.NEEDLE || "Everything you need";

const browser = await chromium.launch({ args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
await page.goto(BASE + ROUTE, { waitUntil: "networkidle" });
await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), THEME);
await page.waitForTimeout(400);

const out = await page.evaluate((needle) => {
  const hit = [...document.querySelectorAll("*")].find(
    (el) => (el.textContent || "").includes(needle) && el.children.length === 0
  );
  if (!hit) return { error: "needle not found" };
  const tokens = ["--text-strong", "--text", "--text-dim", "--accent", "--bg", "--surface"];
  const rows = [];
  let n = hit;
  while (n) {
    const cs = getComputedStyle(n);
    rows.push({
      node: n.tagName.toLowerCase() + "." + (n.className || "").toString().trim().split(/\s+/).slice(0, 4).join("."),
      color: cs.color,
      background: cs.backgroundColor,
      fontSize: cs.fontSize,
      tokens: Object.fromEntries(tokens.map((t) => [t, cs.getPropertyValue(t).trim()])),
      inlineStyle: n.getAttribute("style") || "",
      parentFallback: n.parentElement ? "…" : null,
    });
    n = n.parentElement;
  }
  return {
    theme: document.documentElement.getAttribute("data-theme"),
    htmlTokens: Object.fromEntries(tokens.map((t) => [t, getComputedStyle(document.documentElement).getPropertyValue(t).trim()])),
    bodyTokens: Object.fromEntries(tokens.map((t) => [t, getComputedStyle(document.body).getPropertyValue(t).trim()])),
    rootRules: [...document.styleSheets].flatMap((sh) => {
      try { return [...sh.cssRules]; } catch { return []; }
    }).filter((r) => r.cssText && /landing/i.test(r.cssText) && /--(text|accent|bg|surface)/.test(r.cssText))
      .map((r) => r.cssText.slice(0, 400)),
    chain: rows,
  };
}, NEEDLE);

console.log(JSON.stringify(out, null, 1));
await browser.close();
