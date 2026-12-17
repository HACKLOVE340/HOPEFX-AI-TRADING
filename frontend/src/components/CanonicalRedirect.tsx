import type { ReactElement } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

/**
 * Compatibility route helper. Alias URLs may remain bookmarked for years, so
 * changing their owner must not discard filters, record ids, or hash anchors.
 */
export default function CanonicalRedirect({ to }: { to: string }): ReactElement {
  const { search, hash } = useLocation();
  return <Navigate to={{ pathname: to, search, hash }} replace />;
}
