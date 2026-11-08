/**
 * SystemReliability.tsx
 * Full-page System Reliability Dashboard — Super Admin only.
 *
 * Accessible at /system-reliability (behind SuperAdminGuard).
 * Wraps SystemReliabilitySection with a page header and breadcrumb.
 */

import React, { Suspense, lazy } from 'react';
import { Link } from 'react-router-dom';
import { PageShell } from '../components/system/PageShell';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { Badge } from '../components/Badge';
import { CircleDot, Microscope, Search, Shield, Stethoscope, Wrench, Zap } from 'lucide-react';
import { StatusDot } from '../components/ui/StatusDot';
const SR_CROSS_LINKS = [
  { label: 'Super Admin',         href: '/superadmin',         icon: Zap, color: 'var(--loss)' },
  { label: 'System Status',       href: '/status',             icon: CircleDot, color: 'var(--gain)' },
  { label: 'Auto-Heal',           href: '/auto-heal',          icon: Stethoscope, color: 'var(--gain)' },
  { label: 'Security Dashboard',  href: '/security',           icon: Shield, color: 'var(--warn)' },
  { label: 'Audit Log',           href: '/audit',              icon: Search, color: 'var(--ai-model)' },
  { label: 'Admin Panel',         href: '/admin',              icon: Wrench, color: 'var(--focus)' },
];

const SystemReliabilitySection = lazy(
  () => import('./superadmin/SystemReliabilitySection'),
);

const Fallback: React.FC = () => (
  <div style={{
    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
    color: 'var(--text-muted)', padding: '48px 0',
    fontFamily: 'Inter, system-ui, sans-serif',
  }}>
    <div style={{
      width: 20, height: 20, border: '2px solid var(--border-strong)',
      borderTopColor: 'var(--link)', borderRadius: '50%',
      animation: 'spin 0.7s linear infinite',
    }} />
    Loading System Reliability Dashboard…
  </div>
);

const SystemReliability: React.FC = () => (
  <>
    <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    <PageShell width="wide"
          title="System Reliability Dashboard"
        icon={Microscope}
          subtitle="Real-time end-to-end connectivity, OTel tracing, self-test suite, environment audit, and system metrics for every platform component."
          breadcrumbs={[
            { label: 'Home',        href: '/home' },
            { label: 'Admin Panel', href: '/admin' },
            { label: 'Super Admin', href: '/superadmin' },
            { label: 'System Reliability' },
          ]}
          badge={<Badge variant="info" style={{ fontSize: 'var(--fs-label)'}}><Microscope size="1em" aria-hidden /> Live</Badge>}
          actions={
            <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
              <Link to="/superadmin"
                style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid rgb(var(--loss-rgb) / 0.35)', borderRadius: 7, color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 'var(--space-4)' }}>
                <Zap size="1em" aria-hidden /> Super Admin
              </Link>
              <Link to="/status"
                style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.35)', borderRadius: 7, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 'var(--space-4)' }}>
                <StatusDot status="ok" /> Status
              </Link>
            </div>
          }
    >

        {/* Section content */}
        <Suspense fallback={<Fallback />}>
          <SystemReliabilitySection />
        </Suspense>

        <CrossLinkBar links={SR_CROSS_LINKS} title="Related" style={{ marginTop: 'var(--space-32)' }} />
    </PageShell>
  </>
);

export default SystemReliability;
