/**
 * hub/themeTokens.ts — read a semantic colour token from the document.
 *
 * Three.js takes colours as values, not CSS variables, so the 3D presence
 * reads its palette from `index.css` at load. A missing token falls back to
 * the supplied value, which keeps tests and server rendering working.
 */

export function readToken(name: string, fallback: string): string {
  if (typeof document === 'undefined' || typeof getComputedStyle !== 'function') {
    return fallback;
  }
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

/** Whether this browser can create a WebGL context at all. */
export function webglAvailable(): boolean {
  if (typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    return Boolean(canvas.getContext('webgl2') ?? canvas.getContext('webgl'));
  } catch {
    return false;
  }
}
