# Frontend app layers

The frontend uses a small, app-wide stacking contract for fixed and sticky UI. The
source of truth is `frontend/src/lib/layers.ts` (`APP_Z_INDEX`); CSS consumers use
the matching `--z-*` variables in `frontend/src/index.css`.

## Contract

From lowest to highest, document-level layers are:

| Layer | Value | Use |
|---|---:|---|
| `background` / `content` | 0 / 1 | App background and ordinary page content |
| `mobileBackdrop` | 30 | Mobile sidebar backdrop |
| `chrome` | 40 | Mobile top bar and shell chrome |
| `drawerBackdrop` / `drawer` | 800 / 801 | Drawer and page-level panel overlays |
| `banner` | 1000 | Sticky notices |
| `support` | 1200 | Support launcher and support panel |
| `paletteLauncher` | 8000 | Command-palette launcher |
| `paletteBackdrop` / `palette` | 9000 / 9001 | Command palette backdrop and surface |
| `toast` | 9999 | Toasts and transient signal overlays |
| `modal` | 10000 | Confirmations and other blocking modals |

The ordering is intentional: **backdrop < chrome < drawer < support < command
palette < toast < modal**. Consumers should import `APP_Z_INDEX` rather than
introducing another document-level integer. Existing major overlay values were
kept unchanged when they were named by this contract.

Chart internals are a separate local stacking context. The chart-bot `Z` scale
may use small values inside that context; it must not be treated as an app-wide
layer or compared directly with fixed document overlays.

`frontend/src/test/app_layers_contract.test.ts` guards the ordering and the
compatibility values. This is a static contract test, not a browser proof of
paint order across every transformed/positioned ancestor.
