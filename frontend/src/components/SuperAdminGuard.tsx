/**
 * SuperAdminGuard.tsx
 * Blocks everyone except superadmin from accessing superadmin-only pages.
 *
 * A non-superadmin is shown the same page an unknown URL gets. A "Super Admin
 * only" notice would confirm that the page exists, and the audit (§4.4) asks
 * for that to be withheld. The server refusal is the real boundary; this only
 * stops the UI from advertising the route.
 *
 * Must be rendered inside AuthGuard, which fetches /api/auth/me to confirm
 * the server-side role before rendering children. While user is null (role
 * not yet confirmed from the server) we show a loading spinner rather than
 * "Access Denied" to avoid a false rejection during the auth sync window.
 */

import React from 'react';
import { useStore, selectUser } from '../store';
import { isSuperAdmin } from '../lib/subscription';
import NotFound from '../pages/NotFound';

interface Props {
  children: React.ReactNode;
}

const SuperAdminGuard: React.FC<Props> = ({ children }) => {
  const user     = useStore(selectUser);

  // user is null while AuthGuard is still syncing the role from /api/auth/me.
  // Render a spinner instead of "Access Denied" to avoid a false rejection.
  if (!user) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center',
        justifyContent: 'center', background: 'var(--surface)',
      }}>
        <div style={{
          width: 32, height: 32, borderRadius: '50%',
          border: '3px solid var(--border)', borderTopColor: 'var(--link)',
          animation: 'spin 0.7s linear infinite',
        }} />
        <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    );
  }

  if (isSuperAdmin(user.role)) return <>{children}</>;

  // Same page as an unknown URL: the existence of this route is not disclosed.
  return <NotFound />;
};

export default SuperAdminGuard;
