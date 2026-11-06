/**
 * TrialBanner.tsx
 * Sticky top banner shown to users on a free trial.
 *
 * Reads trial state from the Zustand store (populated by usePlan).
 * Dismissed per-session via localStorage so it doesn't reappear on
 * every navigation within the same tab.
 */

import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore, selectTrial, selectTrialDaysRemaining } from '../store';
import { AlertTriangle, PartyPopper } from 'lucide-react';

const DISMISS_KEY = 'hopefx_trial_banner_dismissed';

const TrialBanner: React.FC = () => {
  const trial              = useStore(selectTrial);
  const daysRemaining      = useStore(selectTrialDaysRemaining);
  const navigate           = useNavigate();
  const [dismissed, setDismissed] = useState<boolean>(
    () => sessionStorage.getItem(DISMISS_KEY) === '1',
  );

  if (!trial || dismissed) return null;

  const handleDismiss = () => {
    sessionStorage.setItem(DISMISS_KEY, '1');
    setDismissed(true);
  };

  const urgency = daysRemaining !== null && daysRemaining <= 3;

  return (
    <div style={{
      position: 'sticky',
      top: 0,
      zIndex: 1000,
      background: urgency ? 'var(--loss)' : 'var(--accent-soft)',
      borderBottom: `1px solid ${urgency ? 'var(--loss)' : 'var(--accent)'}`,
      padding: '8px 16px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 'var(--space-12)',
      fontSize: 'var(--fs-body)',
      color: urgency ? 'var(--loss)' : 'var(--focus)',
    }}>
      <span>
        {urgency ? <AlertTriangle size={14} aria-hidden /> : <PartyPopper size={14} aria-hidden />}{' '}
        <strong style={{ color: urgency ? 'var(--on-solid)' : 'var(--on-solid)' }}>
          {daysRemaining !== null
            ? daysRemaining === 0
              ? 'Your free trial expires today'
              : `${daysRemaining} day${daysRemaining === 1 ? '' : 's'} left on your free trial`
            : 'You\'re on a free trial'}
        </strong>
        {' — '}
        Upgrade to keep access to journal, performance analytics, alerts, and more.
      </span>
      <div style={{ display: 'flex', gap: 'var(--space-8)', flexShrink: 0 }}>
        <button
          onClick={() => navigate('/pricing')}
          style={{
            background: urgency ? 'var(--loss)' : 'var(--accent)',
            border: 'none',
            borderRadius: 6,
            color: 'var(--text)',
            cursor: 'pointer',
            fontSize: 'var(--fs-body)',
            fontWeight: 600,
            padding: '5px 14px',
          }}
        >
          Upgrade now
        </button>
        <button
          onClick={handleDismiss}
          aria-label="Dismiss trial banner"
          style={{
            background: 'transparent',
            border: 'none',
            color: urgency ? 'var(--loss)' : 'var(--focus)',
            cursor: 'pointer',
            fontSize: 'var(--fs-value)',
            lineHeight: 1,
            padding: '2px 6px',
          }}
        >
          ×
        </button>
      </div>
    </div>
  );
};

export default TrialBanner;
