/**
 * Model Health — the registry, staleness, drift and calibration workspace.
 *
 * The body is the shared ModelHealthWorkspace component so the console and any
 * future route render the same measured panels from the same source.
 */
import React from 'react';
import { ModelHealthWorkspace as ModelHealthBody } from '../../../components/intelligence/ModelHealthWorkspace';

const ModelHealthWorkspace: React.FC = () => <ModelHealthBody />;

export default ModelHealthWorkspace;
