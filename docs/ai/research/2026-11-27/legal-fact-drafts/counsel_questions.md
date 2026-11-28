# Questions for counsel, by topic (DRAFT, not legal advice)

Market-agnostic: the owner answered "All" for the launch market (directive 28). **First question for the owner, not
counsel: which one or two markets should counsel review first?** Each question below is asked for that market.

## 1. What HOPEFX is (T0-01, directive 28)
1. Does a software and analytics vendor that shows signals and analysis, with execution at the user's own broker
   and no custody, perform a regulated activity (investment advice, a personal recommendation, portfolio
   management)?
2. Does the existing copy-trading page (visible with labels per directive 33) change that answer, even if live
   trading stays disabled?
3. The fiat wallet and withdrawal code exist (ADR 0021; debit flag off by default). Do they make HOPEFX a payment
   or e-money business if switched on?

## 2. Performance figures and financial promotion (T0-05, directive 33)
4. Do labelled backtest or paper figures on the marketplace, leaderboard and copy-trading pages count as a
   financial promotion, and what warning text and placement is required?
5. Replace the interim notice (the general risk warning from `frontend/src/pages/TermsAndRiskDisclosure.tsx`)
   with approved capital-at-risk wording for the copy-trading page.

## 3. Personal data (data map: `personal_data_map.md`)
6. Is a DPIA required, and for which features (KYC, chat memory, perception, camera evidence)?
7. Lawful basis for each table in the data map.
8. Cross-border transfer when hosted AI vendors receive user text (eight OpenAI-compatible vendors plus Anthropic
   and OpenAI are wired in `ai/gateway/`); what contract terms are needed before a superadmin saves the egress
   policy?
9. Account erasure per record class (T0-04): keep, anonymise or delete for ledger, KYC, orders, journal, chat
   memory and the hash-chained audit log.

## 4. Retention (`retention_matrix.md`)
10. Statutory periods per record class.
11. Camera evidence clips: confirm or replace the 7-day planning default; owner-only access; lawful basis.

## 5. AI regulation (`ai_act_feature_table.md`)
12. Correct the draft tier for each feature.
13. Required disclosure that users interact with an AI (chat assistant, retrieval fallback).
14. Is facial-expression inference emotion recognition, and is it permitted?

## 6. AML and KYC (`aml_screening_facts.md`)
15. Which AML duties apply to fiat deposits and withdrawals, if switched on?
16. Is provider-side sanctions screening (World-Check One) with no local list adequate, and what evidence of
    screening must be kept?
17. Which identity checks and countries are required before withdrawals (T1-10)?

## 7. Market data (T1-04, directive 37)
18. Does each data provider's licence permit display to signed-in users, and to anonymous visitors?

## 8. Third-party assets (T0-09, directive 34)
19. Do Mixamo's terms permit the private review use, and what is needed before shipping a character?
