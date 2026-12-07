/**
 * One conversation page per role (owner 2026-12-07).
 *
 * Before this change a trader could talk to the assistant on four surfaces:
 * the /ai-workspace tab, the floating support widget, the Ask AI workspace on
 * /intelligence, and the AI tab of /chat. Each one kept its own history. A
 * superadmin had a fifth surface, inside a Master Control tab. Now there is one
 * page each: /assistant for a trader and /admin/assistant for a superadmin.
 * Every other surface opens one of those two pages.
 *
 * Read from source on purpose. The defect was the NUMBER of conversation UIs,
 * so counting the call sites is the test. Two superadmin surfaces remain
 * outside the count, each named with the reason it is still there: the AI
 * Core Workbench follow-up and the voice presence. The standard lists both as
 * gaps.
 */
import { describe, it, expect } from 'vitest';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

import { NAV_ITEMS, itemVisibleToRole } from '../components/sidebar/navConfig';
import { assistantPathFor } from '../components/ai/AISupportWidget';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p: string) => readFileSync(join(SRC, p), 'utf8');
const APP = read('App.tsx');

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) { if (name !== 'test' && name !== 'node_modules') walk(full, out); }
    else if (/\.(tsx?|jsx?)$/.test(name)) out.push(full);
  }
  return out;
}

/** Files that open a conversation UI: the core's component or hook, or the raw send/stream. */
const conversationFiles = walk(SRC)
  .map((f) => relative(SRC, f).split('\\').join('/'))
  .filter((f) => !f.startsWith('components/chat/core/') && f !== 'hooks/useApi.ts' && f !== 'components/ai/AIChat.tsx')
  .filter((f) => /<AIChat\b|useChatStream\(|aiAssistantApi\.(send|stream)\(/.test(read(f)));

const REMAINING_SUPERADMIN_GAPS: Record<string, string> = {
  'components/ai/GenerationWorkbench.tsx': 'AI Core Workbench follow-up on a generation; the admin page does not yet take a generation id',
  'components/ai/PresencePanel.tsx': 'the voice presence on AI Core, which speaks the answers aloud',
};

describe('one conversation page per role', () => {
  it('the trader has exactly one conversation UI, and it is /assistant', () => {
    const trader = conversationFiles.filter((f) => !(f in REMAINING_SUPERADMIN_GAPS) && !f.startsWith('pages/superadmin/'));
    expect(trader).toEqual(['pages/AIAssistant.tsx']);
  });

  it('the superadmin has exactly one conversation page, plus the named gaps', () => {
    const admin = conversationFiles.filter((f) => f.startsWith('pages/superadmin/') || f in REMAINING_SUPERADMIN_GAPS);
    expect(admin.sort()).toEqual(['components/ai/GenerationWorkbench.tsx', 'components/ai/PresencePanel.tsx', 'pages/superadmin/AIAssistantSection.tsx']);
    expect(read('pages/AdminAssistant.tsx')).toMatch(/<AIAssistantSection\s*\/>/);
  });

  it('each role sees its own assistant in the sidebar, and only its own', () => {
    const rows = (admin: boolean, sa: boolean) => NAV_ITEMS.filter((i) => itemVisibleToRole(i, admin, sa)).map((i) => i.path);
    expect(rows(false, false)).toContain('/assistant');
    expect(rows(false, false)).not.toContain('/admin/assistant');
    expect(rows(true, true)).toContain('/admin/assistant');
    expect(rows(true, true)).not.toContain('/assistant');
  });

  it('routes: both pages exist; old paths and a superadmin on /assistant are redirected', () => {
    expect(APP).toMatch(/path="\/assistant"\s+element=\{wrap\(<AuthGuard><AssistantForRole \/>/);
    expect(APP).toMatch(/path="\/admin\/assistant"\s+element=\{wrap\(superAdminOnly\(<AdminAssistant \/>/);
    expect(APP).toMatch(/path="\/ai-assistant"\s+element=\{<AssistantRedirect \/>/);
    expect(APP).toMatch(/role === 'superadmin'\) return <Navigate to="\/admin\/assistant"/);
    expect(read('pages/AIWorkspace.tsx')).toMatch(/requested === "assistant"\) return <Navigate to="\/assistant"/);
    expect(APP).not.toMatch(/id: 'assistant', label: 'Assistant'/);
  });

  it('every former chat surface now opens the page instead', () => {
    expect(read('components/ai/AISupportWidget.tsx')).not.toMatch(/<AIChat\b/);
    expect(assistantPathFor('superadmin')).toBe('/admin/assistant');
    expect(assistantPathFor('user')).toBe('/assistant');
    expect(read('pages/AIIntelligence.tsx')).toMatch(/<Link to="\/assistant"/);
    expect(read('pages/SuperAdminDashboard.tsx')).toMatch(/<Link to="\/admin\/assistant"/);
    expect(existsSync(join(SRC, 'pages/UnifiedChatPage.tsx'))).toBe(false);
    expect(APP).toMatch(/path="\/chat"\s+element=\{wrap\(<AuthGuard><ChatPage \/>/);
    expect(read('pages/ChatPage.tsx')).not.toMatch(/aiAssistantApi|<AIChat\b/);
  });
});
