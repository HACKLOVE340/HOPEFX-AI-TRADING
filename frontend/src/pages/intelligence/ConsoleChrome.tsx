/**
 * Console chrome — the frame every AI Command Center workspace renders inside.
 *
 * The toolbar, the grouped workspace rail, the source strip, the evidence
 * chips and the operator's dialogs live here ONCE, and the active workspace
 * renders through <Outlet/>. That is the whole point of the split: before it,
 * fourteen workspaces were branches of one page — nothing was linkable, the
 * browser's back button left the console, and every workspace paid for every
 * other workspace's queries.
 *
 * Motion discipline (owner directive C): nothing here animates. A rail an
 * operator uses ten times an hour rewards muscle memory, not movement; motion
 * belongs to state changes (see index.css) and never to repeated-action
 * controls.
 */
import React, { useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import {
  AlertTriangle, CircleDot, Command, ExternalLink, RefreshCw, Search, SlidersHorizontal, Sparkles, XCircle,
} from 'lucide-react';
import { WORKSPACES, chips, useConsole } from './console';
import { PanelSkeleton } from '../../components/ui/Skeleton';
import { StatusBadge, MiniSelect, panel, label, tone, fmt, isoAge, priceDigits, REQUIRED_CONTROLS } from './console';

// ── source strip: what is connected, what is degraded, right now ────────────

const SourceHealthStrip: React.FC = () => {
  const { commandCenter, symbol } = useConsole();
  const sources = commandCenter.sources;
  const items = [
    ['Market data', sources.prices], ['Brain state', sources.brain], ['Risk gate', sources.risk], ['ML health', sources.mlHealth], ['Teams', sources.teams],
  ] as const;
  return <div role="status" aria-live="polite" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
    {items.map(([name, source]) => <StatusBadge key={name} status={source.status === 'ready' ? 'green' : source.status === 'loading' ? 'blue' : 'amber'}>{name}: {source.status.toUpperCase()}</StatusBadge>)}
    <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', alignSelf: 'center' }}>instrument {symbol} · authoritative sources only</span>
  </div>;
};

// ── the rail: one workspace = one route, grouped the way an operator works ──

const WorkspaceRail: React.FC = () => {
  const groups = Array.from(new Set(WORKSPACES.map((entry) => entry.group)));
  return <nav aria-label="AI Command Center workspaces" style={{ display: 'flex', overflowX: 'auto', gap: 14, padding: '7px 12px', borderBottom: '1px solid var(--border)', backgroundColor: 'var(--raised)' }}>
    {groups.map((group) => <div key={group} style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
      <span style={{ ...label, paddingRight: 4 }}>{group}</span>
      {WORKSPACES.filter((entry) => entry.group === group).map(({ name, path, icon: Icon, purpose }) => (
        <NavLink
          key={name}
          to={path}
          title={purpose}
          end={path === '/intelligence'}
          style={({ isActive }) => ({
            display: 'flex', alignItems: 'center', gap: 7, padding: '8px 10px', border: 0,
            borderBottom: isActive ? '2px solid var(--link)' : '2px solid transparent',
            backgroundColor: isActive ? 'var(--accent-soft)' : 'transparent',
            color: isActive ? 'var(--text)' : 'var(--text-muted)',
            fontSize: 'var(--fs-label)', fontWeight: isActive ? 850 : 700, textDecoration: 'none', whiteSpace: 'nowrap',
          })}
        >
          <Icon size={13} /> {name}
        </NavLink>
      ))}
    </div>)}
  </nav>;
};

// ── the chrome ──────────────────────────────────────────────────────────────

export const ConsoleChrome: React.FC = () => {
  const c = useConsole();
  const { commandCenter, safe, signals, filteredSignals } = c;
  const [saveName, setSaveName] = useState('');

  const symbolOptions = Array.isArray(commandCenter.sources.symbols.data) && commandCenter.sources.symbols.data.length
    ? (commandCenter.sources.symbols.data as Array<{ symbol: string }>).map((spec) => spec.symbol)
    : [c.symbol];

  return <>
    {/* toolbar — permanent, never hidden behind a hamburger (TradingView lesson) */}
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderBottom: '1px solid var(--border)', backgroundColor: 'var(--raised)', flexWrap: 'wrap' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text)', fontWeight: 850, fontSize: 'var(--fs-value)', minWidth: 205 }}>
        <div style={{ display: 'grid', placeItems: 'center', width: 25, height: 25, borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--link)' }}><Sparkles size={14} /></div> AI Command Center
      </div>
      <div style={{ height: 27, width: 1, backgroundColor: 'var(--raised)' }} />
      <MiniSelect label="Instrument" value={c.symbol} options={symbolOptions} onChange={c.setSymbol} />
      <MiniSelect label="Timeframe filter" value={c.timeframe} options={['All timeframes', '5m', '15m', '1h', '4h']} onChange={c.setTimeframe} />
      <MiniSelect label="Session filter" value={c.session} options={['All sessions', 'Asia', 'London', 'New York']} onChange={c.setSession} />
      <StatusBadge status={safe.data?.paper_mode ? 'green' : safe.data ? 'red' : 'muted'}><CircleDot size={9} /> {safe.data?.paper_mode ? 'PAPER MODE (MEASURED)' : safe.data ? 'LIVE-CAPABLE (MEASURED)' : 'MODE UNMEASURED'}</StatusBadge>
      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>data {c.freshnessLabel}</span>
        <button type="button" aria-label="Refresh data" onClick={commandCenter.refresh} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)' }}><RefreshCw size={14} /></button>
        <button type="button" aria-label="Open command search" onClick={c.toggleSearch} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)' }}><Command size={14} /></button>
      </div>
    </div>

    <WorkspaceRail />

    <div style={{ padding: 16 }}>
      {c.searchOpen && <div style={{ ...panel, padding: 10, marginBottom: 12 }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Search size={15} color="var(--link)" />
          <input
            aria-label="Search workspaces, signals, instruments"
            autoFocus
            value={c.searchTerm}
            onChange={(event) => c.setSearchTerm(event.target.value)}
            onKeyDown={(event) => { if (event.key === 'Enter' && c.searchMatches[0]) c.searchMatches[0].action(); }}
            placeholder="Search workspaces, signals, instruments…"
            style={{ flex: 1, padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
          />
          <button type="button" aria-label="Close search" onClick={() => { c.closeSearch(); c.setSearchTerm(''); }} style={{ border: 0, backgroundColor: 'transparent', color: 'var(--text-muted)' }}><XCircle size={15} /></button>
        </div>
        {c.searchTerm.trim() !== '' && <div style={{ marginTop: 8, display: 'grid', gap: 4 }}>
          {c.searchMatches.length
            ? c.searchMatches.map((match) => <button key={`${match.kind}:${match.name}`} type="button" onClick={match.action} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-label)', textAlign: 'left', cursor: 'pointer' }}><span>{match.name}</span><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{match.kind}</span></button>)
            : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', margin: 0 }}>No workspace, signal, or instrument matches “{c.searchTerm.trim()}”.</p>}
        </div>}
      </div>}

      <SourceHealthStrip />

      <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', marginBottom: 12, alignItems: 'center' }}>
        <span style={label}>Evidence filters</span>
        {chips.map((chip) => (
          <button
            key={chip}
            type="button"
            aria-pressed={c.chips.includes(chip)}
            title={chip === 'Direction' ? 'actionable only (not hold)' : chip === 'Strength' ? 'strong or very_strong' : chip === 'Confidence' ? 'confidence ≥ 0.6' : chip === 'Strategy' ? 'strategy consensus ≥ half' : chip === 'Model' ? 'model_version provenance present' : chip === 'Regime' ? 'known regime' : chip === 'Session' ? 'known session' : 'complete SL/TP/RR evidence'}
            onClick={() => c.toggleChip(chip)}
            style={{ padding: '6px 9px', borderRadius: 5, border: `1px solid ${c.chips.includes(chip) ? 'var(--link)' : 'var(--border)'}`, backgroundColor: c.chips.includes(chip) ? 'var(--accent-soft)' : 'var(--surface)', color: c.chips.includes(chip) ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', cursor: 'pointer' }}
          >
            <SlidersHorizontal size={11} /> {chip}
          </button>
        ))}
        <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{filteredSignals.length} of {signals.length} signals pass</span>
      </div>

      {/* saved views: local config, selectable by name, deletable by name */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 12 }}>
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 160 }}>
          <span style={label}>Saved view</span>
          <select aria-label="Saved view" value={c.activeView} onChange={(event) => c.applyView(event.target.value)} style={{ padding: '7px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}>
            <option value="Live state (unsaved)">Live state (unsaved)</option>
            {c.savedViews.map((view) => <option key={view.name} value={view.name}>{view.name}</option>)}
          </select>
        </span>
        {c.activeView !== 'Live state (unsaved)' && <button type="button" aria-label={`Delete saved view ${c.activeView}`} onClick={c.deleteActiveView} style={{ display: 'grid', placeItems: 'center', width: 30, height: 30, border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)' }}><XCircle size={14} /></button>}
        <button type="button" onClick={c.openSaveDialog} style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}><Command size={13} /> Save view</button>
        <Link to="/audit" style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', textDecoration: 'none' }}>Audit trail<ExternalLink size={12} /></Link>
      </div>

      {signals.length === 0 && c.signalsReady === false && commandCenter.sources.prices.status === 'loading'
        ? <div style={{ display: 'grid', gap: 12 }}><PanelSkeleton rows={5} /><PanelSkeleton rows={4} /></div>
        : <Outlet />}

      <p style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 18 }}><AlertTriangle size={12} /> Model output is not financial advice. Values marked unavailable are intentionally not fabricated; verify source freshness before acting.</p>
    </div>

    {c.saveDialogOpen && <div role="dialog" aria-modal="true" aria-label="Save view" style={{ position: 'fixed', inset: 0, zIndex: 21, display: 'grid', placeItems: 'center', padding: 18, backgroundColor: 'rgba(3,8,16,.68)' }} onClick={c.closeSaveDialog}>
      <section style={{ ...panel, width: 'min(440px, 96vw)', padding: 18 }} onClick={(event) => event.stopPropagation()}>
        <div style={label}>Save the console state</div>
        <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)' }}>Named view</h2>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.5 }}>Captures the workspace route, instrument, evidence chips, direction, timeframe and session. Stored in THIS browser (localStorage) — it is your configuration, not platform data, and it is never presented as a measurement.</p>
        <input
          aria-label="View name"
          value={saveName}
          onChange={(event) => setSaveName(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Enter') { c.saveCurrentView(saveName); setSaveName(''); } }}
          placeholder="e.g. Gold morning scan"
          autoFocus
          style={{ width: '100%', boxSizing: 'border-box', marginTop: 12, padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
        />
        <div style={{ display: 'flex', gap: 8, marginTop: 12, justifyContent: 'flex-end' }}>
          <button type="button" onClick={c.closeSaveDialog} style={{ padding: '8px 12px', borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>Cancel</button>
          {/* named distinctly from the toolbar control — two buttons both called
              "Save view" is an ambiguous surface for operators and screen readers alike */}
          <button type="button" disabled={!saveName.trim()} onClick={() => { c.saveCurrentView(saveName); setSaveName(''); }} style={{ padding: '8px 12px', borderRadius: 7, border: 0, backgroundColor: saveName.trim() ? 'var(--link)' : 'var(--surface-hover)', color: saveName.trim() ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 900 }}>Save named view</button>
        </div>
      </section>
    </div>}

    {c.requiredControlsOpen && <div role="dialog" aria-modal="true" aria-label="Required controls" style={{ position: 'fixed', inset: 0, zIndex: 19, display: 'grid', placeItems: 'center', padding: 18, backgroundColor: 'rgba(3,8,16,.68)' }} onClick={c.closeRequiredControls}>
      <section style={{ ...panel, width: 'min(520px, 96vw)', padding: 18 }} onClick={(event) => event.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div><div style={label}>Operator configuration</div><h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)' }}>Required controls</h2></div>
          <button type="button" aria-label="Close required controls" onClick={c.closeRequiredControls} style={{ border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', padding: 7 }}><XCircle size={15} /></button>
        </div>
        <div style={{ display: 'grid', gap: 8, marginTop: 16 }}>
          {REQUIRED_CONTROLS.map((control) => <label key={control} style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '10px 0', borderBottom: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
            <input type="checkbox" aria-label={control} checked={c.requiredControls[control] ?? false} onChange={() => c.toggleRequiredControl(control)} />{control}
          </label>)}
        </div>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.5, marginBottom: 0 }}>Your selections persist in this browser and annotate the measured control states on Overview. Capital-affecting actions remain permissioned and locked in paper mode.</p>
      </section>
    </div>}

    {c.selectedSignal && <div role="dialog" aria-modal="true" aria-label="Signal inspection" style={{ position: 'fixed', inset: 0, zIndex: 20, display: 'flex', justifyContent: 'flex-end', backgroundColor: 'rgba(3,8,16,.62)' }} onClick={c.closeSignal}>
      <aside style={{ width: 'min(420px, 94vw)', height: '100%', overflowY: 'auto', padding: 18, backgroundColor: 'var(--raised)', borderLeft: '1px solid var(--border-strong)', boxShadow: '-18px 0 40px rgba(0,0,0,.28)' }} onClick={(event) => event.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div><div style={label}>Signal evidence — measured payload</div><h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)' }}>{c.selectedSignal.id}</h2></div>
          <button type="button" aria-label="Close signal inspection" onClick={c.closeSignal} style={{ border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', padding: 7 }}><XCircle size={15} /></button>
        </div>
        <div style={{ ...panel, padding: 12, marginTop: 16, display: 'grid', gap: 6 }}>
          {([
            ['Direction', String(c.selectedSignal.direction ?? 'UNAVAILABLE')],
            ['Strength', String(c.selectedSignal.strength ?? 'UNAVAILABLE')],
            ['Confidence', typeof c.selectedSignal.confidence === 'number' ? `${(c.selectedSignal.confidence * 100).toFixed(1)}%` : 'UNAVAILABLE'],
            ['Entry / SL / TP', `${fmt(c.selectedSignal.entry_price, priceDigits(c.selectedSignal.entry_price ?? 0))} / ${fmt(c.selectedSignal.stop_loss, priceDigits(c.selectedSignal.stop_loss ?? 0))} / ${fmt(c.selectedSignal.take_profit, priceDigits(c.selectedSignal.take_profit ?? 0))}`],
            ['Risk : reward', fmt(c.selectedSignal.risk_reward_ratio, 2)],
            ['Consensus', `${c.selectedSignal.strategies_agreeing?.length ?? 0} of ${c.selectedSignal.total_strategies ?? 0} strategies`],
            ['Regime / session', `${c.selectedSignal.regime || 'unknown'} · ${c.selectedSignal.session || 'unknown'}`],
            ['Timeframe', String(c.selectedSignal.timeframe ?? 'UNAVAILABLE')],
            ['Issued', c.selectedSignal.timestamp ? `${c.selectedSignal.timestamp.slice(0, 19).replace('T', ' ')} (${isoAge(c.selectedSignal.timestamp, c.now)})` : 'UNAVAILABLE'],
          ] as Array<[string, string]>).map(([name, value]) => <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)' }}><span style={{ color: 'var(--text-muted)' }}>{name}</span><strong style={{ color: 'var(--text)' }}>{value}</strong></div>)}
        </div>
        <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
          <StatusBadge status={safe.data?.human_approval_required ? 'amber' : 'muted'}>{safe.data?.human_approval_required ? 'Human approval required (measured)' : 'Approval policy unmeasured'}</StatusBadge>
          <StatusBadge status="muted">{safe.data?.paper_mode ? 'Paper mode · live capital locked (measured)' : 'Mode unmeasured'}</StatusBadge>
          <StatusBadge status={commandCenter.hasDegradedSources ? 'amber' : 'green'}>{commandCenter.hasDegradedSources ? 'Some evidence sources degraded' : 'Evidence sources available'}</StatusBadge>
        </div>
        <button type="button" onClick={() => { c.closeSignal(); c.applyView('Live state (unsaved)'); }} style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>Dismiss evidence panel</button>
      </aside>
    </div>}
  </>;
};

export default ConsoleChrome;
