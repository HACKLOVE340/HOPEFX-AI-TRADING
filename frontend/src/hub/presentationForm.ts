export type PresentationForm = 'robot' | 'human' | 'neutral';

export const PRESENTATION_FORMS: readonly PresentationForm[] = ['robot', 'human', 'neutral'];

export const PRESENTATION_FORM_LABEL: Record<PresentationForm, string> = {
  robot: 'Robot operator',
  human: 'Human guide',
  neutral: 'Neutral text',
};

const KEY = 'hopefx-ai-core-presentation-form';

export function readPresentationForm(): PresentationForm {
  if (typeof window === 'undefined') return 'robot';
  try {
    const value = window.localStorage.getItem(KEY);
    return value === 'human' || value === 'neutral' ? value : 'robot';
  } catch {
    return 'robot';
  }
}

export function writePresentationForm(value: PresentationForm): void {
  try {
    window.localStorage.setItem(KEY, value);
  } catch {
    // Preferences are optional. The live AI Core still works when storage is unavailable.
  }
}

export function registerFor(form: PresentationForm): string {
  if (form === 'human') return 'Plain-language guide';
  if (form === 'neutral') return 'Text-first explanation';
  return 'Evidence-first operator';
}
