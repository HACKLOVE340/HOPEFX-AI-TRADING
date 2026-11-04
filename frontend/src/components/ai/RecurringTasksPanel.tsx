import React, { useEffect, useState } from 'react';
import { Clock, Coins, RefreshCw, XCircle } from 'lucide-react';
import { aiCoreApi, type RecurringTasksInventory, type RecurringTask } from '../../hooks/useApi';

/**
 * What this deployment does again and again, and which of it costs money.
 *
 * BOPS row 11's screen half. The per-schedule decision belongs to the owner and
 * was already enforced by each loop; what nobody could do was see the set, so
 * "which of these am I paying for?" needed eight files. This is the screen.
 *
 * Four rules, and the reason for each:
 *
 *  - **No controls.** It reports and cannot start, stop or re-time anything. A
 *    toggle here would be a second, weaker door to every spending decision at
 *    once, and the loops own their own safe intervals.
 *  - **`on` is reported, never inferred.** A task running at its default
 *    interval is on even though no variable is set; the row says which source
 *    answered so nobody reads `default` as "somebody turned this on".
 *  - **The spend column is two columns.** A loop that calls a model and a loop
 *    that hands work to something that does are different costs, and the second
 *    is the one that gets missed.
 *  - **A failed read is a refusal.** A blank table and a broken table look the
 *    same to a person, and only one of them is fine.
 */
const chip = (label: string, tone: 'on' | 'off' | 'spend' | 'dispatch'): React.ReactNode => {
  const palette = {
    on: { color: 'var(--success)', border: 'var(--success)' },
    off: { color: 'var(--text-dim)', border: 'var(--border)' },
    spend: { color: 'var(--warning)', border: 'var(--warning)' },
    dispatch: { color: 'var(--text-dim)', border: 'var(--border)' },
  }[tone];
  return (
    <span
      key={label}
      style={{
        display: 'inline-block',
        padding: '0 var(--space-8)',
        marginRight: 'var(--space-6)',
        border: `1px solid ${palette.border}`,
        borderRadius: 'var(--radius-sm)',
        color: palette.color,
        fontSize: 'var(--fs-1)',
        whiteSpace: 'nowrap',
      }}
    >
      {label}
    </span>
  );
};

const rowFor = (task: RecurringTask): React.ReactNode => (
  <tr key={task.key}>
    <td style={{ padding: 'var(--space-8) var(--space-12) var(--space-8) 0', verticalAlign: 'top' }}>
      <div style={{ color: 'var(--text-strong)' }}>{task.title}</div>
      <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-1)' }}>
        <code>{task.env_var}</code>
        {task.depends_on ? ` · needs ${task.depends_on}` : ''}
      </div>
    </td>
    <td style={{ padding: 'var(--space-8) var(--space-12) var(--space-8) 0', verticalAlign: 'top', whiteSpace: 'nowrap' }}>
      {task.on ? chip('running', 'on') : chip('off', 'off')}
    </td>
    <td style={{ padding: 'var(--space-8) var(--space-12) var(--space-8) 0', verticalAlign: 'top', whiteSpace: 'nowrap' }}>
      {task.interval_human ?? '—'}
      <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-1)' }}>
        {/* Which source answered: the loop itself, its default, or the variable. */}
        {task.interval_source}
      </div>
    </td>
    <td style={{ padding: 'var(--space-8) var(--space-12) var(--space-8) 0', verticalAlign: 'top' }}>
      {task.spends_model_calls
        ? chip('spends model calls', 'spend')
        : task.dispatches_paid_work
          ? chip('dispatches paid work', 'dispatch')
          : chip('no spend', 'off')}
    </td>
    <td style={{ padding: 'var(--space-8) 0', verticalAlign: 'top', color: 'var(--text-dim)' }}>
      {task.what_it_does}
    </td>
  </tr>
);

export const RecurringTasksPanel: React.FC = () => {
  const [inventory, setInventory] = useState<RecurringTasksInventory | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = React.useCallback(() => {
    setLoading(true);
    setError('');
    if (typeof aiCoreApi.schedules !== 'function') {
      setError('The schedule inventory is unavailable in this build.');
      setLoading(false);
      return;
    }
    void aiCoreApi
      .schedules()
      .then((response) => setInventory(response.data))
      .catch(() => setError('The schedule inventory could not be read; nothing here is current.'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return <p style={{ color: 'var(--text-dim)', margin: 0 }}>Reading the schedule inventory…</p>;
  }
  if (error) {
    return (
      <p role="alert" style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', color: 'var(--failed)', margin: 0 }}>
        <XCircle size={15} aria-hidden /> {error}
        <button
          type="button"
          onClick={load}
          style={{ marginLeft: 'var(--space-8)', background: 'none', border: '1px solid var(--border)', color: 'inherit', borderRadius: 'var(--radius-sm)', cursor: 'pointer' }}
        >
          Try again
        </button>
      </p>
    );
  }
  if (!inventory || inventory.tasks.length === 0) {
    return (
      <p style={{ color: 'var(--text-dim)', margin: 0 }}>
        No recurring tasks are registered. That is a fact about this build, not a clean bill of health: a loop added
        without a row in <code>ai/schedules.py</code> is invisible here.
      </p>
    );
  }

  const { totals } = inventory;
  return (
    <div>
      <p style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-12)', alignItems: 'center', margin: '0 0 var(--space-12)' }}>
        <span style={{ display: 'flex', gap: 'var(--space-6)', alignItems: 'center' }}>
          <RefreshCw size={14} aria-hidden /> {totals.on} of {totals.tasks} running, {totals.off} off
        </span>
        <span style={{ display: 'flex', gap: 'var(--space-6)', alignItems: 'center', color: totals.spending_now.length ? 'var(--warning)' : 'var(--text-dim)' }}>
          <Coins size={14} aria-hidden />
          {totals.spending_now.length
            ? `spending now: ${totals.spending_now.join(', ')}`
            : 'nothing is spending model calls on a schedule'}
        </span>
        <span style={{ display: 'flex', gap: 'var(--space-6)', alignItems: 'center', color: 'var(--text-dim)' }}>
          <Clock size={14} aria-hidden /> intervals come from the code that runs each loop
        </span>
      </p>

      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-2)' }}>
        <thead>
          <tr style={{ textAlign: 'left', color: 'var(--text-dim)', fontSize: 'var(--fs-1)' }}>
            <th style={{ padding: '0 var(--space-12) var(--space-6) 0' }}>Task</th>
            <th style={{ padding: '0 var(--space-12) var(--space-6) 0' }}>State</th>
            <th style={{ padding: '0 var(--space-12) var(--space-6) 0' }}>Every</th>
            <th style={{ padding: '0 var(--space-12) var(--space-6) 0' }}>Cost</th>
            <th style={{ padding: '0 0 var(--space-6)' }}>What it does</th>
          </tr>
        </thead>
        <tbody>{inventory.tasks.map(rowFor)}</tbody>
      </table>

      {/* The inventory's own limit, in its own words rather than softened. */}
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-1)', margin: 'var(--space-12) 0 0' }}>{inventory.cost_note}</p>
    </div>
  );
};
