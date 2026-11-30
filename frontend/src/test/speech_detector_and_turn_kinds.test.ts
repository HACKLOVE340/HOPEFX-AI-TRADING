import { describe, it, expect, beforeEach } from 'vitest';
import { EnergyVad, type SpeechDetector } from '../hub/vad';
import {
  exportTurns, markBackchannel, markBargeIn, markPresenceStopped, markReplyAudioStart, markUserSpeechEnd, resetTurns,
} from '../hub/turnRecorder';

beforeEach(() => resetTurns());

const loud = new Float32Array(256).fill(0.5);
const quiet = new Float32Array(256);

describe('SpeechDetector', () => {
  it('the energy detector implements it over audio frames', () => {
    const d: SpeechDetector = new EnergyVad();
    expect(d.name).toBe('energy');
    expect(d.push(quiet, 0)).toBe(0);
    expect(d.push(loud, 100)).toBe(0);
    expect(d.push(loud, 400)).toBe(300);
    expect(d.push(quiet, 500)).toBe(0);
  });
});

describe('recorded turns carry a kind', () => {
  it('a reply after the user ends is a turn', () => {
    markUserSpeechEnd(100);
    markReplyAudioStart(400);
    expect(exportTurns()[0]!.kind).toBe('turn');
  });

  it('a reply that starts before the user ended is an overlap', () => {
    markUserSpeechEnd(500);
    markReplyAudioStart(450);
    expect(exportTurns()[0]!.kind).toBe('overlap');
  });

  it('a barge-in that stopped the reply makes it an interruption', () => {
    markUserSpeechEnd(0);
    markReplyAudioStart(300);
    markBargeIn('vad');
    markPresenceStopped();
    expect(exportTurns()[0]!.kind).toBe('interruption');
  });

  it('speech held as a backchannel is its own row, not a turn without a reply', () => {
    markUserSpeechEnd(0);
    markReplyAudioStart(300);
    markBackchannel(900, 250);
    const rows = exportTurns();
    expect(rows.map((r) => r.kind)).toEqual(['turn', 'backchannel']);
    expect(rows[1]).toMatchObject({ user_end_ms: 900, reply_start_ms: null, speech_ms: 250 });
  });
});
