/**
 * AI Hologram — the spatial view of live platform state.
 *
 * It receives the console's own degraded flag so the hologram never renders a
 * confident scene while an authoritative source is missing.
 */
import React from 'react';
import { HologramPanel } from '../../../components/intelligence/VisualIntelligenceWorkspaces';
import { useConsole } from '../console';

const HologramWorkspace: React.FC = () => {
  const { commandCenter } = useConsole();
  return <HologramPanel degraded={commandCenter.hasDegradedSources} />;
};

export default HologramWorkspace;
