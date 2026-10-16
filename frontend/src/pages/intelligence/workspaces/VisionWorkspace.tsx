/**
 * Vision Scanner — chart-image interpretation through the sandboxed service.
 *
 * The scanner is its own measured surface: it reports when the vision service
 * is not connected rather than describing an image it never saw.
 */
import React from 'react';
import { VisionScanner } from '../../../components/intelligence/VisualIntelligenceWorkspaces';

const VisionWorkspace: React.FC = () => <VisionScanner />;

export default VisionWorkspace;
