/**
 * OrderAttemptTrail.tsx — what the platform did with the order you just sent.
 *
 * The ticket used to end at one line: "Order failed" or a JSON blob. Neither answers the question
 * an operator actually has after pressing the button — *which gate decided, and against what?*
 *
 * So the attempt keeps its whole record: a placed order opens the decision that permitted it; a
 * refusal opens the decision the refusal named in `X-Risk-Decision`; a refusal with no recorded
 * decision says so, and says that "not recorded" is not "not checked". Remedies the server returned
 * are listed as the server wrote them.
 *
 * Nothing here retries, re-sends or cancels. It reads the record of what already happened.
 */
import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { tradingApi } from '../../hooks/useApi';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import { decisionNode, type ApiDecision } from '../../hub/spatial/ordersScene';
import { measure } from '../../hub/spatial/drill';

export interface OrderAttempt {
  /** `placed` means the broker acknowledged; it does not mean filled. */
  readonly kind: 'placed' | 'refused' | 'unknown';
  readonly headline: string;
  readonly detail?: string;
  readonly remedy?: readonly string[];
  readonly orderId?: string | null;
  readonly decisionId?: string | null;
  readonly at: string;
}

interface DecisionEnvelope {
  recorded?: boolean;
  reason?: string | null;
  not_a_claim?: string | null;
  decision?: ApiDecision | null;
}

export const OrderAttemptTrail: React.FC<{ attempt: OrderAttempt | null }> = ({ attempt }) => {
  const decision = useQuery<DecisionEnvelope | ApiDecision>({
    queryKey: ['order-attempt', attempt?.decisionId ?? attempt?.orderId ?? 'none'],
    enabled: Boolean(attempt && (attempt.decisionId || attempt.orderId)),
    staleTime: Infinity,
    retry: false,
    queryFn: async () => {
      if (attempt?.decisionId) return (await tradingApi.riskDecision(attempt.decisionId)).data;
      return (await tradingApi.orderRiskDecision(String(attempt?.orderId))).data;
    },
  });

  if (!attempt) return null;

  const envelope = decision.data as DecisionEnvelope | undefined;
  const record: ApiDecision | null =
    envelope && 'decision_id' in envelope
      ? (envelope as ApiDecision)
      : (envelope?.decision ?? null);
  const unrecordedReason = envelope && 'recorded' in envelope && envelope.recorded === false ? envelope.reason ?? null : null;
  const noneReason =
    !attempt.decisionId && !attempt.orderId
      ? attempt.kind === 'refused'
        ? 'The refusal carried no decision id, so there is no gate run to open. This order was refused before the pre-trade gates recorded anything.'
        : null
      : null;

  const tone = attempt.kind === 'refused' ? 'var(--loss)' : attempt.kind === 'placed' ? 'var(--gain)' : 'var(--warn)';

  return (
    <section
      role="alert"
      aria-label="What the platform did"
      style={{
        marginTop: 10,
        border: `1px solid ${tone}`,
        borderRadius: 'var(--r-md)',
        background: 'var(--surface)',
        overflow: 'hidden',
      }}
    >
      <header style={{ display: 'flex', alignItems: 'baseline', gap: 8, padding: '8px 10px', borderBottom: '1px solid var(--hairline)' }}>
        <strong style={{ color: tone, fontSize: 'var(--fs-label)', fontWeight: 800 }}>{attempt.headline}</strong>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginLeft: 'auto', fontVariantNumeric: 'tabular-nums' }}>
          {new Date(attempt.at).toLocaleTimeString()}
        </span>
      </header>

      {attempt.detail && (
        <p style={{ margin: 0, padding: '8px 10px', fontSize: 'var(--fs-label)', color: 'var(--text)', lineHeight: 1.55 }}>
          {attempt.detail}
        </p>
      )}

      {attempt.remedy && attempt.remedy.length > 0 && (
        <div style={{ padding: '0 10px 10px' }}>
          <div style={{ fontSize: 'var(--fs-micro)', letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-faint)', fontWeight: 700, marginBottom: 4 }}>
            what would change it
          </div>
          <ol style={{ margin: 0, paddingLeft: 18, fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.55 }}>
            {attempt.remedy.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ol>
        </div>
      )}

      {record ? (
        <div style={{ padding: '0 10px 10px' }}>
          {record.outcome === 'permitted' && attempt.kind !== 'placed' && (
            <p style={{ margin: '0 0 6px', fontSize: 'var(--fs-label)', color: 'var(--text)', lineHeight: 1.5 }}>
              Every gate permitted. The failure came after the gates, so nothing was sent — the record
              below is the permission the order never used.
            </p>
          )}
          <div style={{ fontSize: 'var(--fs-micro)', letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-faint)', fontWeight: 700, marginBottom: 4 }}>
            the record · {measure(decisionNode(record, null)).depth} levels
          </div>
          <DrilldownInspector root={decisionNode(record, null)} height={330} />
        </div>
      ) : decision.isLoading ? (
        <p style={{ margin: 0, padding: '0 10px 10px', fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>reading the decision…</p>
      ) : decision.isError ? (
        <p style={{ margin: 0, padding: '0 10px 10px', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
          The decision read failed. That is not the same as no decision existing — the ledger may hold it.
        </p>
      ) : (
        <p style={{ margin: 0, padding: '0 10px 10px', fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.55 }}>
          {unrecordedReason ?? noneReason ?? (attempt.kind === 'placed' ? 'No decision is linked to this order.' : 'No decision record was returned.')}
          {envelope && 'not_a_claim' in envelope && envelope.not_a_claim ? ` ${envelope.not_a_claim}.` : ''}
        </p>
      )}
    </section>
  );
};
