/** Bracket feedback is conditional on a real, measured fill. */
import { describe, it, expect } from 'vitest';
import { describeOrderAcknowledgement } from '../lib/utils';

const request = { side: 'buy', symbol: 'XAUUSD', quantity: 2 };
const fill = { order_id: 'fill-1', status: 'success', filled_quantity: 2, filled_price: 2000 };

describe('unprotected-position warning', () => {
  it('a measured unprotected fill is a warning the trader can act on', () => {
    const outcome = describeOrderAcknowledgement({ ...fill, stop_loss_placed: false }, request);
    expect(outcome.severity).toBe('warning');
    expect(outcome.message).toContain('UNPROTECTED');
    expect(outcome.message).toContain('close it or set a stop');
  });

  it('absent bracket requests do not become unprotected warnings', () => {
    const outcome = describeOrderAcknowledgement({ ...fill, stop_loss_placed: null }, request);
    expect(outcome.severity).toBe('success');
    expect(outcome.message).not.toContain('UNPROTECTED');
  });

  it('an accepted order cannot become a filled position from its bracket metadata', () => {
    const outcome = describeOrderAcknowledgement({
      order_id: 'pending-1', status: 'accepted', filled_quantity: 0, stop_loss_placed: false,
    }, request);
    expect(outcome.status).toBe('pending');
    expect(outcome.message).toContain('awaiting a confirmed fill');
    expect(outcome.message).not.toContain('UNPROTECTED');
  });
});
