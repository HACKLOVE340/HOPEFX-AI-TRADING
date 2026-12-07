/**
 * The visible half of T0-05 (owner decision 2026-11-27, directive 33): a
 * performance figure is shown with its source, or not shown at all.
 */
import React from 'react';
import { NOT_AVAILABLE, NOT_AVAILABLE_REASON, PROVENANCE_LABEL, type PerformanceSource } from '../lib/performanceProvenance';

const tag: React.CSSProperties = {
  fontSize: 'var(--fs-label)',
  color: 'var(--text-muted)',
  border: '1px solid var(--border-strong)',
  borderRadius: 'var(--radius-sm, 4px)',
  padding: '0 var(--space-4)',
  whiteSpace: 'nowrap',
};

export const ProvenanceTag: React.FC<{ source: PerformanceSource }> = ({ source }) => (
  <span style={tag} title={`Source of these figures: ${PROVENANCE_LABEL[source]}`}>
    {PROVENANCE_LABEL[source]}
  </span>
);

export const FigureUnavailable: React.FC = () => (
  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }} title={NOT_AVAILABLE_REASON}>
    {NOT_AVAILABLE}
    <span style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
      {`: ${NOT_AVAILABLE_REASON}`}
    </span>
  </span>
);
