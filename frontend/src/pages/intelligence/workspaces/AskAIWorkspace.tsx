/**
 * Ask AI — the console's conversational surface.
 *
 * The route badge states which model route would answer before a question is
 * asked, and the intro tells the operator what this surface will and will not
 * do: model output is identified as model output, and a measurement the
 * platform does not have stays unavailable instead of being guessed.
 */
import React from 'react';
import AIChat from '../../../components/ai/AIChat';
import ModelRouteBadge from '../../../components/ai/ModelRouteBadge';
import { label, panel } from '../console';

const AskAIWorkspace: React.FC = () => (
  <section style={{ ...panel, padding: 16 }}>
    <div style={label}>Console</div>
    <h2 style={{ margin: '5px 0 8px', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>Ask the AI — answers are model output, never a measurement</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, marginTop: 0, maxWidth: 760 }}>
      The route badge below says which model would answer and whether it is reachable. Anything the assistant quotes from the
      platform arrives with its source; anything the platform has not measured stays unavailable rather than being estimated.
    </p>
    <ModelRouteBadge />
    <AIChat
      sessionId="command-center"
      intro="Ask about the platform or its available evidence. A model response is identified; unavailable measurements stay unavailable."
      placeholder="Ask the AI Command Center…"
    />
  </section>
);

export default AskAIWorkspace;
