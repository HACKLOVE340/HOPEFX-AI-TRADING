/**
 * AI Assistant — one conversational assistant, backed by AI Core. A trader and
 * user surface at /assistant (the old /ai-assistant redirects there); it is not part of the Super Admin's AI Hub
 * (AI_HUB_DECISIONS D5).
 *
 * Wraps the shared <AIChat> core (POST /api/chat/stream). The conversation is
 * the one saved server-side, so it survives a reload, another device and a
 * reply that finished after the user left; saved conversations can be
 * resumed, renamed and deleted. The answering model is the
 * gateway chain provided by AI Core — a hosted vendor or a local Ollama
 * model, with fall-through — and <ModelRouteBadge> shows which, measured.
 * Images can be attached; with no model able to answer, the platform's own
 * reference answers and says so.
 */
import { PageShell } from '../components/system/PageShell';
import React from 'react';
import { useLocation } from 'react-router-dom';
import {
  Sparkles, Brain, Radar, Cpu,
   BookOpen,
} from 'lucide-react';
import AIChat from '../components/ai/AIChat';
import ModelRouteBadge from '../components/ai/ModelRouteBadge';
import type { HubChatContext } from '../hub/chatContext';

const SUGGESTIONS = [
  'What is my account balance and P&L?',
  'Show me my open positions',
  'What are the latest trade signals?',
  'What economic events are coming up?',
  'Explain how the risk kill-switch works',
  'Which AI model is answering me, and how do I change it?',
  'Help me write, plan, research, or reason through something unrelated to trading',
  'Explain a technical or business topic step by step',
];

const INTRO =
  '**HOPEFX AI Assistant.** Ask me anything: general knowledge, writing, planning, research, ' +
  'software, business, your account, open positions, live signals, markets, risk controls, ' +
  'or how to use any part of the platform. Trading is a specialist domain, not the limit. ' +
  'You can also attach an image with the paperclip, or paste one.';

const AIAssistant: React.FC = () => {
  const location = useLocation();
  const hubContext = (location.state as { hubContext?: HubChatContext } | null)?.hubContext;

  return (
    <PageShell title="AI Assistant" width="standard" related={[
          { to: '/intelligence', label: 'AI intelligence', hint: 'What the model knows', icon: Sparkles },
          { to: '/ai-strategy', label: 'AI strategy', hint: 'Generate a strategy', icon: Cpu },
          { to: '/signals', label: 'Signal feed', hint: 'Live model output', icon: Radar },
          { to: '/docs', label: 'Documentation', hint: 'How the platform works', icon: BookOpen },
        ]}>
      <div style={{ padding: '16px 20px 12px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 'var(--space-10)' }}>
        <Brain size={20} strokeWidth={1.75} aria-hidden />
        <div>
          <h2 style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>AI Assistant</h2>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Conversational assistant — backed by AI Core with specialist trading intelligence</div>
          <ModelRouteBadge />
        </div>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        <AIChat sessionId="assistant" serverHistory hubContext={hubContext} intro={INTRO} suggestions={SUGGESTIONS} placeholder="Ask anything — general questions, platform, account, markets, code…" />
      </div>


    </PageShell>
  );
};

export default AIAssistant;
