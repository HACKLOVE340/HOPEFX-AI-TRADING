/**
 * hub/AiTaskPanel.tsx — the result panel of the governed-task gate (ADR 0054).
 *
 * The operator asks for the one read-only task that exists, watches its
 * progress, can cancel it, and finds it here again after a reload — restored,
 * not re-run. Every state on this panel is measured task state from the
 * server; refusals and errors are shown as what they are. Nothing here can
 * place, cancel, or propose an order: the only kind on the button is a sweep
 * of three read-only ToolBus actions.
 */

import React, { useEffect, useRef, useState } from 'react';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';
import { TASK_KIND_LABEL, terminalAnnouncement, useAiTasks } from './aiTasks';
import { AI_TASKS_LANE, isRailLane, LANE_GAP_PX, readLanes, releaseLane, reserveLane, subscribeLanes } from './floatingLanes';
import './AiTaskPanel.css';

/** The pill's resting offset, mirrored from `.ai-tasks` in AiTaskPanel.css. */
const BASE_BOTTOM = 16;
/** Held in tests without a layout engine: the pill renders 119x40 in Chromium. */
export const PILL_MEASURED = { width: 119, height: 40 };

const STEP_LABEL: Record<string, string> = {
  pending: 'waiting',
  running: 'running',
  ok: 'answered',
  refused: 'refused',
  error: 'failed',
};

const STATUS_LABEL: Record<string, string> = {
  running: 'running',
  completed: 'completed',
  cancelled: 'cancelled',
  failed: 'failed',
};

export function AiTaskPanel() {
  const { tasks, error, starting, start, cancel } = useAiTasks();
  const [open, setOpen] = useState(false);
  // The pill is a persistent corner control, and the corner is contested: the
  // ask dock's strip runs underneath it and the ⌘K hint used to sit exactly
  // on top of it (measured at 1440x781: hint x24-124 over pill x16-135, both
  // across the input's first words). It joins the lane registry with the
  // same two duties as every other floater — avoid claimed lanes in its
  // corner, and claim where it actually sits so others can avoid it.
  const pillRef = useRef<HTMLElement | null>(null);
  const [laneFloor, setLaneFloor] = useState(0);

  // Avoid: lift above bottom-edge lanes (the ask dock's strip), settling back
  // the moment they release. The probe is the collapsed pill, never the open
  // panel: the body is in-flow above the toggle, and probing the full box
  // would let another control's lane push the section — and the close toggle
  // with it — off the top of the screen. Lanes that own a whole side (rails
  // ≥ 90% of the viewport, like the sidebar) are chrome under this pill's
  // z-order and never lift it.
  useEffect(() => {
    const settle = () => {
      const el = pillRef.current;
      if (!el) return;
      const vh = window.innerHeight;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) return;
      let floor = 0;
      const lanes = readLanes(AI_TASKS_LANE).filter((l) => !isRailLane(l, vh));
      for (let pass = 0; pass < 5; pass++) {
        const at = { x: rect.x, y: vh - (BASE_BOTTOM + floor) - PILL_MEASURED.height, width: rect.width, height: PILL_MEASURED.height };
        const hit = lanes.find(
          (l) => l.x < at.x + at.width && at.x < l.x + l.width && l.y < at.y + at.height && at.y < l.y + l.height,
        );
        if (!hit) break;
        const next = vh - hit.y + LANE_GAP_PX - BASE_BOTTOM;
        if (next <= floor) break;
        floor = next;
      }
      setLaneFloor(floor);
    };
    settle();
    return subscribeLanes(settle);
  }, []);

  // Claim where the pill actually is, base corner at rest, lifted while a
  // lane is below it — so the ⌘K hint reads this lane and stacks above it
  // instead of rendering straight through it. x/width/height come from the
  // box; y is derived from the floor because a bottom-only move keeps
  // x/width/height but the point of this claim is the y that just changed.
  useEffect(() => {
    const publish = () => {
      const el = pillRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        reserveLane(AI_TASKS_LANE, {
          x: r.x,
          y: window.innerHeight - (BASE_BOTTOM + laneFloor) - r.height,
          width: r.width,
          height: r.height,
        });
      }
    };
    publish();
    window.addEventListener('resize', publish);
    return () => {
      window.removeEventListener('resize', publish);
      releaseLane(AI_TASKS_LANE);
    };
    // `open` changes the section's height (the result body is in-flow below
    // the pill), so the claim re-publishes for it too.
  }, [laneFloor, open]);
  // The completion announcement: the newest terminal task, one measured
  // sentence. Its own role=status region — scoped to task completions, not a
  // second mouth for the presence's announcements (a11yLiveRegion's rule:
  // two regions for the same message interleave and the operator hears
  // neither whole).
  const lastTerminal = tasks.find((task) => task.status !== 'running' && task.terminal_at !== null);

  return (
    <section
      ref={pillRef}
      className="ai-tasks"
      style={{ bottom: BASE_BOTTOM + laneFloor }}
      aria-label="Governed platform tasks"
    >
      <button
        type="button"
        className={`ai-tasks__pill ${HIT_AREA} ${FOCUS_RING}`}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        Platform tasks
        {tasks.some((task) => task.status === 'running') && (
          <span className="ai-tasks__dot" aria-hidden="true" />
        )}
      </button>
      {open && (
        <div className="ai-tasks__body" role="region" aria-label="Governed task results">
          <span className="ai-tasks__announcer" role="status">
            {lastTerminal ? terminalAnnouncement(lastTerminal) : ''}
          </span>
          <div className="ai-tasks__row">
            <button
              type="button"
              className={`ai-tasks__run ${HIT_AREA} ${FOCUS_RING}`}
              disabled={starting}
              onClick={() => void start('platform_health_sweep')}
            >
              {starting ? 'Requesting…' : TASK_KIND_LABEL.platform_health_sweep}
            </button>
          </div>
          <div className="ai-tasks__row">
            <button
              type="button"
              className={`ai-tasks__run ${HIT_AREA} ${FOCUS_RING}`}
              disabled={starting}
              onClick={() => void start('model_route_sweep')}
            >
              {starting ? 'Requesting…' : TASK_KIND_LABEL.model_route_sweep}
            </button>
          </div>
          {error && <p className="ai-tasks__error" role="alert">{error}</p>}
          {tasks.length === 0 && !error && (
            <p className="ai-tasks__empty">No governed tasks yet — what you run is listed here, and stays restorable for this session.</p>
          )}
          <ul className="ai-tasks__list">
            {tasks.slice(0, 5).map((task) => (
              <li key={task.id} className="ai-tasks__task" data-status={task.status}>
                <div className="ai-tasks__task-head">
                  <span className="ai-tasks__kind">{TASK_KIND_LABEL[task.kind] ?? task.kind}</span>
                  <span className="ai-tasks__status">{STATUS_LABEL[task.status] ?? task.status}</span>
                  {task.status === 'running' && (
                    <button
                      type="button"
                      className={`ai-tasks__cancel ${HIT_AREA} ${FOCUS_RING}`}
                      disabled={task.cancel_requested}
                      onClick={() => void cancel(task.id)}
                    >
                      {task.cancel_requested ? 'cancelling…' : 'cancel'}
                    </button>
                  )}
                </div>
                <ol className="ai-tasks__steps">
                  {task.steps.map((step) => (
                    <li key={step.tool} className="ai-tasks__step" data-step={step.status}>
                      <span className="ai-tasks__tool">{step.tool}</span>
                      <span className="ai-tasks__step-status">{STEP_LABEL[step.status] ?? step.status}</span>
                      {step.status === 'refused' && step.reason_codes && step.reason_codes.length > 0 && (
                        <span className="ai-tasks__why">{step.reason_codes.join(', ')}</span>
                      )}
                      {step.status === 'error' && step.error && (
                        <span className="ai-tasks__why">{step.error}</span>
                      )}
                    </li>
                  ))}
                </ol>
              </li>
            ))}
          </ul>
          <p className="ai-tasks__note">Read-only, both gates on every step. History lives with the API process — a restart clears it, and this panel says so rather than pretending.</p>
        </div>
      )}
    </section>
  );
}
