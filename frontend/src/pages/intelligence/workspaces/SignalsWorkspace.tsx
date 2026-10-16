/**
 * Signals — the measured signal queue.
 *
 * Direction, timeframe and session are real filters over the live payload, and
 * the evidence chips (owned by the console core) are predicates rather than
 * decoration. An empty list says which filter emptied it and refuses to invent
 * a signal to fill the space.
 */
import React from 'react';
import { EmptyState } from '../../../components/EmptyState';
import { SignalIntelligenceCard } from '../../../components/intelligence/SignalIntelligenceCard';
import { panel, label } from '../console';
import type { EngineSignal } from '../../../types';

const DIRECTIONS = ['all', 'BUY', 'SELL'] as const;
const TIMEFRAMES = ['All timeframes', '5m', '15m', '1h', '4h'];

const SignalsWorkspace: React.FC<{
  filteredSignals: EngineSignal[];
  totalSignals: number;
  direction: 'all' | 'BUY' | 'SELL';
  setDirection: (next: 'all' | 'BUY' | 'SELL') => void;
  timeframe: string;
  setTimeframe: (next: string) => void;
  onInspect: (signal: EngineSignal) => void;
}> = ({ filteredSignals, totalSignals, direction, setDirection, timeframe, setTimeframe, onInspect }) => (
  <div style={{ display: 'grid', gap: 12 }}>
    <div style={{ ...panel, padding: 10, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
      <span style={label}>Direction</span>
      {DIRECTIONS.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={direction === option}
          onClick={() => setDirection(option)}
          style={{ padding: '7px 10px', borderRadius: 6, border: `1px solid ${direction === option ? 'var(--link)' : 'var(--border)'}`, backgroundColor: direction === option ? 'var(--accent-soft)' : 'var(--surface)', color: direction === option ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}
        >
          {option === 'all' ? 'ALL DIRECTIONS' : option}
        </button>
      ))}
      <span style={{ ...label, marginLeft: 10 }}>Timeframe</span>
      {TIMEFRAMES.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={timeframe === option}
          onClick={() => setTimeframe(option)}
          style={{ padding: '7px 10px', borderRadius: 6, border: `1px solid ${timeframe === option ? 'var(--link)' : 'var(--border)'}`, backgroundColor: timeframe === option ? 'var(--accent-soft)' : 'var(--surface)', color: timeframe === option ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}
        >
          {option.toUpperCase()}
        </button>
      ))}
      <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
        {filteredSignals.length} of {totalSignals} signals
      </span>
    </div>
    {filteredSignals.length
      ? filteredSignals.map((signal) => (
        <button
          key={signal.id}
          type="button"
          onClick={() => onInspect(signal)}
          aria-label={`Inspect signal ${signal.id}`}
          style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, padding: 0, backgroundColor: 'transparent', cursor: 'pointer' }}
        >
          <SignalIntelligenceCard signal={signal} />
        </button>
      ))
      : <EmptyState icon="·" title="No matching signals" description="Adjust direction, timeframe, session or evidence filters — or wait for an authoritative signal payload. No signal is ever invented to fill this list." links={[]} />}
  </div>
);

export default SignalsWorkspace;
