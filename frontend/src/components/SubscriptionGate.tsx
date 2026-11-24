/**
 * SubscriptionGate.tsx
 * Wraps any route/component and blocks access if the user's plan is below
 * the required tier. Admins always pass through.
 */

import React from 'react';
import { Lock } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useStore, selectUser, selectPlan } from '../store';
import { hasFeatureAccess, PLAN_LABELS, PLAN_COLORS, requiredPlan } from '../lib/subscription';
import type { Plan } from '../lib/subscription';

interface Props {
  featureKey: string;
  children: React.ReactNode;
}

const SubscriptionGate: React.FC<Props> = ({ featureKey, children }) => {
  const user    = useStore(selectUser);
  const plan    = useStore(selectPlan);
  const navigate = useNavigate();

  // user is null while AuthGuard is syncing the role from /api/auth/me.
  // Return a spinner rather than null (blank) or the upgrade wall (wrong role).
  if (!user) {
    return (
      <div style={{
        minHeight: '60vh', flex: '1 0 auto', display: 'flex', alignItems: 'center',
        justifyContent: 'center', background: 'var(--surface)',
      }}>
        <div style={{
          width: 28, height: 28, borderRadius: '50%',
          border: '3px solid var(--border)', borderTopColor: 'var(--link)',
          animation: 'spin 0.7s linear infinite',
        }} />
        <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    );
  }

  if (hasFeatureAccess(user.role, plan, featureKey)) {
    return <>{children}</>;
  }

  const needed      = requiredPlan(featureKey) as Plan;
  const neededLabel = PLAN_LABELS[needed];
  const neededColor = PLAN_COLORS[needed];

  return (
    <div style={{
      minHeight: '60vh', flex: '1 0 auto', display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: 'var(--surface)', padding: 'var(--space-40)',
    }}>
      <div style={{
        maxWidth: 440, textAlign: 'center',
        background: 'var(--raised)', border: '1px solid var(--border-strong)',
        borderRadius: 16, padding: '40px 36px',
      }}>
        <div style={{
          width: 56, height: 56, borderRadius: '50%',
          background: `color-mix(in srgb, ${neededColor} 9%, transparent)`, border: `2px solid color-mix(in srgb, ${neededColor} 25%, transparent)`,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          margin: '0 auto 20px', fontSize: 'var(--fs-head)',
        }}>
          <Lock size={26} strokeWidth={1.75} aria-hidden />
        </div>

        <h2 style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 10px' }}>
          {neededLabel} plan required
        </h2>
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '0 0 28px', lineHeight: 1.6 }}>
          This feature is available on the{' '}
          <span style={{ color: neededColor, fontWeight: 600 }}>{neededLabel}</span> plan and above.
          Upgrade to unlock it.
        </p>

        <div style={{ display: 'flex', gap: 'var(--space-12)', justifyContent: 'center' }}>
          <button
            onClick={() => navigate('/upgrade')}
            style={{
              background: neededColor, border: 'none', borderRadius: 8,
              color: 'var(--text)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600,
              padding: '10px 24px',
            }}
          >
            Upgrade now
          </button>
          <button
            onClick={() => navigate(-1)}
            style={{
              background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 8,
              color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 500,
              padding: '10px 20px',
            }}
          >
            Go back
          </button>
        </div>
      </div>
    </div>
  );
};

export default SubscriptionGate;
