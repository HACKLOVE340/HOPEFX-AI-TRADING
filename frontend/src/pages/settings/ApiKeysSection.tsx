// settings/ApiKeysSection.tsx — Create, list, and revoke API keys
import React, { useState, useEffect } from 'react';
import { api } from '../../hooks/useApi';
import { useConfirm } from '../../components/ConfirmDialog';
import { useToast } from '../../components/Toast';
import type { ApiKey } from './types';
import { Card, SectionHeader, Field, Input, Button, StatusBadge } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useStore, selectUser } from '../../store';
import { CheckCircle2, ClipboardList, KeyRound, XCircle } from 'lucide-react';
const ApiKeysSection: React.FC = () => {
  const confirm = useConfirm();
  const toast   = useToast();
  const user    = useStore(selectUser);
  // 'admin' is offered only to staff — and validated server-side regardless, so
  // hiding the chip is convenience rather than the boundary.
  const isOperator = user?.role === 'admin' || user?.role === 'superadmin';
  const SCOPE_OPTIONS = isOperator ? ['read', 'trade', 'admin'] : ['read', 'trade'];
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [newKeyName, setNewKeyName] = useState('');
  const [newKeyScopes, setNewKeyScopes] = useState<string[]>(['read']);
  const [revealedKey, setRevealedKey] = useState<{ key_id: string; api_key: string } | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);
  const [createError, setCreateError] = useState('');
  const [loadError, setLoadError] = useState('');

  const load = React.useCallback(() => {
    setLoading(true);
    setLoadError('');
    api.get<{ api_keys: ApiKey[] }>('/settings/api-keys')
      // Defence in depth: the server no longer returns revoked keys, but a
      // revoked key must never be listed as active even against an older build.
      .then((r) => setKeys((r.data.api_keys ?? []).filter((k) => !k.revoked)))
      .catch((err: unknown) => {
        console.warn('[Settings/ApiKeys] load:', err);
        // "No keys yet" and "we couldn't check" are different answers, and only
        // one of them means it is safe to assume nothing is live.
        setLoadError(extractApiError(err, 'Could not load your API keys.'));
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleCreate = async () => {
    if (!newKeyName.trim()) { setCreateError('Key name is required.'); return; }
    setCreating(true);
    setCreateError('');
    try {
      const res = await api.post<{ key_id: string; api_key: string; name: string; scopes: string[] }>(
        '/settings/api-keys',
        { name: newKeyName.trim(), scopes: newKeyScopes },
      );
      setRevealedKey({ key_id: res.data.key_id, api_key: res.data.api_key });
      setKeys((prev) => [...prev, {
        key_id: res.data.key_id,
        name: res.data.name,
        scopes: res.data.scopes,
        key_prefix: res.data.api_key.slice(0, 10) + '…',
        created_at: new Date().toISOString(),
        last_used: null,
        revoked: false,
      }]);
      setNewKeyName('');
      setNewKeyScopes(['read']);
    } catch (err: unknown) {
      setCreateError(extractApiError(err, 'Failed to create API key.'));
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (keyId: string) => {
    const ok = await confirm({
      title: 'Revoke API key?',
      description: 'This key will stop working immediately. Any integrations using it will break.',
      confirmLabel: 'Revoke key',
      variant: 'danger',
    });
    if (!ok) return;
    setRevoking(keyId);
    try {
      await api.delete(`/settings/api-keys/${keyId}`);
      setKeys((prev) => prev.filter((k) => k.key_id !== keyId));
      if (revealedKey?.key_id === keyId) setRevealedKey(null);
      toast.success('API key revoked.');
    } catch (err: unknown) {
      toast.error('Failed to revoke key.');
      console.warn('[Settings/ApiKeys] revoke:', err);
    } finally {
      setRevoking(null);
    }
  };

  const toggleScope = (scope: string) => {
    setNewKeyScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope],
    );
  };

  return (
    <div>
      <SectionHeader icon={<KeyRound size={18} aria-hidden />} title="API Keys" description="Generate keys to access HOPEFX programmatically. Keys are shown once — store them securely." />

      {/* Revealed key banner */}
      {revealedKey && (
        <div style={{
          padding: '16px 20px', background: 'var(--gain)', border: '1px solid var(--gain)',
          borderRadius: 12, marginBottom: 'var(--space-20)',
        }}>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--gain)', marginBottom: 'var(--space-8)' }}>
            <CheckCircle2 size="1em" aria-hidden /> API key created — copy it now. It will not be shown again.
          </div>
          <div style={{
            fontFamily: 'JetBrains Mono, monospace', fontSize: 'var(--fs-body)', color: 'var(--text-strong)',
            background: 'var(--surface)', padding: '10px 14px', borderRadius: 8,
            wordBreak: 'break-all', letterSpacing: '0.02em',
          }}>
            {revealedKey.api_key}
          </div>
          <div style={{ display: 'flex', gap: 'var(--space-10)', marginTop: 'var(--space-10)' }}>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => navigator.clipboard.writeText(revealedKey.api_key)}
            >
              <ClipboardList size="1em" aria-hidden /> Copy
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setRevealedKey(null)}
              style={{ color: 'var(--text-muted)' }}
            >
              Dismiss
            </Button>
          </div>
        </div>
      )}

      {/* Create new key */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>
          Create new key
        </h3>
        <Field label="Key name" description="A label to identify this key (e.g. 'My trading bot').">
          <Input
            value={newKeyName}
            onChange={(e) => setNewKeyName(e.target.value)}
            placeholder="My trading bot"
            maxLength={60}
          />
        </Field>
        <Field label="Scopes" description="Permissions granted to this key.">
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            {SCOPE_OPTIONS.map((scope) => (
              <button
                key={scope}
                onClick={() => toggleScope(scope)}
                style={{
                  padding: '6px 14px', borderRadius: 20, fontSize: 'var(--fs-body)', fontWeight: 600,
                  cursor: 'pointer', transition: 'all 0.15s',
                  background: newKeyScopes.includes(scope) ? 'var(--accent-soft)' : 'var(--surface)',
                  border: `1px solid ${newKeyScopes.includes(scope) ? 'var(--link)' : 'var(--border-strong)'}`,
                  color: newKeyScopes.includes(scope) ? 'var(--link)' : 'var(--text-muted)',
                }}
              >
                {scope}
              </button>
            ))}
          </div>
        </Field>
        {createError && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', marginBottom: 'var(--space-10)' }}><XCircle size="1em" aria-hidden /> {createError}</div>}
        <Button
          onClick={handleCreate}
          loading={creating}
          disabled={!newKeyName.trim() || newKeyScopes.length === 0}
        >
          Generate key
        </Button>
      </Card>

      {/* Existing keys */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>
          Active keys
        </h3>
        {loading ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading keys…</div>
        ) : loadError ? (
          <ErrorBanner message={`${loadError} This is not the same as having none — do not assume no keys are live.`} />
        ) : keys.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>No API keys yet.</div>
        ) : (
          keys.map((key) => (
            <div key={key.key_id} style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start',
              padding: '14px 0', borderBottom: '1px solid var(--border)',
            }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-4)' }}>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{key.name}</span>
                  <StatusBadge status="info" label={key.scopes.join(', ')} />
                </div>
                <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-2)' }}>
                  {key.key_prefix}
                </div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
                  Created {new Date(key.created_at).toLocaleDateString()}
                  {key.last_used && ` · Last used ${new Date(key.last_used).toLocaleDateString()}`}
                </div>
              </div>
              <Button
                variant="danger"
                size="sm"
                loading={revoking === key.key_id}
                onClick={() => handleRevoke(key.key_id)}
                style={{ marginLeft: 'var(--space-12)', flexShrink: 0 }}
              >
                Revoke
              </Button>
            </div>
          ))
        )}
      </Card>
    </div>
  );
};

export default ApiKeysSection;
