/**
 * App-wide stacking contract.
 *
 * These values cover fixed/sticky UI owned by the application shell. Chart
 * internals intentionally keep their own local stacking context and must not
 * compete with these document-level layers. Keep the ordering monotonic:
 * mobile backdrop < chrome < drawers < support < command palette < toast < modal.
 */
export const APP_Z_INDEX = {
  background: 0,
  content: 1,
  mobileBackdrop: 30,
  chrome: 40,
  drawerBackdrop: 800,
  drawer: 801,
  banner: 1000,
  support: 1200,
  paletteLauncher: 8000,
  paletteBackdrop: 9000,
  palette: 9001,
  toast: 9999,
  modal: 10000,
} as const;

export type AppLayer = keyof typeof APP_Z_INDEX;
