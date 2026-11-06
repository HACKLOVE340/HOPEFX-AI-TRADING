// audit-2026-10/browser/prototype-row-height.mjs
// Why does the "28 px floor" row measure 35 px? Measure the box chain instead of
// reading the stylesheet: which table, which child, and what the computed
// line-height/padding actually is at each density.
import puppeteer from "puppeteer-core";
import path from "node:path";

const FILE = path.resolve(process.cwd(), "../../docs/audit/prototypes/WP-12-alert-to-incident/alert-to-incident.html");
const { default: chromium } = await import("@sparticuz/chromium");
const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(), headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
});
const page = await browser.newPage();
await page.setViewport({ width: 1600, height: 1000 });
await page.goto("file://" + FILE, { waitUntil: "load" });
await new Promise((r) => setTimeout(r, 250));

const probe = await page.evaluate(() => {
  const rowsEl = [...document.querySelectorAll("main tbody tr")];
  return {
    table_count: document.querySelectorAll("main table").length,
    row_count: rowsEl.length,
    rows: rowsEl.map((tr) => {
      const td = tr.querySelector("td");
      const kids = [...td.querySelectorAll("*")].map((k) => {
        const cs = getComputedStyle(k);
        return { tag: k.tagName, cls: k.className, h: +k.getBoundingClientRect().height.toFixed(1),
                 lh: cs.lineHeight, fs: cs.fontSize, pad: cs.padding, disp: cs.display };
      });
      const cs = getComputedStyle(td);
      const rowcs = getComputedStyle(tr);
      const firstCellTag = td.textContent.trim().slice(0, 18);
      return {
        text: tr.innerText.replace(/\s+/g, " ").trim().slice(0, 40),
        tr_h: +tr.getBoundingClientRect().height.toFixed(1),
        td_h: +td.getBoundingClientRect().height.toFixed(1),
        td_css_height: cs.height, td_lh: cs.lineHeight, td_fs: cs.fontSize,
        td_pad: cs.padding, td_va: cs.verticalAlign,
        tr_lh: rowcs.lineHeight,
        body_lh: getComputedStyle(document.body).lineHeight,
        firstCellTag,
        kids,
      };
    }),
  };
});
console.log(JSON.stringify(probe, null, 2).slice(0, 6000));
await browser.close();
