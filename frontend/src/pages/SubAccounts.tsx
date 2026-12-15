/**
 * SubAccounts — manage sub-accounts and trading teams.
 *
 * Backend:
 *   GET/POST/PATCH/DELETE /api/accounts/sub-accounts
 *   GET/POST              /api/accounts/teams
 *   POST/PATCH/DELETE     /api/accounts/teams/{id}/members
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { DataTable, type Column } from '../components/DataTable';
import { Badge, type BadgeVariant } from '../components/Badge';
import { Modal } from '../components/Modal';
import { Spinner } from '../components/Spinner';
import { ErrorBanner } from '../components/ErrorBanner';
import { EmptyState } from '../components/EmptyState';
import { MetricCard } from '../components/MetricCard';
import { Banknote, BarChart3, FolderTree, TrendingUp, Users, Zap } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

interface SubAccount {
  account_id: string;
  label: string;
  broker: string;
  balance: number;
  equity: number;
  daily_pnl: number;
  active: boolean;
  created_at: string;
}

interface TeamMember {
  user_id: string;
  username: string;
  email: string;
  role: string;
  joined_at: string;
}

interface Team {
  team_id: string;
  name: string;
  creator_id: string;
  created_at: string;
  members: TeamMember[];
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const ROLE_VARIANT: Record<string, BadgeVariant> = {
  admin:   'danger',
  manager: 'warning',
  trader:  'info',
  viewer:  'neutral',
};

/** Sum of the measured values; null when any is missing, so a gap is never drawn as part of a total. */
function sumMeasured(values: Array<number | null | undefined>): number | null {
  let t = 0;
  for (const v of values) {
    if (typeof v !== 'number' || !Number.isFinite(v)) return null;
    t += v;
  }
  return t;
}

function fmt(n: number | null | undefined, prefix = '$'): string {
  if (n == null || !Number.isFinite(n)) return '—';
  return `${prefix}${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

// ── Sub-account columns ───────────────────────────────────────────────────────

function buildAccCols(
  onEdit: (a: SubAccount) => void,
  onDelete: (a: SubAccount) => void,
): Column<SubAccount>[] {
  return [
    {
      key: 'label',
      header: 'Label',
      sortKey: 'label',
      sortable: true,
      render: (r) => <span style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{r.label}</span>,
    },
    {
      key: 'broker',
      header: 'Broker',
      render: (r) => <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{r.broker}</span>,
    },
    {
      key: 'balance',
      header: 'Balance',
      align: 'right',
      sortKey: 'balance',
      sortable: true,
      render: (r) => <span style={{ fontFamily: 'monospace' }}>{fmt(r.balance)}</span>,
      total: (rows) => <span style={{ fontFamily: 'monospace' }}>{fmt(sumMeasured(rows.map((r) => r.balance)))}</span>,
    },
    {
      key: 'equity',
      header: 'Equity',
      align: 'right',
      sortKey: 'equity',
      sortable: true,
      render: (r) => <span style={{ fontFamily: 'monospace' }}>{fmt(r.equity)}</span>,
      total: (rows) => <span style={{ fontFamily: 'monospace' }}>{fmt(sumMeasured(rows.map((r) => r.equity)))}</span>,
    },
    {
      key: 'daily_pnl',
      header: 'Daily P&L',
      align: 'right',
      sortKey: 'daily_pnl',
      sortable: true,
      render: (r) => (
        <span style={{ color: r.daily_pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontFamily: 'monospace', fontWeight: 600 }}>
          {r.daily_pnl >= 0 ? '+' : ''}{fmt(r.daily_pnl)}
        </span>
      ),
    },
    {
      key: 'active',
      header: 'Status',
      render: (r) => <Badge variant={r.active ? 'success' : 'neutral'}>{r.active ? 'Active' : 'Inactive'}</Badge>,
    },
    {
      key: 'actions',
      header: '',
      width: '100px',
      render: (r) => (
        <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
          <button onClick={() => onEdit(r)} style={btnStyle}>Edit</button>
          <button onClick={() => onDelete(r)} style={{ ...btnStyle, color: 'var(--loss)', border: '1px solid rgb(var(--loss-rgb) / 0.3)' }}>Del</button>
        </div>
      ),
    },
  ];
}

// ── Team member columns ───────────────────────────────────────────────────────

function buildMemberCols(
  onRoleChange: (m: TeamMember) => void,
  onRemove: (m: TeamMember) => void,
): Column<TeamMember>[] {
  return [
    {
      key: 'username',
      header: 'Username',
      sortKey: 'username',
      sortable: true,
      render: (r) => <span style={{ color: 'var(--link)', fontWeight: 600 }}>{r.username}</span>,
    },
    {
      key: 'email',
      header: 'Email',
      render: (r) => <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{r.email}</span>,
    },
    {
      key: 'role',
      header: 'Role',
      render: (r) => <Badge variant={ROLE_VARIANT[r.role] ?? 'neutral'}>{r.role}</Badge>,
    },
    {
      key: 'joined_at',
      header: 'Joined',
      render: (r) => (
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
          {new Date(r.joined_at).toLocaleDateString()}
        </span>
      ),
    },
    {
      key: 'actions',
      header: '',
      width: '120px',
      render: (r) => (
        <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
          <button onClick={() => onRoleChange(r)} style={btnStyle}>Role</button>
          <button onClick={() => onRemove(r)} style={{ ...btnStyle, color: 'var(--loss)', border: '1px solid rgb(var(--loss-rgb) / 0.3)' }}>Remove</button>
        </div>
      ),
    },
  ];
}

// ── Page ──────────────────────────────────────────────────────────────────────

const SubAccounts: React.FC = () => {
  const navigate = useNavigate();
  const [accounts, setAccounts]   = useState<SubAccount[]>([]);
  const [teams, setTeams]         = useState<Team[]>([]);
  const [selectedTeam, setSelectedTeam] = useState<Team | null>(null);
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState<string | null>(null);

  // Modals
  const [showCreateAcc, setShowCreateAcc]   = useState(false);
  const [showCreateTeam, setShowCreateTeam] = useState(false);
  const [showInvite, setShowInvite]         = useState(false);
  const [editAcc, setEditAcc]               = useState<SubAccount | null>(null);

  // Form state
  const [newAccLabel, setNewAccLabel]   = useState('');
  const [newAccBroker, setNewAccBroker] = useState('oanda_paper');
  const [newAccBalance, setNewAccBalance] = useState('10000');
  const [newTeamName, setNewTeamName]   = useState('');
  const [inviteUserId, setInviteUserId] = useState('');
  const [inviteUsername, setInviteUsername] = useState('');
  const [inviteEmail, setInviteEmail]   = useState('');
  const [inviteRole, setInviteRole]     = useState('trader');
  const [saving, setSaving]             = useState(false);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [accRes, teamRes] = await Promise.all([
        api.get<{ accounts: SubAccount[] }>('/accounts/sub-accounts'),
        api.get<{ teams: Team[] }>('/accounts/teams'),
      ]);
      if (!mountedRef.current) return;
      const accounts = accRes.data.accounts ?? [];
      const teams    = teamRes.data.teams ?? [];
      setAccounts(accounts);
      setTeams(teams);
      const firstTeam = teams[0];
      if (firstTeam && !selectedTeam) {
        setSelectedTeam(firstTeam);
      }
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load accounts'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [selectedTeam]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Sub-account actions ──────────────────────────────────────────────────

  const handleCreateAcc = async () => {
    setSaving(true);
    try {
      await api.post('/accounts/sub-accounts', {
        label: newAccLabel,
        broker: newAccBroker,
        initial_balance: parseFloat(newAccBalance) || 10000,
      });
      setShowCreateAcc(false);
      setNewAccLabel('');
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Create failed'));
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteAcc = async (acc: SubAccount) => {
    if (!confirm(`Delete sub-account "${acc.label}"?`)) return;
    try {
      await api.delete(`/accounts/sub-accounts/${acc.account_id}`);
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Delete failed'));
    }
  };

  const handleEditAcc = async () => {
    if (!editAcc) return;
    setSaving(true);
    try {
      await api.patch(`/accounts/sub-accounts/${editAcc.account_id}`, {
        label: editAcc.label,
        active: editAcc.active,
      });
      setEditAcc(null);
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Update failed'));
    } finally {
      setSaving(false);
    }
  };

  // ── Team actions ─────────────────────────────────────────────────────────

  const handleCreateTeam = async () => {
    setSaving(true);
    try {
      await api.post('/accounts/teams', { name: newTeamName });
      setShowCreateTeam(false);
      setNewTeamName('');
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Create team failed'));
    } finally {
      setSaving(false);
    }
  };

  const handleInvite = async () => {
    if (!selectedTeam) return;
    setSaving(true);
    try {
      await api.post(`/accounts/teams/${selectedTeam.team_id}/members`, {
        user_id: inviteUserId,
        username: inviteUsername,
        email: inviteEmail,
        role: inviteRole,
      });
      setShowInvite(false);
      setInviteUserId('');
      setInviteUsername('');
      setInviteEmail('');
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Invite failed'));
    } finally {
      setSaving(false);
    }
  };

  const handleRemoveMember = async (member: TeamMember) => {
    if (!selectedTeam) return;
    if (!confirm(`Remove ${member.username} from team?`)) return;
    try {
      await api.delete(`/accounts/teams/${selectedTeam.team_id}/members/${member.user_id}`);
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Remove failed'));
    }
  };

  const handleRoleChange = async (member: TeamMember) => {
    if (!selectedTeam) return;
    const newRole = prompt(`New role for ${member.username} (admin/manager/trader/viewer):`, member.role);
    if (!newRole || !['admin', 'manager', 'trader', 'viewer'].includes(newRole)) return;
    try {
      await api.patch(`/accounts/teams/${selectedTeam.team_id}/members/${member.user_id}`, { role: newRole });
      await load();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Role update failed'));
    }
  };

  // ── Derived metrics ───────────────────────────────────────────────────────

  const totalBalance = accounts.reduce((s, a) => s + (a.balance ?? 0), 0);
  const totalEquity  = accounts.reduce((s, a) => s + (a.equity ?? 0), 0);
  const totalPnl     = accounts.reduce((s, a) => s + (a.daily_pnl ?? 0), 0);

  const accCols    = buildAccCols((a) => setEditAcc({ ...a }), handleDeleteAcc);
  const memberCols = buildMemberCols(handleRoleChange, handleRemoveMember);
  const currentMembers = selectedTeam?.members ?? [];

  return (
    <PageShell width="wide"
        title="Sub-Accounts & Teams"
        subtitle="Manage trading accounts and team access"
        actions={
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <button onClick={() => navigate('/trade')}
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--link) 12%, var(--surface))', border: '1px solid rgb(var(--link-rgb) / 0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <Zap size="1em" aria-hidden style={{ verticalAlign: '-2px' }} /> Trade
            </button>
            <button onClick={() => setShowCreateAcc(true)} style={s.primaryBtn}>+ Sub-Account</button>
            <button onClick={() => setShowCreateTeam(true)} style={s.secondaryBtn}>+ Team</button>
          </div>
        }
    >

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} style={{ marginBottom: 'var(--space-16)' }} />}

      {/* Summary metrics */}
      <div style={s.metrics}>
        <MetricCard label="Total Balance"  value={fmt(totalBalance)}  icon={<Banknote size={18} aria-hidden />} loading={loading} />
        <MetricCard label="Total Equity"   value={fmt(totalEquity)}   icon={<BarChart3 size={18} aria-hidden />} loading={loading} />
        <MetricCard
          label="Daily P&L"
          value={fmt(totalPnl)}
          delta={totalPnl >= 0 ? `+${fmt(totalPnl)}` : fmt(totalPnl)}
          deltaPositive={totalPnl >= 0}
          icon={<TrendingUp size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard label="Sub-Accounts"   value={accounts.length}    icon={<FolderTree size={18} aria-hidden />} loading={loading} />
      </div>

      {/* Sub-accounts table */}
      <section style={s.section}>
        <h2 style={s.sectionTitle}>Sub-Accounts</h2>
        {!loading && accounts.length === 0 ? (
          <EmptyState
            icon={FolderTree}
            title="No sub-accounts yet"
            description="Create a sub-account to track separate P&L, risk limits, or broker connections."
            action={<button onClick={() => setShowCreateAcc(true)} style={s.primaryBtn}>Create Sub-Account</button>}
          />
        ) : (
          <DataTable<SubAccount>
            columns={accCols}
            data={accounts}
            rowKey={(r) => r.account_id}
            loading={loading}
            pageSize={10}
            exportFilename="sub-accounts"
          />
        )}
      </section>

      {/* Teams section */}
      <section style={s.section}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-12)' }}>
          <h2 style={s.sectionTitle}>Teams</h2>
          {teams.length > 1 && (
            <select
              value={selectedTeam?.team_id ?? ''}
              onChange={(e) => setSelectedTeam(teams.find((t) => t.team_id === e.target.value) ?? null)}
              style={s.select}
            >
              {teams.map((t) => (
                <option key={t.team_id} value={t.team_id}>{t.name}</option>
              ))}
            </select>
          )}
          {selectedTeam && (
            <button onClick={() => setShowInvite(true)} style={s.secondaryBtn}>+ Invite Member</button>
          )}
        </div>

        {!loading && teams.length === 0 ? (
          <EmptyState
            icon={Users}
            title="No teams yet"
            description="Create a team to collaborate with other traders and share strategies."
            action={<button onClick={() => setShowCreateTeam(true)} style={s.primaryBtn}>Create Team</button>}
          />
        ) : selectedTeam ? (
          <DataTable<TeamMember>
            columns={memberCols}
            data={currentMembers}
            rowKey={(r) => r.user_id}
            loading={loading}
            pageSize={20}
          />
        ) : null}
      </section>

      {/* ── Modals ─────────────────────────────────────────────────────────── */}

      {/* Create sub-account */}
      <Modal
        open={showCreateAcc}
        onClose={() => setShowCreateAcc(false)}
        title="Create Sub-Account"
        footer={
          <>
            <button onClick={() => setShowCreateAcc(false)} style={s.cancelBtn}>Cancel</button>
            <button onClick={handleCreateAcc} disabled={saving || !newAccLabel} style={s.primaryBtn}>
              {saving ? <Spinner size="sm" /> : 'Create'}
            </button>
          </>
        }
      >
        <div style={s.formGrid}>
          <label id="subaccounts-label-label" htmlFor="subaccounts-label" style={s.label}>Label</label>
          <input id="subaccounts-label" aria-labelledby="subaccounts-label-label"
            value={newAccLabel}
            onChange={(e) => setNewAccLabel(e.target.value)}
            placeholder="e.g. Paper Trading"
            style={s.input}
          />
          <label style={s.label}>Broker</label>
          <select value={newAccBroker} onChange={(e) => setNewAccBroker(e.target.value)} style={s.input}>
            <option value="oanda_paper">OANDA Paper</option>
            <option value="oanda_live">OANDA Live</option>
            <option value="ibkr">Interactive Brokers</option>
            <option value="mt5">MetaTrader 5</option>
          </select>
          <label id="subaccounts-initial-balance-label" htmlFor="subaccounts-initial-balance" style={s.label}>Initial Balance ($)</label>
          <input id="subaccounts-initial-balance" aria-labelledby="subaccounts-initial-balance-label"
            type="number"
            value={newAccBalance}
            onChange={(e) => setNewAccBalance(e.target.value)}
            min="0"
            style={s.input}
          />
        </div>
      </Modal>

      {/* Edit sub-account */}
      <Modal
        open={!!editAcc}
        onClose={() => setEditAcc(null)}
        title="Edit Sub-Account"
        footer={
          <>
            <button onClick={() => setEditAcc(null)} style={s.cancelBtn}>Cancel</button>
            <button onClick={handleEditAcc} disabled={saving} style={s.primaryBtn}>
              {saving ? <Spinner size="sm" /> : 'Save'}
            </button>
          </>
        }
      >
        {editAcc && (
          <div style={s.formGrid}>
            <label id="subaccounts-label-2-label" htmlFor="subaccounts-label-2" style={s.label}>Label</label>
            <input id="subaccounts-label-2" aria-labelledby="subaccounts-label-2-label"
              value={editAcc.label}
              onChange={(e) => setEditAcc({ ...editAcc, label: e.target.value })}
              style={s.input}
            />
            <label style={s.label}>Status</label>
            <select
              value={editAcc.active ? 'active' : 'inactive'}
              onChange={(e) => setEditAcc({ ...editAcc, active: e.target.value === 'active' })}
              style={s.input}
            >
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
        )}
      </Modal>

      {/* Create team */}
      <Modal
        open={showCreateTeam}
        onClose={() => setShowCreateTeam(false)}
        title="Create Team"
        footer={
          <>
            <button onClick={() => setShowCreateTeam(false)} style={s.cancelBtn}>Cancel</button>
            <button onClick={handleCreateTeam} disabled={saving || !newTeamName} style={s.primaryBtn}>
              {saving ? <Spinner size="sm" /> : 'Create'}
            </button>
          </>
        }
      >
        <div style={s.formGrid}>
          <label id="subaccounts-team-name-label" htmlFor="subaccounts-team-name" style={s.label}>Team Name</label>
          <input id="subaccounts-team-name" aria-labelledby="subaccounts-team-name-label"
            value={newTeamName}
            onChange={(e) => setNewTeamName(e.target.value)}
            placeholder="e.g. Alpha Desk"
            style={s.input}
          />
        </div>
      </Modal>

      {/* Invite member */}
      <Modal
        open={showInvite}
        onClose={() => setShowInvite(false)}
        title={`Invite to ${selectedTeam?.name ?? 'Team'}`}
        footer={
          <>
            <button onClick={() => setShowInvite(false)} style={s.cancelBtn}>Cancel</button>
            <button
              onClick={handleInvite}
              disabled={saving || !inviteUserId || !inviteUsername}
              style={s.primaryBtn}
            >
              {saving ? <Spinner size="sm" /> : 'Invite'}
            </button>
          </>
        }
      >
        <div style={s.formGrid}>
          <label id="subaccounts-user-id-label" htmlFor="subaccounts-user-id" style={s.label}>User ID</label>
          <input id="subaccounts-user-id" aria-labelledby="subaccounts-user-id-label" value={inviteUserId} onChange={(e) => setInviteUserId(e.target.value)} placeholder="user-xxx" style={s.input} />
          <label id="subaccounts-username-label" htmlFor="subaccounts-username" style={s.label}>Username</label>
          <input id="subaccounts-username" aria-labelledby="subaccounts-username-label" value={inviteUsername} onChange={(e) => setInviteUsername(e.target.value)} placeholder="trader_x" style={s.input} />
          <label id="subaccounts-email-label" htmlFor="subaccounts-email" style={s.label}>Email</label>
          <input id="subaccounts-email" aria-labelledby="subaccounts-email-label" type="email" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="trader@example.com" style={s.input} />
          <label style={s.label}>Role</label>
          <select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)} style={s.input}>
            <option value="viewer">Viewer</option>
            <option value="trader">Trader</option>
            <option value="manager">Manager</option>
            <option value="admin">Admin</option>
          </select>
        </div>
      </Modal>
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const btnStyle: React.CSSProperties = {
  background: 'transparent',
  border: '1px solid var(--border, var(--border-strong))',
  borderRadius: 5,
  color: 'var(--text-dim)',
  cursor: 'pointer',
  fontSize: 'var(--fs-label)',
  padding: '3px 8px',
};

const s: Record<string, React.CSSProperties> = {
  page:    { padding: '24px 28px', maxWidth: 1200 },
  metrics: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-28)' },
  section: { marginBottom: 'var(--space-32)' },
  sectionTitle: { color: 'var(--text, var(--text-strong))', fontSize: 'var(--fs-value)', fontWeight: 600, marginBottom: 'var(--space-12)' },
  primaryBtn: {
    alignItems: 'center', background: 'var(--link)', border: 'none', borderRadius: 6,
    color: 'var(--accent-ink)', cursor: 'pointer', display: 'flex', fontSize: 'var(--fs-body)', fontWeight: 600,
    gap: 'var(--space-6)', padding: '7px 16px',
  },
  secondaryBtn: {
    background: 'transparent', border: '1px solid var(--border, var(--border-strong))', borderRadius: 6,
    color: 'var(--text-muted, var(--text-dim))', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '7px 14px',
  },
  cancelBtn: {
    background: 'transparent', border: '1px solid var(--border, var(--border-strong))', borderRadius: 6,
    color: 'var(--text-muted, var(--text-dim))', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '7px 14px',
  },
  formGrid: { display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' },
  label:    { color: 'var(--text-muted, var(--text-dim))', fontSize: 'var(--fs-body)', fontWeight: 600 },
  input: {
    background: 'var(--surface-raised, var(--raised))', border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6, color: 'var(--text, var(--text-strong))', fontSize: 'var(--fs-body)', outline: 'none', padding: '8px 12px',
  },
  select: {
    background: 'var(--surface, var(--raised))', border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6, color: 'var(--text, var(--text-strong))', fontSize: 'var(--fs-body)', padding: '6px 10px',
  },
};

export default SubAccounts;
