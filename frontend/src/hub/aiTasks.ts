/**
 * hub/aiTasks.ts — the operator side of the governed-task gate (ADR 0054).
 *
 * A read-only task is requested, its progress streams back, and what ran is
 * kept and restorable. The transport degrades honestly: server-sent events
 * when the browser has them, polling when it does not — a client without
 * EventSource is not shown a fake live view, it polls the same measured
 * state. Everything here reads task state the server owns; nothing local
 * guesses what a tool "probably" returned.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../hooks/useApi';

export type TaskStepStatus = 'pending' | 'running' | 'ok' | 'refused' | 'error';
export type TaskStatus = 'running' | 'completed' | 'cancelled' | 'failed';

export interface TaskStep {
  tool: string;
  status: TaskStepStatus;
  allowed?: boolean;
  reason_codes?: string[];
  value?: unknown;
  truncated?: boolean;
  error?: string;
  finished_at?: string;
}

export interface AiTask {
  id: string;
  kind: string;
  operator: string;
  created_at: string;
  status: TaskStatus;
  cancel_requested: boolean;
  terminal_at: string | null;
  error: string | null;
  steps: TaskStep[];
  storage: string;
}

const POLL_MS = 800;

export const TASK_KIND_LABEL: Record<string, string> = {
  platform_health_sweep: 'Platform health sweep (read-only)',
  model_route_sweep: 'Model route sweep (read-only)',
};

/** The one sentence a finished task deserves spoken back. Measured counts
 *  off the task's own steps — answered, refused, failed — never a bare
 *  "done". */
export function terminalAnnouncement(task: AiTask): string {
  const label = TASK_KIND_LABEL[task.kind] ?? task.kind;
  const answered = task.steps.filter((step) => step.status === 'ok').length;
  const refused = task.steps.filter((step) => step.status === 'refused').length;
  const failed = task.steps.filter((step) => step.status === 'error').length;
  const total = task.steps.length;
  if (task.status === 'cancelled') {
    return `${label} cancelled; ${answered} of ${total} steps had answered.`;
  }
  const parts: string[] = [`${answered} of ${total} steps answered`];
  if (refused > 0) parts.push(`${refused} refused`);
  if (failed > 0) parts.push(`${failed} failed`);
  return `${label} finished: ${parts.join(', ')}.`;
}

export function useAiTasks() {
  const [tasks, setTasks] = useState<AiTask[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const streamsRef = useRef(new Map<string, EventSource>());
  const pollRef = useRef(new Map<string, ReturnType<typeof setInterval>>());

  const stopWatching = useCallback((id: string) => {
    const stream = streamsRef.current.get(id);
    if (stream) {
      stream.close();
      streamsRef.current.delete(id);
    }
    const poll = pollRef.current.get(id);
    if (poll) {
      clearInterval(poll);
      pollRef.current.delete(id);
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const res = await api.get<{ tasks: AiTask[] }>('/ai-core/tasks');
      setTasks(res.data.tasks);
      setError(null);
      return res.data.tasks;
    } catch {
      setError('The task surface could not be reached — nothing is claimed about task state.');
      return [];
    }
  }, []);

  /** Watch one running task: SSE when the browser has it, polling when not. */
  const watch = useCallback((id: string) => {
    if (typeof EventSource === 'undefined') {
      const poll = setInterval(() => {
        void api.get<AiTask>(`/ai-core/tasks/${id}`).then((res) => {
          const record = res.data;
          setTasks((prev) => prev.map((task) => (task.id === id ? record : task)));
          if (record.status !== 'running') {
            stopWatching(id);
            void refresh();
          }
        }).catch(() => { /* the next tick reports it */ });
      }, POLL_MS);
      pollRef.current.set(id, poll);
      return;
    }
    const stream = new EventSource(`/api/ai-core/tasks/${id}/stream`, { withCredentials: true });
    streamsRef.current.set(id, stream);
    const apply = (record: Partial<AiTask> & { steps?: TaskStep[] }) => {
      setTasks((prev) => prev.map((task) => (task.id === id ? { ...task, ...record } : task)));
    };
    stream.addEventListener('snapshot', (event) => {
      apply(JSON.parse((event as MessageEvent).data));
    });
    stream.addEventListener('progress', (event) => {
      const data = JSON.parse((event as MessageEvent).data) as { index: number; step: TaskStep; status: TaskStatus };
      setTasks((prev) =>
        prev.map((task) => {
          if (task.id !== id) return task;
          const steps = task.steps.map((step, i) => (i === data.index ? data.step : step));
          return { ...task, steps, status: data.status };
        }),
      );
    });
    stream.addEventListener('terminal', (event) => {
      const data = JSON.parse((event as MessageEvent).data) as { status: TaskStatus; error: string | null };
      apply({ status: data.status, error: data.error });
      stopWatching(id);
      void refresh();
    });
    stream.onerror = () => {
      // The stream dropped — degrade to polling the same state, never to a guess.
      stopWatching(id);
      watch(id);
    };
  }, [refresh, stopWatching]);

  // Restore on mount: whatever this process still holds, the panel shows.
  useEffect(() => {
    let live = true;
    const streams = streamsRef.current;
    const polls = pollRef.current;
    void refresh().then((restored) => {
      if (!live) return;
      for (const task of restored) {
        if (task.status === 'running') watch(task.id);
      }
    });
    return () => {
      live = false;
      for (const id of [...streams.keys()]) streams.get(id)?.close();
      streams.clear();
      for (const poll of polls.values()) clearInterval(poll);
      polls.clear();
    };
  }, [refresh, watch]);

  const start = useCallback(async (kind: string) => {
    setStarting(true);
    try {
      const res = await api.post<{ task: AiTask }>('/ai-core/tasks', { kind });
      setTasks((prev) => [res.data.task, ...prev.filter((task) => task.id !== res.data.task.id)]);
      setError(null);
      watch(res.data.task.id);
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setError(detail ?? 'The task was refused before it started.');
    } finally {
      setStarting(false);
    }
  }, [watch]);

  const cancel = useCallback(async (id: string) => {
    try {
      const res = await api.post<{ task: AiTask }>(`/ai-core/tasks/${id}/cancel`);
      setTasks((prev) => prev.map((task) => (task.id === id ? res.data.task : task)));
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setError(detail ?? 'The cancel request was refused.');
    }
  }, []);

  return { tasks, error, starting, start, cancel, refresh };
}
