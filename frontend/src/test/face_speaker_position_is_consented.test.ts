import { describe, expect, it, vi } from 'vitest';

import { FaceSpeakerSource, speakerFromFace, NOSE_TIP } from '../hub/speakerFromFace';
import { SPEAKER_STALE_MS, speakerTurn } from '../hub/character/vrmMotion';

/** 478 landmarks, all centred, with the nose tip moved to (x, y) in 0..1 image space. */
function face(x: number, y: number) {
  const pts = Array.from({ length: 478 }, () => ({ x: 0.5, y: 0.5, z: 0 }));
  pts[NOSE_TIP] = { x, y, z: 0 };
  return pts;
}

describe('speakerFromFace — a measured position from face landmarks', () => {
  it('maps the nose tip to -1..1, mirrored for a selfie camera, y up', () => {
    const p = speakerFromFace(face(0.25, 0.25), 1000, { mirrored: true })!;
    expect(p.x).toBeCloseTo(0.5, 9); // left in the image is the operator's right
    expect(p.y).toBeCloseTo(0.5, 9);
    expect(p.measuredAtMs).toBe(1000);
    expect(p.source).toBe('mediapipe_face_landmarker');
    expect(speakerFromFace(face(0.25, 0.5), 1000, { mirrored: false })!.x).toBeCloseTo(-0.5, 9);
  });

  it('returns null for no face, a short or non-finite landmark set', () => {
    expect(speakerFromFace(undefined, 1000)).toBeNull();
    expect(speakerFromFace([], 1000)).toBeNull();
    expect(speakerFromFace(face(Number.NaN, 0.5), 1000)).toBeNull();
  });
});

const consentOf = (granted: boolean) => vi.fn(async () => ({ granted, reason: granted ? '' : 'no consent has been given for camera' }));

describe('FaceSpeakerSource — consent first, revocable', () => {
  it('never loads the model or reads a frame without stored consent', async () => {
    const load = vi.fn();
    const src = new FaceSpeakerSource({ readConsent: consentOf(false), loadLandmarker: load });
    expect(await src.start()).toEqual({ running: false, reason: 'no consent has been given for camera' });
    expect(load).not.toHaveBeenCalled();
    expect(src.sample({} as HTMLVideoElement, 1000)).toBeNull();
  });

  it('yields a position the head turn accepts once consented', async () => {
    const detectForVideo = vi.fn(() => ({ faceLandmarks: [face(0.5, 0.5)] }));
    const src = new FaceSpeakerSource({ readConsent: consentOf(true), loadLandmarker: async () => ({ detectForVideo, close: vi.fn() }) });
    expect((await src.start()).running).toBe(true);
    const p = src.sample({} as HTMLVideoElement, 1000);
    expect(p).not.toBeNull();
    const t = speakerTurn({ listening: true, speaker: p, nowMs: 1000 + SPEAKER_STALE_MS - 1, reducedMotion: false });
    expect(t.source).toBe('mediapipe_face_landmarker');
  });

  it('stops at once on revoke, and a stopped source yields nothing', async () => {
    const close = vi.fn();
    const detectForVideo = vi.fn(() => ({ faceLandmarks: [face(0.5, 0.5)] }));
    const src = new FaceSpeakerSource({ readConsent: consentOf(true), loadLandmarker: async () => ({ detectForVideo, close }) });
    await src.start();
    src.revoke();
    expect(close).toHaveBeenCalled();
    expect(src.sample({} as HTMLVideoElement, 2000)).toBeNull();
    expect(detectForVideo).toHaveBeenCalledTimes(0);
  });

  it('treats an unreadable consent record as no consent', async () => {
    const src = new FaceSpeakerSource({ readConsent: async () => { throw new Error('503'); }, loadLandmarker: vi.fn() });
    const s = await src.start();
    expect(s.running).toBe(false);
    expect(s.reason).toMatch(/could not be read/);
  });

  it('reports a model that cannot load, and does not run', async () => {
    const src = new FaceSpeakerSource({ readConsent: consentOf(true), loadLandmarker: async () => { throw new Error('404 face_landmarker.task'); } });
    const s = await src.start();
    expect(s.running).toBe(false);
    expect(s.reason).toMatch(/face model could not load/);
  });
});
