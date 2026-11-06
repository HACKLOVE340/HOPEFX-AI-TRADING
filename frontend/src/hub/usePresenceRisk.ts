/**
 * hub/usePresenceRisk.ts — the risk headroom the AI presence shows, read from the
 * same measured constraints as the risk bar.
 *
 * Owned by the page that hosts the presence, not by the presence. The presence
 * is a pure view of the values it is given, so it can be rendered and tested
 * without a query client, and the page is where a query client already exists.
 *
 * Returns null when no constraint can be measured. The endpoint is gated to the
 * professional plan and refuses below it; that is "unknown", never zero or full.
 */

import { useQuery } from '@tanstack/react-query';

import { propFirmApi } from '../hooks/useApi';
import { deriveConstraints, remainingFraction, type PropFirmHeadroom } from '../lib/risk_headroom';
import { useStore, selectAccount, selectIsAuth } from '../store';

export function usePresenceRiskHeadroom(): number | null {
  const isAuth = useStore(selectIsAuth);
  const account = useStore(selectAccount);
  const { data } = useQuery<PropFirmHeadroom | null>({
    queryKey: ['prop-firm-headroom'],
    queryFn: async () => {
      try {
        return ((await propFirmApi.status()).data ?? null) as PropFirmHeadroom | null;
      } catch {
        return null;
      }
    },
    enabled: isAuth,
    staleTime: 15_000,
    retry: false,
  });
  return remainingFraction(deriveConstraints(data, account ?? undefined));
}
