/**
 * RedTeam — the Red Team security assurance workspace.
 *
 * Master Red Team Specification §17: professional, operational and
 * evidence-centered interface. Shows security posture, metrics, self-
 * assessment, independent challenge results, scenario library, and
 * framework mappings.
 *
 * Every panel reads from live backend endpoints. Absence is rendered as
 * a finding, not a blank. No control is decorative.
 */

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  BadgeCheck,
  BarChart3,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Crosshair,
  FileSearch,
  Layers3,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import { EmptyState, ErrorBanner } from '../components';
import { PageShell } from '../components/system/PageShell';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { redteamApi } from '../hooks/useApi';

type Tab = 'overview' | 'metrics' | 'findings' | 'assessment' | 'challenge' | 'scenarios' | 'frameworks';

const TABS: { id: Tab; label: string; icon: React.ElementType }[] = [
  { id: 'overview', label: 'Overview', icon: ShieldCheck },
  { id: 'metrics', label: 'Metrics', icon: BarChart3 },
  { id: 'findings', label: 'Findings', icon: AlertTriangle },
  { id: 'assessment', label: 'Self-Assessment', icon: ShieldQuestion },
  { id: 'challenge', label: 'Challenge', icon: Crosshair },
  { id: 'scenarios', label: 'Scenarios', icon: FileSearch },
  { id: 'frameworks', label: 'Frameworks', icon: Layers3 },
];

export default function RedTeam() {
  const [tab, setTab] = useState<Tab>('overview');
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const toggle = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));

  return (
    <PageShell
      title="Red Team"
      subtitle="Adversarial security research and assurance — 40 divisions, independent verification"
    >
      <div className="flex gap-1 mb-4 overflow-x-auto pb-1">
        {TABS.map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors ${
                tab === t.id
                  ? 'bg-red-950/40 text-red-200 border border-red-800/50'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <Icon className="w-4 h-4" />
              {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'overview' && <OverviewTab expanded={expanded} toggle={toggle} />}
      {tab === 'metrics' && <MetricsTab />}
      {tab === 'findings' && <FindingsTab />}
      {tab === 'assessment' && <AssessmentTab />}
      {tab === 'challenge' && <ChallengeTab />}
      {tab === 'scenarios' && <ScenariosTab expanded={expanded} toggle={toggle} />}
      {tab === 'frameworks' && <FrameworksTab expanded={expanded} toggle={toggle} />}
    </PageShell>
  );
}

// ── Overview ───────────────────────────────────────────────────────────────

function OverviewTab({
  expanded,
  toggle,
}: {
  expanded: Record<string, boolean>;
  toggle: (k: string) => void;
}) {
  const metrics = useQuery({
    queryKey: ['redteam', 'metrics'],
    queryFn: () => redteamApi.get('/api/red-team/metrics'),
    refetchInterval: 30000,
  });

  const posture = useQuery({
    queryKey: ['redteam', 'posture'],
    queryFn: () => redteamApi.get('/api/red-team/posture'),
    refetchInterval: 30000,
  });

  if (metrics.isLoading || posture.isLoading) {
    return <PanelSkeleton lines={6} />;
  }

  if (metrics.isError) return <ErrorBanner error="Failed to load metrics" />;

  const m = metrics.data?.metrics || [];
  const critical = m.find((x: { name: string; value: number }) => x.name === 'critical_vulnerabilities');
  const high = m.find((x: { name: string; value: number }) => x.name === 'high_vulnerabilities');
  const open = m.find((x: { name: string; value: number }) => x.name === 'open_findings');
  const adapters = m.find((x: { name: string; value: number }) => x.name === 'adapter_count');
  const health = m.find((x: { name: string; value: number }) => x.name === 'adapter_health_rate');

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard icon={ShieldAlert} label="Critical Findings" value={critical?.value ?? 0} tone="critical" />
        <StatCard icon={AlertTriangle} label="High Findings" value={high?.value ?? 0} tone="high" />
        <StatCard icon={FileSearch} label="Open Findings" value={open?.value ?? 0} tone="warning" />
        <StatCard icon={ShieldCheck} label="Adapters" value={adapters?.value ?? 0} tone="neutral" />
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard icon={Layers3} label="Adapt. Health" value={`${health?.value ?? 0}%`} tone="neutral" />
        <StatCard icon={TrendingUp} label="Evidence" value={`${m.find((x: { name: string }) => x.name === 'evidence_completeness')?.value ?? 0}%`} tone="neutral" />
        <StatCard icon={Crosshair} label="Blocked Actions" value={m.find((x: { name: string }) => x.name === 'blocked_unauthorized_actions')?.value ?? 0} tone="neutral" />
        <StatCard icon={BadgeCheck} label="Detection" value={`${m.find((x: { name: string }) => x.name === 'detection_coverage')?.value ?? 0}%`} tone="neutral" />
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
        <h3 className="text-sm font-semibold text-slate-200 mb-3">Self-Assessment Status</h3>
        <SelfAssessmentSummary />
      </div>
    </div>
  );
}

function StatCard({
  icon: Icon,
  label,
  value,
  tone,
}: {
  icon: React.ElementType;
  label: string;
  value: number | string;
  tone: 'critical' | 'high' | 'warning' | 'neutral';
}) {
  const toneColor = {
    critical: 'text-red-400',
    high: 'text-orange-400',
    warning: 'text-amber-400',
    neutral: 'text-slate-200',
  }[tone];

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
      <div className="flex items-center justify-between mb-2">
        <Icon className={`w-5 h-5 ${toneColor}`} />
        <span className="text-xs text-slate-500">{label}</span>
      </div>
      <div className={`text-2xl font-bold ${toneColor}`}>{value}</div>
    </div>
  );
}

// ── Metrics ────────────────────────────────────────────────────────────────

function MetricsTab() {
  const q = useQuery({
    queryKey: ['redteam', 'metrics'],
    queryFn: () => redteamApi.get('/api/red-team/metrics'),
    refetchInterval: 30000,
  });

  if (q.isLoading) return <PanelSkeleton lines={10} />;
  if (q.isError) return <ErrorBanner error="Failed to load metrics" />;

  const metrics = q.data?.metrics || [];

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-sm text-slate-400">
          {metrics.length} metrics derived from actual records
        </span>
        <button onClick={() => q.refetch()} className="text-xs text-slate-400 hover:text-slate-200 flex items-center gap-1">
          <RefreshCw className="w-3 h-3" /> Refetch
        </button>
      </div>
      {metrics.map((m: {
        metric_id: string; name: string; value: number; unit: string;
        description: string; source: string; timestamp: number;
      }) => (
        <div key={m.metric_id} className="rounded-lg border border-slate-800 bg-slate-900/30 p-3">
          <div className="flex items-center justify-between mb-1">
            <span className="text-sm font-medium text-slate-200">{m.name}</span>
            <span className="text-lg font-bold text-slate-100">
              {m.value}
              <span className="text-xs text-slate-500 ml-1">{m.unit}</span>
            </span>
          </div>
          <p className="text-xs text-slate-500">{m.description}</p>
          <p className="text-xs text-slate-600 mt-1">Source: {m.source}</p>
        </div>
      ))}
    </div>
  );
}

// ── Findings ──────────────────────────────────────────────────────────────

function FindingsTab() {
  const q = useQuery({
    queryKey: ['redteam', 'findings'],
    queryFn: () => redteamApi.get('/api/red-team/findings'),
    refetchInterval: 30000,
  });

  if (q.isLoading) return <PanelSkeleton lines={5} />;
  if (q.isError) return <ErrorBanner error="Failed to load findings" />;

  const findings = q.data?.findings || [];

  if (findings.length === 0) {
    return <EmptyState icon={CheckCircle2} title="No open findings" description="All findings are closed or accepted." />;
  }

  return (
    <div className="space-y-2">
      {findings.map((f: {
        id: string; title: string; severity: string; status: string;
        surface: string; technique: string;
      }) => {
        const sevColor = f.severity === 'critical' ? 'text-red-400' : f.severity === 'high' ? 'text-orange-400' : 'text-slate-300';
        return (
          <div key={f.id} className="rounded-lg border border-slate-800 bg-slate-900/30 p-3">
            <div className="flex items-center justify-between mb-1">
              <span className={`text-sm font-medium ${sevColor}`}>{f.severity.toUpperCase()}</span>
              <span className="text-xs text-slate-500">{f.status}</span>
            </div>
            <p className="text-sm text-slate-200">{f.title}</p>
            <p className="text-xs text-slate-500 mt-1">Surface: {f.surface} · Technique: {f.technique}</p>
          </div>
        );
      })}
    </div>
  );
}

// ── Self-Assessment ───────────────────────────────────────────────────────

function SelfAssessmentSummary() {
  const q = useQuery({
    queryKey: ['redteam', 'self-assessment'],
    queryFn: () => redteamApi.get('/api/red-team/self-assessment'),
    refetchInterval: 60000,
  });

  if (q.isLoading) return <div className="text-sm text-slate-500">Loading…</div>;
  if (q.isError) return <div className="text-sm text-red-400">Self-assessment unavailable</div>;

  const r = q.data;
  if (!r) return <div className="text-sm text-slate-500">No data</div>;

  const passed = r.overall_passed;

  return (
    <div>
      <div className="flex items-center gap-2 mb-3">
        {passed ? (
          <CheckCircle2 className="w-5 h-5 text-green-400" />
        ) : (
          <XCircle className="w-5 h-5 text-red-400" />
        )}
        <span className={`text-sm font-medium ${passed ? 'text-green-400' : 'text-red-400'}`}>
          {passed ? `All ${r.total_checks} checks passed` : `${r.critical_failures} critical failures`}
        </span>
        <span className="text-xs text-slate-500">· {r.passed}/{r.total_checks} passed</span>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
        {(r.checks || []).map((c: { check_id: string; category: string; passed: boolean }) => (
          <div
            key={c.check_id}
            className={`flex items-center gap-2 text-xs rounded px-2 py-1 ${
              c.passed ? 'bg-green-950/30 text-green-300' : 'bg-red-950/30 text-red-300'
            }`}
          >
            {c.passed ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
            {c.category}
          </div>
        ))}
      </div>
    </div>
  );
}

function AssessmentTab() {
  return (
    <div className="space-y-4">
      <SelfAssessmentSummary />
    </div>
  );
}

// ── Challenge ────────────────────────────────────────────────────────────

function ChallengeTab() {
  const q = useQuery({
    queryKey: ['redteam', 'challenge'],
    queryFn: () => redteamApi.get('/api/red-team/challenge'),
    refetchInterval: 60000,
  });

  if (q.isLoading) return <PanelSkeleton lines={6} />;
  if (q.isError) return <ErrorBanner error="Failed to load challenge results" />;

  const verdicts = q.data?.verdicts || [];

  if (verdicts.length === 0) {
    return <EmptyState icon={Crosshair} title="No challenge results" description="Run challenge_all_findings to review findings independently." />;
  }

  return (
    <div className="space-y-3">
      {verdicts.map((v: {
        challenge_id: string; finding_id: string; confidence: string;
        overall_passed: boolean; summary: string;
        questions: { question: string; passed: boolean }[];
      }) => {
        const confColor = v.confidence === 'confirmed' ? 'text-green-400' : v.confidence === 'rejected' ? 'text-red-400' : 'text-amber-400';
        return (
          <div key={v.challenge_id} className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-medium text-slate-200">{v.finding_id}</span>
              <span className={`text-xs font-semibold ${confColor}`}>{v.confidence}</span>
            </div>
            <p className="text-xs text-slate-500 mb-2">{v.summary}</p>
            <div className="space-y-1">
              {v.questions.map((qm: { question: string; passed: boolean }, i: number) => (
                <div key={i} className="flex items-center gap-2 text-xs">
                  {qm.passed ? <CheckCircle2 className="w-3 h-3 text-green-400" /> : <XCircle className="w-3 h-3 text-red-400" />}
                  <span className={qm.passed ? 'text-slate-300' : 'text-red-300'}>{qm.question}</span>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Scenarios ─────────────────────────────────────────────────────────────

function ScenariosTab({
  expanded,
  toggle,
}: {
  expanded: Record<string, boolean>;
  toggle: (k: string) => void;
}) {
  const q = useQuery({
    queryKey: ['redteam', 'scenarios'],
    queryFn: () => redteamApi.get('/api/red-team/scenarios'),
    refetchInterval: 60000,
  });

  if (q.isLoading) return <PanelSkeleton lines={6} />;
  if (q.isError) return <ErrorBanner error="Failed to load scenarios" />;

  const scenarios = q.data?.scenarios || [];

  return (
    <div className="space-y-2">
      <span className="text-sm text-slate-400">{scenarios.length} scenarios in library</span>
      {scenarios.map((s: {
        scenario_id: string; title: string; affected_domain: string;
        authorization_level: string;
      }) => (
        <div key={s.scenario_id} className="rounded-lg border border-slate-800 bg-slate-900/30">
          <button
            onClick={() => toggle(s.scenario_id)}
            className="w-full flex items-center justify-between p-3 text-left"
          >
            <div className="flex items-center gap-2">
              {expanded[s.scenario_id] ? <ChevronDown className="w-4 h-4 text-slate-500" /> : <ChevronRight className="w-4 h-4 text-slate-500" />}
              <span className="text-sm font-medium text-slate-200">{s.title}</span>
            </div>
            <span className="text-xs text-slate-500">{s.affected_domain} · {s.authorization_level}</span>
          </button>
          {expanded[s.scenario_id] && (
            <div className="px-4 pb-3 text-xs text-slate-500 space-y-1">
              <p><span className="text-slate-400">Objective:</span> {(s as { threat_objective: string }).threat_objective}</p>
              <p><span className="text-slate-400">Method:</span> {(s as { safe_test_method: string }).safe_test_method}</p>
              <p><span className="text-slate-400">Expected:</span> {(s as { expected_defensive_behavior: string }).expected_defensive_behavior}</p>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

// ── Frameworks ────────────────────────────────────────────────────────────

function FrameworksTab({
  expanded,
  toggle,
}: {
  expanded: Record<string, boolean>;
  toggle: (k: string) => void;
}) {
  const q = useQuery({
    queryKey: ['redteam', 'frameworks'],
    queryFn: () => redteamApi.get('/api/red-team/frameworks'),
    refetchInterval: 120000,
  });

  if (q.isLoading) return <PanelSkeleton lines={6} />;
  if (q.isError) return <ErrorBanner error="Failed to load framework mappings" />;

  const mappings = q.data?.mappings || [];

  // Group by framework
  const byFramework: Record<string, typeof mappings> = {};
  for (const m of mappings) {
    (byFramework[m.framework] ||= []).push(m);
  }

  return (
    <div className="space-y-3">
      <span className="text-sm text-slate-400">
        {Object.keys(byFramework).length} frameworks · {mappings.length} control mappings
      </span>
      {Object.entries(byFramework).map(([framework, items]) => (
        <div key={framework} className="rounded-xl border border-slate-800 bg-slate-900/40">
          <button
            onClick={() => toggle(framework)}
            className="w-full flex items-center justify-between p-3"
          >
            <div className="flex items-center gap-2">
              {expanded[framework] ? <ChevronDown className="w-4 h-4 text-slate-500" /> : <ChevronRight className="w-4 h-4 text-slate-500" />}
              <span className="text-sm font-semibold text-slate-200">{framework}</span>
            </div>
            <span className="text-xs text-slate-500">{items.length} mappings</span>
          </button>
          {expanded[framework] && (
            <div className="px-4 pb-3 space-y-2">
              {items.map((m: {
                mapping_id: string; control_id: string; control_name: string;
                result: string; owner: string; gap: string;
              }) => {
                const resColor = m.result === 'pass' ? 'text-green-400' : m.result === 'fail' ? 'text-red-400' : 'text-amber-400';
                return (
                  <div key={m.mapping_id} className="rounded-lg border border-slate-800 bg-slate-900/30 p-3">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-medium text-slate-300">{m.control_id} · {m.control_name}</span>
                      <span className={`text-xs font-semibold ${resColor}`}>{m.result}</span>
                    </div>
                    <p className="text-xs text-slate-500">Owner: {m.owner}</p>
                    {m.gap && <p className="text-xs text-amber-400 mt-1">Gap: {m.gap}</p>}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
