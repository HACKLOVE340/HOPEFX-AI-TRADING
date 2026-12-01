/**
 * Owner instruction 2026-12-01: the Stage layout shows the owner's own presence
 * world page, exactly as built. The loader only frames it: it registers the
 * worker that answers three@0.186.1 locally, waits until that worker is ACTIVE,
 * and only then points a sandboxed same-origin iframe at the superadmin-only
 * route. Without a worker the page would fetch three from unpkg, so the frame
 * is not drawn at all and the reason is said instead.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';

import { judgeFrame, OwnerPageStage, OWNER_PAGE_URL, OWNER_PAGE_ORIGINAL_URL, OWNER_PAGE_VERSIONS, OWNER_PAGE_WORKER, OWNER_PAGE_SCOPE } from '../hub/stage/OwnerPageStage';

type Listener = () => void;
function fakeWorker(initial: string) {
  const listeners: Listener[] = [];
  return {
    state: initial,
    addEventListener: (_: string, fn: Listener) => listeners.push(fn),
    removeEventListener: () => undefined,
    become(state: string) { this.state = state; listeners.forEach((fn) => fn()); },
  };
}

function withServiceWorker(register: (...a: unknown[]) => Promise<unknown>) {
  Object.defineProperty(window.navigator, 'serviceWorker', { configurable: true, value: { register } });
}

afterEach(() => {
  // @ts-expect-error test cleanup of an injected property
  delete window.navigator.serviceWorker;
});

const FALLBACK = <div>old presence</div>;

describe('the Stage is the owner page', () => {
  it('frames the route only after the worker is active, sandboxed, same origin', async () => {
    const w = fakeWorker('installing');
    const register = vi.fn(async () => ({ active: null, installing: w, waiting: null }));
    withServiceWorker(register);
    render(<OwnerPageStage fallback={FALLBACK} webgl />);
    expect(register).toHaveBeenCalledWith(OWNER_PAGE_WORKER, { scope: OWNER_PAGE_SCOPE });
    expect(document.querySelector('iframe')).toBeNull();
    w.become('activated');
    const frame = await waitFor(() => {
      const f = document.querySelector('iframe');
      if (!f) throw new Error('no frame yet');
      return f;
    });
    expect(frame.getAttribute('src')).toBe(OWNER_PAGE_URL);
    expect(frame.getAttribute('sandbox')).toBe('allow-scripts allow-same-origin');
    expect(frame.getAttribute('title')).toMatch(/presence world/i);
  });

  // Owner decision 2026-12-01 ("Yes, do it"): one small exit, and nothing else.
  it('is the whole presence page with two controls only: Back to AI Core, and Voice (off)', async () => {
    withServiceWorker(async () => ({ active: fakeWorker('activated') }));
    const onExit = vi.fn();
    render(<OwnerPageStage fallback={FALLBACK} webgl onExit={onExit} />);
    await waitFor(() => { if (!document.querySelector('iframe')) throw new Error('no frame'); });
    expect(screen.queryByRole('group', { name: 'Presence layout' })).toBeNull();
    const buttons = screen.getAllByRole('button');
    expect(buttons.map((b) => b.textContent)).toEqual(['Voice: off', 'Back to AI Core']);
    expect(screen.getByRole('button', { name: 'Voice: off' })).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(screen.getByRole('button', { name: 'Back to AI Core' }));
    expect(onExit).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('old presence')).toBeNull();
  });

  it('Escape leaves the page, from the app document', async () => {
    withServiceWorker(async () => ({ active: fakeWorker('activated') }));
    const onExit = vi.fn();
    render(<OwnerPageStage fallback={FALLBACK} webgl onExit={onExit} />);
    await waitFor(() => { if (!document.querySelector('iframe')) throw new Error('no frame'); });
    await act(async () => {}); // the window listener is a passive effect: let it attach
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('Escape that another control claims (app palette input, a dialog, handled) does not leave', async () => {
    withServiceWorker(async () => ({ active: fakeWorker('activated') }));
    const onExit = vi.fn();
    render(<><input aria-label="palette" /><div role="dialog"><button type="button">x</button></div><OwnerPageStage fallback={FALLBACK} webgl onExit={onExit} /></>);
    await waitFor(() => { if (!document.querySelector('iframe')) throw new Error('no frame'); });
    await act(async () => {}); // the window listener is a passive effect: let it attach
    fireEvent.keyDown(screen.getByLabelText('palette'), { key: 'Escape' });
    fireEvent.keyDown(screen.getByRole('button', { name: 'x' }), { key: 'Escape' });
    const handled = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true, bubbles: true });
    handled.preventDefault();
    window.dispatchEvent(handled);
    expect(onExit).not.toHaveBeenCalled();
    fireEvent.keyDown(document.body, { key: 'Escape' });
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('Escape pressed inside the framed page is left to the page (it closes its own palette, cards, rooms, map)', async () => {
    withServiceWorker(async () => ({ active: fakeWorker('activated') }));
    const onExit = vi.fn();
    render(<OwnerPageStage fallback={FALLBACK} webgl onExit={onExit} />);
    const frame = await waitFor(() => { const f = document.querySelector('iframe'); if (!f) throw new Error('no frame'); return f; });
    // The real frame is worker-controlled (the loader drops one that is not).
    Object.defineProperty(frame.contentWindow!.navigator, 'serviceWorker', { configurable: true, value: { controller: {} } });
    fireEvent.load(frame);
    frame.contentWindow!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(onExit).not.toHaveBeenCalled();
  });

  it('without WebGL the old presence is the fallback, and no frame is drawn', async () => {
    withServiceWorker(async () => ({ active: fakeWorker('activated') }));
    render(<OwnerPageStage fallback={FALLBACK} webgl={false} />);
    expect(await screen.findByText('old presence')).toBeTruthy();
    expect(screen.getByRole('status')).toHaveTextContent(/WebGL/);
    expect(document.querySelector('iframe')).toBeNull();
  });

  it('without service workers it draws no frame and says why', async () => {
    render(<OwnerPageStage fallback={FALLBACK} webgl />);
    expect(await screen.findByText(/three\.js cannot be served locally/i)).toBeTruthy();
    expect(document.querySelector('iframe')).toBeNull();
    expect(screen.getByText('old presence')).toBeTruthy();
  });

  it('a refused registration (e.g. 403 for a non-superadmin) draws no frame', async () => {
    withServiceWorker(async () => { throw new Error('403'); });
    render(<OwnerPageStage fallback={FALLBACK} webgl />);
    expect(await screen.findByText(/could not start/i)).toBeTruthy();
    expect(document.querySelector('iframe')).toBeNull();
  });

  it('a worker that becomes redundant draws no frame', async () => {
    const w = fakeWorker('installing');
    withServiceWorker(async () => ({ installing: w }));
    render(<OwnerPageStage fallback={FALLBACK} webgl />);
    await new Promise((r) => setTimeout(r, 0));
    w.become('redundant');
    expect(await screen.findByText(/could not start/i)).toBeTruthy();
    expect(document.querySelector('iframe')).toBeNull();
  });

  // A frame that loaded something other than the owner page must not cover the app.
  describe('judging what the frame actually loaded', () => {
    const doc = (contentType: string, failed = false) => ({
      contentType,
      getElementById: (id: string) => (id === 'plReload' ? { hidden: !failed } : null),
    });
    const win = (controlled: boolean) => ({ navigator: { serviceWorker: { controller: controlled ? {} : null } } });

    it('accepts the HTML page controlled by the worker', () => {
      expect(judgeFrame(doc('text/html') as never, win(true) as never)).toBeNull();
    });
    it('refuses a JSON refusal (404 parts missing, 409 wrong pin, 403)', () => {
      expect(judgeFrame(doc('application/json') as never, win(true) as never)).toMatch(/route refused/);
    });
    it('refuses a page the worker does not control (it would fetch three from unpkg)', () => {
      expect(judgeFrame(doc('text/html') as never, win(false) as never)).toMatch(/not served locally/);
    });
    it('refuses a page that reports its own load failure (e.g. local three 503)', () => {
      expect(judgeFrame(doc('text/html', true) as never, win(true) as never)).toMatch(/could not load/);
    });
    it('a page that booted wins over its own slow-load watchdog (reload button shown at 15 s)', () => {
      const booted = { ...win(true), __protoBooted: true };
      expect(judgeFrame(doc('text/html', true) as never, booted as never)).toBeNull();
    });
    it('refuses a frame it cannot read', () => {
      expect(judgeFrame(null, null)).toMatch(/route refused \(or its frame cannot be read\)/);
    });
  });

  // Owner decision 2026-12-01: a new pinned version is shown first; the owner's original stays the fallback.
  describe('versions', () => {
    const ready = async () => waitFor(() => { const f = document.querySelector('iframe'); if (!f) throw new Error('no frame'); return f; });

    it('opens the newest pinned version first', async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      render(<OwnerPageStage fallback={FALLBACK} webgl />);
      expect((await ready()).getAttribute('src')).toBe(OWNER_PAGE_URL);
      expect(OWNER_PAGE_URL).toMatch(/\?v=2026-12-01-globe-land$/);
      expect(OWNER_PAGE_VERSIONS).toEqual([
        '/api/presence/world/page?v=2026-12-01-globe-land',
        '/api/presence/world/page?v=2026-12-01-real-data',
        '/api/presence/world/page',
      ]);
    });

    it("falls back to the owner's original when the new version cannot load, then to the old presence", async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      render(<OwnerPageStage fallback={FALLBACK} webgl />);
      fireEvent.load(await ready()); // jsdom: no worker controls the frame, so each version is refused in turn
      await waitFor(() => expect(document.querySelector('iframe')?.getAttribute('src')).toBe(OWNER_PAGE_VERSIONS[1]));
      fireEvent.load(document.querySelector('iframe')!);
      await waitFor(() => expect(document.querySelector('iframe')?.getAttribute('src')).toBe(OWNER_PAGE_ORIGINAL_URL));
      fireEvent.load(document.querySelector('iframe')!);
      expect(await screen.findByText('old presence')).toBeTruthy();
    });

    it("?page=original opens the owner's original directly", async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      render(<OwnerPageStage fallback={FALLBACK} webgl original />);
      expect((await ready()).getAttribute('src')).toBe(OWNER_PAGE_ORIGINAL_URL);
    });
  });

  // Owner decision 2026-12-01: Kokoro voice for the captions, optional and OFF by default.
  describe('voice toggle', () => {
    const ready = async () => waitFor(() => { const f = document.querySelector('iframe'); if (!f) throw new Error('no frame'); return f; });
    afterEach(() => { window.localStorage.clear(); vi.unstubAllGlobals(); });

    it('is off by default and creates no audio until turned on', async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      const AC = vi.fn(); vi.stubGlobal('AudioContext', AC);
      render(<OwnerPageStage fallback={FALLBACK} webgl />);
      await ready();
      expect(screen.getByRole('button', { name: 'Voice: off' })).toHaveAttribute('aria-pressed', 'false');
      expect(AC).not.toHaveBeenCalled();
    });

    it('turning it on when the voice is not installed says why and stays off', async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      vi.stubGlobal('AudioContext', vi.fn(function AudioContextFake() { return { state: 'running', resume: async () => undefined, close: async () => undefined }; }));
      vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ready: false, reason: 'the pinned Kokoro files are not installed' }) })));
      render(<OwnerPageStage fallback={FALLBACK} webgl />);
      await ready();
      fireEvent.click(screen.getByRole('button', { name: 'Voice: off' }));
      expect(await screen.findByText(/not installed/)).toBeTruthy();
      expect(screen.getByRole('button', { name: 'Voice: off' })).toHaveAttribute('aria-pressed', 'false');
      expect(window.localStorage.getItem('hopefx.presence.ownerPageVoice')).not.toBe('on');
    });

    it('turning it on when the voice is ready switches it on and remembers it', async () => {
      withServiceWorker(async () => ({ active: fakeWorker('activated') }));
      vi.stubGlobal('AudioContext', vi.fn(function AudioContextFake() { return { state: 'running', resume: async () => undefined, close: async () => undefined }; }));
      vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ready: true, reason: '' }) })));
      render(<OwnerPageStage fallback={FALLBACK} webgl />);
      await ready();
      fireEvent.click(screen.getByRole('button', { name: 'Voice: off' }));
      expect(await screen.findByRole('button', { name: 'Voice: on' })).toHaveAttribute('aria-pressed', 'true');
      expect(window.localStorage.getItem('hopefx.presence.ownerPageVoice')).toBe('on');
    });
  });
});
