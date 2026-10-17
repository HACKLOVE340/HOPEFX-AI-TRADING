/**
 * pages/NuclearDashboardPage.tsx
 * Route wrapper for the nuclear AI trading dashboard.
 * Accessible at /nuclear
 */

import React from 'react';
import { Link } from 'react-router-dom';
import { BarChart3, Globe, Microscope, Newspaper, Radiation, Sparkles, Zap } from 'lucide-react';
import { NuclearDashboard } from '../features/chart-bot';
import { NuclearWorkspace } from '../components/system/NuclearWorkspace';
import { PageShell } from '../components/system/PageShell';
import { useNuclearStore } from '../features/chart-bot/store/nuclear-store';
import { feedLine, transportLabel, type FeedState } from '../features/chart-bot/lib/nuclearProtocol';

const CROSS_LINKS = [
  { label: 'Geopolitical', icon: Globe, to: '/geopolitical', color: 'var(--warn)' },
  { label: 'Correlation', icon: BarChart3,  to: '/correlation',  color: 'var(--focus)' },
  { label: 'Research', icon: Microscope,     to: '/research',     color: 'var(--ai-model)' },
  // There were five. The fifth was called "Nuclear Risk" and went to /geopolitical — the same
  // destination as the first chip, under a name that is not where it goes, on the page that IS
  // the nuclear risk dashboard. Clicking it moved the operator to a different page expecting a
  // risk reading. The destination is still offered once, by the chip whose label names it
  // (F-35; the census counted this as an undeclared departure).
  { label: 'Trade XAU', icon: Zap,    to: '/trade',        color: 'var(--gain)' },
];

/*
 * On the standard shell, at the fourth width.
 *
 * This page could not migrate until `PageShell` had a `full` width: it is a
 * workspace, and the three max-width tiers would have letterboxed the dashboard
 * inside it. `fills` is what lets `<NuclearDashboard />` keep its own scroller
 * instead of growing the page.
 *
 * The hand-rolled header strip is gone and nothing it carried is: the title,
 * the icon, the subtitle, the breadcrumbs, the LIVE badge and the four cross
 * links are all `PageShell` props now. The radiation glyph in the title went with it — the
 * `icon={Radiation}` beside it said the same thing, and one of the two was an
 * emoji standing in for an icon.
 */
/**
 * The header badge, derived from the same rule as the dashboard's own transport bar.
 *
 * It read `● LIVE` as literal text — in a header, on a page whose bar was simultaneously reporting
 * `WS UP · NO DATA` and whose feed line said the endpoint had sent status snapshots and no candles. Two
 * statements about one socket, one of them true. `transportLabel` is the single rule
 * (`features/chart-bot/lib/nuclearProtocol.ts`): `LIVE` requires data, not merely a connection, so the
 * header and the bar cannot disagree again.
 */
const LiveBadge: React.FC = () => {
  const price         = useNuclearStore((s) => s.price);
  const received      = useNuclearStore((s) => s.feedReceived);
  const applied       = useNuclearStore((s) => s.feedApplied);
  const dropped       = useNuclearStore((s) => s.feedDropped);
  const lastDiagnosis = useNuclearStore((s) => s.feedLastDiagnosis);
  const connectedSince = useNuclearStore((s) => s.feedConnectedSince);
  const lastMessageAt = useNuclearStore((s) => s.feedLastAt);
  const bars1mCount   = useNuclearStore((s) => s.bars1m.length);
  const bars5mCount   = useNuclearStore((s) => s.bars5m.length);
  const bars1hCount   = useNuclearStore((s) => s.bars1h.length);
  const wsStatus      = useNuclearStore((s) => s.wsStatus);

  const feed: FeedState = {
    wsStatus,
    received,
    applied,
    dropped,
    lastDiagnosis,
    chartReady: price !== null || bars1mCount + bars5mCount + bars1hCount > 0,
    connectedSince,
    lastMessageAt,
    now: Date.now(),
  };
  const { label, tone } = transportLabel(feed);
  const color =
    tone === 'live' ? 'var(--gain)' : tone === 'down' ? 'var(--loss)' : 'var(--warn)';

  return (
    <span
      role="status"
      title={feedLine(feed) ?? 'The nuclear feed has delivered data.'}
      style={{
        fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 8px', borderRadius: 10,
        background: `color-mix(in srgb, ${color} 11%, var(--surface))`, color,
        border: `1px solid color-mix(in srgb, ${color} 35%, transparent)`, letterSpacing: 1,
      }}
    >
      {label}
    </span>
  );
};

const NuclearDashboardPage: React.FC = () => (
  <PageShell
    width="full"
    fills
    title="Nuclear AI Dashboard"
    icon={Radiation}
    subtitle="Real-time nuclear risk intelligence · geopolitical threat scoring · XAU/USD safe-haven impact"
    breadcrumbs={[
      { label: 'Dashboard',    href: '/dashboard' },
      { label: 'Analytics',    href: '/performance' },
      { label: 'Geopolitical', href: '/geopolitical' },
      { label: 'Nuclear AI' },
    ]}
    badge={<LiveBadge />}
    actions={
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {CROSS_LINKS.map(({ label, to, color }) => (
          <Link
            key={to + label}
            to={to}
            style={{
              padding: '4px 10px',
              background: `${color}12`,
              border: `1px solid ${color}35`,
              borderRadius: 6,
              color,
              fontSize: 'var(--fs-label)',
              fontWeight: 600,
              textDecoration: 'none',
              transition: 'background 0.15s',
            }}
            onMouseEnter={e => { (e.currentTarget as HTMLAnchorElement).style.background = `${color}22`; }}
            onMouseLeave={e => { (e.currentTarget as HTMLAnchorElement).style.background = `${color}12`; }}
          >
            {label}
          </Link>
        ))}
      </div>
    }
    related={[
      { to: '/geopolitical', label: 'Geopolitical risk', hint: 'What is driving the hedge', icon: Globe },
      { to: '/news', label: 'News & sentiment', hint: 'Headlines behind the score', icon: Newspaper },
      { to: '/intelligence', label: 'AI intelligence', hint: 'Model health and gates', icon: Sparkles },
      { to: '/trade', label: 'Trading ticket', hint: 'Act on the signal', icon: Zap },
    ]}
  >
    {/* The board first: the two risk statements and the socket, as records. The dashboard keeps
        its own scroller and a bounded height — a percentage height inside an auto-height parent
        let the chart grow to 8 700 px (measured), which put its empty-state card far off screen. */}
    <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <div style={{ flexShrink: 0 }}>
        <NuclearWorkspace height={360} />
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
        <NuclearDashboard />
      </div>
    </div>
  </PageShell>
);

export default NuclearDashboardPage;
