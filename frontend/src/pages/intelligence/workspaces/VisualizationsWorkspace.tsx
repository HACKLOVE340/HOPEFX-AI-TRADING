/**
 * Visualizations — visual analytics built from measured data.
 *
 * Every series it draws carries its source; a figure with no measurement is
 * printed as unavailable rather than drawn as a plausible shape.
 */
import React from 'react';
import { VisualizationsPanel } from '../../../components/intelligence/VisualIntelligenceWorkspaces';

const VisualizationsWorkspace: React.FC = () => <VisualizationsPanel />;

export default VisualizationsWorkspace;
