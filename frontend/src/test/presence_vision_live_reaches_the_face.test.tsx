/**
 * Defect 6 (AI_PRESENCE_ACTUAL.md): `mimicking` could never fire.
 *
 * `chooseHeadMode` returns `mimicking` only when `visionLive` is true — frames
 * actually arriving — and `PresenceCore` reads it from a prop. The stage knew
 * its camera state (the hand detector's `LandmarkStatus`) but never passed it,
 * so the face had no way to know a vision source was live. The mode existed in
 * `headModes.ts` and in tests only.
 *
 * This test holds the wiring: `PresenceStage` derives `visionLive` from the
 * hand detector's status and hands it to `PresenceCore`. The detector's status
 * is `measured` only when it is receiving frames (`HandDetector.receiving`),
 * which is the per-frame measurement the face needs; before that it is a state
 * an operator is in, not a claim that the camera is live.
 */

import { render } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';

const visionLiveProp = { current: undefined as boolean | undefined };

vi.mock('../hub/PresenceCore', () => ({
  PresenceCore: (props: Record<string, unknown>) => {
    visionLiveProp.current = props.visionLive as boolean | undefined;
    return null;
  },
}));

let handStatus: { state: string; reason: string } = { state: 'unpermitted', reason: 'the camera has not been permitted' };

vi.mock('../hub/useHandGestures', () => ({
  useHandGestures: () => ({ status: handStatus }),
}));

import { PresenceStage } from '../hub/PresenceStage';

const noop = () => {};

function renderStage() {
  return render(
    <PresenceStage
      presence={{ state: 'idle' } as never}
      surfaces={[]}
      focusedId={null}
      listening={false}
      muted={false}
      sttSupported
      transcript={[]}
      layout={'focus' as never}
      onCommand={noop}
      onTalk={noop}
      onStop={noop}
      onToggleMute={noop}
      onCloseSurface={noop}
      onPinSurface={noop}
      onExit={noop}
    />,
  );
}

describe('the stage tells the face when a vision source is live', () => {
  beforeEach(() => {
    visionLiveProp.current = undefined;
  });

  it('passes visionLive=false while no landmarks have arrived', () => {
    handStatus = { state: 'unpermitted', reason: 'the camera is permitted and no landmarks have arrived yet' };
    renderStage();
    expect(visionLiveProp.current).toBe(false);
  });

  it('passes visionLive=true once the detector is receiving frames', () => {
    handStatus = { state: 'measured', reason: '' };
    renderStage();
    expect(visionLiveProp.current).toBe(true);
  });

  it('does not claim a live vision source before the detector is measured', () => {
    // An unconfigured or unsupported detector is a state the operator is in —
    // the face must not read it as frames arriving.
    handStatus = { state: 'unconfigured', reason: 'no hand-landmark model is deployed' };
    renderStage();
    expect(visionLiveProp.current).toBe(false);
  });
});
