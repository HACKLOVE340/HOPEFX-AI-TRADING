/**
 * hub/speakerFromFace.ts — where the operator's face is, from MediaPipe face
 * landmarks, for Rose's head turn (`character/vrmMotion.ts::speakerTurn`).
 *
 * Consent first: `FaceSpeakerSource.start()` reads the stored camera consent
 * (`lib/cameraConsent.ts`) and does not load the model or read a frame without
 * it. `revoke()` stops at once and frees the model. Only a position (two
 * numbers and a timestamp) leaves this module; no frame, landmark set or image
 * is kept or sent anywhere.
 *
 * The model is not committed. It is loaded from this origin
 * (`DEFAULT_FACE_MODEL_PATH`) the same way the hand model is; absent, start()
 * says so and nothing runs.
 */
import type { SpeakerPosition } from './character/vrmMotion';
import { WASM_BASE } from './handRuntime';

/** MediaPipe Face Mesh / Face Landmarker index of the nose tip. */
export const NOSE_TIP = 1;
export const SOURCE = 'mediapipe_face_landmarker';
export const DEFAULT_FACE_MODEL_PATH = '/models/face_landmarker.task';

interface Pt { x: number; y: number }

/** Nose tip in 0..1 image space → -1..1, x right and y up as the operator sees it. */
export function speakerFromFace(
  landmarks: readonly Pt[] | undefined,
  measuredAtMs: number,
  { mirrored = true }: { mirrored?: boolean } = {},
): SpeakerPosition | null {
  const nose = landmarks && landmarks.length > NOSE_TIP ? landmarks[NOSE_TIP] : undefined;
  if (!nose || !Number.isFinite(nose.x) || !Number.isFinite(nose.y) || !Number.isFinite(measuredAtMs)) return null;
  const xImage = nose.x * 2 - 1;
  return {
    // A selfie camera shows the operator mirrored: their right is the image's left.
    x: mirrored ? -xImage : xImage,
    y: 1 - nose.y * 2,
    measuredAtMs,
    source: SOURCE,
  };
}

export interface FaceLandmarkerLike {
  detectForVideo(video: HTMLVideoElement, timestampMs: number): { faceLandmarks?: Pt[][] };
  close(): void;
}

export interface SourceState { running: boolean; reason: string }

export interface FaceSpeakerOptions {
  readConsent: () => Promise<{ granted: boolean; reason: string }>;
  loadLandmarker?: () => Promise<FaceLandmarkerLike>;
  mirrored?: boolean;
}

export async function loadFaceLandmarker(modelUrl = DEFAULT_FACE_MODEL_PATH): Promise<FaceLandmarkerLike> {
  const vision = await import('@mediapipe/tasks-vision');
  const fileset = await vision.FilesetResolver.forVisionTasks(WASM_BASE);
  return vision.FaceLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: modelUrl },
    numFaces: 1,
    runningMode: 'VIDEO',
  }) as unknown as FaceLandmarkerLike;
}

export class FaceSpeakerSource {
  private landmarker: FaceLandmarkerLike | null = null;
  private stopped = false;
  constructor(private readonly opts: FaceSpeakerOptions) {}

  async start(): Promise<SourceState> {
    this.stopped = false;
    let consent: { granted: boolean; reason: string };
    try {
      consent = await this.opts.readConsent();
    } catch {
      return { running: false, reason: 'camera consent could not be read, so the camera is not used' };
    }
    if (!consent.granted) return { running: false, reason: consent.reason || 'no camera consent' };
    try {
      const landmarker = await (this.opts.loadLandmarker ?? (() => loadFaceLandmarker()))();
      if (this.stopped) {
        landmarker.close();
        return { running: false, reason: 'consent was withdrawn while the model loaded' };
      }
      this.landmarker = landmarker;
      return { running: true, reason: '' };
    } catch (e) {
      return { running: false, reason: `the face model could not load (${e instanceof Error ? e.message : 'unknown'})` };
    }
  }

  /** One measured position from the current video frame, or null. */
  sample(video: HTMLVideoElement, nowMs: number): SpeakerPosition | null {
    if (this.stopped || !this.landmarker) return null;
    try {
      const result = this.landmarker.detectForVideo(video, nowMs);
      return speakerFromFace(result.faceLandmarks?.[0], nowMs, { mirrored: this.opts.mirrored ?? true });
    } catch {
      return null;
    }
  }

  /** Consent withdrawn or the view closed: stop now and free the model. */
  revoke(): void {
    this.stopped = true;
    this.landmarker?.close();
    this.landmarker = null;
  }
}
