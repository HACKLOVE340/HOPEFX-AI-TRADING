/**
 * hub/useListeningGate.ts — the microphone gate the conversation runs through.
 *
 * `listening.ts` decides when the microphone is open; before this, nothing
 * called it. The conversation opened the microphone directly, so a tab that
 * was hidden or a window that lost focus left it recording. This hook puts the
 * `Listening` gate between the conversation and the microphone, and closes the
 * microphone on the two events listening.ts names: the tab hiding and the
 * window blurring.
 *
 * It deliberately does NOT call `dispose()` on unmount. React StrictMode in
 * development mounts, unmounts and remounts once, and a disposed gate never
 * reopens, so that would silence the microphone for the rest of the session.
 * Closing the microphone is what the cleanup must guarantee; the conversation
 * owns the final dispose.
 */

import { useEffect, useRef } from 'react';
import { Listening, type Mic } from './listening';

export function useListeningGate(mic: Mic): Listening {
  const gateRef = useRef<Listening | null>(null);
  if (gateRef.current === null) gateRef.current = new Listening(mic);
  const gate = gateRef.current;

  useEffect(() => {
    const onVisibility = () => {
      if (typeof document !== 'undefined' && document.hidden) gate.interrupt('the tab was hidden');
    };
    const onBlur = () => gate.interrupt('the window lost focus');
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('blur', onBlur);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('blur', onBlur);
      gate.interrupt('the listener unmounted');
    };
  }, [gate]);

  return gate;
}
