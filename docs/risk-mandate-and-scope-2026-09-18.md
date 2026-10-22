# Risk mandate and proposal alignment

18 September 2026. Decision record from the project discussion. This records the agreed research direction and distinguishes it from experimental settings and unresolved design choices. It is not a claim that the controller, learning models or memory system have been implemented or shown to improve outcomes.

Updated 21 September 2026 to record agent-directed retrieval and link the proposed hypothesis-driven improvement experiment. Those updates do not change the account-risk mandate.

## Agreed research direction

> Allow an externally supplied trading programme to operate within an agreed risk mandate, using the least intervention necessary to contain unacceptable downside.

The institutional analogy is independent market-risk oversight. The external trading process supplies proposals and remains responsible for its trading strategy. Our subsystem assesses proposed increases, monitors existing positions and may reject, reduce or close exposure under a declared policy. It does not originate speculative trades or attempt to recover the trader's private investment thesis.

Profit maximisation is not the primary objective. Missed profitable trades need not become a penalty in the optimisation objective. Realised losses, unrealised losses, funding and execution costs must nevertheless remain in the accounting: closing a losing position cannot erase its loss.

Unrestricted loss minimisation has a trivial solution: reject every proposal and remain flat. Conversely, an acceptance quota can require inappropriate trading. We therefore do not adopt either permanent inactivity as the service being studied or a requirement to accept a fixed percentage of trades. Full rejection or closure can be justified when the circumstances warrant it.

“Least intervention necessary” expresses the intended mandate. The agreed account-level allowance is a 10% drawdown from running peak equity within each continuous replay episode. Several future assessment horizons may be explored. Forecast targets, aggregation of evaluation measures and review opportunities remain to be specified; the agent chooses whether to hold, reduce or close and how much to reduce within the permitted actions.

## Selected working loss allowance

The user has fixed both the percentage and its reference: a 10% drawdown allowance against the account's running peak equity. It is an experimental design choice, not an empirically optimal value, a bank-wide standard or a guaranteed maximum loss. Subsequent discussion agreed 15% and 20% sensitivity comparisons alongside the 10% primary setting. These compare tolerances without making either a second primary mandate or changing the agent's actions automatically.

The [bounded drawdown-analysis task](drawdown-analysis-handover-2026-09-18.md) has subsequently been reported complete in the supplied pilot report. It measures the existing paths at those allowances and provides a decision example. It does not test the effect of intervention or select an optimal tolerance; the supplied findings are distinct from independently reproducing the remote analysis.

At each declared valuation time, use the following definitions:

- `E_t`: current simulated account equity, including realised and unrealised PnL, signed funding and commissions.
- `P_t`: the highest observed `E_s` from the start of the continuous replay episode through time `t`, including its positive initial equity.
- `F_t = 0.90 * P_t`: the equity boundary implied by the allowance.
- `B_t = E_t - F_t`: signed remaining headroom. Positive values are room above the boundary, zero means the allowance is fully consumed, and negative values record a breach. If a calculation needs nonnegative available room, use `max(0, B_t)` while preserving the signed value.
- `D_t = (P_t - E_t) / P_t`: current percentage drawdown. Keep the running maximum of `D_t` for whole-episode evaluation, including values above 100% if the simulated equity becomes negative.

For peak equity of 10,000 USDT and current equity of 9,500 USDT, the boundary is 9,000 USDT and remaining headroom is 500 USDT. If the account subsequently reaches a new peak of 12,000 USDT, the boundary rises to 10,800 USDT. A new review, position closure, calendar boundary, data-processing batch or forecast horizon does not reset the peak. Each genuinely independent, flat-reset pilot window starts its own episode; a processing window inside a continuous account replay does not. The present simulation has no external deposits or withdrawals. Any future extension with cash flows needs an explicit adjustment before applying the same definition.

The gate assesses proposed instructions against their effect on the account's risk and headroom. The monitor manages open positions and may intervene before the boundary is reached. This choice does not introduce an automatic close-all instruction or a fixed reduction percentage. Mandatory platform requirements remain separate; agentic discretion cannot change the accounting or erase a recorded breach.

Comparing a forecast of additional loss from now with `B_t` assesses today's boundary. Forecasting a breach of the running drawdown boundary is different: future gains can raise the peak, so projected paths and realised labels must update their peaks as they evolve. Do not freeze today's boundary and label the result as future running-peak drawdown. Forecast target selection remains open.

The user favours examining several future periods. A forecast horizon specifies how far ahead a risk estimate looks; it does not specify review frequency or a holding deadline. Exact horizons remain open, and development findings must not be used to select a favourable final test result after the fact. The agent chooses its action and reduction amount at review opportunities. The agreed calling pattern combines two-hour scheduled reviews with earlier calls when numerical checks identify a substantial change in account risk. Between calls, software updates prices, positions and account quantities without a language-model invocation. Trigger conditions, repeat-call handling, execution delay, fallback behaviour, admissible output representation and the numerical comparison policy remain to be specified without prescribing the agent's response to every situation.

## What is established and what remains open

| Item | Current status |
|---|---|
| Research role | Risk oversight of externally supplied trading; no independent speculative origination. |
| Platform controls and internal mandate | Separate layers. Simulated admission and maintenance rules describe the environment; the research risk mandate describes additional acceptable risk. |
| Numerical calculations | Position sizes, costs, equity and margin are calculated from state. Fixed formulas still produce changing values as the account changes. |
| Stress scenarios | A useful candidate for assessing consequences without predicting that a shock will occur. Exact shocks and their use in decisions remain open. |
| Loss allowance | Fixed at a 10% drawdown from running peak account equity within a continuous replay episode. Signed headroom is current equity minus 90% of that peak. |
| Forecasting | A candidate contribution whose value must be demonstrated. Useful risk oversight must not depend on an assumed successful directional forecast. |
| Forecast outputs | Direction, movement size, volatility, position downside and account downside remain alternatives to examine. No final model or output vector has been adopted. |
| Forecast horizons | Examine several future periods before selecting the final reporting design. The discussed minute, hour, day, week and month horizons are candidates, not a required suite. |
| Agent scheduling | Agreed: two-hour scheduled reviews plus a warning based on remaining drawdown room. Request review on warning entry, avoid repeated unchanged alerts and allow review on further deterioration. Numerical thresholds, exact reset/re-alert conditions, execution delay and fallback remain open; count candidate schedules on development paths. |
| Agent authority | Hold, reduce or close existing exposure within declared controls. Hard constraints cannot be relaxed by the agent. Direct execution authority is an explicit simulation/automation convention. |
| Execution interface | Agreed direct simulated reduction/closure tool with mechanical validation and clear errors for correction; no compulsory preview or double confirmation. Approximate a full fill at the first recorded Binance perpetual trade/aggregate-trade price after the order becomes effective, including elapsed decision/tool time and any declared execution delay. Additional delay value, timestamp ties and timeout handling remain to be specified; finer coverage must be verified for the experiment dates. |
| Memory | Revisable case notes linked to measured evidence may contain observations, open questions, tentative explanations, tested principles or no justified lesson. Reflection can use retrieval, calculation and replay tools to investigate questions. Only information available at the relevant time may be retrieved; alternative replay results remain simulated evidence. |
| Memory retrieval | The agent chooses queries, filters and refinements. Software enforces time and experimental eligibility. A fixed handpicked set of memories is not required. |
| Memory implementation | SQL is a candidate. The database, query interface, resource budget and whether to expose free-form SQL remain open. |
| Autonomy | Agent-directed investigation and judgement. No prescribed reasoning sequence, fixed memory count or arbitrary small context allowance. Essential chronology, accounting, action authority and evaluation boundaries remain explicit; additional behavioural restrictions need evidence and a recorded reason. |
| First learning comparison | Live monitor first, with pre-trade admission and accounting held unchanged. Same model, tools and eligible raw historical records for both agent versions; the learning version additionally uses earlier developed and tested reflections and decision principles. A new predictor is not a prerequisite. |
| Learning from reflection | Aim to improve risk judgement, including intervention timing, affected holdings and reduction amounts. Agent-selected hypotheses may revise decision principles and review procedures. The learning mechanism, validation and adoption criteria are not yet settled or implemented. |
| Reflection cadence | One daily reflection opportunity in simulated time during learning, shared across eligible accounts in the same experimental run. Agent-selected cases; no forced lesson or requirement to wait for full closure. Follow-up checkpoints and clock anchor remain open. |
| First evaluation of learning | Freeze the learned notes and decision principles developed in the earlier period, then compare on later cases. This does not fix the agent's actions. Continual learning during evaluation is a separate later experiment. |
| Training unit | To be fixed with the prediction task. A decision record, a market observation, a scenario variant and a memory episode are different objects. |
| Evaluation | The running-peak drawdown definition and 10% boundary are fixed. Compare drawdown and breaches alongside other severe losses, margin events, costs and intervention. Aggregation and any combined score remain open; drawdown alone is not the entire objective. |

The active paper now expresses the boundary as `F_t = (1 - rho) * P_t`, with `rho = 0.10`, and signed remaining headroom as `B_t = E_t - F_t`. The former unspecified formula `B_t = rho * C_t` is superseded: 10% of peak equity is the total peak-to-boundary allowance, not remaining room after losses. No arbitrary per-position allocation or holding deadline is introduced.

## Evaluation direction

The agreed working evaluation objective is whether experience improves protection against unacceptable downside at comparable levels of intervention and cost. Compare the learning agent with its non-learning counterpart and credible simpler controls. Similar protection with less intervention is also useful. This is an evaluation direction, not yet a complete numerical adoption rule.

The target is improved risk judgement, rather than workflow efficiency alone or a uniquely correct action label for every observation. The 10% drawdown allowance defines part of the mandate but does not determine how much trading disruption is acceptable. Where better protection requires substantially more intervention, expose that trade-off. Exact aggregation, comparability tolerances and any automatic adoption rule remain open; choosing them cannot be delegated to a favourable test result after it is observed.

Report downside and intervention separately before choosing any combined score. Useful candidate observations include:

- Account losses, drawdowns, severe outcomes and margin breaches, with their units and denominators declared.
- Requested dollar exposure rejected, existing exposure removed, changes in holding duration and execution costs.
- Individual-position contributions alongside the combined account, including losses incurred while the account remains solvent.

Trade counts alone are inadequate. A method that accepts every instruction and immediately closes the position must not appear to preserve the trading programme merely because its acceptance count is high. Related capital scenarios and minute snapshots are not independent traders or decisions.

Keep net PnL available as an accounting result. Its presence in a report does not make profit maximisation the objective. Assess losses after costs and retain realised losses when positions close.

The comparison set under discussion is:

1. A reference replay with no additional risk intervention, retaining simulated platform admission/maintenance, costs, funding and source reductions or closures. The accounting pilot is close to this reference; it is not an unconstrained trade-all policy.
2. Transparent numerical risk rules.
3. Rules assisted by learned estimates, if those estimates prove useful.
4. Agent-assisted monitoring with comparable information and permitted actions.
5. The proposed memory comparisons: no memory, numerical episodes and reflected episodes.

The final experiment matrix is not fixed. Isolate contributions: for an agent comparison, hold the pre-trade gate, predictor and review opportunities constant where possible. Trigger design can then be tested separately. Numerical forecasts require their own predictive evaluation; policy outcomes alone do not establish forecast quality.

The [21 September literature note](hypothesis-driven-risk-review-2026-09-21.md) proposes an additional focused comparison: a fixed improvement procedure versus agent-directed investigation and tested procedural updates. Match permitted evidence and resources while allowing the agent to choose different retrievals and investigation cases. The evidence used to develop a procedure determines when that procedure becomes available; it cannot be applied retrospectively as though it had already been learned.

## Continuity with the paper

The active local manuscript is `output/overleaf/agentic-risk-team-overleaf-revised/sections/00_condensed.tex`, included by `neurips_2026.tex`. The other numbered section files are inactive earlier drafts. The agreed peak-equity allowance and its headroom formula have been aligned in the active manuscript; the broader data and experimental revisions below remain pending.

| Paper element | Assessment and subsequent revision |
|---|---|
| External trading process; gate, monitor and reflection | Core scope remains aligned. The introduction already separates trading from prudential control. |
| Software calculates known quantities; learning estimates uncertain losses | Remains sound. Make the incremental value of learning a research question rather than an assumed dependency of basic risk checks. |
| Routine monitoring without language-model calls | Already explicit. Record the desired mix of scheduled and triggered agent reviews once its rules are settled. |
| Multi-output position/account forecasts and named model architecture | Proposed hypotheses, not final specifications. Direction-only forecasting would answer a different question and cannot simply be relabelled account-loss forecasting. |
| Loss-budget equation | Updated to a 10% running-peak drawdown boundary and signed remaining headroom. Forecast statistics and the discretionary response remain to be evaluated. |
| Hyperliquid data and feasibility section | Substantive update required. It describes the earlier source pilot rather than the current GMX/Binance experiment. |
| Account histories, transfers and execution grouping | Explain the executed-instruction stream, simulated backing, source-to-simulation mapping and declared starting/reset conventions. Do not imply original complete wealth or intentions were recovered. |
| Open interest and liquidity features | Include only where coverage is established. Current price candles, volume and funding do not establish complete order-book or open-interest history. |
| Return, Sharpe and risk metrics | Distinguish accounting/descriptive results from the primary risk-control objective. Final metrics remain to be selected. |
| Agent and memory comparisons | Remain meaningful hypotheses. Their usefulness must be measured against simpler comparators. |

The research purpose has therefore remained stable, while its mandate and success criteria are becoming more explicit. The data construction has changed materially since the local paper's earlier version and must be described accordingly.

## Current experiment and evidence status

The current experiment uses observed GMX V1/V2 BTC/ETH executed position changes as instructions, historical Binance USD-M perpetual trade prices and funding, and declared shared USDT capital/margin scenarios. See the [collection handover](gmx-binance-collection-handover.md).

These are constructed BTC/ETH portfolio trajectories. They are not recovered complete GMX accounts, actual Binance accounts, or evidence of how the source trader would react after our intervention. Source instructions continue under the declared replay convention. Simulated capital is explicit; source transactions are not invented. This remains consistent with rejecting fabricated trading histories as a substitute for data.

The first bounded Mac Studio accounting-pilot documents, supplied on 18 September, report:

- Eight addresses, ten diagnostic windows and 175 exposure instructions.
- Nine original capital/margin scenarios, producing 90 related window-scenario runs.
- Passing accounting checks, 59 unit/integration tests and a reproducible repeat.
- Identical fills and economic outcomes across the original scenarios, with no simulated admission rejection, maintenance exit or account exhaustion in this selected historical sample.

These are reported results, not an independent inspection of the remote code or Parquet evidence in this local review. They support further accounting validation, not claims of predictive accuracy or intervention benefit. Passing deterministic fixtures does not establish the population frequency of the events they exercise.

The subsequent expanded report is now supplied, with 74 independently reset windows across 72 addresses, 24,233 retained instructions and 1,110 related window/scenario runs. The example pack and per-window CSV were inspected locally. Their checked accounting identities and aggregate results reconcile; this is not an independent full replay of the remote implementation or source files. The [expanded risk review](expanded-pilot-risk-review-2026-09-18.md) separates censored windows and documents the observed losses and negative-equity cases. Its loss-below-starting-capital counts are descriptive; exact running-peak percentage drawdown requires the saved equity paths.

The collection, collateral audit, source mapping, cash accounting and existing pilot remain useful for every controller under discussion. They do not depend on forecasting profitable trades and require no conceptual restart because of this mandate clarification.

## Choices to settle next

The immediate reflection-design task is to [specify one complete learning cycle](hypothesis-driven-risk-review-2026-09-21.md#recommended-next-step), including what may change and what evidence would justify adoption. The wider experiment choices below remain open.

1. Define the risk estimates and adverse scenarios used with the agreed 10% running-peak drawdown allowance across candidate horizons. Separate platform controls from review conditions. The agent chooses hold, reduce or close and its reduction amount; specify review opportunities and a credible numerical comparison policy.
2. Define the prediction question, if learning is used, and how later instructions and interventions enter its measured outcome.
3. Specify one training example and one memory episode, including timestamps, available inputs, outcome availability and links to source evidence.
4. Choose review timing, triggers and the numerical comparator receiving the same decision opportunities as the agent.
5. Fix the primary risk measure and intervention comparison before held-out evaluation, then revise the manuscript consistently.

## Institutional references and limits of the analogy

The [Basel corporate-governance principles](https://www.bis.org/committees/bcbs/basel-consolidated-guidelines/module/cgo/10) distinguish business-line responsibility from independent risk oversight and describe risk appetite, limits, monitoring and challenge. [CME's pre-trade controls](https://www.cmegroup.com/solutions/market-access/globex/trade-on-globex/pre-trade-risk-management.html) illustrate operational monetary and position limits, alerts and order controls. [JPMorganChase's 2025 Form 10-K](https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm) describes market-risk limits, stress testing and escalation in the context of business strategy.

These sources support the institutional analogy. They do not validate this cryptocurrency replay, select our numerical limits, establish that all institutions organise a “middle office” identically, or demonstrate that an ML model or language-model agent improves control. The experimental design above is our interpretation and must be evaluated on its own evidence.
