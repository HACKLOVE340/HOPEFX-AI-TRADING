/**
 * The media panel's depth: what it measured, what failed, where it came from.
 *
 * The checkpoint that wired supplied media into the workspace left the panel as a
 * bare element and a single sentence for every failure (`hub_media_workflow`
 * holds that baseline, and still passes). This file holds the depth added on top:
 *
 *   1. **Kind inference is named, never silent.** `show /assets/gold.mp4` opens a
 *      video panel whose label says `inferred from .mp4`, so the operator can see
 *      that the workspace chose the kind. An extension it cannot be sure about is
 *      a refusal that lists what it accepts, not a coin toss.
 *   2. **Measured means measured.** Natural dimensions, duration and load time
 *      come off the element that loaded. What the browser did not report renders
 *      as `not measured` — and a stream's `Infinity` duration is exactly that
 *      case, because `0:00` would be a fabrication about a live feed.
 *   3. **A failure is diagnosed.** The `MediaError` code is named and explained,
 *      because "wrong URL", "server hung up" and "codec unsupported" are three
 *      different operator actions.
 *   4. **Transport does real work** — the buttons call the element's own methods
 *      and the clock is the element's own clock.
 *   5. **A signed URL's query is withheld.** The panel says a query exists and
 *      does not render its contents anywhere, including in a tooltip.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';

import { Media } from '../hub/VizMarks';
import { readIntent } from '../hub/intent';
import { EXTENSION_KINDS, MEDIA_EXTENSIONS, mediaKindFromSource } from '../hub/mediaSource';

const fact = (container: HTMLElement, name: string): string =>
  container.querySelector(`[data-fact="${name}"]`)?.textContent ?? '';

beforeEach(() => {
  vi.restoreAllMocks();
  // jsdom implements neither of these; the component must still be driven.
  Object.defineProperty(HTMLMediaElement.prototype, 'play', { configurable: true, writable: true, value: vi.fn().mockResolvedValue(undefined) });
  Object.defineProperty(HTMLMediaElement.prototype, 'pause', { configurable: true, writable: true, value: vi.fn() });
});

describe('kind inference is stated, and refusal is informative', () => {
  it.each([
    ['/assets/gold.mp4', 'video', 'mp4'],
    ['/assets/shot.PNG', 'image', 'png'],
    ['https://cdn.example.com/clip.webm?token=1', 'video', 'webm'],
    ['/docs/diagram.svg', 'image', 'svg'],
  ])('infers %s as %s and says why', (src, kind, ext) => {
    const intent = readIntent(`show ${src}`);
    expect(intent.open).toHaveLength(1);
    expect(intent.open[0]?.kind).toBe(kind);
    expect(intent.open[0]?.intent).toContain(`inferred from .${ext}`);
    expect(intent.refusal).toBeUndefined();
  });

  it('refuses an extension it cannot state a kind for, and lists what it accepts', () => {
    const intent = readIntent('show /assets/report.pdf');
    expect(intent.open).toEqual([]);
    expect(intent.unhandled).toBe(false);
    expect(intent.refusal).toMatch(/Name the media type/);
    expect(intent.refusal).toMatch(/mp4/);
    expect(intent.refusal).toMatch(/png/);
  });

  it('refuses a bare source with no extension rather than guessing', () => {
    const intent = readIntent('show https://example.com/stream');
    expect(intent.open).toEqual([]);
    expect(intent.refusal).toMatch(/Name the media type/);
  });

  it("keeps the operator's explicit word over the extension", () => {
    const intent = readIntent('show image /assets/gold.mp4');
    expect(intent.open[0]?.kind).toBe('image');
    expect(intent.open[0]?.intent).toBe('Supplied image');
  });

  it('does not read a subject as a source', () => {
    // The bare-source branch must not swallow ordinary subjects.
    const intent = readIntent('show me gold');
    expect(intent.refusal).toBeUndefined();
    expect(intent.open.length).toBeGreaterThan(0);
    expect(intent.open.every((s) => s.kind !== 'image' && s.kind !== 'video')).toBe(true);
  });

  it('still refuses an unsafe source through the bare branch', () => {
    const intent = readIntent('show https://user:secret@example.com/a.mp4');
    expect(intent.open).toEqual([]);
    expect(intent.refusal).toMatch(/without embedded credentials/);
  });

  it('exposes the same inference to any caller', () => {
    expect(mediaKindFromSource('/a/b.jpeg')?.kind).toBe('image');
    expect(mediaKindFromSource('/a/b.m3u8')?.kind).toBe('video');
    expect(mediaKindFromSource('/a/b.unknown')).toBeNull();
  });
});

describe('the panel shows what the browser measured', () => {
  it('reports an image\'s natural pixels and the time its metadata took', () => {
    // A clock we move by hand. A `mockReturnValueOnce` chain was the first
    // attempt and measured 0 ms: React and the test library call
    // `performance.now()` too, so the "once" was spent before the component's
    // own first render and its start and finish readings came from the same
    // instant. An implementation over a mutable value cannot be spent.
    let clock = 1000;
    vi.spyOn(performance, 'now').mockImplementation(() => clock);
    const { container } = render(<Media media={{ kind: 'image', src: '/shot.png', alt: 'A shot' }} />);
    const img = container.querySelector('img')!;
    Object.defineProperty(img, 'naturalWidth', { configurable: true, value: 1200 });
    Object.defineProperty(img, 'naturalHeight', { configurable: true, value: 800 });
    clock = 1042;
    fireEvent.load(img);
    expect(fact(container, 'pixels')).toBe('1200 × 800');
    expect(fact(container, 'metadata-in')).toBe('42 ms');
    expect(fact(container, 'duration')).toBe('still image');
  });

  it('reports a video\'s frame and duration', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video')!;
    Object.defineProperty(video, 'videoWidth', { configurable: true, value: 320 });
    Object.defineProperty(video, 'videoHeight', { configurable: true, value: 180 });
    Object.defineProperty(video, 'duration', { configurable: true, value: 12.5 });
    fireEvent.loadedMetadata(video);
    expect(fact(container, 'frame')).toBe('320 × 180');
    expect(fact(container, 'duration')).toBe('0:12');
  });

  it('says not measured for what the browser did not report, and never prints a zero', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video')!;
    fireEvent.loadedMetadata(video); // jsdom reports no dimensions and NaN duration
    expect(fact(container, 'frame')).toBe('not measured');
    expect(fact(container, 'duration')).toBe('not measured');
  });

  it('treats a stream\'s infinite duration as an absence, not as 0:00', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/feed.m3u8', alt: 'A feed' }} />);
    const video = container.querySelector('video')!;
    Object.defineProperty(video, 'duration', { configurable: true, value: Infinity });
    fireEvent.loadedMetadata(video);
    expect(fact(container, 'duration')).toBe('not measured');
  });

  it('clears every measured fact when the source changes', () => {
    const { container, rerender } = render(<Media media={{ kind: 'video', src: '/a.mp4', alt: 'First' }} />);
    const video = container.querySelector('video')!;
    Object.defineProperty(video, 'duration', { configurable: true, value: 30 });
    fireEvent.loadedMetadata(video);
    expect(fact(container, 'duration')).toBe('0:30');
    rerender(<Media media={{ kind: 'video', src: '/b.mp4', alt: 'Second' }} />);
    expect(fact(container, 'duration')).toBe('not measured');
  });
});

describe('failures are diagnosed, not summarised', () => {
  it('names the media error code and what it means', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/gone.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'error', { configurable: true, value: { code: 4 } });
    fireEvent.error(video);
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent(/could not be played/);
    expect(alert).toHaveTextContent(/MEDIA_ERR_SRC_NOT_SUPPORTED/);
    expect(alert).toHaveTextContent(/not playable in this browser/);
  });

  it('says the cause is not measured when no code was reported', () => {
    const { container } = render(<Media media={{ kind: 'image', src: '/gone.png', alt: 'An image' }} />);
    fireEvent.error(container.querySelector('img')!);
    expect(screen.getByRole('alert')).toHaveTextContent(/did not report a media error code/);
  });

  it('distinguishes a network failure from a decode failure', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'error', { configurable: true, value: { code: 2 } });
    fireEvent.error(video);
    expect(screen.getByRole('alert')).toHaveTextContent(/MEDIA_ERR_NETWORK/);
    expect(screen.getByRole('alert')).not.toHaveTextContent(/MEDIA_ERR_DECODE/);
  });
});

describe('transport drives the element itself', () => {
  it('plays and pauses through the element, and follows its events', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    // jsdom implements neither the transport nor `paused`; the element's own
    // state is the input the control reads, so the test supplies it rather than
    // asserting against jsdom's fidelity.
    let paused = true;
    Object.defineProperty(video, 'paused', { configurable: true, get: () => paused });

    fireEvent.click(screen.getByRole('button', { name: 'Play' }));
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();

    paused = false;
    fireEvent.play(video);
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();

    fireEvent.pause(video);
    expect(screen.getByRole('button', { name: 'Play' })).toBeTruthy();
  });

  it('seeks by five seconds within bounds', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'duration', { configurable: true, value: 20 });
    video.currentTime = 10;
    fireEvent.click(screen.getByRole('button', { name: 'Forward 5 seconds' }));
    expect(video.currentTime).toBe(15);
    fireEvent.click(screen.getByRole('button', { name: 'Back 5 seconds' }));
    expect(video.currentTime).toBe(10);
    video.currentTime = 18;
    fireEvent.click(screen.getByRole('button', { name: 'Forward 5 seconds' }));
    expect(video.currentTime).toBe(20); // clamped to the duration
  });

  it('mutes, unmutes and cycles the playback rate', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    fireEvent.click(screen.getByRole('button', { name: 'Mute' }));
    expect(video.muted).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Unmute' }));
    expect(video.muted).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: /Playback speed 1x/ }));
    expect(video.playbackRate).toBe(1.5);
  });

  it('shows the element\'s own clock against the measured duration', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'duration', { configurable: true, value: 125 });
    fireEvent.loadedMetadata(video);
    video.currentTime = 65;
    fireEvent.timeUpdate(video);
    expect(container.querySelector('[data-media-clock]')).toHaveTextContent('1:05 / 2:05');
  });
});

describe('provenance is shown without leaking credentials', () => {
  it('shows origin and file, and withholds a signed query string', () => {
    const src = 'https://cdn.example.com/live/camera.mp4?token=SECRET-TOKEN';
    const { container } = render(<Media media={{ kind: 'video', src, alt: 'A feed' }} />);
    expect(fact(container, 'source')).toBe('https://cdn.example.com');
    expect(fact(container, 'file')).toBe('camera.mp4');
    expect(fact(container, 'query-string')).toBe('present, not displayed');

    // The media element's own `src` attribute necessarily carries the query —
    // the browser cannot fetch the resource without it — so "withheld" cannot
    // mean "absent from the DOM". What it means is that nothing the panel
    // *displays* contains it: not a fact cell, not a tooltip, not the caption.
    // Asserting on innerHTML would have failed on the element doing its job, and
    // asserting nothing would have missed a fact cell echoing the token.
    const displayed = [
      container.querySelector('dl')?.textContent ?? '',
      container.querySelector('[data-media-clock]')?.textContent ?? '',
      ...Array.from(container.querySelectorAll('[title]')).map((el) => el.getAttribute('title') ?? ''),
    ].join(' ');
    expect(displayed).not.toContain('SECRET-TOKEN');
    expect(screen.queryByText(/SECRET-TOKEN/)).toBeNull();
  });

  it('does not call an in-memory recording an app asset', () => {
    // Found in the real render of a MediaRecorder clip: the strip said
    // "app asset" about a blob URL. These are different facts about a source.
    const { container } = render(<Media media={{ kind: 'video', src: 'blob:http://localhost:5199/9f2a-4c1b', alt: 'A recording' }} />);
    expect(fact(container, 'source')).toBe('in-memory object URL (this session)');
    expect(fact(container, 'source')).not.toBe('app asset');
    expect(fact(container, 'file')).toBe('9f2a-4c1b');
  });

  it('labels a source it cannot classify as unrecognised rather than guessing', () => {
    const { container } = render(<Media media={{ kind: 'image', src: 'ftp://example.com/a.png', alt: 'Odd' }} />);
    expect(fact(container, 'source')).toBe('unrecognised source');
  });

  it('labels an app asset as an app asset', () => {
    const { container } = render(<Media media={{ kind: 'image', src: '/assets/gold.png', alt: 'Gold' }} />);
    expect(fact(container, 'source')).toBe('app asset');
  });

  it('does not claim a supplied URL is a live feed', () => {
    const { container } = render(<Media media={{ kind: 'video', src: '/feed.m3u8', alt: 'Feed' }} />);
    expect(container).toHaveTextContent(/not evidence that a stream is live/);
    expect(container).toHaveTextContent(/does not claim to be a CCTV, RTSP or NVR integration/);
  });

  // ── Defects reported after the first review, held closed ──────────────────

  it('advertises exactly the extensions the parser accepts', async () => {
    // The parser accepted .ico, .ogg and .mkv while the refusal copy omitted all
    // three, so a message told an operator that a source it would have accepted
    // was not recognised. Both are derived from EXTENSION_KINDS now; this asserts
    // the derivation rather than trusting it.
    const accepted = Object.keys(EXTENSION_KINDS);
    expect([...MEDIA_EXTENSIONS].sort()).toEqual([...accepted].sort());
    for (const ext of ['ico', 'ogg', 'mkv']) {
      expect(MEDIA_EXTENSIONS).toContain(ext);
      const kind = mediaKindFromSource(`/assets/clip.${ext}`);
      expect(kind?.kind).toBe(EXTENSION_KINDS[ext]);
      expect(kind?.reason).toBe(`inferred from .${ext}`);
    }
  });

  it('names a refused play() instead of swallowing the rejection', async () => {
    // An autoplay-policy refusal (NotAllowedError) fires no media error event, so
    // the old `.catch(() => undefined)` left the operator with a dead button and
    // no reason. jsdom's play() is a stub that resolves, so the refusal is
    // injected the way a browser produces it: a rejecting promise.
    const { container } = render(<Media media={{ kind: 'video', src: '/assets/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'paused', { configurable: true, get: () => true });
    (video as unknown as { play: () => Promise<void> }).play = () =>
      Promise.reject(Object.assign(new Error('blocked'), { name: 'NotAllowedError' }));

    await act(async () => {
      screen.getByRole('button', { name: 'Play' }).click();
      await Promise.resolve();
    });

    const note = await screen.findByText(/refused to start playback/i);
    expect(note).toBeTruthy();
    expect(note.getAttribute('data-play-refusal')).toBe('NotAllowedError');
    expect(note.textContent).toContain('interacts with the page');
  });

  it('distinguishes a transport refusal from a media error', async () => {
    // They are separate facts: a source can be perfectly readable and playback
    // still refused. Rendering one as the other is how a diagnosable problem
    // becomes an unexplained one.
    const { container } = render(<Media media={{ kind: 'video', src: '/assets/clip.mp4', alt: 'A clip' }} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    Object.defineProperty(video, 'paused', { configurable: true, get: () => true });
    (video as unknown as { play: () => Promise<void> }).play = () =>
      Promise.reject(Object.assign(new Error('blocked'), { name: 'SecurityError' }));

    await act(async () => {
      screen.getByRole('button', { name: 'Play' }).click();
      await Promise.resolve();
    });

    const note = await screen.findByText(/refused to start playback/i);
    expect(note.getAttribute('data-play-refusal')).toBe('SecurityError');
    expect(note.textContent).toContain('blocked for security reasons');
    expect(container.textContent).not.toMatch(/MEDIA_ERR_/);
  });
});
