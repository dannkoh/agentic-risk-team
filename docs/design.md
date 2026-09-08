# Design checkpoint

8 September 2026. The scope is agreed. Prediction targets, model choices and action policies remain provisional.

## Scope

The project studies a risk subsystem for cryptocurrency perpetual-futures accounts through offline evaluation. An external trading process supplies exposure changes and retains responsibility for alpha generation and profit taking. The risk team combines calculated constraints with forecasts of position and account risk, monitors accepted exposure and retrieves experience from earlier decisions.

Public account-linked histories are the preferred data source. Account identifiers support reconstruction and evaluation. Model inputs describe exposure, collateral and market conditions. Stop-loss and take-profit instructions can be inputs where their historical availability is established.

## Data

The earlier local audit examined a [third-party BTC account export](https://github.com/pystashell/track_paul_btc_hyperliquid_trade/tree/646df2b5390392fdc7f5c307840100fbfa5da178).

| Check | Recorded finding |
|---|---|
| Executions | 341 fills across 203 executed orders. |
| Positions | All fills were quantity-consistent after resolving timestamp ties; reconstructed positions matched 47 checkpoints. |
| Exposure segments | Ten completed directional segments and one still open under the audit's constant-sign convention. |
| Liquidations | All 37 fill annotations identified other accounts as liquidated. |
| Capital | Two deposits totalled 99,999.804 USDC; inventory accounting reproduced the final saved balance. |

These checks establish internal consistency. Authentication against the exchange and completeness remain unverified. The export lacks continuous market history and explicit account-mode history. Funding includes daily aggregates. Balance reconciliation used the publisher's account-mode convention and retained small discrepancies at some checkpoints. The segment count is an audit convention; training units remain to be defined.

The next source is [Hyperliquid's official historical archive](https://hyperliquid.gitbook.io/hyperliquid-docs/historical-data). Its object inventory, usable coverage and access costs have not been checked. Start with a small overlapping sample of fills, non-trade events and market observations. Verify starting balances, concurrent positions, cash movements, account modes and pricing inputs before selecting accounts. Preserve source files and hashes. Five years of coverage and a storage budget remain unconfirmed.

## Learning task

Preserve each account as a chronological trajectory. The proposed gate dataset samples decisions immediately before exposure increases, including the opening portion of reversals. Grouping partial fills into decisions requires an explicit rule. Reductions and closures remain in the history, and idle periods remain relevant while positions are open. The input representation may use trailing features or a history window.

Execution-time gating is a retrospective assumption. Resting orders can acquire exposure long after submission; the replay must specify how a gate decision affects their fills. A live implementation would require a separate execution interface.

Forecasts should cover both the affected position and the account across several supported horizons. Candidate quantities include downside quantiles, loss-threshold probabilities, account drawdown and margin-buffer deterioration. Near-liquidation and liquidation targets depend on sufficient labelled events. Exact targets and horizons follow the data audit. Longer forecasts require adequate follow-up; a forecast horizon does not prescribe when a position must close.

Use a compact multiscale feature set describing market behaviour, exposure and collateral. Input lookback windows and forecast horizons are separate choices. Record standard indicator settings in the implementation.

Later trades or transfers change the exposure being forecast. We must choose how targets treat those actions. Ending an observation at the next action may introduce informative censoring because the trader can respond to deteriorating risk. Survival modelling remains a candidate to assess. A truncated observation cannot be labelled safe for the unobserved remainder of a horizon.

## Gate and monitor

The gate calculates current exposure, concentration and margin quantities under the applicable account rules. It combines these checks with learned forecasts and explicit risk tolerances. The initial policy uses numerical thresholds; tolerance selection remains part of model development.

The proposed monitor has three states:

| State | Handling |
|---|---|
| Routine | Update risk numerically and continue. |
| Deteriorating | Let the agent inspect current state, forecasts and retrieved experience before choosing an allowed action. |
| Hard breach | Apply a predefined response that the agent cannot override. |

Candidate actions are continue, reduce and close. Each action must be checked against the resulting account state. Observation cadence, reduction sizes, breach responses and fallback behaviour remain open. The agent's authority is limited to risk management.

Compare this monitor with a deterministic policy using the same observations, forecasts and permitted actions.

## Reflection memory

Reflection supports the monitor through compact records of completed risk decisions. Each record should contain:

```text
reference: episode, decision time, outcome window, available_at
context: account state, position state, market features, forecasts
action: decision and policy/model versions
outcome: measurements, observed or replayed, data-quality flags
reflection: short diagnosis, tentative lesson, uncertainty
sources: supporting record references
```

Measurements come from recorded data or an explicitly defined replay. The agent supplies the diagnosis and lesson. Untested alternative actions have no known outcome.

Retrieve only records whose outcomes were available before the current decision. Begin with eligibility filters and numerical similarity using preprocessing fitted on past data. Text-based ranking is optional. The retrieval budget and storage implementation remain open.

Evaluate the same agent with no memory, raw numerical records and reflected records. Shuffled reflections are an optional control. Numerical model retraining uses matured labels on a separate schedule so that its contribution can be distinguished from memory retrieval. Reflections cannot relax hard limits.

## Evaluation

Split all accounts globally by time. Exclude training examples whose outcome windows overlap held-out periods and fit preprocessing on training data. An additional test can hold out accounts in a later period. Report account counts and market-period coverage alongside the number of decisions.

At each decision, the gate and monitor can use only information then available. Outcome labels may use later observations. Retrieval must respect memory availability times. Historical data delays and gaps need explicit treatment.

Candidate measures include calibration, risk-event detection, drawdown, tail loss, breaches and retained exposure or return. Sharpe requires a defined account-return series and cash-flow treatment. Compare calculated limits, simple learned models and agent policies under comparable information and execution assumptions. Stress-period evaluation should include adverse moves in both directions.

Forecast evaluation and account-policy replay are separate experiments. Rejecting an opening or closing early changes the simulated account. Rules for subsequent instructions, collateral and execution costs must therefore be specified. Recorded trader actions do not reveal how the trader would respond to our interventions. Claims about improved performance depend on those replay assumptions.

## Pending work

- [ ] Inventory a bounded archive period and estimate download size and cost.
- [ ] Establish account reconstruction, decision grouping and label definitions.
- [ ] Specify baselines, tolerances and replay accounting.
- [ ] Implement reconstruction tests before the model and agent experiments.
- [ ] Revise the proposal after these choices are settled; retain citations in `refs.bib`.

Setup, code layout and results will be added with implementation.

Related work to review: [Reflexion](https://arxiv.org/abs/2303.11366) and [Generative Agents](https://arxiv.org/abs/2304.03442).
