import { describe, expect, it, beforeEach } from 'vitest';
import { readPresentationForm, registerFor, writePresentationForm } from '../hub/presentationForm';

describe('presentation form preference', () => {
  beforeEach(() => window.localStorage.clear());

  it('defaults safely and persists only supported forms', () => {
    expect(readPresentationForm()).toBe('robot');
    writePresentationForm('human');
    expect(readPresentationForm()).toBe('human');
    writePresentationForm('neutral');
    expect(readPresentationForm()).toBe('neutral');
    window.localStorage.setItem('hopefx-ai-core-presentation-form', 'unknown');
    expect(readPresentationForm()).toBe('robot');
  });

  it('maps each form to an explicit register label', () => {
    expect(registerFor('robot')).toMatch(/Evidence-first/);
    expect(registerFor('human')).toMatch(/Plain-language/);
    expect(registerFor('neutral')).toMatch(/Text-first/);
  });
});
