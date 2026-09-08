# Design checkpoint

**8 September 2026.** This note preserves the project discussion and the earlier uploaded-file audit. Agreed scope, working proposals and unresolved choices are distinguished below. The statistical formulation and agent policies are not yet final.

## 1. Scope

The project studies risk management for cryptocurrency perpetual futures. It is a contained subsystem of a larger trading architecture; it does not generate alpha, choose assets or operate a complete trading strategy. Initial development and evaluation are offline.

The agreed direction is to use real, public account-linked histories, preserving both position and account context. Two accounts facing the same market can reasonably receive different decisions because their exposure and collateral differ. Account identifiers are for reconstruction and evaluation; predictive inputs should describe the account's state rather than the owner's identity.

Current quantities and hard constraints are calculated directly. ML estimates uncertain future risk. The preferred retrospective decision point is immediately before acquiring additional exposure, using the account state then. This is a proposed replay interface, not evidence that historical resting orders could have been intercepted at that instant.

## 2. Trajectories, examples and horizons

An account history is a trajectory containing orders, fills, positions and cash movements. Preserve that trajectory before constructing model examples. One account need not become one fixed-length training vector, and one fill need not represent one independent trading decision.

The working proposal creates gate examples at exposure increases and at the opening portion of a reversal. The model may consume a state snapshot with trailing features or a history window; the representation remains open. Multiple partial fills from one order require explicit grouping. Reductions and closures remain in the trajectory, while an idle interval does not end an episode if exposure is still open. Stop-loss and take-profit instructions are inputs only when their historical availability is established.

Monitoring examples would be drawn while exposure remains active. Event-driven versus periodic observation is unresolved. Accounts trading during the same event provide different portfolio states but share market conditions, so sample counts must distinguish accounts, decisions and market periods.

The desired forecast range spans minutes through longer holding periods. Use several supported horizons without forcing trades to close at those horizons. Input lookback windows and forecast horizons are separate choices. Maintain a compact multiscale feature set covering market behaviour, funding or liquidity where available, current exposure and collateral. Standard indicators need implementation settings, not lengthy derivations in the proposal.

**Unresolved target semantics:** a later trade or transfer changes the account being forecast. We have discussed ending a decision interval at the next relevant action and treating longer outcomes as censored. Survival or time-to-event modelling is a candidate, not an adopted solution. Its assumptions need checking because account actions may themselves respond to risk. An interval ending without an observed event must not automatically become a long-horizon safe label. Distinguish forecasts of the observed trading process from risk under hypothetical unchanged exposure.

## 3. Risk-team design

### Gate and risk forecasts

The gate combines policy-defined constraints with a learned position-and-account risk profile. Exposure, concentration and margin quantities should be calculated from available state under the applicable account mode. Calculable limits need no learned substitute, and passing them does not guarantee that a position is safe.

Candidate forecast families are recorded below. These are not a commitment to a particular number of output heads.

| Scope | Candidate quantities |
|---|---|
| Position | Future downside or adverse-PnL quantiles, loss-threshold probabilities and adverse excursion. |
| Account | Equity loss or drawdown, margin-buffer deterioration and excessive margin utilisation. |
| Severe outcomes | Near-liquidation or own-account liquidation, if definitions and sufficient observations are available. |

Several thresholds or horizons can be derived from a distribution or time-to-event formulation instead of separate unrelated classifiers. The model output may contain probabilities, quantiles and other estimates; they should not all be labelled probabilities. Each retained output needs an operational definition, an observable target and a role in a decision. Final targets, loss functions and consistency checks are TODOs.

The starting gate policy is hard checks followed by explicit tolerances on selected forecasts. Tolerances are development choices to validate. A secondary learned policy is optional; an LLM is not required on the fast gate path.

### Live monitor

The working proposal is an exception-driven monitor with three operational states:

| State | Proposed handling |
|---|---|
| Routine | Update risk and continue without an LLM call. |
| Deteriorating | Let an agent inspect the state, forecasts and relevant prior experience before choosing a permitted action. |
| Hard breach | Apply a specified mandatory response that the agent cannot override. |

The suggested actions are continue, reduce or close. Fixed reduction fractions were discussed as examples, not selected settings. The response must be checked against the resulting account state; no action is assumed to guarantee loss containment. Account-level action allocation, stale-data handling, response latency and fallback behaviour remain TODOs. The monitor cannot originate speculative exposure and has no profit-taking mandate.

A deterministic monitor should receive the same risk forecasts, observations and permitted actions. This is the main comparison for deciding whether agent reasoning adds value beyond a numerical policy.

### Reflection and retrieval

The preferred role for reflection is to support the live monitor through queryable experience. Numerical model retraining remains a separate scheduled process using matured labels. Reflection does not automatically rewrite model weights or relax hard limits.

Each memory should retain the decision context, forecasts, action and outcome with source references. Quantitative fields are computed from records. Agent-written fields are a short diagnosis, a tentative lesson and its uncertainty. An observed historical outcome and a counterfactual replay outcome must be labelled separately; an untested alternative action has no known outcome.

A provisional memory record contains:

```text
identity: episode reference, decision time, outcome window, available_at
context: account and position state, market features, forecasts
action: selected action, policy/model versions
outcome: measured result, observed-or-replayed status, data-quality flags
reflection: diagnosis, short lesson, uncertainty
provenance: references to the supporting records
```

Only memories available before the current decision may be retrieved. Start with eligibility filters and numerical similarity using features scaled on past data. Optional semantic ranking can select a few concise records from those candidates. Similarity features, retention rules and retrieval budget remain open; no particular database or embedding service is selected.

Evaluate the same monitor with no memory, raw numerical experience and reflected experience. Irrelevant or shuffled reflections are a possible negative control. Keep model updates, information access and agent budgets comparable so that extra retraining is not mistaken for a benefit from reflection.

## 4. Data evidence and archive plan

The earlier full-file audit examined a user-uploaded, third-party Hyperliquid account export at repository revision `646df2b5390392fdc7f5c307840100fbfa5da178` [1]. Its reported findings were:

| Check | Result in that archive |
|---|---|
| Coverage | One BTC account; 341 fills and 203 executed orders. |
| Position reconstruction | All fills consistent after resolving timestamp ties; quantities match all 47 position checkpoints. |
| Directional segments | Ten completed through reversals and one still open, under the audit's constant-sign convention. |
| Liquidation annotations | 37 fills identify other accounts as liquidated; no own-account liquidation in those fills. |
| Capital | Two recorded deposits total 99,999.804 USDC. Inventory accounting reproduces the final saved balance. |
| Missing information | No continuous market-price history, incomplete intraday funding detail and no explicit account-mode history. |

These are internal consistency findings, not independent exchange authentication or proof of completeness. Some balance checks retained small discrepancies. Equity reconciliation used a publisher-specific account-mode convention and prices inferred from the snapshots; it is not a general multi-account accounting implementation. The directional segments are an audit convention, not the final training units.

The local evidence was saved as `full_account_audit/audit_report.md` and `full_account_audit/results/summary.json` during the prior audit. The full audit bundle and raw data are not included in this documentation checkpoint. The input ZIP SHA-256 is `68dfcc395f809ecdf415449aed78642f44c8de8d3e685229d676f1067ad29126`.

The next source to investigate is Hyperliquid's documented S3 history [2], including account-linked fills, non-trade events and matching market observations. No S3 objects have yet been inventoried or downloaded in this project. Five years of coverage, a storage estimate and download costs have not been established. The GitHub export's omissions must not be attributed automatically to S3.

Begin with a small overlapping period. Measure object sizes and coverage before bulk transfer. Check schemas, ordering, initial account state, cash movements, account modes and historical pricing or margin inputs. Cross-margin reconstruction must account for relevant simultaneous exposures. Preserve source files and hashes, keep unknown fields unknown and clarify redistribution terms before publishing data.

## 5. Evaluation and information boundaries

The study asks whether a risk overlay reduces downside while retaining useful exposure and returns. Rejecting every proposal is not sufficient evidence of usefulness. Candidate measures include risk-forecast calibration, event detection, tail loss, drawdown, breaches, retained exposure, intervention costs and return. Sharpe may be a secondary account-level measure once return accounting and cash flows are defined.

Compare calculated limits, simple learned risk models, the learned gate, a deterministic monitor and the agent with and without memory. Specific baselines and matched budgets remain TODOs. Report results across accounts and market periods, including defined stress periods. Do not identify operators as retail or institutional without evidence.

Split globally by time, exclude training examples whose outcomes reach into held-out periods and fit preprocessing on past data. Later-time unseen-account evaluation is an additional test. Future observations may form labels, but the gate, monitor and retrieval store may use only information available at their respective decision times. Historical publication delays, missing data and memory maturity need explicit treatment. Long-horizon predictions require adequate follow-up; more rows do not establish that support.

Forecast testing and full-account policy replay are separate experiments. After a rejected opening or an early exit, simulated account state differs from history. Rules for subsequent orders, reductions, collateral and costs remain unresolved. Historical trader actions are not known responses to our intervention, and recorded fills do not establish counterfactual execution prices. No replay-performance claim should precede those definitions.

## 6. Next checkpoint

- [ ] **Archive pilot:** inventory a bounded period, check overlap and estimate download size/cost before scaling.
- [ ] **Dataset definition:** determine reconstructable accounts, available state, decision grouping, target semantics and supported horizons.
- [ ] **Baseline implementation:** specify tolerances and accounting, then build reconstruction tests and a simple gate/monitor comparison.
- [ ] **Agent experiment:** implement bounded retrieval and reflection only after numerical outcomes can be reproduced.
- [ ] **Paper:** condense the confirmed design into the proposal, retain a feature table and keep equations for study-specific definitions. Verify related-work claims and maintain citations in `refs.bib`.

Code layout, setup commands, final schema, numerical settings and results remain placeholders. Add files when needed by a working component rather than scaffolding the whole system now.

### Sources and provenance

[1] [Pinned account-export repository](https://github.com/pystashell/track_paul_btc_hyperliquid_trade/tree/646df2b5390392fdc7f5c307840100fbfa5da178). The numerical findings above summarise the earlier local audit of the uploaded ZIP, not claims taken from the publisher's README.

[2] [Hyperliquid historical-data documentation](https://hyperliquid.gitbook.io/hyperliquid-docs/historical-data). Starting point identified in the earlier source review; access, schemas, coverage and charges must be rechecked during the pilot.

Agent-memory papers discussed as possible related work: [Reflexion](https://arxiv.org/abs/2303.11366) and [Generative Agents](https://arxiv.org/abs/2304.03442). They are conceptual references, not evidence that reflection improves this financial-risk task. A task-specific literature review remains pending.
