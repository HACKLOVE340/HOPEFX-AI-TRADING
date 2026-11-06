// HOPEFX-AI-TRADING — AGPL-3.0
import { wsClient } from './wsClient';

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;

  readyState = MockWebSocket.CONNECTING;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  readonly sent: string[] = [];
  readonly closeCalls: [number | undefined, string | undefined][] = [];

  send(payload: string): void {
    this.sent.push(payload);
  }

  close(code?: number, reason?: string): void {
    this.readyState = MockWebSocket.CLOSED;
    this.closeCalls.push([code, reason]);
  }
}

describe('mobile WebSocket credential rotation', () => {
  const originalWebSocket = (globalThis as { WebSocket?: unknown }).WebSocket;

  beforeEach(() => {
    jest.useFakeTimers();
    Object.defineProperty(globalThis, 'WebSocket', {
      configurable: true,
      writable: true,
      value: MockWebSocket,
    });
  });

  afterEach(() => {
    wsClient.disconnect();
    jest.clearAllTimers();
    jest.useRealTimers();
    if (originalWebSocket === undefined) {
      delete (globalThis as { WebSocket?: unknown }).WebSocket;
    } else {
      Object.defineProperty(globalThis, 'WebSocket', {
        configurable: true,
        writable: true,
        value: originalWebSocket,
      });
    }
  });

  it('closes the old socket and authenticates the replacement with the rotated token', () => {
    wsClient.connect('access-old');
    const oldSocket = (wsClient as unknown as { _ws: MockWebSocket })._ws;
    oldSocket.readyState = MockWebSocket.OPEN;
    oldSocket.onopen?.({} as Event);
    expect(JSON.parse(oldSocket.sent[0])).toEqual({ type: 'auth', token: 'Bearer access-old' });

    wsClient.replaceAuthToken('access-new');

    expect(oldSocket.closeCalls).toEqual([[1000, 'credentials rotated']]);
    expect(oldSocket.onopen).toBeNull();
    const newSocket = (wsClient as unknown as { _ws: MockWebSocket })._ws;
    expect(newSocket).not.toBe(oldSocket);
    newSocket.readyState = MockWebSocket.OPEN;
    newSocket.onopen?.({} as Event);
    expect(JSON.parse(newSocket.sent[0])).toEqual({ type: 'auth', token: 'Bearer access-new' });
  });
});
