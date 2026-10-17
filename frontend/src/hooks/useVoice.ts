/**
 * useVoice — browser-native speech-to-text (dictation) and text-to-speech
 * (read-out) via the Web Speech API. No external service, no API key, no money
 * path: STT is browser-managed (its vendor may process audio remotely), and
 * TTS falls back to the OS voice. This hook adds no external STT provider call.
 *
 * Degrades gracefully: on browsers without the API (or in tests/SSR) `supported`
 * is false and every method is a safe no-op, so callers never need to guard.
 *
 * Used by:
 *   - AIChat (talk + listen) — all users
 *   - voice alerts (read-out)  — all users
 *   - voice trading commands   — superadmin only (gated by the caller)
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { voiceApi } from './useApi';
import { SILENT, publishSpeech } from '../hub/speechBus';
import { publishMic } from '../hub/micBus';
import { pronounce } from '../hub/pronunciation';
import {
  claimPlayback,
  createPlaybackOwner,
  isPlaybackOwner,
  releasePlayback,
  type PlaybackOwner,
} from './playbackOwnership';

// ── Cloud TTS availability (cached once per page load) ────────────────────────
// The backend /api/voice/* routes provide higher-quality cloud TTS/STT when a
// provider key is configured. We probe once; on any failure (no key → 503, or
// no network) we cache "unavailable" and every caller falls back to Web Speech.
let _cloudTtsProbe: Promise<boolean> | null = null;
function cloudTtsAvailable(): Promise<boolean> {
  if (_cloudTtsProbe) return _cloudTtsProbe;
  _cloudTtsProbe = voiceApi
    .status()
    .then((r) => Boolean(r.data?.tts_available))
    .catch(() => false);
  return _cloudTtsProbe;
}

// ── Minimal Web Speech typings (not in the standard DOM lib) ──────────────────
interface SpeechRecognitionResultLike {
  0: { transcript: string };
  isFinal: boolean;
}
interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: { length: number; [i: number]: SpeechRecognitionResultLike };
}
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(audioTrack?: MediaStreamTrack): void;
  stop(): void;
  abort(): void;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
  onend: (() => void) | null;
}
type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function ttsAvailable(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && typeof window.speechSynthesis !== 'undefined';
}

export interface UseVoice {
  /** True when both STT and TTS (or at least one, see sttSupported/ttsSupported) are available. */
  supported: boolean;
  sttSupported: boolean;
  ttsSupported: boolean;
  listening: boolean;
  speaking: boolean;
  transcript: string;
  /** Begin dictation. `onFinal` fires with the final transcript when the user stops. */
  startListening: (onFinal?: (text: string) => void) => void;
  stopListening: (discard?: boolean) => void;
  /** Actual capture settings, or an explicit browser-managed/unsupported state. */
  microphoneStatus?: string;
  /** Speak `text` aloud (cancels any in-progress utterance). */
  speak: (text: string) => void;
  cancelSpeak: () => void;
  /** The text of the utterance currently being spoken, or '' when silent. */
  spokenText: string;
  /**
   * How far through that utterance synthesis has actually got, 0-1 — or **null**
   * when nothing has measured it.
   *
   * Measured, never estimated. Cloud TTS plays through an `<audio>` element and
   * reports `currentTime / duration`; Web Speech emits `boundary` events
   * carrying a character index. Neither is available while muted, before the
   * first event fires, or on an engine that does not emit them, and in those
   * cases this stays null.
   *
   * Null must not be read as zero. A caller that stepped a highlight from a
   * word-count timer would drift within two sentences and point at the wrong
   * panel while the AI described another — precise and wrong, which is worse
   * than imprecise and right.
   */
  speechProgress: number | null;
}


/**
 * What the OS should actually be asked to SAY.
 *
 * Assistant replies are Markdown and were handed to the speech engine raw, so
 * the platform asked the OS to pronounce "star star Dashboard arrow Account
 * star star" and "underscore open-paren" — measured in Chromium by spying on
 * `window.speechSynthesis.speak` while driving /ai-assistant.
 *
 * This is a READ-ALOUD transform only. The on-screen text and the transcript
 * keep their formatting; only the string going to the voice is flattened. It is
 * deliberately not a Markdown parser — a parser would pull in a dependency and
 * an AST to produce a flat string, and the failure mode here is a mispronounced
 * character, not a wrong document.
 *
 * Exported so it can be tested directly: the hook needs a browser, the rule
 * does not.
 */
export function speechText(markdown: string): string {
  let t = markdown ?? '';

  // Fenced code: keep the code, drop the fence and its language tag.
  t = t.replace(/```[a-zA-Z0-9_-]*\n?([\s\S]*?)```/g, '$1');
  // Inline code, emphasis, strikethrough — keep the words, drop the marks.
  t = t.replace(/`([^`]+)`/g, '$1');
  t = t.replace(/~~([^~]+)~~/g, '$1');
  t = t.replace(/(\*\*\*|___)(\S[\s\S]*?\S|\S)\1/g, '$2');
  t = t.replace(/(\*\*|__)(\S[\s\S]*?\S|\S)\1/g, '$2');
  t = t.replace(/(\*|_)(\S[\s\S]*?\S|\S)\1/g, '$2');
  // A link is read by its text; the URL is noise out loud. Images likewise.
  t = t.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1');
  t = t.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
  // Headings, block quotes, list bullets: the marker is layout, not language.
  t = t.replace(/^\s{0,3}#{1,6}\s+/gm, '');
  t = t.replace(/^\s{0,3}>\s?/gm, '');
  t = t.replace(/^\s*[-*+]\s+/gm, '');
  t = t.replace(/^\s*\d+[.)]\s+/gm, '');
  // A horizontal rule has nothing to say.
  t = t.replace(/^\s*([-*_])\1{2,}\s*$/gm, '');
  // Any leftover emphasis characters that did not pair up.
  t = t.replace(/[*_`]+/g, '');

  // Line breaks become sentence breaks: without this the engine runs lines
  // together, and a run of blank lines becomes a long dead pause.
  // Line breaks become sentence breaks BETWEEN lines only. Appending to the
  // last line as well made every single-line reply end in a spoken full stop
  // it never had.
  const lines = t
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);

  return lines
    .reduce((acc, line, i) => {
      if (i === 0) return line;
      const sep = /[.!?:,;—]$/.test(acc) ? ' ' : '. ';
      return acc + sep + line;
    }, '')
    .replace(/\s+/g, ' ')
    .trim();
}


export function useVoice(lang = 'en-US', options: { filteredInput?: boolean } = {}): UseVoice {
  const filteredInput = options.filteredInput === true;
  const sttSupported = getRecognitionCtor() !== null;
  const ttsSupported = ttsAvailable();
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [spokenText, setSpokenText] = useState('');
  const [speechProgress, setSpeechProgress] = useState<number | null>(null);
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  // Invalidates pending probes, requests and callbacks on replace/cancel/unmount.
  const speechEpoch = useRef(0);
  const playbackOwnerRef = useRef<PlaybackOwner | null>(null);
  if (!playbackOwnerRef.current) playbackOwnerRef.current = createPlaybackOwner();
  const microphoneRef = useRef<MediaStream | null>(null);
  const [microphoneStatus, setMicrophoneStatus] = useState<string>();

  const releaseMicrophone = useCallback(() => {
    microphoneRef.current?.getTracks().forEach((track) => track.stop());
    microphoneRef.current = null;
  }, []);

  const stopListening = useCallback((discard = false) => {
    const recognition = recRef.current;
    if (discard) recRef.current = null;
    try { if (discard) recognition?.abort(); else recognition?.stop(); } catch { /* ignore */ }
    releaseMicrophone();
    setListening(false);
    if (filteredInput) setMicrophoneStatus('Microphone stopped.');
  }, [releaseMicrophone, filteredInput]);

  const startListening = useCallback((onFinal?: (text: string) => void) => {
    const Ctor = getRecognitionCtor();
    if (!Ctor) return; // unsupported → no-op
    const previous = recRef.current;
    recRef.current = null;
    try { previous?.abort(); } catch { /* already ended */ }
    releaseMicrophone();
    setTranscript('');
    const rec = new Ctor();
    let lastHeard = '';
    let delivered = false;
    let errored = false;

    const deliver = (text: string) => {
      const clean = text.trim();
      if (!clean || delivered || recRef.current !== rec) return;
      delivered = true;
      onFinal?.(clean);
    };

    rec.lang = lang;
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (e) => {
      if (recRef.current !== rec) return;
      let finalText = '';
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        const alt = r?.[0];
        if (!alt) continue;
        if (r.isFinal) finalText += alt.transcript;
        else interim += alt.transcript;
      }
      const heard = (finalText || interim).trim();
      if (heard) lastHeard = heard;
      setTranscript(heard);
      if (finalText) deliver(finalText);
    };
    rec.onerror = (event) => {
      if (recRef.current !== rec) return;
      errored = true;
      releaseMicrophone();
      if (filteredInput) setMicrophoneStatus(event.error === 'not-allowed'
        ? 'Microphone access denied. Allow access or use typed input.'
        : 'Speech recognition failed. Retry or use typed input.');
      setListening(false);
    };
    rec.onend = () => {
      if (recRef.current !== rec) return;
      releaseMicrophone();
      setListening(false);
      if (filteredInput && !errored) setMicrophoneStatus('Microphone stopped.');
      // Safari/WebKit and some OS speech engines occasionally end a session
      // after producing only an interim hypothesis. Once the recognizer has
      // ended normally there is no later revision coming, so that last heard
      // phrase is the best terminal result. Errors never promote an interim.
      if (!errored && !delivered && lastHeard) deliver(lastHeard);
    };
    recRef.current = rec;
    const start = (track?: MediaStreamTrack) => {
      if (recRef.current !== rec) return;
      try { rec.start(track); setListening(true); } catch {
        if (recRef.current === rec) recRef.current = null;
        releaseMicrophone();
        setListening(false);
        if (filteredInput) setMicrophoneStatus('Speech input could not start. Retry or use typed input.');
      }
    };
    // Chrome 135 introduced start(audioTrack). Do not acquire an extra stream
    // on browsers that may silently ignore that argument (notably iOS WebKit).
    // https://developer.chrome.com/release-notes/135
    const chromium = typeof navigator === 'undefined' ? null : /(?:Chrome|Chromium)\/(\d+)/.exec(navigator.userAgent);
    const trackInput = filteredInput && Number(chromium?.[1] ?? 0) >= 135
      && typeof navigator.mediaDevices?.getUserMedia === 'function';
    if (!trackInput) {
      if (filteredInput) setMicrophoneStatus('Browser-managed microphone; noise filtering is not verified.');
      start();
      return;
    }
    setMicrophoneStatus('Requesting microphone with noise suppression and echo cancellation.');
    void navigator.mediaDevices.getUserMedia({ audio: {
      noiseSuppression: true, echoCancellation: true, autoGainControl: true,
    } }).then((stream) => {
      if (recRef.current !== rec) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      microphoneRef.current = stream;
      const track = stream.getAudioTracks()[0];
      if (!track || track.readyState !== 'live') {
        releaseMicrophone();
        recRef.current = null;
        setMicrophoneStatus('No live microphone track. Retry or use typed input.');
        return;
      }
      const settings = track.getSettings();
      const setting = (value: boolean | undefined) => value === true ? 'on' : value === false ? 'off' : 'unmeasured';
      setMicrophoneStatus(`Microphone: noise suppression ${setting(settings.noiseSuppression)}, echo cancellation ${setting(settings.echoCancellation)}, automatic gain ${setting(settings.autoGainControl)}.`);
      start(track);
    }).catch((error: unknown) => {
      if (recRef.current !== rec) return;
      recRef.current = null;
      setListening(false);
      setMicrophoneStatus((error as { name?: string }).name === 'NotAllowedError'
        ? 'Microphone access denied. Allow access or use typed input.'
        : 'Microphone unavailable. Retry or use typed input.');
    });
  }, [lang, filteredInput, releaseMicrophone]);

  const stopCloudAudio = useCallback(() => {
    const a = audioRef.current;
    if (a) {
      try { a.pause(); if (a.src) URL.revokeObjectURL(a.src); } catch { /* ignore */ }
      audioRef.current = null;
    }
  }, []);

  const invalidatePlayback = useCallback((cancelGlobal: boolean, release: boolean) => {
    speechEpoch.current += 1;
    stopCloudAudio();
    if (cancelGlobal && ttsAvailable()) { try { window.speechSynthesis.cancel(); } catch { /* ignore */ } }
    if (release) releasePlayback(playbackOwnerRef.current!);
    setSpeaking(false);
    setSpokenText('');
    setSpeechProgress(null);
  }, [stopCloudAudio]);

  const cancelSpeak = useCallback(() => {
    const owner = playbackOwnerRef.current!;
    const wasOwner = isPlaybackOwner(owner);
    invalidatePlayback(wasOwner, wasOwner);
    // Cleared together. A stale utterance with a live progress figure would
    // leave a highlight burning on a panel nobody is talking about.
    if (wasOwner) publishSpeech(SILENT);
  }, [invalidatePlayback]);

  const speakWebSpeech = useCallback((t: string, epoch: number, owner: PlaybackOwner) => {
    if (speechEpoch.current !== epoch || !isPlaybackOwner(owner) || !ttsAvailable()) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(t);
      u.lang = lang;
      const finish = () => {
        if (speechEpoch.current !== epoch || !isPlaybackOwner(owner)) return;
        setSpeaking(false);
        setSpokenText('');
        setSpeechProgress(null);
        releasePlayback(owner);
        publishSpeech(SILENT);
      };
      // A real measurement from the engine, not a timer. Not every browser
      // emits it (Firefox historically did not), and where it does not,
      // progress stays null and the caller falls back to a whole-utterance
      // highlight rather than a drifting one.
      u.onboundary = (e: SpeechSynthesisEvent) => {
        if (speechEpoch.current !== epoch || !isPlaybackOwner(owner)) return;
        if (t.length > 0 && typeof e.charIndex === 'number') {
          setSpeechProgress(Math.max(0, Math.min(1, e.charIndex / t.length)));
        }
      };
      u.onend = finish;
      u.onerror = finish;
      window.speechSynthesis.speak(u);
      setSpeaking(true);
      setSpokenText(t);
      setSpeechProgress(null);
    } catch {
      if (!isPlaybackOwner(owner)) return;
      setSpeaking(false);
      setSpokenText('');
      setSpeechProgress(null);
      releasePlayback(owner);
      publishSpeech(SILENT);
    }
  }, [lang]);

  const speak = useCallback((text: string) => {
    // Flattened before it reaches any engine — cloud or Web Speech — because
    // both pronounce Markdown. See `speechText`.
    const t = pronounce(speechText(text ?? '').trim());
    if (!t) return;
    cancelSpeak();
    const owner = playbackOwnerRef.current!;
    claimPlayback(owner, () => invalidatePlayback(true, false));
    // The previous owner may have left a live frame in the shared bus; the
    // new lease owns the transition to silence until its engine starts.
    publishSpeech(SILENT);
    const epoch = speechEpoch.current;
    // Prefer cloud TTS when configured; fall back to Web Speech on any failure.
    void cloudTtsAvailable().then((cloud) => {
      if (speechEpoch.current !== epoch || !isPlaybackOwner(owner)) return;
      if (!cloud || typeof Audio === 'undefined') { speakWebSpeech(t, epoch, owner); return; }
      voiceApi
        .tts(t)
        .then((res) => {
          if (speechEpoch.current !== epoch || !isPlaybackOwner(owner)) return;
          let url: string | null = null;
          try {
            stopCloudAudio();
            if (ttsAvailable()) window.speechSynthesis.cancel();
            url = URL.createObjectURL(res.data as Blob);
            const audioUrl = url;
            const audio = new Audio(audioUrl);
            audioRef.current = audio;
            audio.ontimeupdate = () => {
              if (speechEpoch.current !== epoch || !isPlaybackOwner(owner) || audioRef.current !== audio) return;
              // `duration` is NaN until metadata loads, and Infinity for a
              // stream. Both are "not measured", not zero.
              const d = audio.duration;
              if (Number.isFinite(d) && d > 0) {
                setSpeechProgress(Math.max(0, Math.min(1, audio.currentTime / d)));
              }
            };
            audio.onended = () => {
              if (speechEpoch.current !== epoch || !isPlaybackOwner(owner) || audioRef.current !== audio) return;
              audio.ontimeupdate = null;
              audio.onended = null;
              audio.onerror = null;
              audioRef.current = null;
              setSpeaking(false);
              setSpokenText('');
              setSpeechProgress(null);
              try { URL.revokeObjectURL(audioUrl); } catch { /* ignore */ }
              releasePlayback(owner);
              publishSpeech(SILENT);
            };
            audio.onerror = () => { if (speechEpoch.current !== epoch || !isPlaybackOwner(owner) || audioRef.current !== audio) return; stopCloudAudio(); setSpeaking(false); speakWebSpeech(t, epoch, owner); };
            setSpeaking(true);
            setSpokenText(t);
            setSpeechProgress(null);
            void audio.play().catch(() => { if (speechEpoch.current !== epoch || !isPlaybackOwner(owner) || audioRef.current !== audio) return; stopCloudAudio(); setSpeaking(false); speakWebSpeech(t, epoch, owner); });
          } catch {
            if (audioRef.current) stopCloudAudio();
            else if (url) { try { URL.revokeObjectURL(url); } catch { /* ignore */ } }
            if (speechEpoch.current === epoch && isPlaybackOwner(owner)) speakWebSpeech(t, epoch, owner);
          }
        })
        .catch(() => { if (speechEpoch.current === epoch && isPlaybackOwner(owner)) speakWebSpeech(t, epoch, owner); });
    });
  }, [speakWebSpeech, stopCloudAudio, cancelSpeak, invalidatePlayback]);

  /**
   * Tell the rest of the app what is being said (§7 lip sync, everywhere).
   *
   * Before this, speech was component state: `AICore` could animate its head
   * because it owned the hook, and `PresenceAnywhere` — the presence on every
   * other page in the platform — could not, so its mouth was painted shut for
   * the life of the component while the assistant talked. See `hub/speechBus`.
   *
   * It publishes `spokenText`, which is the string the ENGINE was given —
   * `speak` flattens Markdown through `speechText` first. The mouth is driven
   * by a character index into that string, so publishing the raw Markdown
   * would index a different string from the one being spoken and land the
   * mouth on the wrong character for the whole reply.
   *
   * It publishes `speechProgress` verbatim, null included. Null means nobody
   * measured it and `mouthFor` holds a steady shape; substituting zero here
   * would pin every head in the app to the first character of the utterance.
   */
  useEffect(() => {
    if (isPlaybackOwner(playbackOwnerRef.current!)) {
      publishSpeech({ utterance: spokenText, progress: speechProgress, speaking });
    }
  }, [speaking, spokenText, speechProgress]);

  // A component that unmounts mid-utterance cancels synthesis below. Without
  // this the bus would hold that frame forever and every head in the app would
  // keep an open mouth over an utterance nobody can hear.
  useEffect(() => () => {
    if (isPlaybackOwner(playbackOwnerRef.current!)) publishSpeech(SILENT);
  }, []);

  // Cancel any in-flight speech/recognition on unmount.
  useEffect(() => () => {
    const owner = playbackOwnerRef.current!;
    const wasOwner = isPlaybackOwner(owner);
    invalidatePlayback(wasOwner, wasOwner);
    const recognition = recRef.current;
    recRef.current = null;
    try { recognition?.abort(); } catch { /* ignore */ }
    releaseMicrophone();
    if (wasOwner) publishSpeech(SILENT);
  }, [invalidatePlayback, releaseMicrophone]);

  // The head on every page reads this bus. Keeping it here, next to the state it mirrors, is the
  // only place where "the microphone is capturing" is known.
  useEffect(() => {
    publishMic(listening);
    return () => publishMic(false);
  }, [listening]);

  return {
    supported: sttSupported || ttsSupported,
    sttSupported,
    ttsSupported,
    listening,
    speaking,
    transcript,
    startListening,
    stopListening,
    speak,
    cancelSpeak,
    spokenText,
    speechProgress,
    microphoneStatus,
  };
}

export default useVoice;
