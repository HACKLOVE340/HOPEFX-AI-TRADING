import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../hub/PresenceCore', () => ({ PresenceCore: () => <div>presence</div> }));
vi.mock('../hub/SurfaceView', () => ({
  SurfaceView: ({ surface }: { surface: { meaning: string } }) => (
    <section aria-label={surface.meaning}>{surface.meaning}</section>
  ),
}));
vi.mock('../hub/useFrameBudget', () => ({
  useFrameBudget: () => ({ fidelity: 'full', reason: '' }),
}));

const noop = () => {};

function fakePopup(): Window {
  const doc = document.implementation.createHTMLDocument('secondary');
  let isClosed = false;
  return {
    document: doc,
    get closed() {
      return isClosed;
    },
    close: vi.fn(() => {
      isClosed = true;
    }),
  } as unknown as Window;
}

async function renderStage(withSurfaces = false) {
  const { PresenceStage } = await import('../hub/PresenceStage');
  return render(
    <PresenceStage
      presence={{ state: 'idle' } as never}
      surfaces={
        withSurfaces
          ? ([
              {
                id: 'risk',
                kind: 'table',
                meaning: 'risk limits',
                priority: 'critical',
                span: 12,
                data: { rows: [] },
                pinned: false,
                key: 'risk',
                openedAt: 1,
                order: 1,
              },
              {
                id: 'news',
                kind: 'news',
                meaning: 'gold headlines',
                priority: 'secondary',
                span: 4,
                data: { rows: [] },
                pinned: false,
                key: 'news',
                openedAt: 2,
                order: 2,
              },
            ] as never)
          : []
      }
      focusedId={null}
      listening={false}
      muted={false}
      sttSupported={false}
      transcript={[]}
      layout={'compare' as never}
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

describe('multi-display reaches the real AI Hub plane', () => {
  let getScreenDetails: ReturnType<typeof vi.fn>;
  let openSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    getScreenDetails = vi.fn().mockResolvedValue({
      screens: [
        { label: 'built-in', left: 0, top: 0, width: 1440, height: 900, isPrimary: true },
        { label: 'desk', left: 1440, top: 0, width: 1920, height: 1080, isPrimary: false },
      ],
    });
    Object.defineProperty(window, 'getScreenDetails', {
      value: getScreenDetails,
      configurable: true,
    });
    openSpy = vi.spyOn(window, 'open').mockImplementation(() => fakePopup());
  });

  afterEach(() => {
    vi.restoreAllMocks();
    delete (window as unknown as Record<string, unknown>).getScreenDetails;
  });

  it('never requests display permission or opens a satellite merely by rendering', async () => {
    await renderStage();
    expect(getScreenDetails).not.toHaveBeenCalled();
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('measures on one click and opens secondary windows only on another explicit click', async () => {
    await renderStage(true);

    fireEvent.click(screen.getByRole('button', { name: /detect displays/i }));
    await waitFor(() => expect(getScreenDetails).toHaveBeenCalledTimes(1));
    expect(openSpy).not.toHaveBeenCalled();

    fireEvent.click(await screen.findByRole('button', { name: /spread displays/i }));
    await waitFor(() => expect(openSpy).toHaveBeenCalledTimes(1));

    const features = String(openSpy.mock.calls[0]?.[2] ?? '');
    expect(features).toContain('left=1440');
    expect(features).toContain('width=1920');

    expect(screen.getByRole('region', { name: /risk limits/i })).toBeTruthy();
    expect(screen.queryByRole('region', { name: /gold headlines/i })).toBeNull();
  });
});
