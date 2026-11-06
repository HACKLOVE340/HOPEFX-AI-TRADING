import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { PresencePanel } from '../components/ai/PresencePanel';
import { aiAssistantApi } from '../hooks/useApi';
import { useStore } from '../store';
import { readIntent } from '../hub/intent';
import { surfaceData } from '../hub/surfaceData';
import { Media } from '../hub/VizMarks';

vi.mock('../hooks/useVoice', () => ({ useVoice: () => ({ speak: vi.fn(), cancelSpeak: vi.fn(),
  startListening: vi.fn(), stopListening: vi.fn(), speaking: false, listening: false,
  sttSupported: false, transcript: '', spokenText: '', speechProgress: null }) }));
beforeEach(() => { vi.restoreAllMocks(); useStore.setState({ wsStatus: 'connected', feedStale: false, aiJobs: {} }); });
function ask(phrase: string) {
  const input = screen.getByLabelText(/^ask$/i);
  fireEvent.change(input, { target: { value: phrase } });
  fireEvent.submit(input.closest('form')!);
}
describe('media commands operate the real Presence workspace', () => {
  it('opens the supplied video without a model call or local-camera capture', () => {
    const gateway = vi.spyOn(aiAssistantApi, 'stream');
    const { container } = render(<PresencePanel ready providersReachable={1} />);
    ask('show video https://example.com/gold.mp4');
    const video = container.querySelector('video[src="https://example.com/gold.mp4"]');
    expect(video).toBeTruthy(); expect(video).toHaveAttribute('controls');
    expect(gateway).not.toHaveBeenCalled();
  });
  it('opens a supplied image without treating URL words as workspace commands', () => {
    const { container } = render(<PresencePanel ready providersReachable={1} />);
    ask('show image https://example.com/clear-risk.png');
    expect(container.querySelector('img[src="https://example.com/clear-risk.png"]')).toBeTruthy();
    expect(screen.queryByText('Cleared.')).toBeNull();
  });
  it('opens a supplied public CCTV feed as video without claiming it is measured live', () => {
    const intent = readIntent('show public CCTV feed https://example.com/feed.m3u8');
    expect(intent.open).toHaveLength(1); expect(intent.open[0]?.kind).toBe('video');
    expect(intent.open[0]?.intent).not.toMatch(/live/i);
  });
  it.each(['javascript:alert(1)', 'data:text/html,hello', '//example.com/a.mp4', 'https://user:secret@example.com/a.mp4'])('refuses unsafe source %s locally', (src) => {
    const intent = readIntent(`show video ${src}`);
    expect(intent.open).toEqual([]); expect(intent.unhandled).toBe(false);
    expect(intent).toHaveProperty('refusal');
  });
});
describe('supplied media and distributions reach renderers', () => {
  it.each(['image', 'video'] as const)('passes valid %s data without inventing a source', (kind) => {
    const media = { kind, src: '/reference.mp4', alt: 'Operator supplied source' };
    expect(surfaceData({ kind, key: 'operator-media', data: { media } })).toMatchObject({ empty: false, media });
  });
  it('rejects a media-kind mismatch and missing description', () => {
    expect(surfaceData({ kind: 'video', key: 'bad', data: { media: { kind: 'image', src: '/a.png', alt: 'Image' } } }).empty).toBe(true);
    expect(surfaceData({ kind: 'image', key: 'bad', data: { media: { kind: 'image', src: '/a.png', alt: '' } } }).empty).toBe(true);
  });
  it('preserves actual bar values, including a measured zero', () => {
    expect(surfaceData({ kind: 'distribution', key: 'supplied', data: { values: [0, 2, 7] } })).toMatchObject({ empty: false, values: [0, 2, 7] });
  });
  it.each([[NaN], [Infinity], [-1], ['2']])('rejects malformed distribution %j', (values) => {
    expect(surfaceData({ kind: 'distribution', key: 'bad', data: { values } }).empty).toBe(true);
  });
  it('reports a failed video source and clears that failure for a different source', () => {
    const { container, rerender } = render(<Media media={{ kind: 'video', src: '/a.mp4', alt: 'First source' }} />);
    fireEvent.error(container.querySelector('video')!);
    expect(screen.getByRole('alert')).toHaveTextContent(/could not be played/i);
    rerender(<Media media={{ kind: 'video', src: '/b.mp4', alt: 'Second source' }} />);
    expect(screen.queryByRole('alert')).toBeNull(); expect(container.querySelector('video')).toHaveAttribute('src', '/b.mp4');
  });
});
