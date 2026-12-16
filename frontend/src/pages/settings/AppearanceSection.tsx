// settings/AppearanceSection.tsx — Theme, accent color, chart style, display prefs
import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../hooks/useApi';
import type { AppearanceSettings } from './types';
import { ACCENT_COLORS, mergeOverDefaults } from './types';
import { Card, SectionHeader, Field, Select, Toggle, SaveBar } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { Laptop, Moon, Palette, Sun } from 'lucide-react';
import { useDensityPref } from '../../lib/densityPref';
import type { Density } from '../../components/system/PageSurface';

const DEFAULT: AppearanceSettings = {
  theme: 'dark',
  accent_color: 'var(--link)',
  chart_style: 'candles',
  compact_sidebar: false,
  show_pnl_in_header: true,
  number_format: 'standard',
  currency_display: 'USD',
};

const STORAGE_KEY = 'hopefx_appearance';

function applyTheme(theme: AppearanceSettings['theme'], accent: string) {
  const root = document.documentElement;
  const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  root.style.setProperty('--bg', isDark ? '#0f172a' : '#f8fafc');
  root.style.setProperty('--surface', isDark ? '#1e293b' : '#ffffff');
  root.style.setProperty('--text', isDark ? '#f1f5f9' : '#0f172a');
  root.style.setProperty('--accent', accent);
  root.setAttribute('data-theme', isDark ? 'dark' : 'light');
}

/**
 * The density tiers, and what each one is FOR.
 *
 * Named by what they do to the page rather than by their token values: nobody
 * chooses a setting called "promax" on the strength of the word.
 */
const DENSITIES: readonly { value: Density | null; label: string; hint: string }[] = [
  { value: null, label: 'Per page', hint: 'Each page picks what suits it. The default.' },
  { value: 'comfortable', label: 'Comfortable', hint: 'More room. Easier to read, less on screen.' },
  { value: 'promax', label: 'Pro', hint: 'Tighter. A working balance.' },
  { value: 'ultra', label: 'Ultra', hint: 'Tightest. The most on screen at once.' },
];

const AppearanceSection: React.FC = () => {
  const [density, setDensity] = useDensityPref();
  const [form, setForm] = useState<AppearanceSettings>(() => {
    try {
      const cached = localStorage.getItem(STORAGE_KEY);
      if (cached) return mergeOverDefaults(DEFAULT, JSON.parse(cached));
    } catch { /* ignore */ }
    return DEFAULT;
  });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    api.get<AppearanceSettings>('/settings/appearance')
      .then((r) => {
        const merged = mergeOverDefaults(DEFAULT, r.data);
        setForm(merged);
        applyTheme(merged.theme, merged.accent_color);
      })
      .catch(() => {
        // Non-fatal: keep the cached/default look, but say so — a silent
        // fallback let a save push those defaults over the stored settings.
        setLoadFailed(true);
        applyTheme(form.theme, form.accent_color);
      });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const update = useCallback((patch: Partial<AppearanceSettings>) => {
    setForm((prev) => {
      const next = { ...prev, ...patch };
      applyTheme(next.theme, next.accent_color);
      return next;
    });
  }, []);

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      await api.post('/settings/appearance', form);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(form));
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (err: unknown) {
      setError(extractApiError(err, 'Failed to save appearance settings.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <SectionHeader icon={<Palette size={18} aria-hidden />} title="Appearance" description="Theme, colors, and display preferences." />
      {loadFailed && (
        <ErrorBanner
          level="warning"
          message="Couldn't load your appearance settings. Showing this device's saved look or the defaults — saving now would replace your stored settings with what you see."
          onDismiss={() => setLoadFailed(false)}
        />
      )}

      {/* Theme */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>Theme</h3>
        <div style={{ display: 'flex', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
          {(['dark', 'light', 'system'] as const).map((t) => (
            <button
              key={t}
              onClick={() => update({ theme: t })}
              style={{
                flex: 1, padding: '14px 8px', borderRadius: 10, cursor: 'pointer',
                border: `2px solid ${form.theme === t ? 'var(--link)' : 'var(--border-strong)'}`,
                background: form.theme === t ? 'var(--raised)' : 'var(--surface)',
                color: form.theme === t ? 'var(--link)' : 'var(--text-muted)',
                fontSize: 'var(--fs-body)', fontWeight: 600, transition: 'all 0.15s',
                display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-6)',
              }}
            >
              <span style={{ fontSize: 'var(--fs-head)'}}>
                {t === 'dark' ? <Moon size="1em" aria-hidden /> : t === 'light' ? <Sun size="1em" aria-hidden /> : <Laptop size="1em" aria-hidden />}
              </span>
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>

        {/*
          A button group, not a `Field`.

          `Field` renders a `<label>` that WRAPS its control, which is right for
          one input and wrong for four buttons: a label may name a single
          control, and wrapping a group makes every button carry the same
          accessible name. The Theme picker above already uses a heading plus a
          group for exactly this reason.
        */}
        <div style={{ marginBottom: 'var(--space-20)' }}>
          <h3 id="density-label" style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-4)' }}>
            Density
          </h3>
          <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: '0 0 12px' }}>
            How tightly the interface packs. Trading surfaces — positions, P&amp;L, the
            order ticket — stay at Ultra whatever you choose here, because how many
            rows of open risk you can see at once is not a preference.
          </p>
          <div role="group" aria-labelledby="density-label" style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap' }}>
            {DENSITIES.map((option) => {
              const selected = density === option.value;
              return (
                <button
                  key={option.label}
                  type="button"
                  onClick={() => setDensity(option.value)}
                  aria-pressed={selected}
                  style={{
                    flex: '1 1 140px', padding: '12px 10px', borderRadius: 10, cursor: 'pointer',
                    border: `2px solid ${selected ? 'var(--link)' : 'var(--border)'}`,
                    background: selected ? 'var(--raised)' : 'var(--surface)',
                    color: selected ? 'var(--link)' : 'var(--text-muted)',
                    fontSize: 'var(--fs-body)', fontWeight: 600, transition: 'border-color .15s, color .15s',
                    display: 'grid', gap: 'var(--space-4)', textAlign: 'left',
                  }}
                >
                  {option.label}
                  <span style={{ fontSize: 'var(--fs-label)', fontWeight: 500, color: 'var(--text-dim)' }}>
                    {option.hint}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <Field label="Accent color">
          <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap' }}>
            {ACCENT_COLORS.map((color) => (
              <button
                key={color}
                onClick={() => update({ accent_color: color })}
                // The only text here is a hex code, which says what the swatch
                // is rather than what pressing it does.
                aria-label={`Accent colour ${color}`}
                aria-pressed={form.accent_color === color}
                title={color}
                style={{
                  width: 36, height: 36, borderRadius: '50%', background: color,
                  border: `3px solid ${form.accent_color === color ? '#fff' : 'transparent'}`,
                  cursor: 'pointer', transition: 'transform 0.15s',
                  transform: form.accent_color === color ? 'scale(1.2)' : 'scale(1)',
                  outline: 'none',
                }}
              />
            ))}
            <input
              type="color"
              value={form.accent_color}
              onChange={(e) => update({ accent_color: e.target.value })}
              aria-label="Custom accent colour"
              title="Custom color"
              style={{
                width: 36, height: 36, borderRadius: '50%', border: '2px solid var(--border-strong)',
                cursor: 'pointer', background: 'transparent', padding: 0,
              }}
            />
          </div>
        </Field>
      </Card>

      {/* Charts */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>Charts</h3>
        <Field label="Default chart style">
          <Select
            value={form.chart_style}
            onChange={(e) => update({ chart_style: e.target.value as AppearanceSettings['chart_style'] })}
            options={[
              { value: 'candles', label: 'Candlestick' },
              { value: 'bars',    label: 'OHLC Bars' },
              { value: 'line',    label: 'Line' },
              { value: 'area',    label: 'Area' },
            ]}
          />
        </Field>
      </Card>

      {/* Display */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-8)' }}>Display</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-16)', marginBottom: 'var(--space-16)' }}>
          <Field label="Number format">
            <Select
              value={form.number_format}
              onChange={(e) => update({ number_format: e.target.value as AppearanceSettings['number_format'] })}
              options={[
                { value: 'standard', label: '1,234,567.89' },
                { value: 'compact',  label: '1.23M' },
              ]}
            />
          </Field>
          <Field label="Currency display">
            <Select
              value={form.currency_display}
              onChange={(e) => update({ currency_display: e.target.value as AppearanceSettings['currency_display'] })}
              options={[
                { value: 'USD', label: '$ USD' },
                { value: 'EUR', label: '€ EUR' },
                { value: 'GBP', label: '£ GBP' },
              ]}
            />
          </Field>
        </div>
        <Toggle
          id="compact-sidebar"
          label="Compact sidebar"
          description="Show icons only in the navigation sidebar."
          checked={form.compact_sidebar}
          onChange={(v) => update({ compact_sidebar: v })}
        />
        <Toggle
          id="pnl-header"
          label="Show P&L in header"
          description="Display live unrealized P&L in the top navigation bar."
          checked={form.show_pnl_in_header}
          onChange={(v) => update({ show_pnl_in_header: v })}
        />
      </Card>

      <SaveBar onSave={handleSave} saving={saving} saved={saved} error={error} />
    </div>
  );
};

export default AppearanceSection;
