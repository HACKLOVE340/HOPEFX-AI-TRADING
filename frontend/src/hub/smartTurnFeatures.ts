/**
 * Whisper log-mel features for pipecat smart-turn v3.2, in the browser.
 *
 * A port of `ai/evals/smart_turn.py::whisper_log_mel` (which matches
 * transformers' WhisperFeatureExtractor to 1.3e-6): last 8 s at 16 kHz,
 * zero-padded at the start; zero-mean / unit-variance; periodic Hann, n_fft
 * 400, hop 160, reflect padding; Slaney mel 0-8 kHz, 80 bins; log10 clamped
 * to max-8; (x + 4) / 4; the last frame dropped. Output is row-major [80][800].
 * `smart_turn_features_match_numpy.test.ts` holds it to the numpy reference.
 */

export const SR = 16000;
export const N_SAMPLES = 8 * SR;
export const N_FFT = 400;
export const HOP = 160;
export const N_MELS = 80;
export const N_FRAMES = N_SAMPLES / HOP;
const N_BINS = N_FFT / 2 + 1;
const BREAK_HZ = 1000;
const BREAK_MEL = 15;
const LOGSTEP = Math.log(6.4) / 27;

export function last8Seconds(x: Float32Array): Float32Array {
  if (x.length >= N_SAMPLES) return x.slice(x.length - N_SAMPLES);
  const out = new Float32Array(N_SAMPLES);
  out.set(x, N_SAMPLES - x.length);
  return out;
}

const hzToMel = (f: number) => (f >= BREAK_HZ ? BREAK_MEL + Math.log(f / BREAK_HZ) / LOGSTEP : f / (200 / 3));
const melToHz = (m: number) => (m >= BREAK_MEL ? BREAK_HZ * Math.exp(LOGSTEP * (m - BREAK_MEL)) : m * (200 / 3));

let filters: Float64Array[] | null = null;
function melFilters(): Float64Array[] {
  if (filters) return filters;
  const fft = Array.from({ length: N_BINS }, (_, k) => (k * (SR / 2)) / (N_BINS - 1));
  const lo = hzToMel(0);
  const hi = hzToMel(SR / 2);
  const hz = Array.from({ length: N_MELS + 2 }, (_, i) => melToHz(lo + ((hi - lo) * i) / (N_MELS + 1)));
  filters = Array.from({ length: N_MELS }, (_, m) => {
    const row = new Float64Array(N_BINS);
    const enorm = 2 / (hz[m + 2]! - hz[m]!);
    for (let k = 0; k < N_BINS; k += 1) {
      const lower = (fft[k]! - hz[m]!) / (hz[m + 1]! - hz[m]!);
      const upper = (hz[m + 2]! - fft[k]!) / (hz[m + 2]! - hz[m + 1]!);
      row[k] = Math.max(0, Math.min(lower, upper)) * enorm;
    }
    return row;
  });
  return filters;
}

let tables: { cos: Float64Array; sin: Float64Array; win: Float64Array } | null = null;
function dftTables() {
  if (tables) return tables;
  const cos = new Float64Array(N_BINS * N_FFT);
  const sin = new Float64Array(N_BINS * N_FFT);
  for (let k = 0; k < N_BINS; k += 1) {
    for (let n = 0; n < N_FFT; n += 1) {
      const a = (-2 * Math.PI * k * n) / N_FFT;
      cos[k * N_FFT + n] = Math.cos(a);
      sin[k * N_FFT + n] = Math.sin(a);
    }
  }
  const win = new Float64Array(N_FFT);
  for (let n = 0; n < N_FFT; n += 1) win[n] = 0.5 - 0.5 * Math.cos((2 * Math.PI * n) / N_FFT);
  tables = { cos, sin, win };
  return tables;
}

export function whisperLogMel(audio: Float32Array): Float32Array {
  const raw = last8Seconds(audio);
  let mean = 0;
  for (let i = 0; i < raw.length; i += 1) mean += raw[i]!;
  mean /= raw.length;
  let v = 0;
  for (let i = 0; i < raw.length; i += 1) v += (raw[i]! - mean) ** 2;
  const sd = Math.sqrt(v / raw.length + 1e-7);
  const pad = N_FFT / 2;
  const xp = new Float64Array(raw.length + 2 * pad);
  for (let i = 0; i < raw.length; i += 1) xp[i + pad] = (raw[i]! - mean) / sd;
  for (let i = 1; i <= pad; i += 1) {
    xp[pad - i] = xp[pad + i]!;
    xp[pad + raw.length - 1 + i] = xp[pad + raw.length - 1 - i]!;
  }
  const { cos, sin, win } = dftTables();
  const fb = melFilters();
  const out = new Float64Array(N_MELS * N_FRAMES);
  const frame = new Float64Array(N_FFT);
  const power = new Float64Array(N_BINS);
  let maxLog = -Infinity;
  for (let t = 0; t < N_FRAMES; t += 1) {
    const off = t * HOP;
    for (let n = 0; n < N_FFT; n += 1) frame[n] = xp[off + n]! * win[n]!;
    for (let k = 0; k < N_BINS; k += 1) {
      let re = 0;
      let im = 0;
      const base = k * N_FFT;
      for (let n = 0; n < N_FFT; n += 1) {
        re += frame[n]! * cos[base + n]!;
        im += frame[n]! * sin[base + n]!;
      }
      power[k] = re * re + im * im;
    }
    for (let m = 0; m < N_MELS; m += 1) {
      const row = fb[m]!;
      let s = 0;
      for (let k = 0; k < N_BINS; k += 1) s += row[k]! * power[k]!;
      const l = Math.log10(Math.max(s, 1e-10));
      out[m * N_FRAMES + t] = l;
      if (l > maxLog) maxLog = l;
    }
  }
  const res = new Float32Array(out.length);
  for (let i = 0; i < out.length; i += 1) res[i] = (Math.max(out[i]!, maxLog - 8) + 4) / 4;
  return res;
}
