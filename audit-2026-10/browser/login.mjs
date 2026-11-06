/**
 * Sign in to the running platform as the seeded superadmin — both factors.
 *
 * Shared by the browser harnesses so the journey is written once. The account has
 * a TOTP second factor enrolled, so the password alone stops at the code prompt;
 * the code comes from the enrolled secret via `totp.mjs`.
 *
 * If the platform asks for a code and no secret file is present, this reports it
 * rather than signing in some other way: a harness that can bypass the second
 * factor would be measuring a session nobody has.
 */
import { readFileSync } from 'node:fs';
import { secretFromFile, totp } from './totp.mjs';

export const SEED_SUPERADMIN_EMAIL = 'superadmin@hopefx.io';
export const DEFAULT_TOTP_SECRET_FILE = '/tmp/superadmin_totp_secret';

const ROOT = '/home/user/HOPEFX-AI-TRADING';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function envValue(key, root = ROOT) {
  const text = readFileSync(`${root}/.env`, 'utf8');
  const line = text.split('\n').find((l) => l.startsWith(`${key}=`));
  if (!line) throw new Error(`${key} is not in .env`);
  return line.slice(key.length + 1).replace(/^["']|["']$/g, '').trim();
}

/**
 * @returns {{url: string, twoFactor: 'supplied'|'not-asked'|'no-secret', secretFile: string}}
 */
export async function signInSuperadmin(page, base, options = {}) {
  const email = options.email || SEED_SUPERADMIN_EMAIL;
  const secretFile = options.totpSecretFile || process.env.HOPEFX_TOTP_SECRET_FILE || DEFAULT_TOTP_SECRET_FILE;

  await page.goto(`${base}/login`, { waitUntil: 'networkidle0' });
  await page.type('input[autocomplete="username"]', email);
  await page.type('input[autocomplete="current-password"]', envValue('BOOTSTRAP_SUPERADMIN_PASSWORD'));
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle0' }).catch(() => {}),
    page.click('button[type="submit"]'),
  ]);
  await sleep(1500);

  const codeAsked = !!(await page.$('input#totp'));
  if (!codeAsked) return { url: page.url(), twoFactor: 'not-asked', secretFile };

  let secret;
  try {
    secret = secretFromFile(secretFile);
  } catch (err) {
    return { url: page.url(), twoFactor: 'no-secret', secretFile, error: String(err.message || err) };
  }

  await page.type('input#totp', totp(secret));
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle0' }).catch(() => {}),
    page.click('button[type="submit"]'),
  ]);
  await sleep(1500);
  return { url: page.url(), twoFactor: 'supplied', secretFile };
}
