// audit-2026-10/browser/repo-path.mjs
//
// One line, shared by every traversal harness: evidence that lands in the repo
// names files the way the repo names them.
//
// A traversal used to record the absolute path of the document it loaded
// ("/home/user/HOPEFX-AI-TRADING/docs/..."), which is the path on one machine, on
// one day. The artifact is then shown on the review page, quoted in findings and
// read back by the evidence-path control — so a host-specific string is a small
// leak, a portability bug and a check that quietly skips what it cannot resolve.
// Committed evidence we can be judged on is repo-relative.

import path from "node:path";
import { fileURLToPath } from "node:url";

export const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

/** The path as the repository would write it — absolute only if it is outside the repo. */
export function repoRelative(file) {
  const rel = path.relative(REPO_ROOT, path.resolve(file));
  return rel && !rel.startsWith("..") ? rel : path.resolve(file);
}
