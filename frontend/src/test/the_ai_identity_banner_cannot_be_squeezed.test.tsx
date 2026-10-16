/**
 * The AI identity banner cannot be squeezed into a one-word column by its own badge.
 *
 * Measured 2026-10-16 in Chromium on /ai-chart (screenshot:
 * live-evidence/allowlist-ui-proof-XAG-USD.png): the banner's purpose line rendered one
 * word per line in a column about 30px wide, because the model-route badge beside it
 * carried a long "no model can answer" notice and — with `flexShrink: 0` and no bound of
 * its own — took its full intrinsic width, leaving the identity text whatever was left.
 *
 * jsdom computes no layout, so this asserts the component's own contract that makes the
 * crush impossible: the banner may wrap, the identity block has a real flex basis, and the
 * badge's long notice is bounded and wraps. That is the mechanism, checked where it lives.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

// The badge reads the gateway's route; a long "nothing can answer" explanation is
// exactly the input that produced the measured layout, so the test supplies one.
vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: {
    status: () =>
      Promise.resolve({
        data: {
          ready: false,
          detail:
            'Any of these fixes: run a local model with Ollama (set LOCAL_MODEL_AUTOSTART=true and '
            + 'LOCAL_MODEL_NAMES=llama3), or save the egress policy on AI Core so a hosted vendor is allowed.',
        },
      }),
  },
}));

import AISurfaceBanner from '../components/ai/AISurfaceBanner';

describe('the AI identity banner keeps its own text readable', () => {
  it('wraps rather than sacrificing the purpose line, and bounds the badge notice', async () => {
    render(
      <MemoryRouter>
        <AISurfaceBanner surface="AI Chart Bot" purpose="The model annotates the live chart." />
      </MemoryRouter>,
    );

    const region = screen.getByRole('region', { name: /AI surface: AI Chart Bot/ });
    expect(region.style.flexWrap).toBe('wrap');

    const identity = screen.getByText('AI Chart Bot');
    // The identity block declares a basis, so it is never the thing that yields.
    expect(identity.parentElement?.style.flex).toBe('1 1 240px');

    // The notice appears (it was the measured input) and is bounded inside its column.
    const notice = await screen.findByRole('status');
    expect(notice.style.maxWidth).toContain('64ch');
    expect(notice.textContent).toContain('No AI model can answer right now');
  });
});
