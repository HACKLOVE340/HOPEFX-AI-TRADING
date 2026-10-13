/**
 * Which element makes a page scroll sideways at 1440?
 *
 *   node overflow-probe.mjs [url] [width]
 *
 * Written while repairing F-85: the check said "no sideways scroll at 1440" was
 * red, and a page-level boolean cannot name the element responsible. This prints
 * the widest offenders with their bounding boxes, so the fix lands on the element
 * rather than on the check's threshold.
 */
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const chromium = require('@sparticuz/chromium');

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  args: [...chromium.args, '--no-sandbox', '--disable-dev-shm-usage'],
  headless: 'shell',
  env: { ...process.env, LD_LIBRARY_PATH: '/tmp/al2023/lib' },
});
const target = process.argv[2] ?? 'http://127.0.0.1:8000/review/';
const width = Number(process.argv[3] ?? 1440);

const page = await browser.newPage();
await page.setViewport({ width, height: 900 });
await page.goto(target, { waitUntil: 'networkidle0' });

const facts = await page.evaluate(() => {
  const vw = window.innerWidth;
  const out = [];
  document.querySelectorAll('body *').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 && r.width > 0) {
      out.push({
        tag: el.tagName.toLowerCase(),
        cls: el.className && typeof el.className === 'string' ? el.className : '',
        right: Math.round(r.right),
        width: Math.round(r.width),
        text: (el.textContent || '').trim().slice(0, 60),
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
      });
    }
  });
  return { vw, scrollWidth: document.documentElement.scrollWidth, offenders: out.slice(0, 12) };
});
console.log(JSON.stringify(facts, null, 2));
await browser.close();
