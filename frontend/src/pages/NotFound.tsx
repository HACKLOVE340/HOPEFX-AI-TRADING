/**
 * NotFound — 404 page shown for any unmatched route.
 *
 * "Go to Dashboard" resolves to the role-appropriate landing page:
 *   superadmin → /superadmin
 *   admin      → /audit
 *   trader/user → /dashboard
 *
 * Unauthenticated visitors are sent to /login.
 */

import { BarChart3, Notebook, Radio, Shield, Zap } from 'lucide-react';
import React, { useMemo } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useStore, selectIsAuth } from '../store';
import type { UserRole } from '../store';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { sessionBoardConfig, useSessionAnswer } from '../hub/spatial/sessionBoard';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';

function dashboardForRole(role: UserRole | undefined, isAuth: boolean): string {
  if (!isAuth) return '/login';
  if (role === 'superadmin') return '/superadmin';
  if (role === 'admin') return '/audit';
  return '/dashboard';
}

const NotFound: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const isAuth   = useStore(selectIsAuth);
  const user     = useStore((s) => s.user);

  const destination = dashboardForRole(user?.role, isAuth);
  const btnLabel    = isAuth ? 'Go to Dashboard' : 'Sign In';

  // The one read a page that does not exist can still make honestly: who the platform thinks the
  // visitor is. A stranger gets 401 — a refusal, stated as one — and a signed-in visitor gets the
  // account. Everything on this page is a real answer or an explicit lack of one.
  const session = useSessionAnswer();
  const board = useMemo<AutoBoardConfig>(
    () => sessionBoardConfig({ title: 'Route board', path: location.pathname, session }),
    [session, location.pathname],
  );

  return (
    <div
      style={{
        display:        'flex',
        flexDirection:  'column',
        alignItems:     'center',
        justifyContent: 'center',
        flex:           1,
        minHeight:      0,
        background:     'var(--bg, var(--bg))',
        color:          'var(--text, var(--text-strong))',
        fontFamily:     'Inter, system-ui, -apple-system, sans-serif',
        padding:        '2rem',
        textAlign:      'center',
        gap:            '1.5rem',
      }}
    >
      {/* Status code */}
      <div
        style={{
          fontSize:    '6rem',
          fontWeight:  900,
          lineHeight:  1,
          background:  'linear-gradient(135deg, var(--info), var(--ai-model))',
          WebkitBackgroundClip: 'text',
          WebkitTextFillColor:  'transparent',
          backgroundClip:       'text',
          userSelect:           'none',
        }}
      >
        404
      </div>

      {/* Heading */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700, margin: 0, color: 'var(--text-strong)' }}>
          Page not found
        </h1>
        <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', margin: 0 }}>
          <code
            style={{
              background:   'var(--border)',
              borderRadius: '4px',
              padding:      '2px 6px',
              fontSize:     '0.8rem',
              color:        'var(--text-dim)',
            }}
          >
            {location.pathname}
          </code>{' '}
          does not exist.
        </p>
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', justifyContent: 'center' }}>
        <button
          className="figure-door-link"
          onClick={() => navigate(destination, { replace: true })}
          style={{
            background:   'var(--link)',
            border:       'none',
            borderRadius: '8px',
            color:        'var(--accent-ink)',
            cursor:       'pointer',
            fontSize:     '0.875rem',
            fontWeight:   600,
            padding:      '10px 20px',
            transition:   'background 0.15s',
          }}
          onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.background = 'var(--accent)'; }}
          onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.background = 'var(--link)'; }}
        >
          {btnLabel}
        </button>

        {/* F-35: history-back is not a destination anyone can name, and on a 404 it
            can leave the app. This goes to a page the label names. */}
        <button
          onClick={() => navigate('/dashboard')}
          style={{
            background:   'transparent',
            border:       '1px solid var(--border-strong)',
            borderRadius: '8px',
            color:        'var(--text-dim)',
            cursor:       'pointer',
            fontSize:     '0.875rem',
            fontWeight:   600,
            padding:      '10px 20px',
            transition:   'border-color 0.15s, color 0.15s',
          }}
          onMouseEnter={(e) => {
            const btn = e.currentTarget as HTMLButtonElement;
            btn.style.borderColor = 'var(--border-strong)';
            btn.style.color = '#f1f5f9';
          }}
          onMouseLeave={(e) => {
            const btn = e.currentTarget as HTMLButtonElement;
            btn.style.borderColor = 'var(--border-strong)';
            btn.style.color = 'var(--text-faint)';
          }}
        >
          Dashboard
        </button>
      </div>

      {/* Quick links for authenticated users */}
      {isAuth && (
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', justifyContent: 'center', marginTop: '0.5rem' }}>
          {[
            { icon: Zap,        label: 'Trade',       path: '/trade'      },
            { icon: Radio,      label: 'Signals',     path: '/signals'    },
            { icon: Notebook,   label: 'Journal',     path: '/journal'    },
            { icon: BarChart3,  label: 'Performance', path: '/performance'},
            { icon: Shield,     label: 'Risk Calc',   path: '/risk-calculator' },
          ].map(({ icon: Icon, label, path }) => (
            <button
              key={path}
              className="figure-door-link"
              onClick={() => navigate(path)}
              style={{
                background:   'rgb(var(--info-rgb) / 0.08)',
                border:       '1px solid var(--border)',
                borderRadius: '6px',
                color:        'var(--text-muted)',
                cursor:       'pointer',
                fontSize:     '0.75rem',
                fontWeight:   600,
                padding:      '6px 12px',
              }}
            >
              <Icon size="1em" aria-hidden /> {label}
            </button>
          ))}
        </div>
      )}

      <div style={{ width: '100%', maxWidth: 760, textAlign: 'left' }}>
        <PayloadWorkspace config={board} testId="not-found-workspace" height={220} />
      </div>
    </div>
  );
};

export default NotFound;
