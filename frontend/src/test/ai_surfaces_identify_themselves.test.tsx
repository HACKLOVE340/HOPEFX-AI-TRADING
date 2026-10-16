/**
 * Every AI surface says it is an AI surface — owner directive 2026-10-16 #6:
 * "AI pages must be visibly identifiable as AI pages", with a truthful
 * measured route beside the name.
 *
 * This gate reads the pages' source: each one in the AI family must import and
 * mount <AISurfaceBanner>. If a page is added to the family (or the banner is
 * dropped in a refactor), this fails by name instead of the surface quietly
 * losing its identity.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(__dirname, '../..');

/** Every routed AI surface, and the name it must declare. */
const AI_SURFACES: Array<{ file: string; surface: string }> = [
  { file: 'src/pages/AIIntelligence.tsx', surface: 'AI Command Center' },
  { file: 'src/pages/AIAssistant.tsx', surface: 'AI Assistant' },
  { file: 'src/pages/AIStrategyGenerator.tsx', surface: 'AI Strategy Generator' },
  { file: 'src/pages/AIChartDashboard.tsx', surface: 'AI Chart Dashboard' },
  { file: 'src/pages/AICore.tsx', surface: 'AI Core' },
  { file: 'src/pages/AIOperations.tsx', surface: 'AI Operations' },
  { file: 'src/features/chart-bot/components/ChartDashboard.tsx', surface: 'AI Chart Bot' },
];

describe('AI surfaces identify themselves', () => {
  for (const { file, surface } of AI_SURFACES) {
    it(`${file} mounts the AI banner declaring "${surface}"`, () => {
      const source = readFileSync(resolve(root, file), 'utf8');
      expect(source, `${file} must import AISurfaceBanner`).toMatch(/import\s+AISurfaceBanner\s+from/);
      expect(source, `${file} must mount <AISurfaceBanner`).toMatch(/<AISurfaceBanner/);
      expect(source, `${file} must declare the surface name "${surface}"`).toContain(`surface="${surface}"`);
      // the purpose line is required — an unlabeled AI surface is the problem this solves
      expect(source, `${file} must carry a purpose line`).toMatch(/purpose="[^"]{20,}"/);
    });
  }

  it('the banner itself carries the measured model route, not a static claim', () => {
    const banner = readFileSync(resolve(root, 'src/components/ai/AISurfaceBanner.tsx'), 'utf8');
    expect(banner).toMatch(/import\s+ModelRouteBadge\s+from/);
    expect(banner).toMatch(/<ModelRouteBadge\s*\/>/);
    // and it must not hardcode a provider claim
    for (const claim of ['OpenAI', 'Anthropic', 'Claude', 'GPT-4', 'llama']) {
      expect(banner, `the banner must not hardcode "${claim}"`).not.toContain(claim);
    }
  });
});
