/**
 * The deployment's trading mode, from the same source the sidebar badge reads
 * (GET /api/health/live). `null` while unknown: callers that guard money must
 * treat unknown as live, never as paper.
 */
import { useQuery } from '@tanstack/react-query';

export function useTradingMode(): 'paper' | 'live' | null {
  const { data } = useQuery({
    queryKey: ['health-live'],
    queryFn: async () => {
      const res = await fetch('/api/health/live');
      if (!res.ok) throw new Error(String(res.status));
      return (await res.json()) as { trading_mode?: string };
    },
    staleTime: 60_000,
    retry: 1,
  });
  if (!data) return null;
  if (data.trading_mode === 'live') return 'live';
  if (data.trading_mode === 'paper') return 'paper';
  return null;
}
