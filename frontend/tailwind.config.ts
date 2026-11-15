import type { Config } from 'tailwindcss';

/** The eleven steps of the neutral ramp, as CSS variables declared per theme in
 *  `src/index.css`. Declared once so the five stock family names that share it
 *  cannot drift apart — see the F-43 note below. */
const ramp = {
  50:  'rgb(var(--slate-50-rgb) / <alpha-value>)',
  100: 'rgb(var(--slate-100-rgb) / <alpha-value>)',
  200: 'rgb(var(--slate-200-rgb) / <alpha-value>)',
  300: 'rgb(var(--slate-300-rgb) / <alpha-value>)',
  400: 'rgb(var(--slate-400-rgb) / <alpha-value>)',
  500: 'rgb(var(--slate-500-rgb) / <alpha-value>)',
  600: 'rgb(var(--slate-600-rgb) / <alpha-value>)',
  700: 'rgb(var(--slate-700-rgb) / <alpha-value>)',
  800: 'rgb(var(--slate-800-rgb) / <alpha-value>)',
  900: 'rgb(var(--slate-900-rgb) / <alpha-value>)',
  950: 'rgb(var(--slate-950-rgb) / <alpha-value>)',
} as const;

const config: Config = {
  darkMode: ['class', '[data-theme="dark"]'],
  // Test files are excluded from the content scan. Tailwind's scanner picks up
  // any string that looks like a class — including assertion strings like
  // `'max-w-[var(--page-wide)]'` in test files — and emits CSS for them. Those
  // classes are never rendered, so the CSS is dead weight, and in some
  // configurations (Lightning CSS minification) a malformed token can break the
  // production build. Excluding test files prevents this class of issue.
  content: [
    './index.html',
    './src/**/*.{ts,tsx}',
    // Exclude test files — see comment above
    '!./src/**/*.{test,spec}.{ts,tsx}',
  ],
  theme: {
    // Override default screens to add xs breakpoint for very small phones
    screens: {
      xs:  '375px',
      sm:  '640px',
      md:  '768px',
      lg:  '1024px',
      xl:  '1280px',
      '2xl': '1536px',
    },
    extend: {
      colors: {
        // ── Obsidian & Gold stock-palette remap ────────────────────────────
        // main-line pages are written against Tailwind's default palette
        // (blue-600 buttons, slate-900 panels, emerald gains…). The approved
        // identity is Obsidian & Gold, so the default ramps are re-aimed at
        // the token values instead of re-editing ~100 components. Same hue
        // ROLE, different paint: blues/golds for actions, the obsidian ramp
        // for neutrals, gain/loss/warn for state.
        //
        // THE NEUTRAL RAMP IS A VARIABLE NOW, NOT A LITERAL — that is F-43.
        // It was eleven fixed hex values: a dark palette whatever theme was
        // on, so `text-slate-100` (#e8e6e1) on the light theme's ground
        // (#f4f2ee) measured 1.09:1 — invisible, on 93 of 96 routes, with no
        // user action needed to reach it, because ThemeContext resolves
        // stored preference -> OS preference -> dark. The ramp reads
        // `--slate-*-rgb`, declared per theme in src/index.css and inverted
        // in light, so one step keeps one role, every existing call site
        // follows the theme, and the `[data-surface="ai"]` subtree follows
        // its own.
        //
        // `rgb(… / <alpha-value>)` is required, not decorative: six call
        // sites use an opacity modifier (`bg-slate-500/10`, `bg-slate-900/90`)
        // and Tailwind cannot compose an alpha into a bare `var()` colour —
        // it emits the colour and silently drops the modifier.
        slate: ramp,
        // The same ramp under its other four stock names, so a page that
        // reaches for `text-gray-400` follows the theme exactly as
        // `text-slate-400` does. One declaration above, five names.
        gray: ramp,
        zinc: ramp,
        neutral: ramp,
        stone: ramp,
        blue: {
          50: '#faf5e8', 100: '#f3e8cf', 200: '#ecd9ae', 300: 'rgb(var(--link-rgb) / <alpha-value>)',
          400: 'rgb(var(--link-rgb) / <alpha-value>)', 500: 'rgb(var(--link-rgb) / <alpha-value>)', 600: 'rgb(var(--link-rgb) / <alpha-value>)', 700: 'rgb(var(--link-rgb) / <alpha-value>)',
          800: '#57492e', 900: '#3f3521', 950: '#262013',
        },
        sky: {
          50: '#faf5e8', 100: '#f3e8cf', 200: '#ecd9ae', 300: 'rgb(var(--link-rgb) / <alpha-value>)',
          400: 'rgb(var(--link-rgb) / <alpha-value>)', 500: 'rgb(var(--link-rgb) / <alpha-value>)', 600: 'rgb(var(--link-rgb) / <alpha-value>)', 700: 'rgb(var(--link-rgb) / <alpha-value>)',
          800: '#57492e', 900: '#3f3521', 950: '#262013',
        },
        cyan: {
          50: '#faf5e8', 100: '#f3e8cf', 200: '#ecd9ae', 300: 'rgb(var(--link-rgb) / <alpha-value>)',
          400: 'rgb(var(--link-rgb) / <alpha-value>)', 500: 'rgb(var(--link-rgb) / <alpha-value>)', 600: 'rgb(var(--link-rgb) / <alpha-value>)', 700: 'rgb(var(--link-rgb) / <alpha-value>)',
          800: '#57492e', 900: '#3f3521', 950: '#262013',
        },
        indigo: {
          50: '#faf5e8', 100: '#f3e8cf', 200: '#ecd9ae', 300: 'rgb(var(--link-rgb) / <alpha-value>)',
          400: 'rgb(var(--link-rgb) / <alpha-value>)', 500: 'rgb(var(--link-rgb) / <alpha-value>)', 600: 'rgb(var(--link-rgb) / <alpha-value>)', 700: 'rgb(var(--link-rgb) / <alpha-value>)',
          800: '#57492e', 900: '#3f3521', 950: '#262013',
        },
        green: {
          50: '#edf9f2', 100: '#dbf3e5', 200: '#b5e6cb', 300: 'rgb(var(--gain-rgb) / <alpha-value>)',
          400: 'rgb(var(--gain-rgb) / <alpha-value>)', 500: 'rgb(var(--gain-rgb) / <alpha-value>)', 600: 'rgb(var(--gain-rgb) / <alpha-value>)', 700: 'rgb(var(--gain-rgb) / <alpha-value>)',
          800: '#125a36', 900: '#0d452a', 950: '#07301d',
        },
        emerald: {
          50: '#edf9f2', 100: '#dbf3e5', 200: '#b5e6cb', 300: 'rgb(var(--gain-rgb) / <alpha-value>)',
          400: 'rgb(var(--gain-rgb) / <alpha-value>)', 500: 'rgb(var(--gain-rgb) / <alpha-value>)', 600: 'rgb(var(--gain-rgb) / <alpha-value>)', 700: 'rgb(var(--gain-rgb) / <alpha-value>)',
          800: '#125a36', 900: '#0d452a', 950: '#07301d',
        },
        teal: {
          50: '#edf9f2', 100: '#dbf3e5', 200: '#b5e6cb', 300: 'rgb(var(--gain-rgb) / <alpha-value>)',
          400: 'rgb(var(--gain-rgb) / <alpha-value>)', 500: 'rgb(var(--gain-rgb) / <alpha-value>)', 600: 'rgb(var(--gain-rgb) / <alpha-value>)', 700: 'rgb(var(--gain-rgb) / <alpha-value>)',
          800: '#125a36', 900: '#0d452a', 950: '#07301d',
        },
        lime: {
          50: '#edf9f2', 100: '#dbf3e5', 200: '#b5e6cb', 300: 'rgb(var(--gain-rgb) / <alpha-value>)',
          400: 'rgb(var(--gain-rgb) / <alpha-value>)', 500: 'rgb(var(--gain-rgb) / <alpha-value>)', 600: 'rgb(var(--gain-rgb) / <alpha-value>)', 700: 'rgb(var(--gain-rgb) / <alpha-value>)',
          800: '#125a36', 900: '#0d452a', 950: '#07301d',
        },
        red: {
          50: '#fdf1f1', 100: '#fbe0e1', 200: '#f8c1c3', 300: 'rgb(var(--loss-rgb) / <alpha-value>)',
          400: 'rgb(var(--loss-rgb) / <alpha-value>)', 500: 'rgb(var(--loss-rgb) / <alpha-value>)', 600: 'rgb(var(--loss-rgb) / <alpha-value>)', 700: 'rgb(var(--loss-rgb) / <alpha-value>)',
          800: '#832124', 900: '#691b1e', 950: '#451013',
        },
        rose: {
          50: '#fdf1f1', 100: '#fbe0e1', 200: '#f8c1c3', 300: 'rgb(var(--loss-rgb) / <alpha-value>)',
          400: 'rgb(var(--loss-rgb) / <alpha-value>)', 500: 'rgb(var(--loss-rgb) / <alpha-value>)', 600: 'rgb(var(--loss-rgb) / <alpha-value>)', 700: 'rgb(var(--loss-rgb) / <alpha-value>)',
          800: '#832124', 900: '#691b1e', 950: '#451013',
        },
        amber: {
          50: '#fef8ec', 100: '#fcefda', 200: '#fadfae', 300: 'rgb(var(--warn-rgb) / <alpha-value>)',
          400: 'rgb(var(--warn-rgb) / <alpha-value>)', 500: 'rgb(var(--warn-rgb) / <alpha-value>)', 600: 'rgb(var(--warn-rgb) / <alpha-value>)', 700: 'rgb(var(--warn-rgb) / <alpha-value>)',
          800: '#7c510c', 900: '#63410a', 950: '#3f2a07',
        },
        yellow: {
          50: '#fef8ec', 100: '#fcefda', 200: '#fadfae', 300: 'rgb(var(--warn-rgb) / <alpha-value>)',
          400: 'rgb(var(--warn-rgb) / <alpha-value>)', 500: 'rgb(var(--warn-rgb) / <alpha-value>)', 600: 'rgb(var(--warn-rgb) / <alpha-value>)', 700: 'rgb(var(--warn-rgb) / <alpha-value>)',
          800: '#7c510c', 900: '#63410a', 950: '#3f2a07',
        },
        orange: {
          50: '#fef8ec', 100: '#fcefda', 200: '#fadfae', 300: 'rgb(var(--warn-rgb) / <alpha-value>)',
          400: 'rgb(var(--warn-rgb) / <alpha-value>)', 500: 'rgb(var(--warn-rgb) / <alpha-value>)', 600: 'rgb(var(--warn-rgb) / <alpha-value>)', 700: 'rgb(var(--warn-rgb) / <alpha-value>)',
          800: '#7c510c', 900: '#63410a', 950: '#3f2a07',
        },
        purple: {
          50: '#f6f4fa', 100: '#ece8f5', 200: '#d7d0ea', 300: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          400: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 500: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 600: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 700: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          800: '#453b58', 900: '#332c42', 950: '#201b2a',
        },
        violet: {
          50: '#f6f4fa', 100: '#ece8f5', 200: '#d7d0ea', 300: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          400: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 500: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 600: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 700: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          800: '#453b58', 900: '#332c42', 950: '#201b2a',
        },
        fuchsia: {
          50: '#f6f4fa', 100: '#ece8f5', 200: '#d7d0ea', 300: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          400: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 500: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 600: 'rgb(var(--ai-model-rgb) / <alpha-value>)', 700: 'rgb(var(--ai-model-rgb) / <alpha-value>)',
          800: '#453b58', 900: '#332c42', 950: '#201b2a',
        },
        pink: {
          50: '#fdf1f1', 100: '#fbe0e1', 200: '#f8c1c3', 300: 'rgb(var(--loss-rgb) / <alpha-value>)',
          400: 'rgb(var(--loss-rgb) / <alpha-value>)', 500: 'rgb(var(--loss-rgb) / <alpha-value>)', 600: 'rgb(var(--loss-rgb) / <alpha-value>)', 700: 'rgb(var(--loss-rgb) / <alpha-value>)',
          800: '#832124', 900: '#691b1e', 950: '#451013',
        },
        // F-108: the ink and mid steps (300-700) of every stock hue family read
      // the family's role token as an rgb triplet, declared per theme in
      // src/index.css. The dark theme's values are unchanged by construction —
      // the triplets hold exactly what these steps held — and the light theme
      // now gets the light role colour instead of the dark one. Steps 50-200
      // (tints) and 800-950 (deep panels) are untouched.
      // ── end stock-palette remap ────────────────────────────────────────
        // Obsidian & Gold — mature graphite terminal palette (2026-10-09 reskin).
        // Names kept stable so existing class sites restyle in place.
        // F-104: five fixed dark literals until 2026-10-14. The dark theme is
        // unchanged by construction — the triplets hold exactly the values these
        // literals held — but in the light theme `bg-terminal-raised` kept
        // painting #1a1e24 under theme ink: 1.04:1 on /wallet. The family now
        // reads the same roles the rest of the app reads.
        terminal: {
          bg:       'rgb(var(--bg-rgb) / <alpha-value>)',
          surface:  'rgb(var(--surface-rgb) / <alpha-value>)',
          raised:   'rgb(var(--raised-rgb) / <alpha-value>)',
          border:   'rgb(var(--border-rgb) / <alpha-value>)',
          muted:    'rgb(var(--surface-hover-rgb) / <alpha-value>)',
        },
        // Champagne-gold accent family; semantics matured (no neon).
        neon: {
          blue:   '#d9be8c',
          green:  '#2fbf71',
          amber:  '#f5a524',
          red:    '#e5484d',
          purple: '#a78bfa',
          cyan:   '#c9a96a',
        },
        // P&L
        bull:  '#2fbf71',
        bear:  '#e5484d',
        // Signal confidence
        conf: {
          high:   '#2fbf71',
          medium: '#f5a524',
          low:    '#e5484d',
        },
      },
      fontFamily: {
        mono:  ['JetBrains Mono', 'Fira Code', 'Cascadia Code', 'monospace'],
        sans:  ['Inter', 'system-ui', 'sans-serif'],
        display: ['Inter', 'system-ui', 'sans-serif'],
      },
      fontSize: {
        '2xs': ['0.625rem', { lineHeight: '0.875rem' }],
      },
      animation: {
        'pulse-fast':   'pulse 0.8s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'blink':        'blink 1s step-end infinite',
        'slide-in-up':  'slideInUp 0.2s ease-out',
        'fade-in':      'fadeIn 0.15s ease-out',
        'ticker-scroll': 'tickerScroll 30s linear infinite',
        'glow':         'glow 2s ease-in-out infinite alternate',
      },
      keyframes: {
        blink: {
          '0%, 100%': { opacity: '1' },
          '50%':      { opacity: '0' },
        },
        slideInUp: {
          from: { transform: 'translateY(8px)', opacity: '0' },
          to:   { transform: 'translateY(0)',   opacity: '1' },
        },
        fadeIn: {
          from: { opacity: '0' },
          to:   { opacity: '1' },
        },
        tickerScroll: {
          from: { transform: 'translateX(0)' },
          to:   { transform: 'translateX(-50%)' },
        },
        glow: {
          from: { boxShadow: '0 0 4px currentColor' },
          to:   { boxShadow: '0 0 12px currentColor, 0 0 24px currentColor' },
        },
      },
      // ── Semantic scale, 2026-09-14 ────────────────────────────────────
      //
      // Every entry below resolves to a token in src/index.css rather than to
      // a literal, so a class written here follows the theme and the surface.
      // `bg-surface` is correct in dark, in light, and on an AI page; the
      // `terminal-*` and `neon-*` groups above are fixed literals and are not
      // — they are kept because 201 files reference them, and they are the
      // thing new code should stop reaching for.
      //
      // Naming is by ROLE, never by appearance: `text-dim`, not `text-grey`.
      // Five different greys were doing "muted" before there were names for
      // the jobs, which is how the pages drifted apart in the first place.
      textColor: {
        ink:       'var(--text)',
        strong:    'var(--text-strong)',
        dim:       'var(--text-dim)',
        muted:     'var(--text-muted)',
        faint:     'var(--text-faint)',
        accent:    'var(--accent)',
        'on-accent': 'var(--accent-ink)',
        link:      'var(--link)',
        gain:      'var(--gain)',
        loss:      'var(--loss)',
        warn:      'var(--warn)',
        info:      'var(--info)',
        model:     'var(--ai-model)',
      },
      backgroundColor: {
        // Roles that existed for text and borders but not for fills, so a page
        // needing a muted divider or a gain-coloured chip had to reach for a
        // `terminal-*` / `neon-*` literal -- which does not follow the theme.
        // Added when the landing page was moved onto tokens.
        edge:      'var(--border)',
        hairline:  'var(--hairline)',
        gain:      'var(--gain)',
        loss:      'var(--loss)',
        warn:      'var(--warn)',
        info:      'var(--info)',
        base:      'var(--bg)',
        surface:   'var(--surface)',
        raised:    'var(--raised)',
        sunken:    'var(--sunken)',
        hover:     'var(--surface-hover)',
        accent:    'var(--accent)',
        'accent-soft': 'var(--accent-soft)',
        overlay:   'var(--overlay)',
      },
      borderColor: {
        gain:      'var(--gain)',
        loss:      'var(--loss)',
        warn:      'var(--warn)',
        info:      'var(--info)',
        edge:      'var(--border)',
        'edge-strong': 'var(--border-strong)',
        hairline:  'var(--hairline)',
        accent:    'var(--accent)',
        focus:     'var(--focus)',
      },
      ringColor: {
        focus:     'var(--focus)',
        accent:    'var(--accent)',
      },
      fontSize: {
        // The seven-step scale. A page picks a ROLE; it does not pick a number.
        micro: ['var(--fs-micro)', { lineHeight: 'var(--lh-snug)' }],
        label: ['var(--fs-label)', { lineHeight: 'var(--lh-snug)', letterSpacing: 'var(--tracking-label)' }],
        body:  ['var(--fs-body)',  { lineHeight: 'var(--lh-body)' }],
        value: ['var(--fs-value)', { lineHeight: 'var(--lh-snug)' }],
        title: ['var(--fs-title)', { lineHeight: 'var(--lh-snug)' }],
        head:  ['var(--fs-head)',  { lineHeight: 'var(--lh-tight)' }],
        hero:  ['var(--fs-hero)',  { lineHeight: 'var(--lh-tight)' }],
        // Display — above hero. For a page title or the one figure the screen
        // is for, never for sizing an emoji: see index.css.
        'display-sm': ['var(--fs-display-sm)', { lineHeight: 'var(--lh-tight)' }],
        display:      ['var(--fs-display)',    { lineHeight: 'var(--lh-tight)' }],
        'display-lg': ['var(--fs-display-lg)', { lineHeight: 'var(--lh-tight)' }],
      },
      borderRadius: {
        sm2:  'var(--r-sm)',
        md2:  'var(--r-md)',
        lg2:  'var(--r-lg)',
        pill: 'var(--r-pill)',
      },
      transitionDuration: {
        fast: 'var(--dur-fast)',
        base: 'var(--dur-base)',
        slow: 'var(--dur-slow)',
      },
      transitionTimingFunction: {
        out:    'var(--ease-out)',
        smooth: 'var(--ease-in-out)',
      },
      boxShadow: {
        e1: 'var(--e-1)',
        e2: 'var(--e-2)',
        e3: 'var(--e-3)',
        'terminal': '0 0 0 1px rgba(0,212,255,0.1), 0 4px 24px rgba(0,0,0,0.6)',
        'neon-blue': '0 0 8px rgba(0,212,255,0.4)',
        'neon-green': '0 0 8px rgba(0,255,136,0.4)',
        'neon-red':   '0 0 8px rgba(255,59,92,0.4)',
        'panel':      '0 1px 3px rgba(0,0,0,0.4), 0 0 0 1px rgba(30,45,61,0.8)',
      },
      backgroundImage: {
        'grid-terminal': `
          linear-gradient(rgba(0,212,255,0.03) 1px, transparent 1px),
          linear-gradient(90deg, rgba(0,212,255,0.03) 1px, transparent 1px)
        `,
        'gradient-bull': 'linear-gradient(135deg, rgba(0,230,118,0.15), transparent)',
        'gradient-bear': 'linear-gradient(135deg, rgba(255,23,68,0.15), transparent)',
      },
      backgroundSize: {
        'grid-terminal': '32px 32px',
      },
      spacing: {
        // Numeric spacing reads the density-aware scale (DENSITY-CANNOT-REACH).
        // At the default `promax` tier each var is byte-identical to the rem the
        // key compiled to before, so no pixel moves; at `ultra`/`comfortable`
        // they follow `[data-density]`, which is what the attribute was for.
        // A key missing here is counted by scripts/frontend_size_ratchet.py as
        // an unreachable size rather than being silently unscalable.
        '0': 'var(--dsp-0)',
        '0.5': 'var(--dsp-0-5)',
        '1': 'var(--dsp-1)',
        '1.5': 'var(--dsp-1-5)',
        '2': 'var(--dsp-2)',
        '2.5': 'var(--dsp-2-5)',
        '3': 'var(--dsp-3)',
        '3.5': 'var(--dsp-3-5)',
        '4': 'var(--dsp-4)',
        '5': 'var(--dsp-5)',
        '6': 'var(--dsp-6)',
        '7': 'var(--dsp-7)',
        '8': 'var(--dsp-8)',
        '10': 'var(--dsp-10)',
        '12': 'var(--dsp-12)',
        '24': 'var(--dsp-24)',

        // Density scale — pro-max. Tighter than a consumer app on purpose:
        // this is an instrument, and a trader wants more of the book on
        // screen rather than more air around less of it.
        s1: 'var(--sp-1)', s2: 'var(--sp-2)', s3: 'var(--sp-3)', s4: 'var(--sp-4)',
        s5: 'var(--sp-5)', s6: 'var(--sp-6)', s7: 'var(--sp-7)', s8: 'var(--sp-8)',
        card: 'var(--pad-card)',
        row:  'var(--pad-row)',
        grid: 'var(--gap-grid)',
        'chip-x': 'var(--pad-chip-x)',
        'chip-y': 'var(--pad-chip-y)',
        // Safe-area aware spacing tokens
        'safe-top':    'env(safe-area-inset-top,    0px)',
        'safe-right':  'env(safe-area-inset-right,  0px)',
        'safe-bottom': 'env(safe-area-inset-bottom, 0px)',
        'safe-left':   'env(safe-area-inset-left,   0px)',
        // Sidebar widths
        'sidebar':           '224px',
        'sidebar-collapsed': '60px',
        // Mobile top bar
        'topbar': '56px',
      },
      minHeight: {
        'touch': '44px',
      },
      minWidth: {
        'touch': '44px',
      },
      zIndex: {
        'sidebar':  '20',
        'backdrop': '30',
        'topbar':   '40',
        'modal':    '50',
        'toast':    '60',
        'tooltip':  '70',
      },
    },
  },
  plugins: [],
};

export default config;
