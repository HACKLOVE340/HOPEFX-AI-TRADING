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

import React, { useState } from 'react';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';
import { TASK_KIND_LABEL, terminalAnnouncement, useAiTasks } from './aiTasks';
import './AiTaskPanel.css';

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
  // The completion announcement: the newest terminal task, one measured
  // sentence. Its own role=status region — scoped to task completions, not a
  // second mouth for the presence's announcements (a11yLiveRegion's rule:
  // two regions for the same message interleave and the operator hears
  // neither whole).
  const lastTerminal = tasks.find((task) => task.status !== 'running' && task.terminal_at !== null);

  return (
    <section className="ai-tasks" aria-label="Governed platform tasks">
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
