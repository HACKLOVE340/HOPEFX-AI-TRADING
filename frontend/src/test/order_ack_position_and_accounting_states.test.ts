/**
 * The order acknowledgement's book states, exactly as `POST /api/trading/orders`
 * now emits them (`OrderResponse`: accounting_state / accounting_error /
 * position_state / position_error). Until the backend model declared those keys
 * FastAPI stripped them, so none of these warnings could ever fire.
 */
import { describe, it, expect } from 'vitest';
import { describeOrderAcknowledgement } from '../lib/utils';

const request = { side: 'sell', symbol: 'XAUUSD', quantity: 1 };
const fill = {
  order_id: 'fill-1', status: 'success', filled_quantity: 1, filled_price: 2010,
  stop_loss_placed: null, accounting_state: 'posted', accounting_error: null,
};

describe('position and accounting states on an order acknowledgement', () => {
  it('a broker-proven close ("closed") is a typed, clean success', () => {
    const outcome = describeOrderAcknowledgement({ ...fill, position_state: 'closed', position_error: null }, request);
    expect(outcome.positionState).toBe('closed');
    expect(outcome.severity).toBe('success');
    expect(outcome.message).not.toContain('NOT recorded');
  });

  it('an opening fill the platform recorded is a clean success', () => {
    const outcome = describeOrderAcknowledgement({ ...fill, position_state: 'recorded', position_error: null }, request);
    expect(outcome.positionState).toBe('recorded');
    expect(outcome.severity).toBe('success');
  });

  it('an unresolved position is a warning that carries the server reason', () => {
    const outcome = describeOrderAcknowledgement({
      ...fill, position_state: 'unresolved', position_error: 'the position manager cannot lower a position',
    }, request);
    expect(outcome.positionState).toBe('unresolved');
    expect(outcome.severity).toBe('warning');
    expect(outcome.message).toContain('NOT recorded by the platform');
    expect(outcome.message).toContain('cannot lower a position');
  });

  it('an accounting error is a warning even when the position is fine', () => {
    const outcome = describeOrderAcknowledgement({
      ...fill, accounting_state: 'unconfirmed', accounting_error: 'ledger unavailable',
      position_state: 'closed', position_error: null,
    }, request);
    expect(outcome.severity).toBe('warning');
    expect(outcome.message).toContain('NOT been confirmed in the ledger');
    expect(outcome.message).toContain('ledger unavailable');
  });
});
