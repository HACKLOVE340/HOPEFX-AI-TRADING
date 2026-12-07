/**
 * Admin Assistant — the superadmin's ONE conversation page (owner 2026-12-07:
 * one assistant page per role).
 *
 * Until now this conversation was a tab inside Master Control, and four
 * other surfaces each held a chat of their own. The superadmin assistant's
 * capabilities live in `superadmin/AIAssistantSection.tsx`: the command
 * parser, the read-only lookups, the CONTROL confirmation cards (typed text
 * never fires a control), and the capability dashboards. Here it is mounted
 * whole, so nothing it could do is lost. Master Control's tab now links here.
 *
 * It is not yet on the shared chat core (`components/chat/core/`), because
 * the core refuses the `superadmin` profile until a superadmin backend exists.
 * That gap is listed in docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md. It does
 * share the core's saved-history reader (`serverHistory.ts`) and conversation
 * list: the conversation is read from the server, so it survives a reload.
 */
import React, { Suspense, lazy } from 'react';
import { Bot, Cpu, Gauge, ShieldCheck } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';

const AIAssistantSection = lazy(() => import('./superadmin/AIAssistantSection'));

const AdminAssistant: React.FC = () => (
  <PageShell
    title="Admin Assistant"
    subtitle="Ask about the platform, look things up, and propose controls. A control runs only after you confirm it on its card."
    width="wide"
    related={[
      { to: '/ai-core', label: 'AI Core', hint: 'Models, routing and spend', icon: Cpu },
      { to: '/master-control', label: 'Master Control', hint: 'The control plane', icon: Gauge },
      { to: '/reliability', label: 'Reliability', hint: 'What is degraded', icon: ShieldCheck },
      { to: '/audit', label: 'Audit', hint: 'Who did what', icon: Bot },
    ]}
  >
    <Suspense fallback={<div role="status">Loading the assistant…</div>}>
      <AIAssistantSection />
    </Suspense>
  </PageShell>
);

export default AdminAssistant;
