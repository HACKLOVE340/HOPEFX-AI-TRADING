/**
 * Build-time constants injected by `vite.config.ts` (`define`).
 *
 * `__BUILD_COMMIT__` is the short commit the bundle was built from, or `"unknown"` when
 * the build ran outside a git checkout. `__BUILD_TIME__` is the ISO timestamp of the
 * build. Both are compile-time substitutions — they cannot change while the page runs,
 * which is exactly what makes them a build identity.
 */
declare const __BUILD_COMMIT__: string;
declare const __BUILD_TIME__: string;
