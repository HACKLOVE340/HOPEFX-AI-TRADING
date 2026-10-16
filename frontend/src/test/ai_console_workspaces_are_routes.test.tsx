/**
 * THE AI CONSOLE IS ROUTED, NOT CRAMMED — owner directive C/D.
 *
 * The console used to be one 985-line page holding fourteen workspaces as
 * state branches: nothing was linkable, the browser's back button left the
 * console, saved views could only restore a workspace the page already had in
 * memory, and every workspace paid for every other workspace's queries.
 *
 * This file is the contract for the split. It reads the SOURCES (App.tsx, the
 * console core, the route table, the workspace modules) and fails by name when:
 *
 *   - a workspace in the catalogue has no route, or a route has no workspace;
 *   - a workspace module is missing, or the route table never renders it;
 *   - the rail goes back to buttons instead of links (a workspace that is not a
 *     link is not a route, whatever the router says);
 *   - AIIntelligence.tsx grows workspace branches again (the megapage returning
 *     one commit at a time is exactly how this defect arrived the first time);
 *   - the composition root loses its identity banner or its evidence helpers.
 *
 * No backend is needed: this is source truth, and the live behaviour is covered
 * by ai_command_center_operates_live.test.tsx and page_sweep_live.test.tsx.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';

const repoRoot = resolve(__dirname, '../..');
const read = (relative: string) => readFileSync(resolve(repoRoot, relative), 'utf8');

const APP = read('src/App.tsx');
const CORE = read('src/pages/intelligence/console.tsx');
const ROUTES = read('src/pages/intelligence/workspaceRoutes.tsx');
const CHROME = read('src/pages/intelligence/ConsoleChrome.tsx');
const ROOT = read('src/pages/AIIntelligence.tsx');

/** name → module basename, the contract between the catalogue and the files. */
const EXPECTED_WORKSPACES: Array<[string, string, string]> = [
  ['Overview', '', 'OverviewWorkspace'],
  ['Ask AI', '/ask', 'AskAIWorkspace'],
  ['Signals', '/signals', 'SignalsWorkspace'],
  ['Model Health', '/model-health', 'ModelHealthWorkspace'],
  ['Agents & Teams', '/agents', 'AgentsWorkspace'],
  ['Strategy Lab', '/strategy-lab', 'StrategyLabWorkspace'],
  ['Futures & Markets', '/markets', 'MarketsWorkspace'],
  ['Replay & Backtest', '/replay', 'GovernanceWorkspace'],
  ['Visualizations', '/visualizations', 'VisualizationsWorkspace'],
  ['AI Hologram', '/hologram', 'HologramWorkspace'],
  ['Vision Scanner', '/vision', 'VisionWorkspace'],
  ['Risk & Governance', '/risk', 'GovernanceWorkspace'],
  ['Approvals', '/approvals', 'ApprovalsWorkspace'],
  ['Operations', '/operations', 'OperationsWorkspace'],
  ['Capabilities', '/capabilities', 'CapabilitiesWorkspace'],
  ['Tools', '/tools', 'ToolsWorkspace'],
  ['Jobs', '/jobs', 'JobsWorkspace'],
  ['Memory', '/memory', 'MemoryWorkspace'],
  ['Usage', '/usage', 'UsageWorkspace'],
  ['Action lifecycle', '/actions', 'ActionsWorkspace'],
  ['Evals & trust', '/evals', 'EvalsWorkspace'],
];

describe('AI Command Center — the split is real', () => {
  it('declares a literal route for every workspace, and no orphans', () => {
    const declared = [...APP.matchAll(/<Route path="(\/intelligence\/[^"]+)"\s+element=\{<IntelligenceWorkspace workspace="([^"]+)" \/>\} \/>/g)]
      .map((m) => [m[2] ?? '', m[1] ?? ''] as const);
    // the console root is itself a workspace: an index route, not an empty frame
    expect(APP, 'the console root must render the Overview workspace as an index route')
      .toMatch(/<Route index element=\{<IntelligenceWorkspace workspace="Overview" \/>\} \/>/);
    const expected = EXPECTED_WORKSPACES.filter(([, suffix]) => suffix !== '')
      .map(([name, suffix]) => [name, `/intelligence${suffix}`] as const);

    expect(declared.map(([name]) => name).sort()).toEqual(expected.map(([name]) => name).sort());
    for (const [name, path] of expected) {
      expect(declared.find(([candidate]) => candidate === name)?.[1], `${name} must route to ${path}`).toBe(path);
    }
  });

  it('keeps the console catalogue and the route table in step', () => {
    // every catalogue entry names a path that App.tsx actually routes
    const cataloguePaths = [...CORE.matchAll(/name: '([^']+)',\s+path: '([^']+)'/g)]
      .map((m) => [m[1] ?? '', m[2] ?? ''] as const);
    expect(cataloguePaths.length, 'the catalogue must list every workspace').toBe(EXPECTED_WORKSPACES.length);
    for (const [name, path] of cataloguePaths) {
      const expected = EXPECTED_WORKSPACES.find(([candidate]) => candidate === name);
      expect(expected, `catalogue entry "${name}" is not in the contract`).toBeTruthy();
      expect(path, `${name} catalogue path`).toBe(`/intelligence${expected?.[1] ?? ''}`);
      const routed = path === '/intelligence'
        ? APP.includes('<Route path="/intelligence" element={wrap(')
        : new RegExp(`<Route path="${path}"\\s+element=\\{<IntelligenceWorkspace workspace="${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}" />\\} />`).test(APP);
      expect(routed, `${path} must be routed in App.tsx`).toBe(true);
    }
  });

  it('has a real module for every workspace, rendered by the route table', () => {
    for (const [name, , module] of EXPECTED_WORKSPACES) {
      const file = resolve(repoRoot, `src/pages/intelligence/workspaces/${module}.tsx`);
      expect(existsSync(file), `${name} needs src/pages/intelligence/workspaces/${module}.tsx`).toBe(true);
      expect(ROUTES, `the route table must render ${module}`).toMatch(new RegExp(`import ${module}[ ,}]`));
    }
    // and the switch covers every catalogue name
    for (const [name] of EXPECTED_WORKSPACES) {
      expect(ROUTES, `the switch must handle "${name}"`).toContain(`case '${name}':`);
    }
  });

  it('navigates with links, not buttons — a workspace that is not a link is not a route', () => {
    expect(CHROME).toMatch(/import \{[^}]*NavLink[^}]*\} from 'react-router-dom'/);
    expect(CHROME).toMatch(/<nav aria-label="AI Command Center workspaces"/);
    expect(CHROME).toMatch(/<Outlet \/>/);
    // the rail must not offer a button that swaps a workspace in place
    expect(CHROME).not.toMatch(/setWorkspace\(/);
  });

  it('the composition root renders the console and nothing else', () => {
    expect(ROOT).toMatch(/<ConsoleProvider>/);
    expect(ROOT).toMatch(/<ConsoleChrome \/>/);
    expect(ROOT).toMatch(/<AISurfaceBanner/);
    expect(ROOT).toMatch(/surface="AI Command Center"/);
    // workspace branches must not creep back into the megapage
    for (const marker of ['<Overview ', '<StrategyLab ', '<Markets ', 'setSelectedSignal', 'useSessionPriceHistory']) {
      expect(ROOT.includes(marker), `the composition root must not re-grow "${marker}"`).toBe(false);
    }
    // and it must still export the evidence helpers its safety tests import
    expect(ROOT).toMatch(/export \{ applyEvidenceChips, filterSignalsByDirection \} from '\.\/intelligence\/console';/);
  });

  it('keeps console state in ONE provider, mirrored into the URL for deep links', () => {
    expect(CORE).toMatch(/export const ConsoleProvider/);
    expect(CORE).toMatch(/export function useConsole\(\)/);
    // the URL is the deep link: symbol, chips, direction, timeframe, session
    for (const param of ['symbol', 'chips', 'direction', 'timeframe', 'session']) {
      expect(CORE, `the console must mirror ${param} into the URL`).toContain(`${param}: '${param}'`);
    }
    expect(CORE).toMatch(/useSearchParams\(\)/);
    // and the saved view must navigate, because the workspace is a route now
    expect(CORE).toMatch(/navigate\(route\)/);
  });
});
