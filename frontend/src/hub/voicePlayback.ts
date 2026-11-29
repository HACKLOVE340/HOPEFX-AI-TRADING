/**
 * One page-wide owner for audible speech playback.
 *
 * The assistant hook can play provider audio or browser speech, while several
 * unrelated panels can call Web Speech directly. Without arbitration, a second
 * caller may overwrite the first caller's UI state while leaving its audio
 * alive, and a stale component can cancel speech that now belongs to another.
 * This lease makes every playback path claim the same owner before starting.
 *
 * Claims synchronously cancel the previous owner. A lease can release or
 * publish only while it is current, so late provider responses and media events
 * from an interrupted utterance cannot regain ownership.
 */
export type VoicePlaybackOwner = string | symbol;

export interface VoicePlaybackLease {
  readonly owner: VoicePlaybackOwner;
  isCurrent(): boolean;
  release(): void;
}

interface ActivePlayback {
  owner: VoicePlaybackOwner;
  token: number;
  cancel: () => void;
}

let active: ActivePlayback | null = null;
let nextToken = 0;

type PlaybackListener = () => void;
const playbackListeners = new Set<PlaybackListener>();

/**
 * Called after every change of owner (claim, release, stop, reset). The speech
 * bus uses it to go silent the moment the lease that painted the mouth is gone.
 */
export function onVoicePlaybackChange(listener: PlaybackListener): () => void {
  playbackListeners.add(listener);
  return () => {
    playbackListeners.delete(listener);
  };
}

function notifyPlaybackChange(): void {
  for (const listener of [...playbackListeners]) {
    try {
      listener();
    } catch {
      /* a broken listener must not block the next voice */
    }
  }
}

function safelyCancel(playback: ActivePlayback): void {
  try {
    playback.cancel();
  } catch {
    // A broken or already-unmounted owner must not block the next voice.
  }
}

/** Claim playback for one caller, canceling any previous caller first. */
export function claimVoicePlayback(
  owner: VoicePlaybackOwner,
  cancel: () => void,
): VoicePlaybackLease {
  const previous = active;
  active = null;
  nextToken += 1;
  if (previous) safelyCancel(previous);

  const token = ++nextToken;
  active = { owner, token, cancel };
  notifyPlaybackChange();
  return {
    owner,
    isCurrent: () => active?.token === token,
    release: () => {
      if (active?.token !== token) return;
      active = null;
      nextToken += 1;
      notifyPlaybackChange();
    },
  };
}

/** Stop playback only when the requester still owns it. */
export function stopVoicePlayback(owner: VoicePlaybackOwner): boolean {
  if (!active || active.owner !== owner) return false;
  const previous = active;
  active = null;
  nextToken += 1;
  safelyCancel(previous);
  notifyPlaybackChange();
  return true;
}

/**
 * Barge-in: the user started to speak, so whatever voice is playing stops,
 * whoever owns it. Only a user act (opening the microphone) may call this; a
 * component that merely wants silence uses `stopVoicePlayback(owner)`.
 */
export function interruptVoicePlayback(): boolean {
  if (!active) return false;
  const previous = active;
  active = null;
  nextToken += 1;
  safelyCancel(previous);
  notifyPlaybackChange();
  return true;
}

/** Whether a particular caller currently owns the one audible playback slot. */
export function ownsVoicePlayback(owner: VoicePlaybackOwner): boolean {
  return active?.owner === owner;
}

/** Reset the module singleton between isolated tests. */
export function resetVoicePlayback(): void {
  const previous = active;
  active = null;
  nextToken += 1;
  if (previous) safelyCancel(previous);
  notifyPlaybackChange();
}
