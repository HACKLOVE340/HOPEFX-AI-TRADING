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
import { markBackchannel, markBargeIn, markPresenceStopped } from './turnRecorder';

export type VoicePlaybackOwner = string | symbol;

export interface VoicePlaybackLease {
  readonly owner: VoicePlaybackOwner;
  isCurrent(): boolean;
  release(): void;
  /**
   * Floor hold (R-92): while held, a short voice-activity burst does not barge
   * in; sustained speech, or the user opening the microphone, still does. A
   * stale lease cannot hold the floor for the next owner.
   */
  holdFloor(on: boolean): void;
}

interface ActivePlayback {
  owner: VoicePlaybackOwner;
  token: number;
  cancel: () => void;
  floorHeld: boolean;
}

/** Sustained VAD speech this long (ms) interrupts even a held floor. A starting value for the timing evaluation to calibrate. */
export const FLOOR_HOLD_MIN_SPEECH_MS = 600;

export interface VoicePlaybackEvent {
  kind: 'barge_in' | 'barge_in_held' | 'stopped_by_other_tab' | 'stopped_by_device_change';
  cause: 'user' | 'vad' | 'other_tab' | 'device';
  speechMs: number | null;
  at: number;
}

const EVENT_LIMIT = 200;
const events: VoicePlaybackEvent[] = [];

function record(event: Omit<VoicePlaybackEvent, 'at'>): void {
  events.push({ ...event, at: typeof performance !== 'undefined' ? performance.now() : Date.now() });
  if (events.length > EVENT_LIMIT) events.splice(0, events.length - EVENT_LIMIT);
}

// ── cross-tab ownership and device changes ─────────────────────────────────
const TAB_ID = Math.random().toString(36).slice(2);
let channel: BroadcastChannel | null = null;
let wired = false;

function stopForExternal(kind: 'stopped_by_other_tab' | 'stopped_by_device_change'): void {
  if (!active) return;
  const previous = active;
  active = null;
  nextToken += 1;
  safelyCancel(previous);
  record({ kind, cause: kind === 'stopped_by_other_tab' ? 'other_tab' : 'device', speechMs: null });
  notifyPlaybackChange();
}

/**
 * Wired on the first claim: a claim from another tab (BroadcastChannel) stops
 * this tab's voice, so two tabs cannot speak at once, and an audio device
 * change while speaking stops the voice rather than carrying on into a device
 * the user did not choose. Either API missing means that half is skipped.
 */
function wireOnce(): void {
  if (wired) return;
  wired = true;
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel('hopefx-voice');
      channel.onmessage = (event: MessageEvent) => {
        const data = event?.data as { type?: string; tab?: string } | undefined;
        if (data?.type === 'claim' && data.tab !== TAB_ID) stopForExternal('stopped_by_other_tab');
      };
    }
  } catch {
    channel = null;
  }
  try {
    const md = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined;
    md?.addEventListener?.('devicechange', () => stopForExternal('stopped_by_device_change'));
  } catch {
    /* no device events in this browser */
  }
}

function announceClaim(): void {
  try {
    channel?.postMessage({ type: 'claim', tab: TAB_ID });
  } catch {
    /* a closed channel must not block speech */
  }
}

/** Barge-in decisions, newest last, for the reply-timing evaluation. */
export function voicePlaybackEvents(): readonly VoicePlaybackEvent[] {
  return [...events];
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
  active = { owner, token, cancel, floorHeld: false };
  wireOnce();
  announceClaim();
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
    holdFloor: (on: boolean) => {
      if (active?.token !== token) return;
      active.floorHeld = on === true;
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
export function interruptVoicePlayback(
  trigger: { cause: 'user' | 'vad'; speechMs?: number; turnComplete?: boolean | null } = { cause: 'user' },
): boolean {
  if (!active) return false;
  const cause = trigger.cause === 'vad' ? 'vad' : 'user';
  const speechMs = typeof trigger.speechMs === 'number' && Number.isFinite(trigger.speechMs) ? trigger.speechMs : null;
  // smart-turn's "incomplete" makes a burst a backchannel whatever its length;
  // without a verdict the length rule decides, as before.
  const incomplete = trigger.turnComplete === false;
  if (
    cause === 'vad' &&
    active.floorHeld &&
    (incomplete || speechMs === null || (trigger.turnComplete !== true && speechMs < FLOOR_HOLD_MIN_SPEECH_MS))
  ) {
    record({ kind: 'barge_in_held', cause, speechMs });
    markBackchannel(undefined, speechMs);
    return false;
  }
  const previous = active;
  active = null;
  nextToken += 1;
  safelyCancel(previous);
  record({ kind: 'barge_in', cause, speechMs });
  markBargeIn(cause);
  markPresenceStopped();
  notifyPlaybackChange();
  return true;
}

/** Whether a particular caller currently owns the one audible playback slot. */
export function ownsVoicePlayback(owner: VoicePlaybackOwner): boolean {
  return active?.owner === owner;
}

/** Reset the module singleton between isolated tests. */
export function resetVoicePlayback(): void {
  events.length = 0;
  const previous = active;
  active = null;
  nextToken += 1;
  if (previous) safelyCancel(previous);
  notifyPlaybackChange();
}
