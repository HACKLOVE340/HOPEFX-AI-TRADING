import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const root = resolve(__dirname, '../../../');
// These assertions cover prose, so line wrapping, indentation, and comment
// continuation markers are not part of the contract.
const read = (relativePath: string) =>
  readFileSync(resolve(root, relativePath), 'utf8')
    .replace(/^\s*\*\s?/gm, '')
    .replace(/\s+/g, ' ')
    .trim();

const hierarchyCopyFiles = [
  'ARCHITECTURE.md', 'docs/architecture.md', 'docs/ai/AI_HUB_DECISIONS.md',
  'frontend/src/hub/flag.ts', 'frontend/src/pages/AICore.tsx',
  'frontend/src/pages/AIAssistant.tsx', 'frontend/src/components/ai/PresencePanel.tsx',
  'brain/llm_agent.py',
];

describe('confirmed AI surface hierarchy', () => {
  it('does not describe Core as the primary interface in docs or UI copy', () => {
    // Construct the forbidden phrase so this test's own source cannot satisfy the scan.
    const obsoleteCorePrimaryCopy = ['AI Core', 'is the', 'primary interface'].join(' ');
    for (const file of hierarchyCopyFiles) {
      expect(read(file), file).not.toContain(obsoleteCorePrimaryCopy);
    }
  });

  it('records current routes without treating the retired Hub as a page', () => {
    const architecture = read('ARCHITECTURE.md');
    expect(architecture).toContain('human owner/superadmin');
    expect(architecture).toContain('AI Core');
    expect(architecture).toContain('AI Assistant');
    expect(architecture).toMatch(/ultimate authority/i);
    expect(architecture).toContain('ADR 0073');
    expect(architecture).toMatch(/not be read as a current page/i);
    expect(architecture).toContain('`/admin/assistant`');

    // Preserve the historical decision record, but mark its Hub-as-interface
    // description as superseded by the later accepted navigation decision.
    const hubDecisions = read('docs/ai/AI_HUB_DECISIONS.md');
    expect(hubDecisions).toMatch(/historical decision log[\s\S]*not a current UI specification/i);
    expect(hubDecisions).toContain('ADR 0073');
  });

  it('keeps source copy aligned without changing the interface contract', () => {
    const flag = read('frontend/src/hub/flag.ts');
    const core = read('frontend/src/pages/AICore.tsx');
    const assistant = read('frontend/src/pages/AIAssistant.tsx');
    const prompt = read('brain/llm_agent.py');
    const presence = read('frontend/src/components/ai/PresencePanel.tsx');

    expect(flag).toMatch(/AI Hub is the platform coordinator and primary[\s\S]+interface/i);
    expect(flag).toMatch(/AI Core remains the backend capability\/model\/evidence service/i);
    expect(flag).not.toMatch(/AI Core is the primary interface/i);
    expect(core).toMatch(/AI Hub is the primary interface/i);
    expect(core).toMatch(/AI Core remains the backend capability\/model\/evidence service/i);
    // The owner's decision is recorded on the page (it was reworded in ee4b3c1;
    // this asserts the decision record that replaced the old phrase).
    expect(core).toMatch(/Owner decision 2026-10-18/i);
    expect(assistant).toMatch(/one conversational assistant, backed by AI Core/i);
    expect(assistant).not.toMatch(/General AI Core assistant/i);
    expect(prompt).toMatch(/AI Assistant: a general-purpose intelligence interface/i);
    expect(prompt).toMatch(/presented on the AI Assistant page and backed by AI Core/i);
    expect(prompt).toMatch(/never direct a user to it/i);
    expect(presence).toMatch(/Hub presence is hosted as a tab on the existing AI Core route/i);

    const routes = read('frontend/src/App.tsx');
    expect(routes).toContain('path="/ai-core"');
    expect(routes).toContain('path="/ai-assistant"');
    expect(routes).toContain('path="/ai-workspace"');
    expect(routes).toContain('path="/ai"');
    // Since 2026-12-07 the assistant is its own page, /assistant, one per role
    // (standard: docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md, Chat). Its gate
    // is on the route; /ai-assistant above is a redirect to it.
    expect(routes).toMatch(/path="\/assistant"[^\n]*<AuthGuard><AssistantForRole \/><\/AuthGuard>/);
    expect(routes).toMatch(/path="\/ai-core"[\s\S]*adminOnly/);
  });
});
