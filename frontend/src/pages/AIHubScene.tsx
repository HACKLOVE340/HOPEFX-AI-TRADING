import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowDown, ArrowLeft, ArrowRight, ArrowUp, AudioLines, Boxes,
  Brain, ChevronDown, ChevronRight, Command, Compass, Crosshair, Eye, Fingerprint,
  GitBranch, Globe2, Landmark, Layers3, LockKeyhole, Minus, Orbit, Plus, Radar,
  RotateCcw, Search, ShieldCheck, X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { HUBS, NAV_GROUPS, NAV_ITEMS } from '../components/sidebar/navConfig';
import type { NavItem } from '../components/sidebar/navConfig';
import { NAV_DESCRIPTIONS } from '../components/sidebar/navDescriptions';
import { selectFeedLive, useStore } from '../store';
import './AIHubScene.css';
const AIHubThreeScene = lazy(() => import('../hub/AIHubThreeScene'));
type SceneMode = 'world' | 'chamber';
type InspectorTab = 'overview' | 'evidence' | 'connections' | 'controls';
type WorkspaceCategory = 'Presence & Orchestration' | 'Intelligence & Model Routing' | 'Market & Research' | 'Risk, Portfolio & Execution' | 'Trust, Governance & Operations';

type HubContext = {
  id: string;
  title: string;
  description: string;
  path: string;
  category: WorkspaceCategory;
  sourceGroup?: string;
  kind: 'portal' | 'route' | 'landmark' | 'workflow' | 'facility';
};

type Portal = {
  id: string;
  label: string;
  eyebrow: string;
  description: string;
  path: string;
  category: WorkspaceCategory;
  icon: LucideIcon;
  position: string;
};

const CATEGORY_ORDER: WorkspaceCategory[] = [
  'Presence & Orchestration',
  'Intelligence & Model Routing',
  'Market & Research',
  'Risk, Portfolio & Execution',
  'Trust, Governance & Operations',
];

function categoryFor(item: NavItem): WorkspaceCategory {
  if (['core', 'community'].includes(item.group) && ['/ai-assistant', '/signals', '/chat', '/teams'].includes(item.path)) return 'Presence & Orchestration';
  if (['/ai-core', '/ai-chart', '/ai-chart-dashboard', '/intelligence', '/ai-strategy', '/nuclear', '/ml-ops'].includes(item.path)) return 'Intelligence & Model Routing';
  if (['analytics', 'community'].includes(item.group) && !['/performance', '/pnl', '/correlation', '/tca', '/transparency'].includes(item.path)) return 'Market & Research';
  if (['/performance', '/pnl', '/correlation', '/tca', '/portfolio', '/trade', '/orders', '/risk-calculator', '/prop-firm', '/terminal', '/bot', '/copy-trading'].includes(item.path)) return 'Risk, Portfolio & Execution';
  if (['admin', 'superadmin'].includes(item.group) || ['/audit', '/transparency', '/security', '/observability', '/status', '/reliability'].includes(item.path)) return 'Trust, Governance & Operations';
  if (['/dashboard', '/watchlist', '/calendar', '/news', '/research', '/geopolitical', '/replay', '/indicators', '/pattern-detector', '/walk-forward', '/ab-testing', '/strategy-builder'].includes(item.path)) return 'Market & Research';
  return 'Presence & Orchestration';
}

const PORTALS: Portal[] = [
  {
    id: 'presence', label: 'PRESENCE', eyebrow: 'CONVERSATION & CONTEXT',
    description: 'PRESENCE · REAL-TIME STATE · ONLINE · LISTEN · THINK · ROUTE · ACT. This portal opens the existing AI Assistant; the labels are part of the concept, not live status, and this scene does not listen, inspect an account, or infer context.',
    path: '/ai-assistant', category: 'Presence & Orchestration', icon: AudioLines, position: 'presence',
  },
  {
    id: 'model-route', label: 'MODEL ROUTE', eyebrow: 'MODEL GOVERNANCE',
    description: 'MODEL ROUTE · ORCHESTRATE INTELLIGENCE · FAST · BALANCED · DEEP · CUSTOM. These are conceptual route profiles, not proof of a live provider selection; actual model routing, calls, spend and governance are in guarded AI Core.',
    path: '/ai-core', category: 'Intelligence & Model Routing', icon: GitBranch, position: 'model',
  },
  {
    id: 'agents', label: 'AGENTS', eyebrow: 'ORCHESTRATION FACILITY',
    description: 'AGENTS · DEPLOY & COORDINATE · SPECIALIZED · COLLABORATIVE · AUTONOMOUS · SCALABLE. These are capability labels, not deployment state; related platform controls are grouped in guarded AI Core, not a separate agent console.',
    path: '/ai-core', category: 'Intelligence & Model Routing', icon: Boxes, position: 'agents',
  },
  {
    id: 'risk', label: 'RISK', eyebrow: 'RISK & BOOK',
    description: 'RISK · MONITOR & MITIGATE · LOW · MEDIUM · HIGH · CRITICAL. These are conceptual states, not measured risk; open the existing Risk Calculator for sizing context or Portfolio for the guarded account-specific book.',
    path: '/risk-calculator', category: 'Risk, Portfolio & Execution', icon: ShieldCheck, position: 'risk',
  },
  {
    id: 'market', label: 'MARKET', eyebrow: 'MARKET & EVIDENCE',
    description: 'MARKET · SENSE & ACT · TRENDS · SIGNALS · OPPORTUNITIES · IMPACT. These are navigation themes, not live market measurements; explore existing research and market pages for source-backed data.',
    path: '/research', category: 'Market & Research', icon: Globe2, position: 'market',
  },
];

const LANDMARKS: HubContext[] = [
  { id: 'research', title: 'RESEARCH', description: NAV_DESCRIPTIONS['/research'] ?? 'Research workspace.', path: '/research', category: 'Market & Research', kind: 'landmark' },
  { id: 'strategy', title: 'STRATEGY', description: NAV_DESCRIPTIONS['/strategy-builder'] ?? 'Strategy Builder workspace.', path: '/strategy-builder', category: 'Market & Research', kind: 'landmark' },
  { id: 'operations', title: 'OPERATIONS', description: NAV_DESCRIPTIONS['/operations'] ?? 'Operations workspace.', path: '/operations', category: 'Trust, Governance & Operations', kind: 'landmark' },
  { id: 'simulation', title: 'SIMULATION', description: NAV_DESCRIPTIONS['/walk-forward'] ?? 'Walk-Forward workspace.', path: '/walk-forward', category: 'Market & Research', kind: 'landmark' },
  { id: 'model-governance', title: 'MODEL GOVERNANCE', description: NAV_DESCRIPTIONS['/ai-core'] ?? 'The guarded AI Core workspace.', path: '/ai-core', category: 'Intelligence & Model Routing', kind: 'landmark' },
  { id: 'transparency', title: 'TRANSPARENCY', description: NAV_DESCRIPTIONS['/transparency'] ?? 'Transparency workspace.', path: '/transparency', category: 'Trust, Governance & Operations', kind: 'landmark' },
  { id: 'audit', title: 'AUDIT', description: NAV_DESCRIPTIONS['/audit'] ?? 'Audit Log workspace.', path: '/audit', category: 'Trust, Governance & Operations', kind: 'landmark' },
];

const WORKFLOW: { id: string; title: string; path: string; category: WorkspaceCategory; description: string }[] = [
  { id: 'signal', title: 'Signal', path: '/signals', category: 'Presence & Orchestration', description: NAV_DESCRIPTIONS['/signals'] ?? 'Signal Feed workspace.' },
  { id: 'evidence', title: 'Evidence', path: '/transparency', category: 'Trust, Governance & Operations', description: NAV_DESCRIPTIONS['/transparency'] ?? 'Transparency workspace.' },
  { id: 'strategy', title: 'Strategy', path: '/strategy-builder', category: 'Market & Research', description: NAV_DESCRIPTIONS['/strategy-builder'] ?? 'Strategy Builder workspace.' },
  { id: 'simulation', title: 'Simulation', path: '/walk-forward', category: 'Market & Research', description: NAV_DESCRIPTIONS['/walk-forward'] ?? 'Walk-Forward workspace.' },
  { id: 'risk-review', title: 'Risk review', path: '/risk-calculator', category: 'Risk, Portfolio & Execution', description: NAV_DESCRIPTIONS['/risk-calculator'] ?? 'Risk Calculator workspace.' },
  { id: 'agent-context', title: 'Agent context', path: '/ai-assistant', category: 'Presence & Orchestration', description: NAV_DESCRIPTIONS['/ai-assistant'] ?? 'AI Assistant workspace.' },
  { id: 'performance', title: 'Performance', path: '/performance', category: 'Risk, Portfolio & Execution', description: NAV_DESCRIPTIONS['/performance'] ?? 'Performance workspace.' },
  { id: 'audit', title: 'Audit', path: '/audit', category: 'Trust, Governance & Operations', description: NAV_DESCRIPTIONS['/audit'] ?? 'Audit Log workspace.' },
];

function portalContext(id: string): HubContext {
  const portal = PORTALS.find((item) => item.id === id);
  if (!portal) return { id: 'ai-core', title: 'AI Core', description: NAV_DESCRIPTIONS['/ai-core'] ?? 'AI Core workspace.', path: '/ai-core', category: 'Intelligence & Model Routing', kind: 'facility' };
  return { id: portal.id, title: portal.label, description: portal.description, path: portal.path, category: portal.category, kind: 'portal' };
}

const TAB_INFO: { id: InspectorTab; label: string; icon: LucideIcon }[] = [
  { id: 'overview', label: 'Overview', icon: Eye },
  { id: 'evidence', label: 'Evidence', icon: Radar },
  { id: 'connections', label: 'Connections', icon: GitBranch },
  { id: 'controls', label: 'Controls', icon: LockKeyhole },
];

function toContext(item: NavItem): HubContext {
  return {
    id: item.path.slice(1).replace(/[^a-z0-9-]/gi, '-') || 'workspace',
    title: item.label,
    description: NAV_DESCRIPTIONS[item.path] ?? 'Open this existing workspace.',
    path: item.path,
    category: categoryFor(item),
    sourceGroup: NAV_GROUPS.find((group) => group.id === item.group)?.label ?? item.group,
    kind: 'route',
  };
}

function useReducedMotion(): boolean {
  const readPreference = () => typeof window !== 'undefined'
    && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const [reduced, setReduced] = useState(readPreference);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const sync = () => setReduced(media.matches);
    sync();
    media.addEventListener?.('change', sync);
    return () => media.removeEventListener?.('change', sync);
  }, []);
  return reduced;
}

/**
 * `embedded` renders the navigator as a SECTION of AI Core. A standalone page
 * owns a <main> landmark and an h1; nested inside another page those duplicate
 * the host, so the topbar and landmark are dropped and the host supplies them.
 */
const AIHubScene = ({ embedded = false }: { embedded?: boolean } = {}) => {
  const navigate = useNavigate();
  const reducedMotion = useReducedMotion();
  const wsStatus = useStore((state) => state.wsStatus);
  const feedLive = useStore(selectFeedLive);
  const jobs = useStore((state) => state.aiJobs);
  const jobCounts = useMemo(() => {
    const current = Object.values(jobs);
    return {
      running: current.filter((job) => job.state === 'running').length,
      queued: current.filter((job) => job.state === 'queued').length,
    };
  }, [jobs]);
  const wsStatusLabel = wsStatus === 'connected' ? 'CONNECTED'
    : wsStatus === 'connecting' ? 'CONNECTING'
      : wsStatus === 'error' ? 'ERROR' : 'DISCONNECTED';
  const [mode, setMode] = useState<SceneMode>('world');
  const [selected, setSelected] = useState<HubContext | null>(null);
  const [tab, setTab] = useState<InspectorTab>('overview');
  const [follow, setFollow] = useState(true);
  const [summonOpen, setSummonOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const searchRef = useRef<HTMLInputElement>(null);
  const dragRef = useRef<{ pointerId: number; startX: number; startY: number; startPanX: number; startPanY: number } | null>(null);

  const workspaces = useMemo(() => [
    ...NAV_ITEMS.map(toContext),
    // A hub that points at a page already listed as a nav item is the same destination.
    // Listing it twice gives search two options for one route.
    ...HUBS.filter((hub) => !NAV_ITEMS.some((item) => item.path === hub.path)).map((hub): HubContext => ({
      id: hub.path.slice(1),
      title: hub.label,
      description: hub.description,
      path: hub.path,
      category: hub.id === 'ai' ? 'Intelligence & Model Routing'
        : hub.id === 'operations' ? 'Trust, Governance & Operations'
          : hub.id === 'analytics' ? 'Market & Research' : 'Presence & Orchestration',
      sourceGroup: NAV_GROUPS.find((group) => group.id === hub.group)?.label ?? hub.group,
      kind: 'route',
    })),
  ], []);
  const results = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase();
    const sorted = [...workspaces].sort((a, b) => CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category));
    if (!normalized) return sorted;
    return sorted.filter((item) => `${item.title} ${item.path} ${item.description} ${item.category}`.toLocaleLowerCase().includes(normalized));
  }, [query, workspaces]);

  useEffect(() => {
    if (summonOpen) {
      setActiveIndex(0);
      window.setTimeout(() => searchRef.current?.focus(), 0);
    }
  }, [summonOpen]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
      if (event.key === '/' && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        setSummonOpen(true);
      } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setSummonOpen(true);
      } else if (event.key === 'Escape' && summonOpen) {
        setSummonOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [summonOpen]);

  const openContext = useCallback((context: HubContext) => {
    setSelected(context);
    setTab('overview');
  }, []);

  const navigateTo = useCallback((context: HubContext) => {
    const hubState = {
      id: context.id,
      title: context.title,
      description: context.description,
      path: context.path,
      category: context.category,
      sourceGroup: context.sourceGroup,
      kind: context.kind,
      mode,
      source: 'AI Hub scene',
    };
    navigate(context.path, {
      state: context.path === '/ai-assistant'
        ? { fromAIHub: hubState, hubContext: hubState }
        : { fromAIHub: hubState },
    });
    setSummonOpen(false);
  }, [mode, navigate]);

  const adjustPan = (x: number, y: number) => setPan((position) => ({ x: Math.max(-160, Math.min(160, position.x + x)), y: Math.max(-120, Math.min(120, position.y + y)) }));
  const resetCamera = () => { setZoom(1); setPan({ x: 0, y: 0 }); };
  const changeMode = (nextMode: SceneMode) => {
    setMode(nextMode);
    setZoom(nextMode === 'chamber' ? 1.38 : 1);
    setPan(nextMode === 'chamber' ? { x: 0, y: -8 } : { x: 0, y: 0 });
    if (follow && selected) {
      setSelected(nextMode === 'chamber'
        ? { id: 'citadel', title: 'Citadel Observatory', description: 'A spatial wayfinding landmark for platform AI controls. Model routing and governance are grouped in the guarded AI Core workspace.', path: '/ai-core', category: 'Intelligence & Model Routing', kind: 'facility' }
        : { id: 'outer-observatory', title: 'Outer observatory', description: 'The outer observatory is the wayfinding layer for existing market, research, risk and governance destinations.', path: '/research', category: 'Market & Research', kind: 'facility' });
    }
  };

  const Root = embedded ? 'div' : 'main';
  return (
    <Root className="ai-hub-scene" data-testid="aihub-scene" {...(embedded ? {} : { 'aria-label': 'AI Hub spatial workspace navigator' })}>
      {!embedded && <header className="aihub-topbar">
        <div className="aihub-brand">
          <div className="aihub-brand-mark" aria-hidden="true"><Orbit size={19} /></div>
          <div><div className="aihub-kicker">HOPEFX · CONTROL PLANE</div><h1>AI Hub</h1></div>
        </div>
        <div className="aihub-top-actions">
          <div className="aihub-breadcrumbs" aria-label="Breadcrumb">
            <span>AI Hub</span><ChevronRight size={14} aria-hidden="true" />
            <span aria-current={mode === 'world' ? 'page' : undefined}>Outer observatory</span>
            {mode === 'chamber' && <><ChevronRight size={14} aria-hidden="true" /><span aria-current="page">Citadel chamber</span></>}
          </div>
          <button className="aihub-summon-trigger" type="button" data-testid="aihub-open-summon" onClick={() => setSummonOpen(true)} aria-label="Summon Any Workspace">
            <Search size={16} /><span>Summon Any Workspace</span><kbd>/</kbd><kbd>⌘ K</kbd>
          </button>
        </div>
      </header>}

      <section className={`aihub-layout ${selected ? 'has-inspector' : ''}`}>
        <div className={`aihub-stage-shell mode-${mode}`}>
          <div className="aihub-stage-heading">
            <div><div className="aihub-kicker">SPATIAL INDEX · READ ONLY</div><h2>{mode === 'world' ? 'Outer observatory' : 'Citadel observatory'}</h2></div>
            <div className="aihub-mode-actions">
              <div className="aihub-source-status" role="group" aria-label="Current platform source status">
                <button className="aihub-source-chip" type="button" data-testid="aihub-data-status" onClick={() => openContext({
                  id: 'platform-feed-status', title: 'Platform data status',
                  description: `WebSocket transport is ${wsStatusLabel.toLocaleLowerCase()}; the market feed is ${feedLive ? 'verified live by the shared application selector' : 'not verified live'}. This scene shows no quote values.`,
                  path: '/status', category: 'Market & Research', kind: 'landmark',
                })} aria-label={`Inspect platform data status: WebSocket ${wsStatusLabel.toLocaleLowerCase()}, market feed ${feedLive ? 'verified live' : 'not verified live'}`}>
                  <span className={`aihub-state-dot ${feedLive ? 'is-live' : 'is-unknown'}`} aria-hidden="true" />
                  <span>FEED <strong>{feedLive ? 'LIVE' : 'NOT VERIFIED'}</strong></span>
                  <span className="aihub-source-separator" aria-hidden="true">·</span>
                  <span>WS <strong>{wsStatusLabel}</strong></span>
                </button>
                <button className="aihub-source-chip aihub-job-chip" type="button" data-testid="aihub-job-status" onClick={() => navigateTo({
                  id: 'ai-jobs', title: 'AI Jobs', description: NAV_DESCRIPTIONS['/ai-core'] ?? 'AI job and model operations are grouped in AI Core.',
                  path: '/ai-core', category: 'Intelligence & Model Routing', kind: 'facility',
                })} aria-label={`Open guarded AI Core: ${jobCounts.running} AI jobs running, ${jobCounts.queued} queued`}>
                  <Boxes size={13} aria-hidden="true" /><span>AI JOBS <strong>{jobCounts.running} RUNNING · {jobCounts.queued} QUEUED</strong></span>
                </button>
              </div>
            </div>
          </div>

            <div
              className="aihub-stage"
              role="group"
              aria-label={`${mode === 'world' ? 'Outer observatory' : 'Citadel chamber'} spatial navigation scene. Drag the background or use the camera controls to pan and zoom.`}
              onPointerDown={(event) => {
                if ((event.pointerType === 'mouse' && event.button !== 0) || (event.target instanceof Element && event.target.closest('button'))) return;
                dragRef.current = { pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, startPanX: pan.x, startPanY: pan.y };
                event.currentTarget.setPointerCapture?.(event.pointerId);
              }}
              onPointerMove={(event) => {
                const drag = dragRef.current;
                if (!drag || drag.pointerId !== event.pointerId) return;
                setPan({ x: Math.max(-160, Math.min(160, drag.startPanX + event.clientX - drag.startX)), y: Math.max(-120, Math.min(120, drag.startPanY + event.clientY - drag.startY)) });
              }}
              onPointerUp={(event) => {
                if (dragRef.current?.pointerId !== event.pointerId) return;
                dragRef.current = null;
                event.currentTarget.releasePointerCapture?.(event.pointerId);
              }}
              onPointerCancel={() => { dragRef.current = null; }}
              onWheel={(event) => {
                event.preventDefault();
                const step = event.deltaY < 0 ? 0.05 : -0.05;
                setZoom((value) => Math.max(0.82, Math.min(1.7, Number((value + step).toFixed(2)))));
              }}
            >
            <div className="aihub-camera" style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}>
                            <div className="aihub-art-wash" aria-hidden="true" />
              <span className="aihub-visually-hidden">HOPEFX AI HUB. INTELLIGENCE · ALIGNMENT · ACTION. A MORE CAPABLE TOMORROW. WORLDS · IDEAS · AGENTS · PEOPLE · TOGETHER. HIGHER INTELLIGENCE FOR A BRIGHTER HUMAN TOMORROW. AI HUB · SUMMON ANY WORKSPACE. WORLD · OBSERVATORY · AI HUB.</span>
              <div className="aihub-three-layer" aria-hidden="true"><Suspense fallback={null}><AIHubThreeScene mode={mode} reducedMotion={reducedMotion} /></Suspense></div>
              {mode === 'world' && <><div className="aihub-orbit-line orbit-one" aria-hidden="true" /><div className="aihub-orbit-line orbit-two" aria-hidden="true" /></>}
              <button className="aihub-central-presence" type="button" data-testid="aihub-central-presence" title="Open the AI Assistant" aria-label="Open the existing AI Assistant from the central Presence" onClick={() => navigateTo(portalContext('presence'))}>
                <span className="aihub-visually-hidden">Open the existing AI Assistant from the central Presence.</span>
              </button>
              <div className="aihub-portals" aria-label="Primary destinations">
                {PORTALS.map((portal) => {
                  const Icon = portal.icon;
                  return <button className={`aihub-portal portal-${portal.position}`} type="button" key={portal.id} data-testid={`aihub-portal-${portal.id}`} aria-label={`Inspect ${portal.label}: ${portal.description}`} onClick={() => openContext({ id: portal.id, title: portal.label, description: portal.description, path: portal.path, category: portal.category, kind: 'portal' })}>
                    <span className="aihub-portal-icon"><Icon size={16} /></span><span className="aihub-portal-label">{portal.label}</span><span className="aihub-portal-eyebrow">{portal.eyebrow}</span>
                  </button>;
                })}
              </div>
              <div className="aihub-landmarks" aria-label="Named architecture destinations">
                {LANDMARKS.map((item, index) => <button className={`aihub-landmark landmark-${index + 1}`} type="button" key={item.id} data-testid={`aihub-landmark-${item.id}`} aria-label={`Open ${item.title} workspace. ${item.description}`} onClick={() => openContext(item)}><span className="aihub-landmark-dot" /><span>{item.title}</span></button>)}
              </div>
              <button className="aihub-citadel-node" type="button" data-testid="aihub-citadel-node" aria-label={mode === 'world' ? 'Enter the citadel observatory and inspect the guarded AI Core workspace' : 'Return to the outer observatory'} onClick={() => { if (mode === 'world') { changeMode('chamber'); openContext({ id: 'citadel', title: 'Citadel Observatory', description: 'A spatial wayfinding landmark for platform AI controls. Model routing and governance are grouped in the guarded AI Core workspace.', path: '/ai-core', category: 'Intelligence & Model Routing', kind: 'facility' }); } else { changeMode('world'); } }}><Landmark size={17} /><span>{mode === 'world' ? 'ENTER THE CITADEL' : 'RETURN TO OBSERVATORY'}</span></button>
              {mode === 'chamber' && (
                <div className="aihub-chamber-scene">
                  <div className="aihub-chamber-arch" aria-hidden="true"><span /><span /><span /></div>
                  <div className="aihub-chamber-core" aria-hidden="true"><div className="core-ring" /><Brain size={32} /></div>
                  <div className="aihub-chamber-copy"><span className="aihub-kicker">WITHIN THE CITADEL</span><strong>Governed intelligence</strong><small>No live state · no controls in this scene</small></div>
                  <button className="aihub-chamber-node node-routing" type="button" onClick={() => openContext(portalContext('model-route'))} aria-label="Inspect Model Route, grouped in AI Core"><GitBranch size={15} /> MODEL ROUTE <small>AI CORE WORKSPACE</small></button>
                  <button className="aihub-chamber-node node-agents" type="button" onClick={() => openContext(portalContext('agents'))} aria-label="Inspect Agents, grouped in AI Core"><Boxes size={15} /> AGENTS <small>AI CORE WORKSPACE</small></button>
                  <button className="aihub-chamber-node node-governance" type="button" onClick={() => openContext(LANDMARKS.find((item) => item.id === 'transparency')!)} aria-label="Inspect Transparency workspace"><Fingerprint size={15} /> TRANSPARENCY <small>EXISTING WORKSPACE</small></button>
                  <button className="aihub-chamber-center" type="button" onClick={() => openContext(portalContext('model-route'))} aria-label="Inspect the guarded AI Core workspace">AI CORE <span>GUARDED PLATFORM CONTROLS</span></button>
                </div>
              )}
            </div>
            <div className="aihub-camera-controls" aria-label="Camera controls">
              <div className="aihub-pan-pad" aria-label="Pan camera">
                <button type="button" aria-label="Pan camera up" onClick={() => adjustPan(0, 22)}><ArrowUp size={15} /></button>
                <button type="button" aria-label="Pan camera left" onClick={() => adjustPan(22, 0)}><ArrowLeft size={15} /></button>
                <button type="button" aria-label="Pan camera down" onClick={() => adjustPan(0, -22)}><ArrowDown size={15} /></button>
                <button type="button" aria-label="Pan camera right" onClick={() => adjustPan(-22, 0)}><ArrowRight size={15} /></button>
              </div>
              <button type="button" aria-label="Zoom out" onClick={() => setZoom((value) => Math.max(.82, Number((value - .06).toFixed(2))))}><Minus size={15} /></button>
              <span aria-live="polite">{Math.round(zoom * 100)}%</span>
              <button type="button" aria-label="Zoom in" onClick={() => setZoom((value) => Math.min(1.7, Number((value + .06).toFixed(2))))}><Plus size={15} /></button>
              <button type="button" aria-label="Reset camera view" onClick={resetCamera}><RotateCcw size={15} /></button>
            </div>
          </div>

          <nav className="aihub-mobile-landmark-rail" aria-label="Mobile architectural waypoints" data-testid="aihub-mobile-landmarks">
            <span className="aihub-mobile-landmark-heading">ARCHITECTURAL WAYPOINTS</span>
            <div className="aihub-mobile-landmark-list">
              {LANDMARKS.map((item, index) => <button className="aihub-mobile-waypoint" type="button" key={item.id} data-testid={`aihub-mobile-landmark-${item.id}`} aria-label={`Inspect ${item.title} workspace`} onClick={() => openContext(item)}><span aria-hidden="true">{String(index + 1).padStart(2, '0')}</span><span>{item.title}</span></button>)}
            </div>
          </nav>

          <div className="aihub-workflow-panel">
            <div className="aihub-workflow-title"><div><span className="aihub-kicker">CONNECTED WORKFLOW</span><strong>Explore the existing chain</strong></div><span className="aihub-readonly-label"><Crosshair size={13} /> Navigation only</span></div>
            <div className="aihub-workflow-chain" aria-label="Signal to audit workflow navigation">
              {WORKFLOW.map((step, index) => <div className="aihub-workflow-part" key={step.id}>
                <button className="aihub-workflow-step" type="button" data-testid={`aihub-route-${step.id}`} aria-label={`Open ${step.title}: ${step.description}`} onClick={() => navigateTo({ ...step, id: step.id, kind: 'workflow' })}><span className="workflow-index">{String(index + 1).padStart(2, '0')}</span><span>{step.title}</span><ChevronDown className="workflow-mobile-chevron" size={13} /></button>
                {index < WORKFLOW.length - 1 && <ChevronRight className="workflow-connector" size={15} aria-hidden="true" />}
              </div>)}
            </div>
          </div>
        </div>

        <aside className={`aihub-inspector ${selected ? 'is-open' : ''}`} aria-label="Workspace context inspector" aria-hidden={!selected}>
          {selected ? <>
            <div className="aihub-inspector-header"><div><span className="aihub-kicker">{selected.category}</span><h2>{selected.title}</h2></div><button data-testid="aihub-close-inspector" className="aihub-icon-button" type="button" aria-label="Close workspace inspector" onClick={() => setSelected(null)}><X size={18} /></button></div>
            <p className="aihub-inspector-description">{selected.description}</p>
            <div className="aihub-follow-row"><span>Context behavior</span><div className="aihub-follow-switch" role="group" aria-label="Context follow or pin mode"><button type="button" aria-pressed={follow} onClick={() => setFollow(true)}>Follow</button><button type="button" aria-pressed={!follow} onClick={() => setFollow(false)}>Pin</button></div></div>
            <div className="aihub-tablist" role="tablist" aria-label="Inspector sections">{TAB_INFO.map(({ id, label, icon: Icon }) => <button type="button" role="tab" key={id} id={`aihub-tab-${id}`} data-testid={`aihub-tab-${id}`} aria-selected={tab === id} aria-controls="aihub-tabpanel" onClick={() => setTab(id)}><Icon size={14} /><span>{label}</span></button>)}</div>
            <div className="aihub-tabpanel" role="tabpanel" id="aihub-tabpanel" aria-labelledby={`aihub-tab-${tab}`}>
              {tab === 'overview' && <><h3>Workspace overview</h3><p>{selected.kind === 'portal' || selected.kind === 'facility' ? 'This landmark is a guided entry to an existing workspace, not a new system capability.' : `Open ${selected.title} to work with its source-of-truth view.`}</p><div className="aihub-context-chip"><Layers3 size={14} />{selected.category}</div><button className="aihub-primary-link" type="button" onClick={() => navigateTo(selected)}>Open {selected.path === '/ai-core' ? 'AI Core' : selected.path === '/ai-assistant' ? 'AI Assistant' : selected.title}<ChevronRight size={15} /></button></>}
              {tab === 'evidence' && <><h3>Evidence boundary</h3><p>Workspace descriptions come from the application navigation index. The status strip reads only the shared WebSocket, feed-freshness and AI-job state; this scene does not request quotes, model results, portfolio measures, risk values or account data.</p><div className="aihub-live-evidence"><div><span>WebSocket</span><strong>{wsStatusLabel}</strong></div><div><span>Market feed</span><strong>{feedLive ? 'LIVE' : 'NOT VERIFIED'}</strong></div><div><span>AI jobs</span><strong>{jobCounts.running} running · {jobCounts.queued} queued</strong></div></div><div className="aihub-context-chip"><Eye size={14} />Shared read-only application state</div></>}
              {tab === 'connections' && <><h3>Related workspaces</h3><p>Use these established routes to continue this workflow. Guarded destinations keep their existing access checks.</p><div className="aihub-related-list">{workspaces.filter((item) => item.category === selected.category && item.path !== selected.path).slice(0, 5).map((item) => <button type="button" key={item.path} onClick={() => navigateTo(item)}><span><strong>{item.title}</strong><small>{item.description}</small></span><ChevronRight size={15} /></button>)}</div></>}
              {tab === 'controls' && <><h3>Access & scope</h3><p>The scene is read-only. AI Hub remains Super Admin only; AI Core remains guarded for Admin and Super Admin. Real controls are only available inside their existing guarded workspace.</p><div className="aihub-access-note"><LockKeyhole size={16} /><span>No approve, execute, generation, or write action is available here.</span></div><button className="aihub-primary-link" type="button" onClick={() => navigateTo(workspaces.find((item) => item.path === '/ai-core')!)}>Open guarded AI Core<ChevronRight size={15} /></button></>}
            </div>
          </> : <div className="aihub-inspector-empty"><Compass size={27} /><h2>Choose a landmark</h2><p>Select a portal, route marker or workflow step to inspect its existing destination and context.</p><span>Overview · Evidence · Connections · Controls</span></div>}
        </aside>
      </section>

      <footer className="aihub-footer">
        <div className="aihub-scope"><LockKeyhole size={15} /><span><strong>Scope boundary</strong> · This is a navigational, read-only scene. No live market, portfolio or risk values are shown; no write actions are available.</span></div>
        <div className="aihub-scope-links"><span>Access is unchanged:</span><button type="button" onClick={() => navigateTo(workspaces.find((item) => item.path === '/ai-core')!)}>AI Core · Admin / Super Admin</button><span>·</span><span>AI Hub · Super Admin only</span></div>
      </footer>

      {summonOpen && <div className="aihub-command-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSummonOpen(false); }}>
        <section className="aihub-command-dialog" role="dialog" aria-modal="true" aria-labelledby="aihub-command-title" aria-describedby="aihub-command-help">
          <div className="aihub-command-input-wrap"><Search size={18} /><input ref={searchRef} type="search" value={query} onChange={(event) => { setQuery(event.target.value); setActiveIndex(0); }} onKeyDown={(event) => {
            if (event.key === 'ArrowDown') { event.preventDefault(); setActiveIndex((value) => Math.min(results.length - 1, value + 1)); }
            if (event.key === 'ArrowUp') { event.preventDefault(); setActiveIndex((value) => Math.max(0, value - 1)); }
            if (event.key === 'Enter' && results[activeIndex]) { event.preventDefault(); navigateTo(results[activeIndex]); }
            if (event.key === 'Escape') { event.preventDefault(); setSummonOpen(false); }
          }} placeholder="Search every workspace…" aria-label="Search all workspaces" aria-controls="aihub-command-results" aria-activedescendant={results[activeIndex] ? `aihub-result-${results[activeIndex].id}` : undefined} /><kbd><Command size={12} /> K</kbd><button type="button" className="aihub-icon-button" aria-label="Close workspace search" onClick={() => setSummonOpen(false)}><X size={17} /></button></div>
          <div className="aihub-command-meta"><h2 id="aihub-command-title">Summon Any Workspace</h2><p id="aihub-command-help">Use ↑ ↓ to navigate · Enter to open · Esc to close</p></div>
          <div className="aihub-command-groups" id="aihub-command-results" role="listbox" aria-label="Workspace results">
            {results.length ? results.map((item, index) => <button type="button" key={item.path} id={`aihub-result-${item.id}`} role="option" aria-selected={index === activeIndex} className="aihub-command-result" onMouseEnter={() => setActiveIndex(index)} onClick={() => navigateTo(item)}><span className="aihub-result-icon"><Brain size={15} /></span><span className="aihub-result-copy"><strong>{item.title}</strong><small>{item.description}</small></span><span className="aihub-result-group">{item.category} · {item.sourceGroup}</span><ChevronRight size={15} /></button>) : <p className="aihub-no-results">No matching workspace in the current navigation index.</p>}
          </div>
          <div className="aihub-command-footer"><span>{results.length} existing destinations · access guards remain in place</span><span><kbd>↵</kbd> Open</span></div>
        </section>
      </div>}
    </Root>
  );
};

export default AIHubScene;
