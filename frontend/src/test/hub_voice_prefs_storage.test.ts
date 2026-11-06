/**
 * The operator's speech settings survive a reload, and a corrupt entry falls
 * back to the defaults rather than to whatever the parser happened to return.
 * `useVoice` reads these at the moment it speaks, so this is the contract that
 * changes what an alert sounds like.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { VOICE_PREFS_KEY, readVoicePreferences, writeVoicePreferences } from '../hub/voicePrefs';

beforeEach(() => localStorage.clear());

describe('saved speech settings', () => {
  it('reads the defaults when nothing has been saved', () => {
    expect(readVoicePreferences()).toMatchObject({ rate: 1, pitch: 1, voice: '' });
  });

  it('writes the clamped values, so what is read back is what was used', () => {
    const written = writeVoicePreferences({ rate: 9, pitch: 1.2, voice: 'en-GB' });
    expect(written.rate).toBe(2.0);
    expect(written.clamped).toEqual(['rate']);
    expect(readVoicePreferences()).toMatchObject({ rate: 2.0, pitch: 1.2, voice: 'en-GB' });
  });

  it('falls back to the defaults on a corrupt entry, not to a guessed value', () => {
    localStorage.setItem(VOICE_PREFS_KEY, '{not json');
    expect(readVoicePreferences()).toMatchObject({ rate: 1, pitch: 1 });
  });

  it('ignores a stored value of the wrong type', () => {
    localStorage.setItem(VOICE_PREFS_KEY, JSON.stringify({ rate: 'fast', pitch: null }));
    expect(readVoicePreferences()).toMatchObject({ rate: 1, pitch: 1 });
  });
});
