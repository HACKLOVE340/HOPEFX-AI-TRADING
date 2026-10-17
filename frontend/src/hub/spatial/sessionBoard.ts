/**
 * sessionBoard.ts — the board for a page whose only honest read is "who is this?".
 *
 * A sign-in screen, a registration form and a not-found page all show the visitor a surface without
 * asking the server anything about the market. What they *can* state truthfully is the session
 * answer: `/api/auth/me`, which returns `401 Not authenticated` to a stranger and the account to a
 * signed-in visitor. That answer is a real fact, and a refusal is a legitimate floor for the drill —
 * so the board is built on it rather than on a figure the page never received.
 *
 * The read uses `exchangeFetch`, not the axios client: the interceptor's 401 machinery exists to
 * defend a session, and a public page probing its own state must never trigger a redirect or a
 * refresh race.
 */
import { exchangeFetch } from './provenance';
import type { AutoBoardConfig } from './autoScene';
import { useEffect, useState } from 'react';

export interface SessionAnswer {
  readonly status: number;
  readonly ok: boolean;
  readonly body: unknown;
}

/**
 * Ask `/api/auth/me` once.
 *
 * `null` means the question is still open (in flight). A network that never answered is *not* an
 * open question, and it must not read as one: it resolves to `status: 0`, which the board paints as
 * a failed read. Before this, a dropped connection spun "checking…" forever — the page could not
 * tell "still asking" from "nobody answered", and neither could the reader.
 */
export function useSessionAnswer(): SessionAnswer | null {
  const [answer, setAnswer] = useState<SessionAnswer | null>(null);
  useEffect(() => {
    let alive = true;
    exchangeFetch('/api/auth/me')
      .then(async (res) => {
        const body = await res.clone().json().catch(() => null);
        if (alive) setAnswer({ status: res.status, ok: res.ok, body });
      })
      .catch(() => {
        if (alive) setAnswer({ status: 0, ok: false, body: null });
      });
    return () => { alive = false; };
  }, []);
  return answer;
}

/** The board. `path` is the address the visitor asked for — a fact the browser already knows. */
export function sessionBoardConfig({ title, path, session, note }: {
  title: string;
  path: string;
  session: SessionAnswer | null;
  note?: string | null;
}): AutoBoardConfig {
  return {
    id: 'session',
    title,
    sources: [
      {
        id: 'session',
        label: 'This session',
        endpoint: '/api/auth/me',
        // 401/403 is the platform answering "no" — a refusal, not a failure. Anything else that
        // came back not-ok (500, 502) is a failure and is painted as one.
        state: session
          ? session.ok
            ? 'ready'
            : session.status === 401 || session.status === 403
              ? 'refused'
              : 'error'
          : 'loading',
        error: session && !session.ok
          ? session.status === 0
            ? 'the request to /api/auth/me did not complete — the network never answered, which is not a signed-out answer'
            : session.status === 401 || session.status === 403
              ? `nobody is signed in — HTTP ${session.status} from /api/auth/me`
              : `/api/auth/me answered HTTP ${session.status}`
          : null,
        payload: session?.body,
        note: note ?? null,
      },
    ],
    // The path is not a payload: it is where the browser went. It belongs in the title sentence,
    // beside the read, so the two facts are never confused.
    subtitle: `${path} · /api/auth/me`,
  };
}
