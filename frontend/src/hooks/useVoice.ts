/**
 * useVoice — browser-native speech-to-text where available, with an explicit
 * MediaRecorder/cloud-STT fallback for mobile browsers that lack Web Speech;
 * read-out uses OS speech or the configured cloud TTS provider. Cloud recording
 * starts only after a microphone action and the transcript is reviewed in chat.
 *
 * Degrades gracefully: if neither browser speech nor configured cloud STT is
 * available (or in tests/SSR), dictation is unavailable and methods remain safe.
 *
 * Used by:
 *   - AIChat (talk + listen) — all users
 *   - voice alerts (read-out)  — all users
 *   - voice trading commands   — superadmin only (gated by the caller)
 */
import { readVoicePreferences } from '../hub/voicePrefs';
import { useCallback, useEffect, useRef, useState } from 'react';
import { voiceApi } from './useApi';
import { publishSpeech, SILENT } from '../hub/speechBus';
import { attachVoiceLevel, detachVoiceLevel } from '../hub/voiceLevel';
import { markReplyAudioEnd, markReplyAudioStart, markUserSpeechEnd } from '../hub/turnRecorder';
import { claimVoicePlayback, interruptVoicePlayback, stopVoicePlayback, type VoicePlaybackLease } from '../hub/voicePlayback';
import { pronounce } from '../hub/pronunciation';

// ── Cloud TTS availability (cached once per page load) ────────────────────────
// The backend /api/voice/* routes provide higher-quality cloud TTS/STT when a
// provider key is configured. We probe once; on any failure (no key → 503, or
// no network) we cache "unavailable" and every caller falls back to Web Speech.
let _cloudTtsProbe: Promise<boolean> | null = null;
const MAX_CLOUD_AUDIO_BYTES = 10 * 1024 * 1024;
const MAX_CLOUD_RECORDING_MS = 30_000;
/** Web Speech that has not fired `onstart` by then is reported as not started. */
export const BROWSER_SPEECH_START_TIMEOUT_MS = 5_000;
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
  sttMode: 'browser' | 'cloud' | null;
  ttsSupported: boolean;
  listening: boolean;
  transcribing: boolean;
  error: string | null;
  speaking: boolean;
  transcript: string;
  microphoneStatus: string;
  /** Begin dictation. `onFinal` fires with the final transcript when the user stops. */
  startListening: (onFinal?: (text: string) => void) => void;
  stopListening: (discard?: boolean) => void;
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
 * `window.speechSynthesis.speak` while driving the Assistant tab (/ai-workspace?tab=assistant).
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


export function useVoice(
  lang = 'en-US',
  options: { filteredInput?: boolean; surface?: 'chat' | 'presence' } = {},
): UseVoice {
  const filteredInput = options.filteredInput === true;
  // The presence's voice declares itself, so api/voice.py can apply PRESENCE_ROLE.
  const surface = options.surface === 'presence' ? 'presence' : 'chat';
  const browserSttSupported = getRecognitionCtor() !== null;
  const recorderSupported = typeof MediaRecorder !== 'undefined'
    && typeof navigator !== 'undefined'
    && typeof navigator.mediaDevices?.getUserMedia === 'function';
  const [cloudSttAvailable, setCloudSttAvailable] = useState(false);
  const sttMode: UseVoice['sttMode'] = browserSttSupported
    ? 'browser'
    : cloudSttAvailable && recorderSupported ? 'cloud' : null;
  const sttSupported = sttMode !== null;
  const ttsSupported = ttsAvailable();
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [spokenText, setSpokenText] = useState('');
  const [speechProgress, setSpeechProgress] = useState<number | null>(null);
  const [microphoneStatus, setMicrophoneStatus] = useState('');
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const ttsAbortRef = useRef<AbortController | null>(null);
  const playbackOwnerRef = useRef<symbol>(Symbol('useVoice'));
  const recorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const recordingChunksRef = useRef<Blob[]>([]);
  const recordingBytesRef = useRef(0);
  const cancelCloudUploadRef = useRef(false);
  const cloudCaptureIdRef = useRef(0);
  const recordingTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(false);

  useEffect(() => {
    if (browserSttSupported || !recorderSupported) return;
    let active = true;
    void voiceApi.status()
      .then((response) => {
        if (active) setCloudSttAvailable(Boolean(response.data?.stt_available));
      })
      .catch(() => {
        if (active) setCloudSttAvailable(false);
      });
    return () => { active = false; };
  }, [browserSttSupported, recorderSupported]);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const clearRecordingTimer = useCallback(() => {
    if (recordingTimerRef.current !== null && typeof window !== 'undefined') {
      window.clearTimeout(recordingTimerRef.current);
      recordingTimerRef.current = null;
    }
  }, []);

  const releaseMicrophone = useCallback(() => {
    const stream = mediaStreamRef.current;
    mediaStreamRef.current = null;
    stream?.getTracks().forEach((track) => { try { track.stop(); } catch { /* ignore */ } });
  }, []);

  const stopRecorderSafely = useCallback((recorder: MediaRecorder, cancelUpload = false) => {
    clearRecordingTimer();
    if (cancelUpload) cancelCloudUploadRef.current = true;
    try {
      if (recorder.state !== 'inactive') recorder.stop();
    } catch {
      cancelCloudUploadRef.current = true;
      cloudCaptureIdRef.current += 1;
      if (recorderRef.current === recorder) recorderRef.current = null;
      recordingChunksRef.current = [];
      recordingBytesRef.current = 0;
      releaseMicrophone();
      if (mountedRef.current) {
        setListening(false);
        setVoiceError('Recording could not stop cleanly. Please try again or type your message.');
      }
    }
  }, [clearRecordingTimer, releaseMicrophone]);

  const startCloudRecording = useCallback((onFinal?: (text: string) => void) => {
    const captureId = ++cloudCaptureIdRef.current;
    cancelCloudUploadRef.current = false;
    setTranscript('');
    setVoiceError(null);
    setListening(true);
    const reportCaptureError = (error: unknown) => {
      if (captureId !== cloudCaptureIdRef.current) return;
      cancelCloudUploadRef.current = true;
      clearRecordingTimer();
      const recorder = recorderRef.current;
      if (recorder) {
        if (recorderRef.current === recorder) recorderRef.current = null;
        try { if (recorder.state !== 'inactive') recorder.stop(); } catch { /* ignore */ }
      }
      recordingChunksRef.current = [];
      recordingBytesRef.current = 0;
      releaseMicrophone();
      if (mountedRef.current) {
        setListening(false);
        const denied = error instanceof DOMException && error.name === 'NotAllowedError';
        setVoiceError(denied
          ? 'Microphone access was denied. Allow microphone access or type your message.'
          : 'The microphone is unavailable. Check browser permissions or type your message.');
      }
    };
    let mediaRequest: Promise<MediaStream>;
    try {
      mediaRequest = navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (error) {
      reportCaptureError(error);
      return;
    }
    void mediaRequest.then((stream) => {
      if (!mountedRef.current || cancelCloudUploadRef.current || captureId !== cloudCaptureIdRef.current) {
        stream.getTracks().forEach((track) => { try { track.stop(); } catch { /* ignore */ } });
        return;
      }
      mediaStreamRef.current = stream;

      const mimeCandidates = [
        'audio/webm;codecs=opus',
        'audio/mp4',
        'audio/webm',
        'audio/ogg;codecs=opus',
      ];
      const mimeType = typeof MediaRecorder.isTypeSupported === 'function'
        ? mimeCandidates.find((candidate) => MediaRecorder.isTypeSupported(candidate))
        : undefined;
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      recorderRef.current = recorder;
      recordingChunksRef.current = [];
      recordingBytesRef.current = 0;
      recorder.ondataavailable = (event) => {
        if (captureId !== cloudCaptureIdRef.current || event.data.size === 0 || cancelCloudUploadRef.current) return;
        const nextSize = recordingBytesRef.current + event.data.size;
        if (nextSize > MAX_CLOUD_AUDIO_BYTES) {
          setVoiceError('That recording is too large. Keep voice messages under 10 MB and 30 seconds.');
          stopRecorderSafely(recorder, true);
          return;
        }
        recordingBytesRef.current = nextSize;
        recordingChunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        if (captureId !== cloudCaptureIdRef.current) return;
        setVoiceError('Audio capture failed. Check microphone access and try again.');
        stopRecorderSafely(recorder, true);
      };
      recorder.onstop = async () => {
        if (captureId !== cloudCaptureIdRef.current) return;
        clearRecordingTimer();
        const chunks = recordingChunksRef.current;
        recordingChunksRef.current = [];
        recordingBytesRef.current = 0;
        if (recorderRef.current === recorder) recorderRef.current = null;
        releaseMicrophone();
        if (!mountedRef.current) return;
        setListening(false);
        if (cancelCloudUploadRef.current) return;

        const actualMimeType = recorder.mimeType || chunks[0]?.type || 'audio/webm';
        const audio = new Blob(chunks, { type: actualMimeType });
        if (!audio.size) {
          setVoiceError('No audio was captured. Please try again or type your message.');
          return;
        }
        if (audio.size > MAX_CLOUD_AUDIO_BYTES) {
          setVoiceError('That recording is too large. Keep voice messages under 10 MB and 30 seconds.');
          return;
        }

        const extension = actualMimeType.includes('mp4') || actualMimeType.includes('m4a')
          ? 'mp4'
          : actualMimeType.includes('ogg') ? 'ogg' : 'webm';
        setTranscribing(true);
        try {
          const response = await voiceApi.stt(audio, `voice-message.${extension}`, surface);
          if (!mountedRef.current) return;
          const text = String(response.data?.text ?? '').trim();
          setTranscript(text);
          if (!text) {
            setVoiceError('No speech was recognized. Please try again or type your message.');
            return;
          }
          onFinal?.(text);
        } catch {
          if (mountedRef.current) {
            setVoiceError('The recording could not be transcribed. Check your connection and try again.');
          }
        } finally {
          if (mountedRef.current) setTranscribing(false);
        }
      };
      recorder.start(250);
      recordingTimerRef.current = window.setTimeout(() => {
        if (captureId === cloudCaptureIdRef.current) stopRecorderSafely(recorder);
      }, MAX_CLOUD_RECORDING_MS);
    }).catch(reportCaptureError);
  }, [clearRecordingTimer, releaseMicrophone, stopRecorderSafely, surface]);

  const stopListening = useCallback((discard = false) => {
    const recognition = recRef.current;
    if (discard && recognition) recRef.current = null;
    try {
      if (discard) recognition?.abort();
      else recognition?.stop();
    } catch { /* ignore */ }
    if (discard && recognition) {
      releaseMicrophone();
      setListening(false);
      if (filteredInput) setMicrophoneStatus('Microphone stopped.');
      return;
    }
    if (filteredInput && recognition) return;
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== 'inactive') {
      cancelCloudUploadRef.current = discard;
      stopRecorderSafely(recorder, discard);
      return;
    }
    cloudCaptureIdRef.current += 1;
    cancelCloudUploadRef.current = true;
    clearRecordingTimer();
    releaseMicrophone();
    setListening(false);
  }, [clearRecordingTimer, filteredInput, releaseMicrophone, stopRecorderSafely]);

  const startListening = useCallback((onFinal?: (text: string) => void) => {
    if (transcribing) return;
    // Barge-in: the user is starting to speak, so the voice stops now.
    interruptVoicePlayback();
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      if (cloudSttAvailable && recorderSupported) void startCloudRecording(onFinal);
      return;
    }
    setTranscript('');
    setVoiceError(null);
    const rec = new Ctor();
    let lastHeard = '';
    let delivered = false;
    let errored = false;

    const deliver = (text: string) => {
      const clean = text.trim();
      if (!clean || delivered || recRef.current !== rec) return;
      delivered = true;
      markUserSpeechEnd();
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
      setVoiceError('Speech recognition failed. Please try again or type your message.');
      if (filteredInput) {
        releaseMicrophone();
        setMicrophoneStatus(event.error === 'not-allowed'
          ? 'Microphone access denied. Allow access or use typed input.'
          : 'Speech recognition failed. Retry or use typed input.');
      }
      setListening(false);
    };
    rec.onend = () => {
      if (recRef.current !== rec) return;
      releaseMicrophone();
      setListening(false);
      if (filteredInput) {
        releaseMicrophone();
        if (!errored) setMicrophoneStatus('Microphone stopped.');
      }
      // Safari/WebKit and some OS speech engines occasionally end a session
      // after producing only an interim hypothesis. Once the recognizer has
      // ended normally there is no later revision coming, so that last heard
      // phrase is the best terminal result. Errors never promote an interim.
      if (!errored && !delivered && lastHeard) deliver(lastHeard);
    };
    recRef.current = rec;
    const start = (audioTrack?: MediaStreamTrack) => {
      if (recRef.current !== rec) return;
      try { rec.start(audioTrack); setListening(true); } catch {
        if (recRef.current === rec) recRef.current = null;
        releaseMicrophone();
        setListening(false);
        setVoiceError('Speech recognition could not start. Please try again or type your message.');
        if (filteredInput) setMicrophoneStatus('Speech input could not start. Retry or use typed input.');
      }
    };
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
      noiseSuppression: true,
      echoCancellation: true,
      autoGainControl: true,
    } }).then((stream) => {
      if (recRef.current !== rec) {
        stream.getTracks().forEach((track) => { try { track.stop(); } catch { /* ignore */ } });
        return;
      }
      mediaStreamRef.current = stream;
      const audioTrack = stream.getAudioTracks()[0];
      if (!audioTrack) {
        recRef.current = null;
        setListening(false);
        setMicrophoneStatus('No live microphone track. Retry or use typed input.');
        releaseMicrophone();
        return;
      }
      const settings = audioTrack.getSettings();
      const setting = (value: boolean | undefined) => value === true ? 'on' : value === false ? 'off' : 'unmeasured';
      setMicrophoneStatus(
        `Microphone: noise suppression ${setting(settings.noiseSuppression)}, echo cancellation ${setting(settings.echoCancellation)}, automatic gain ${setting(settings.autoGainControl)}.`,
      );
      start(audioTrack);
    }).catch((error: unknown) => {
      if (recRef.current !== rec) return;
      recRef.current = null;
      setListening(false);
      setMicrophoneStatus((error as { name?: string }).name === 'NotAllowedError'
        ? 'Microphone access denied. Allow access or use typed input.'
        : 'Microphone unavailable. Retry or use typed input.');
    });
  }, [cloudSttAvailable, filteredInput, lang, recorderSupported, releaseMicrophone, startCloudRecording, transcribing]);

  const stopCloudAudio = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audioRef.current = null;
    detachVoiceLevel();
    try {
      audio.pause();
      if (audio.src) URL.revokeObjectURL(audio.src);
    } catch {
      /* ignore */
    }
  }, []);

  // Called only by the playback coordinator when this hook loses its lease.
  // It never cancels a different owner's speech because the coordinator removes
  // this lease before invoking the callback.
  const cancelOwnedPlayback = useCallback(() => {
    // Barge-in / preemption: cancel the provider request too, so a reply the
    // user interrupted is not synthesised (and billed) after the fact.
    try { ttsAbortRef.current?.abort(); } catch { /* ignore */ }
    ttsAbortRef.current = null;
    stopCloudAudio();
    if (ttsAvailable()) {
      try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
    }
    if (mountedRef.current) {
      setSpeaking(false);
      setSpokenText('');
      setSpeechProgress(null);
    }
    // No publish here: the lease is already gone, and the speech bus goes
    // silent by itself when the lease that published its frame ends (R-91).
  }, [stopCloudAudio]);

  const cancelSpeak = useCallback(() => {
    stopVoicePlayback(playbackOwnerRef.current);
    // The local audio element is ours even if it ended between events. Do not
    // call the browser-wide cancel API unless this hook still owns the lease.
    stopCloudAudio();
  }, [stopCloudAudio]);

  const speakWebSpeech = useCallback((text: string, lease: VoicePlaybackLease) => {
    if (!lease.isCurrent()) return;
    if (!ttsAvailable()) {
      if (lease.isCurrent()) {
        setVoiceError('Speech playback is not available in this browser.');
        setSpeaking(false);
        setSpokenText('');
        setSpeechProgress(null);
        publishSpeech(SILENT, lease);
        lease.release();
      }
      return;
    }

    try {
      // Claiming has already interrupted the previous managed owner. Cancel
      // again here to clear any queued utterance from this browser engine.
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = lang;
      const prefs = readVoicePreferences();
      utterance.rate = prefs.rate;
      utterance.pitch = prefs.pitch;
      if (prefs.voice) {
        const match = window.speechSynthesis.getVoices().find((voice) => voice.name === prefs.voice || voice.lang === prefs.voice);
        if (match) utterance.voice = match;
      }
      utterance.onboundary = (event: SpeechSynthesisEvent) => {
        if (!lease.isCurrent() || text.length === 0 || typeof event.charIndex !== 'number') return;
        const progress = Math.max(0, Math.min(1, event.charIndex / text.length));
        setSpeechProgress(progress);
        publishSpeech({ utterance: text, progress, speaking: true }, lease);
      };
      const finish = () => {
        if (!lease.isCurrent()) return;
        setSpeaking(false);
        setSpokenText('');
        setSpeechProgress(null);
        publishSpeech(SILENT, lease);
        lease.release();
      };
      // Speaking is a measured event (R-45): it begins when the browser says the
      // utterance started, not when it was handed over. On iPad, Safari can
      // accept an utterance and never start it, and the presence then said
      // "Speaking" while nothing was heard (owner report, 2026-12-01).
      let started = false;
      const watchdog = window.setTimeout(() => {
        if (started || !lease.isCurrent()) return;
        setVoiceError('Browser speech did not start.');
        finish();
      }, BROWSER_SPEECH_START_TIMEOUT_MS);
      utterance.onstart = () => {
        if (!lease.isCurrent()) return;
        started = true;
        window.clearTimeout(watchdog);
        markReplyAudioStart();
        setSpeaking(true);
        setSpokenText(text);
        setSpeechProgress(null);
        publishSpeech({ utterance: text, progress: null, speaking: true }, lease);
      };
      utterance.onend = () => {
        window.clearTimeout(watchdog);
        markReplyAudioEnd();
        finish();
      };
      utterance.onerror = () => {
        window.clearTimeout(watchdog);
        if (!lease.isCurrent()) return;
        setVoiceError('Browser speech playback failed.');
        finish();
      };
      window.speechSynthesis.speak(utterance);
      setVoiceError(null);
    } catch {
      if (!lease.isCurrent()) return;
      setVoiceError('Browser speech playback could not start.');
      setSpeaking(false);
      setSpokenText('');
      setSpeechProgress(null);
      publishSpeech(SILENT, lease);
      lease.release();
    }
  }, [lang]);

  const speak = useCallback((text: string) => {
    // Flattened before it reaches any engine — cloud or Web Speech — because
    // both pronounce Markdown. See `speechText`.
    const spoken = pronounce(speechText(text ?? '').trim());
    if (!spoken) return;

    setVoiceError(null);
    const lease = claimVoicePlayback(playbackOwnerRef.current, cancelOwnedPlayback);
    let fallbackStarted = false;
    let objectUrl: string | null = null;
    const fallBackToBrowser = () => {
      if (!lease.isCurrent() || fallbackStarted) return;
      fallbackStarted = true;
      if (audioRef.current) stopCloudAudio();
      else if (objectUrl) {
        try { URL.revokeObjectURL(objectUrl); } catch { /* ignore */ }
      }
      objectUrl = null;
      speakWebSpeech(spoken, lease);
    };

    // Prefer cloud TTS when configured; every delayed continuation checks that
    // this invocation still owns playback before it can start audible output.
    void cloudTtsAvailable()
      .then((cloud) => {
        if (!lease.isCurrent()) return;
        if (!cloud || typeof Audio === 'undefined') {
          fallBackToBrowser();
          return;
        }
        const controller = new AbortController();
        ttsAbortRef.current = controller;
        return voiceApi.tts(spoken, undefined, { signal: controller.signal, surface }).then((response) => {
          if (!lease.isCurrent()) return;
          try {
            objectUrl = URL.createObjectURL(response.data as Blob);
            const audio = new Audio(objectUrl);
            audioRef.current = audio;
            // Measure the voice while it plays (ADR 0050): the presence core
            // tracks the level the operator actually hears. Attaching can
            // fail on browsers without the audio API; it then measures
            // nothing and playback is untouched.
            attachVoiceLevel(audio);
            audio.ontimeupdate = () => {
              if (!lease.isCurrent()) return;
              const duration = audio.duration;
              if (Number.isFinite(duration) && duration > 0) {
                const progress = Math.max(0, Math.min(1, audio.currentTime / duration));
                setSpeechProgress(progress);
                publishSpeech({ utterance: spoken, progress, speaking: true }, lease);
              }
            };
            audio.onended = () => {
              if (!lease.isCurrent()) return;
              markReplyAudioEnd();
              stopCloudAudio();
              objectUrl = null;
              setSpeaking(false);
              setSpokenText('');
              setSpeechProgress(null);
              publishSpeech(SILENT, lease);
              lease.release();
            };
            audio.onerror = fallBackToBrowser;
            // Speaking starts when sound starts (the element's `playing`
            // event), not when the reply arrived: an autoplay refusal or a
            // slow decode must not show a talking face over silence.
            audio.onplaying = () => {
              if (!lease.isCurrent()) return;
              markReplyAudioStart();
              setSpeaking(true);
              setSpokenText(spoken);
              setSpeechProgress(null);
              publishSpeech({ utterance: spoken, progress: null, speaking: true }, lease);
            };
            void audio.play().catch(fallBackToBrowser);
          } catch {
            fallBackToBrowser();
          }
        });
      })
      .catch(fallBackToBrowser);
  }, [cancelOwnedPlayback, speakWebSpeech, stopCloudAudio, surface]);

  // Cancel any in-flight speech/recognition on unmount. Do not upload a partial
  // recording after navigation; always release the microphone tracks.
  useEffect(() => () => {
    cloudCaptureIdRef.current += 1;
    cancelCloudUploadRef.current = true;
    clearRecordingTimer();
    try { recorderRef.current?.stop(); } catch { /* ignore */ }
    recordingChunksRef.current = [];
    recordingBytesRef.current = 0;
    releaseMicrophone();
    try { recRef.current?.abort(); } catch { /* ignore */ }
    stopVoicePlayback(playbackOwnerRef.current);
    stopCloudAudio();
  }, [clearRecordingTimer, releaseMicrophone, stopCloudAudio]);

  return {
    supported: sttSupported || ttsSupported,
    sttSupported,
    sttMode,
    ttsSupported,
    listening,
    transcribing,
    error: voiceError,
    speaking,
    transcript,
    microphoneStatus,
    startListening,
    stopListening,
    speak,
    cancelSpeak,
    spokenText,
    speechProgress,
  };
}

export default useVoice;
