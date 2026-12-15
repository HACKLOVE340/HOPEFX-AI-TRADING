/**
 * Live-order approvals on the order ticket (owner decision 2026-12-13).
 *
 * A live order passes only with a second person's approval for that exact order.
 * The trader asks for it in the Live-order approvals panel; once a superadmin has
 * approved it, the ticket finds the approved, unexpired request that names this
 * exact order (symbol, side, quantity) and sends its id with the order. The server
 * decides everything: it spends the approval once and refuses a mismatch. This
 * helper only saves the trader from copying an id by hand, and never throws: if
 * the lookup fails the order goes without one and the server says why.
 */
import { tradingApi, type LiveApprovalRequest } from '../hooks/useApi';

export const normaliseSymbol = (symbol: string): string => symbol.toUpperCase().replace(/[/_\s]/g, '');

export function matchesOrder(
  request: LiveApprovalRequest,
  order: { symbol: string; side: string; quantity: number },
): boolean {
  return (
    request.state === 'approved'
    && normaliseSymbol(request.symbol) === normaliseSymbol(order.symbol)
    && request.side === order.side.toLowerCase()
    && Number(request.quantity) === order.quantity
  );
}

export async function findApprovedRequestId(
  order: { symbol: string; side: string; quantity: number },
): Promise<string | undefined> {
  try {
    const res = await tradingApi.liveApprovalsMine?.();
    const data = res?.data;
    if (!data || data.mode !== 'on' || !Array.isArray(data.requests)) return undefined;
    return data.requests.find((r) => matchesOrder(r, order))?.id;
  } catch {
    return undefined;
  }
}
