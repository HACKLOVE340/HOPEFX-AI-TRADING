/**
 * The scanner had one bare `catch {}` for every failure, which said "a vision
 * analysis service is not connected ... nothing has been uploaded". That was
 * wrong for most failures: a 403 is the server refusing for want of camera
 * consent (the service IS connected), a 422 means the frame WAS sent to the
 * vision model and its reading was refused, and a 503 means the frame was sent
 * and the service failed. "Nothing has been uploaded" was false in all three.
 * Each status now gets its own, accurate copy.
 */
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { beforeEach } from 'vitest';

import { VisionScanner } from '../components/intelligence/VisualIntelligenceWorkspaces';
import { api } from '../hooks/useApi';

// Camera consent is now the stored record (lib/cameraConsent.ts). These tests
// are about what happens once it is given; the refusal without it is covered in
// camera_consent_is_read_not_assumed.test.ts and vision_scanner.test.tsx.
beforeEach(() => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { camera: { allowed: true, reason: '' } } } as never);
});

/**
 * Globals this file replaces, restored after every test.
 *
 * `HTMLCanvasElement.prototype.getContext` in particular is shared across every
 * test file that lands in the same vitest worker, and several components draw
 * sparklines on a canvas. Leaving a stub that only implements `drawImage` in
 * place made an unrelated watchlist test render an empty row in CI while
 * passing locally, because file ordering across workers differs. A test that
 * mutates a prototype has to put it back.
 */
const originals = {
  mediaDevices: Object.getOwnPropertyDescriptor(globalThis.navigator, 'mediaDevices'),
  play: Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'play'),
  getContext: Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, 'getContext'),
  toDataURL: Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, 'toDataURL'),
};

afterEach(() => {
  cleanup();
  if (originals.mediaDevices) {
    Object.defineProperty(globalThis.navigator, 'mediaDevices', originals.mediaDevices);
  } else {
    Reflect.deleteProperty(globalThis.navigator as object, 'mediaDevices');
  }
  if (originals.play) {
    Object.defineProperty(HTMLMediaElement.prototype, 'play', originals.play);
  } else {
    Reflect.deleteProperty(HTMLMediaElement.prototype as object, 'play');
  }
  if (originals.getContext) {
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', originals.getContext);
  } else {
    Reflect.deleteProperty(HTMLCanvasElement.prototype as object, 'getContext');
  }
  if (originals.toDataURL) {
    Object.defineProperty(HTMLCanvasElement.prototype, 'toDataURL', originals.toDataURL);
  } else {
    Reflect.deleteProperty(HTMLCanvasElement.prototype as object, 'toDataURL');
  }
  vi.restoreAllMocks();
});

/** Put the component in the `captured` state without needing a real camera. */
async function captureAFrame(user: ReturnType<typeof userEvent.setup>) {
  const track = { stop: vi.fn() };
  Object.defineProperty(globalThis.navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [track] }) },
  });
  Object.defineProperty(HTMLMediaElement.prototype, 'play', {
    configurable: true,
    value: vi.fn().mockResolvedValue(undefined),
  });
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
    configurable: true,
    value: () => ({
      drawImage: vi.fn(),
      getImageData: vi.fn(() => ({
        data: new Uint8ClampedArray([
          0, 0, 0, 255, 30, 180, 90, 255, 220, 40, 160, 255, 60, 210, 230, 255,
          255, 255, 255, 255, 10, 80, 190, 255, 240, 220, 70, 255, 80, 30, 120, 255,
        ]),
      })),
    }),
  });
  // jsdom's own toDataURL needs the native `canvas` package, which this repo
  // does not install. Stubbed so capture() can read the frame back.
  Object.defineProperty(HTMLCanvasElement.prototype, 'toDataURL', {
    configurable: true,
    value: () => 'data:image/jpeg;base64,QUJD',
  });

  render(<VisionScanner />);
  await user.click(screen.getByRole('button', { name: /start camera/i }));
  await waitFor(() => expect(screen.getByRole('button', { name: /capture frame/i })).toBeTruthy());
  await user.click(screen.getByRole('button', { name: /capture frame/i }));
}


function rejectWith(status?: number, detail = '') {
  const error = Object.assign(new Error(`Request failed with status code ${status ?? 'none'}`), {
    isAxiosError: true,
    response: status === undefined ? undefined : { status, data: { detail } },
  });
  return vi.spyOn(api, 'post').mockRejectedValue(error);
}

async function scanAndRead(user: ReturnType<typeof userEvent.setup>): Promise<string> {
  await captureAFrame(user);
  await user.click(screen.getByRole('button', { name: /scan captured frame/i }));
  await waitFor(() => expect(screen.queryByRole('button', { name: /processing/i })).toBeNull(), { timeout: 3000 });
  await waitFor(() => expect(screen.getByRole('status').textContent ?? '').not.toMatch(/frame captured in memory/i));
  return screen.getByRole('status').textContent ?? '';
}

describe('VisionScanner error statuses', () => {
  it('403: says camera consent is missing, not that the service is disconnected', async () => {
    rejectWith(403, 'camera consent required: no consent recorded');
    const text = await scanAndRead(userEvent.setup());
    expect(text).toMatch(/consent/i);
    expect(text).not.toMatch(/not connected/i);
    expect(text).not.toMatch(/nothing has been uploaded/i);
  });

  it('503: says the service is unavailable and does not claim nothing was uploaded', async () => {
    rejectWith(503, 'vision service unavailable: timeout');
    const text = await scanAndRead(userEvent.setup());
    expect(text).toMatch(/unavailable/i);
    expect(text).toMatch(/was sent/i);
    expect(text).not.toMatch(/nothing has been uploaded/i);
  });

  it('422: says the reading was refused as unreliable', async () => {
    rejectWith(422, 'the frame could not be read reliably: bad json');
    const text = await scanAndRead(userEvent.setup());
    expect(text).toMatch(/unreliable|refused/i);
    expect(text).not.toMatch(/nothing has been uploaded/i);
  });

  it('429: says the request was rate limited', async () => {
    rejectWith(429, 'rate limited');
    const text = await scanAndRead(userEvent.setup());
    expect(text).toMatch(/too many|rate/i);
    expect(text).not.toMatch(/nothing has been uploaded/i);
  });

  it('no response: does not claim to know whether the frame left the browser', async () => {
    rejectWith(undefined);
    const text = await scanAndRead(userEvent.setup());
    expect(text).toMatch(/unavailable|not connected/i);
    expect(text).not.toMatch(/nothing has been uploaded/i);
  });
});
