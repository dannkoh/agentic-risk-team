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

The official-source pilot uses [Hyperliquid's historical archive](https://hyperliquid.gitbook.io/hyperliquid-docs/historical-data). Three separately approved files provide overlapping fills, non-trade events and asset contexts for a bounded inspection. Source objects and SHA-256 hashes are retained. Account starting state, complete cash movements, historical account modes and margin rules remain unresolved.

### Bounded S3 feasibility pilot

Approved Requester Pays access used 46 metadata HTTP attempts to list 901 unique keys, then three GETs transferred 35,723,884 bytes from the Tokyo node bucket and Northern Virginia archive bucket. The selected hour is 27 September 2025 from 10:00 to 11:00 UTC. It contains 197,170 account-side fill records and 211,086 funding deltas. The hourly fill object also contains two records just before the boundary. Daily asset contexts provide 306,331 observations across 213 coins, including 12,780 inside the hour. Broader listings remain partial.

The five accounts selected by fill count have 23,743 perpetual fills and 13,185 spot fills, which remain separate from perpetual arithmetic. Of 421 account-symbol sequences, 410 connect exactly in native occurrence order. The other 11 contain 298 strict mismatches of 1e-10 to 8e-10 native units, retained without rounding. All sequences are left truncated and remain open; observed transitions include 18 reversals but no openings or full closures. Intra-block chronology remains conditional. Funding identifies another 45 account-symbol positions with no fills. The full sample has 12 own-account and 12 counterparty liquidation annotations, counted as fill records. Cash events and preceding minute-resolution mark/oracle observations exist, but initial equity, complete account state, historical margin inputs and public information availability remain unresolved.

Four complete measured key-days imply 257–419 GB compressed per annualized year and roughly $27–44 for one acquisition pass, excluding tax, retries and unmeasured metadata transfer. An 800 GB allocation on a decimal 1 TB local disk holds about 1.9–3.1 years of compressed originals, or 119–195 days with all decoded text retained too. Local retention incurs no AWS storage rent. These are sampled run rates: the candidate common span is only 345 calendar days, with a missing context date and unverified node hours. A complete common year is not established and five years were not found under the requested prefixes. Before training collection, establish historical account-state anchors and precision, ordering and margin semantics. Any larger download requires renewed approval for exact keys, costs and limits. Generated evidence is in `.local/s3-pilot/report.md`, `manifest.json` and `audit.json`; offline reruns verify hashes, reuse matching caches and preserve cumulative budgets without AWS access. No node, replay or model training was started.

### Alternative-source review, 13 September 2026

The [alternative-source review](data-alternatives.md) and completed [Perp v1 pilot](perp-v1-pilot.md) prioritise observed real account histories. The header-confirmed December window spans 14 December 2020 02:51:50 UTC–16 December 2020 04:26:10 UTC and covers 20 traders across two markets. Eight consecutive queries returned 328 ClearingHouse logs, with 326 account events; separate market reads returned 96 funding events. All 40 trader–market pairs have prior-block anchors, 30 were active, and all 80 ending size/margin field checks match exactly. For two selected traders, 58 events yield 116 exact post-block field checks and 58 receipts whose collateral movements and fees reconcile at token precision. Separate May 2022 checks reconcile a real partial liquidation and post-shutdown settlement. This bounded evidence does not establish representative participation or continuous coverage from December 2020 to the 15 May 2022 trading halt. Later settlements are separate outcomes; historical implementations and margin mechanics require venue-specific treatment.

Synthetic account generation is out of scope for this data task, and Binance is not an account-history alternative. Earlier Binance and other market-source inventories remain explicitly excluded background evidence in the review; their prices and funding rates do not supply observed account trajectories. Hyperliquid remains a separate recent account cohort. The manuscript and learning specification remain unchanged by this source review.

The subsequent [five-year coverage review](long-history-coverage.md) retrieves GMX v1/v2 account executions spanning September 2021–September 2026, with examples in every year and six selected transactions corroborated by receipts. Perp v2 also supplies actual 2021, 2023 and 2025 events and historical account-state reads; its original BTC/ETH market closures were verified on 30 December 2025. Thus Perp v1's May 2022 endpoint is not the end of the broader Perp history. GMX v1/v2 is now the strongest demonstrated candidate for a rolling five-year backfill, and Perp v1/v2 remains a route to December 2020. Version-specific accounting, continuous coverage and full multi-year account reconstruction remain pending; individual accounts need not be active throughout the dataset's entire calendar span.

The [GMX accounting and budget audit](gmx-data-audit.md) extends those dated probes to complete observed position episodes, actual liquidations, token/fee reconciliation and a daily activity screen over all 1,826 complete days of the selected five-year span. Its 5.48 million V2 position-change count covers all indexed markets, including non-crypto markets that must be excluded from a cryptocurrency cohort. Public reads used no paid services; optional provider costs are conditional on the extraction workload. V1/V2 accounting differences, the July 2025 incident, missing historical state/rule inputs and whole-account exposure boundaries remain explicit. The audit does not change the learning task or certify a complete five-year training dataset.

## Learning task

The [GMX collection decision](gmx-collection-decision.md) maps the following requirements to the reviewed public endpoints. It recommends an initial BTC/ETH decision cohort while retaining each selected account's other relevant GMX exposures for account-risk calculations. This is a collection recommendation, not a change to the forecast horizons or intervention policy. Repeated actions from one account can supply multiple examples; usable sample counts still depend on state completeness, market history and follow-up.

The subsequent [recovery experiment](gmx-experiment-readiness.md) recovered 8,069 position changes across four selected accounts, historical price observations and additional funding/rule evidence. Seven deeply audited exposure increases remain distinct from the 3,427 inferred historical lifecycles. The report specifies which accounting results can be reproduced and what still prevents complete account-return or intervention-performance claims. It does not alter this design's models or select its forecast horizons.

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

- [x] Complete the bounded S3 inventory, approved three-object download and sample audit; starting account state, chronology and broader coverage remain follow-up work.
- [ ] Establish account reconstruction, decision grouping and label definitions.
- [ ] Specify baselines, tolerances and replay accounting.
- [ ] Implement reconstruction tests before the model and agent experiments.
- [ ] Revise the proposal after these choices are settled; retain citations in `refs.bib`.

Setup, code layout and results will be added with implementation.

Related work to review: [Reflexion](https://arxiv.org/abs/2303.11366) and [Generative Agents](https://arxiv.org/abs/2304.03442).
