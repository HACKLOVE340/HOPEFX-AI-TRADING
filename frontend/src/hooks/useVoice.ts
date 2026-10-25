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
import { publishSpeech } from '../hub/speechBus';
import { pronounce } from '../hub/pronunciation';

// ── Cloud TTS availability (cached once per page load) ────────────────────────
// The backend /api/voice/* routes provide higher-quality cloud TTS/STT when a
// provider key is configured. We probe once; on any failure (no key → 503, or
// no network) we cache "unavailable" and every caller falls back to Web Speech.
let _cloudTtsProbe: Promise<boolean> | null = null;
const MAX_CLOUD_AUDIO_BYTES = 10 * 1024 * 1024;
const MAX_CLOUD_RECORDING_MS = 30_000;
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
  start(): void;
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
  /** Begin dictation. `onFinal` fires with the final transcript when the user stops. */
  startListening: (onFinal?: (text: string) => void) => void;
  stopListening: () => void;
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


export function useVoice(lang = 'en-US'): UseVoice {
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
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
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
          const response = await voiceApi.stt(audio, `voice-message.${extension}`);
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
  }, [clearRecordingTimer, releaseMicrophone, stopRecorderSafely]);

  const stopListening = useCallback(() => {
    try { recRef.current?.stop(); } catch { /* ignore */ }
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== 'inactive') {
      cancelCloudUploadRef.current = false;
      stopRecorderSafely(recorder);
      return;
    }
    cloudCaptureIdRef.current += 1;
    cancelCloudUploadRef.current = true;
    clearRecordingTimer();
    releaseMicrophone();
    setListening(false);
  }, [clearRecordingTimer, releaseMicrophone, stopRecorderSafely]);

  const startListening = useCallback((onFinal?: (text: string) => void) => {
    if (transcribing) return;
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
    rec.onerror = () => {
      if (recRef.current !== rec) return;
      errored = true;
      setVoiceError('Speech recognition failed. Please try again or type your message.');
      setListening(false);
    };
    rec.onend = () => {
      if (recRef.current !== rec) return;
      setListening(false);
      // Safari/WebKit and some OS speech engines occasionally end a session
      // after producing only an interim hypothesis. Once the recognizer has
      // ended normally there is no later revision coming, so that last heard
      // phrase is the best terminal result. Errors never promote an interim.
      if (!errored && !delivered && lastHeard) deliver(lastHeard);
    };
    recRef.current = rec;
    try { rec.start(); setListening(true); } catch {
      if (recRef.current === rec) recRef.current = null;
      setListening(false);
      setVoiceError('Speech recognition could not start. Please try again or type your message.');
    }
  }, [cloudSttAvailable, lang, recorderSupported, startCloudRecording, transcribing]);

  const stopCloudAudio = useCallback(() => {
    const a = audioRef.current;
    if (a) {
      try { a.pause(); if (a.src) URL.revokeObjectURL(a.src); } catch { /* ignore */ }
      audioRef.current = null;
    }
  }, []);

  const cancelSpeak = useCallback(() => {
    stopCloudAudio();
    if (ttsAvailable()) { try { window.speechSynthesis.cancel(); } catch { /* ignore */ } }
    setSpeaking(false);
    // Cleared together. A stale utterance with a live progress figure would
    // leave a highlight burning on a panel nobody is talking about.
    setSpokenText('');
    setSpeechProgress(null);
  }, [stopCloudAudio]);

  const speakWebSpeech = useCallback((t: string) => {
    if (!ttsAvailable()) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(t);
      u.lang = lang;
      // The operator's bounded speech settings (hub/voicePrefs.ts). Defaults are
      // 1.0 and 1.0, so an operator who has not chosen anything hears what they
      // always heard. A named voice is used only when this browser has it.
      const prefs = readVoicePreferences();
      u.rate = prefs.rate;
      u.pitch = prefs.pitch;
      if (prefs.voice) {
        const match = window.speechSynthesis.getVoices().find((v) => v.name === prefs.voice || v.lang === prefs.voice);
        if (match) u.voice = match;
      }
      // A real measurement from the engine, not a timer. Not every browser
      // emits it (Firefox historically did not), and where it does not,
      // progress stays null and the caller falls back to a whole-utterance
      // highlight rather than a drifting one.
      u.onboundary = (e: SpeechSynthesisEvent) => {
        if (t.length > 0 && typeof e.charIndex === 'number') {
          setSpeechProgress(Math.max(0, Math.min(1, e.charIndex / t.length)));
        }
      };
      u.onend = () => { setSpeaking(false); setSpokenText(''); setSpeechProgress(null); };
      u.onerror = () => { setSpeaking(false); setSpokenText(''); setSpeechProgress(null); };
      window.speechSynthesis.speak(u);
      setSpeaking(true);
      setSpokenText(t);
      setSpeechProgress(null);
    } catch {
      setSpeaking(false);
      setSpokenText('');
      setSpeechProgress(null);
    }
  }, [lang]);

  const speak = useCallback((text: string) => {
    // Flattened before it reaches any engine — cloud or Web Speech — because
    // both pronounce Markdown. See `speechText`.
    const t = pronounce(speechText(text ?? '').trim());
    if (!t) return;
    // Prefer cloud TTS when configured; fall back to Web Speech on any failure.
    void cloudTtsAvailable().then((cloud) => {
      if (!cloud || typeof Audio === 'undefined') { speakWebSpeech(t); return; }
      voiceApi
        .tts(t)
        .then((res) => {
          try {
            stopCloudAudio();
            if (ttsAvailable()) window.speechSynthesis.cancel();
            const url = URL.createObjectURL(res.data as Blob);
            const audio = new Audio(url);
            audioRef.current = audio;
            audio.ontimeupdate = () => {
              // `duration` is NaN until metadata loads, and Infinity for a
              // stream. Both are "not measured", not zero.
              const d = audio.duration;
              if (Number.isFinite(d) && d > 0) {
                setSpeechProgress(Math.max(0, Math.min(1, audio.currentTime / d)));
              }
            };
            audio.onended = () => {
              setSpeaking(false);
              setSpokenText('');
              setSpeechProgress(null);
              try { URL.revokeObjectURL(url); } catch { /* ignore */ }
            };
            audio.onerror = () => { setSpeaking(false); speakWebSpeech(t); };
            setSpeaking(true);
            setSpokenText(t);
            setSpeechProgress(null);
            void audio.play().catch(() => { setSpeaking(false); speakWebSpeech(t); });
          } catch {
            speakWebSpeech(t);
          }
        })
        .catch(() => speakWebSpeech(t));
    });
  }, [speakWebSpeech, stopCloudAudio]);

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
    publishSpeech({ utterance: spokenText, progress: speechProgress, speaking });
  }, [speaking, spokenText, speechProgress]);

  // A component that unmounts mid-utterance cancels synthesis below. Without
  // this the bus would hold that frame forever and every head in the app would
  // keep an open mouth over an utterance nobody can hear.
  useEffect(() => () => { publishSpeech({ utterance: '', progress: null, speaking: false }); }, []);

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
    const a = audioRef.current;
    if (a) { try { a.pause(); if (a.src) URL.revokeObjectURL(a.src); } catch { /* ignore */ } }
    if (ttsAvailable()) { try { window.speechSynthesis.cancel(); } catch { /* ignore */ } }
  }, [clearRecordingTimer, releaseMicrophone]);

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
    startListening,
    stopListening,
    speak,
    cancelSpeak,
    spokenText,
    speechProgress,
  };
}

export default useVoice;
