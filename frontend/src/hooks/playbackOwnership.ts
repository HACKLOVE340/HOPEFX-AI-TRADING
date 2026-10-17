/**
 * Shared browser playback ownership for useVoice instances.
 *
 * Web Speech is global to a document while cloud audio is owned by each hook.
 * Keeping the lease here lets a newer hook preempt either kind without letting
 * an older hook's stop/unmount operation cancel the current owner's playback.
 */

export interface PlaybackOwner {
  readonly id: symbol;
}

type Preempt = () => void;

interface ActivePlayback {
  owner: PlaybackOwner;
  onPreempt: Preempt;
}

let activePlayback: ActivePlayback | null = null;

export function createPlaybackOwner(): PlaybackOwner {
  return { id: Symbol('voice-playback-owner') };
}

/** Claim the shared lease; an existing owner's cancellation runs immediately. */
export function claimPlayback(owner: PlaybackOwner, onPreempt: Preempt): void {
  const previous = activePlayback;
  activePlayback = { owner, onPreempt };
  if (previous && previous.owner !== owner) {
    try { previous.onPreempt(); } catch { /* one hook must not block the next owner */ }
  }
}

export function isPlaybackOwner(owner: PlaybackOwner): boolean {
  return activePlayback?.owner === owner;
}

/** Release only this owner; a stale hook cannot release the current lease. */
export function releasePlayback(owner: PlaybackOwner): boolean {
  if (activePlayback?.owner !== owner) return false;
  activePlayback = null;
  return true;
}

/** Tests only: prevent ownership leaking between isolated hook scenarios. */
export function resetPlaybackOwnership(): void {
  activePlayback = null;
}
