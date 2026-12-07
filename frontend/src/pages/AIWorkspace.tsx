/**
 * pages/AIWorkspace.tsx — AI Chart and AI Strategy on one page. The assistant
 * moved to its own page, /assistant, on 2026-12-07 (one assistant page per role).
 *
 * Each tab is an existing page, passed in already wrapped in its own gate by the
 * router. So a plan that cannot see a tab still cannot see it here: this page
 * only chooses which tab is shown. The active tab lives in `?tab=`, so a tab can
 * be linked to, and the browser back button moves between tabs.
 *
 * Tabs are inactive until selected, so an inactive page is not mounted and does
 * not fetch.
 */

import React, { useRef } from "react";
import { Navigate, useSearchParams } from "react-router-dom";

import { InsideShellContext, PageShell } from "../components/system/PageShell";
import { useStore, selectPlan, selectUser } from "../store";
import { hasFeatureAccess } from "../lib/subscription";

export interface WorkspaceTab {
  id: string;
  label: string;
  /** The page for this tab, already wrapped in its gate by the router. */
  element: React.ReactNode;
  /**
   * The plan feature this tab needs. A tab the user's plan cannot open is not
   * listed at all, rather than listed and then shown an upgrade wall. The router
   * gate still applies if the tab is reached by URL.
   */
  featureKey?: string;
}

export interface AIWorkspaceProps {
  tabs: WorkspaceTab[];
}

export function AIWorkspace({ tabs: allTabs }: AIWorkspaceProps) {
  const [params, setParams] = useSearchParams();
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);
  const user = useStore(selectUser);
  const plan = useStore(selectPlan);

  // A gated tab with no signed-in user is hidden too: the user is still syncing.
  const tabs = allTabs.filter(
    (t) => !t.featureKey || (user !== null && hasFeatureAccess(user.role, plan, t.featureKey)),
  );
  const requested = params.get("tab");
  // The assistant was a tab here; it is now its own page (one per role).
  if (requested === "assistant") return <Navigate to="/assistant" replace />;
  const active = tabs.find((t) => t.id === requested) ?? tabs[0];
  if (!active) return null;

  const select = (index: number) => {
    const next = tabs[(index + tabs.length) % tabs.length];
    if (!next) return;
    setParams({ tab: next.id }, { replace: false });
    buttons.current[(index + tabs.length) % tabs.length]?.focus();
  };

  // Arrow keys move between tabs, as the WAI-ARIA tab pattern asks.
  const onKeyDown = (event: React.KeyboardEvent, index: number) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      select(index + 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      select(index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      select(0);
    } else if (event.key === "End") {
      event.preventDefault();
      select(tabs.length - 1);
    }
  };

  return (
    <PageShell
      title="AI Workspace"
      subtitle="Chart analysis and strategy generation."
      width="full"
    >
      <InsideShellContext.Provider value={true}>
        <div className="ai-workspace" style={{ display: "grid", gap: 'var(--space-12)' }}>
          <div
            role="tablist"
            aria-label="AI workspace"
            style={{ display: "flex", gap: 'var(--space-6)', flexWrap: "wrap" }}
          >
            {tabs.map((tab, index) => {
              const selected = tab.id === active.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    buttons.current[index] = el;
                  }}
                  id={`ai-workspace-tab-${tab.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`ai-workspace-panel-${tab.id}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setParams({ tab: tab.id })}
                  onKeyDown={(event) => onKeyDown(event, index)}
                  style={{
                    padding: "6px 14px",
                    borderRadius: 999,
                    border: "1px solid var(--border-strong)",
                    background: selected ? "var(--accent-soft)" : "transparent",
                    color: selected ? "var(--text-strong)" : "var(--text-dim)",
                    font: "inherit",
                    cursor: "pointer",
                  }}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
          <div
            role="tabpanel"
            id={`ai-workspace-panel-${active.id}`}
            aria-labelledby={`ai-workspace-tab-${active.id}`}
          >
            {active.element}
          </div>
        </div>
      </InsideShellContext.Provider>
    </PageShell>
  );
}

export default AIWorkspace;
