/**
 * AI Assistant — one conversational AI Hub surface, backed by AI Core.
 *
 * Wraps the shared <AIChat> core (POST /api/chat). The answering model is the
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
import AISurfaceBanner from '../components/ai/AISurfaceBanner';
import { useStore } from '../store';
import type { HubChatContext } from '../hub/chatContext';

/** Time-of-day greeting — the assistant knows who it is talking to. */
function greetingFor(hour: number): string {
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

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
  const user = useStore((s) => s.user);
  const identity = user
    ? `${greetingFor(new Date().getHours())}, ${user.username || user.email} — signed in as ${String(user.role).replace(/_/g, ' ')}.`
    : null;
  // The model is told who it is speaking to, with the role it must respect.
  // The role is already enforced server-side; this makes the conversation
  // itself role-aware (the assistant answers a trader differently from a
  // superadmin) instead of role-blind until a permission is refused.
  const intro = user
    ? `${INTRO}\n\nYou are speaking with **${user.username || user.email}**, platform role **${String(user.role).replace(/_/g, ' ')}**. Address them by name when it is natural, and scope what you offer to what their role can actually do — never suggest an action their role cannot take without saying so.`
    : INTRO;

  return (
    <PageShell title="AI Assistant" width="standard" related={[
          { to: '/intelligence', label: 'AI intelligence', hint: 'What the model knows', icon: Sparkles },
          { to: '/ai-strategy', label: 'AI strategy', hint: 'Generate a strategy', icon: Cpu },
          { to: '/signals', label: 'Signal feed', hint: 'Live model output', icon: Radar },
          { to: '/docs', label: 'Documentation', hint: 'How the platform works', icon: BookOpen },
        ]}>
      <AISurfaceBanner
        surface="AI Assistant"
        purpose="Conversational AI — answered by the model route shown beside this banner, or told plainly when no model can answer."
      />
      <div style={{ padding: '16px 20px 12px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Brain size={20} strokeWidth={1.75} aria-hidden />
        <div>
          <h2 style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>AI Assistant</h2>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Conversational AI Hub interface — backed by AI Core with specialist trading intelligence</div>
          {identity && <div role="status" style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)', fontWeight: 600, marginTop: 2 }}>{identity}</div>}
          {/* the measured route badge lives in the AI banner above — one
              authoritative copy, not two adjacent ones saying the same thing */}
        </div>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        <AIChat sessionId="assistant" hubContext={hubContext} intro={intro} suggestions={SUGGESTIONS} placeholder="Ask anything — general questions, platform, account, markets, code…" />
      </div>


    </PageShell>
  );
};

export default AIAssistant;
