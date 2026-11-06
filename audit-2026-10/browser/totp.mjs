/**
 * TOTP, without a dependency.
 *
 * The seeded superadmin holds a second factor, so a browser harness that only
 * knows the password cannot get past the login screen. This is the operator's own
 * authenticator, implemented here because the audit's browser harness runs on
 * Node with no package installed for it — RFC 6238, 6 digits, 30-second step,
 * HMAC-SHA1, which is what the server verifies.
 *
 * The secret is read from a file written by `audit-2026-10/enrol_operator_2fa.py`
 * (`--secret-out`). It is never printed by anything in this directory.
 */
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';

const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
const STEP_SECONDS = 30;
const DIGITS = 6;

/** Accept either a bare base32 secret or a full `otpauth://` provisioning URI. */
export function secretFromFile(path) {
  const raw = readFileSync(path, 'utf8').trim();
  const inUri = raw.match(/[?&]secret=([A-Za-z2-7]+)/);
  const value = (inUri ? inUri[1] : raw).replace(/\s+/g, '').toUpperCase();
  if (!value || !/^[A-Z2-7]+=*$/.test(value)) {
    throw new Error(`${path} does not hold a base32 TOTP secret`);
  }
  return value.replace(/=+$/, '');
}

function base32Decode(secret) {
  let bits = 0;
  let value = 0;
  const out = [];
  for (const ch of secret) {
    const idx = ALPHABET.indexOf(ch);
    if (idx === -1) throw new Error(`not a base32 character: ${ch}`);
    value = (value << 5) | idx;
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Buffer.from(out);
}

/** The 6-digit code for `atMs` (default now). */
export function totp(secret, atMs = Date.now()) {
  const counter = Math.floor(atMs / 1000 / STEP_SECONDS);
  const message = Buffer.alloc(8);
  message.writeUInt32BE(Math.floor(counter / 2 ** 32), 0);
  message.writeUInt32BE(counter >>> 0, 4);
  const digest = createHmac('sha1', base32Decode(secret)).update(message).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const truncated =
    ((digest[offset] & 0x7f) << 24) |
    (digest[offset + 1] << 16) |
    (digest[offset + 2] << 8) |
    digest[offset + 3];
  return String(truncated % 10 ** DIGITS).padStart(DIGITS, '0');
}
