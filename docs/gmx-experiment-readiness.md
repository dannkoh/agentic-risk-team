# GMX experiment readiness and limitations

Recovery completed 13 September 2026; chart interpretation corrected 14 September 2026. This extends the [collection decision](gmx-collection-decision.md) with active recovery of missing account, market and accounting inputs. Public reads and offline reconstruction are the empirical work reported here. Model accuracy, policy returns and reflection benefits have not been measured.

## Experiment and evidence boundary

The proposed system retains three components: a gate before additional exposure, a monitor of accepted exposure, and reflection memory used by that monitor. The current recovery covers the affected position and the address's **Arbitrum GMX V2 position portfolio**. V1 positions, other chains and unrelated wallet assets are outside this recovered inventory. V1 and V2 remain separate accounting regimes, with their version and incident periods preserved in a broader evaluation. Combining versions must not silently imply that capital or positions transferred between them.

The completed recovery experiment asks whether the required historical state and observations can be reconstructed from public records. It starts from four previously receipt-checked cryptocurrency position episodes: an ETH close in August 2023, an AVAX liquidation in March–April 2024, a PEPE liquidation in January 2025 and a BTC close in September 2026. The earlier WTIOIL example remains an excluded control. These cases were selected to exercise accounting differences and adverse outcomes. They are not a random or representative training sample.

The four crypto episodes contain **eleven executions and seven exposure increases**. Four increases belong to the same AVAX lifecycle. A saved [candidate-decision inventory](../.local/gmx-recovery/experiment/gate-candidates.json) separates request-time inputs from eventual outcomes. It uses the original order creation as the conservative input cutoff, retains the observed execution separately, and excludes execution prices and realised PnL from inputs. Each candidate identifies the complete position lifecycle's observed outcome under subsequent trader actions. These are not fixed-horizon labels or outcomes under our intervention.

The inventory checks request-before-execution ordering, prior selected-position notional, increase arithmetic, unique order IDs and linkage to the terminal event. It does not make the seven candidates ready for model training. Their market inputs, concurrent account exposure and applicable rules must be joined under the coverage conditions below. [Episode table](../.local/gmx-recovery/experiment/episodes.csv), [machine-readable summary](../.local/gmx-recovery/experiment/summary.json).

## Conditions for the proposed experiments

| Experiment | Unit and comparison | Required evidence and allowed claim |
|---|---|---|
| Accounting reconstruction | Replay observed position changes and compare with emitted state, fees and actual settlement routing | Report exact residuals, matched records and unresolved components. A passing internal ledger is distinct from independently verified cash receipt or complete account equity. |
| Gate risk forecasting | One grouped proposed exposure increase; compare forecasts with predeclared numerical baselines using the same information | Inputs must precede the decision and include the relevant existing exposure. A recorded liquidation or terminal outcome may be labelled from complete events; path losses require corresponding prices and charges. Report forecast quality under observed subsequent trader actions. |
| Gate constraints and monitor | Apply the same permitted continue/reduce/close actions and observation schedule to the agent and deterministic comparator | State, relevant prices, historical rules and accrued liabilities must be available at every evaluated decision. Report results at the verified observation resolution. Sparse prices cannot certify what happened at unobserved times. |
| Reflection ablation | Compare the same agent with no memory, numerical experience records and reflected experience records | Keep underlying forecasts, observations, actions and execution assumptions constant. Retrieve only records whose outcomes had matured before the decision. Reflection quality alone is not evidence of improved trading performance. |
| Account returns and drawdown | Evaluate the defined GMX portfolio, with consistent treatment of contributions, withdrawals, claims and custody | Requires all relevant simultaneous positions and an equity/cash-flow series. Until complete, restrict claims to the separately verified position outcomes and reported exposure quantities. |

Exposure reductions, collateral changes, cancellations and holding periods remain in the trajectory even though they are not additional gate examples. A future action can alter the outcome. Simply ending follow-up at that action can select away difficult cases; incomplete follow-up must not be labelled safe. An account can contribute several examples, but overlapping windows and repeated actions in one lifecycle are dependent observations.

The retrospective gate cases are observed executed exposure increases. Cancelled or unexecuted orders are not assigned a safe/loss outcome merely because no position followed them. An execution-time gate and a gate at order submission require different replay rules, particularly for resting orders. Other positions' collateral must not automatically be treated as collateral available to rescue the selected position.

Horizon and cadence selection must follow the eligible cohort's measured coverage. Neither a five-year activity span nor a four-hour candle series establishes support for an hourly monitor. The seven audit examples are too small and selectively chosen to set model hyperparameters, risk tolerances or performance thresholds. This report does not silently reduce the agreed experiment to prediction from daily candles.

## Evaluation safeguards

Use chronological training, validation and test periods across all accounts. Remove training examples whose outcome windows overlap later held-out periods. Fit feature transformations and model selection using the training/validation periods only. Report a separate later-period test on held-out accounts. Keep lifecycle grouping when estimating uncertainty; report account, episode and event counts separately.

Choose forecast horizons, observation cadence, targets, baseline specifications and thresholds before inspecting the final test outcomes, after measuring data coverage in the development period. Report class prevalence, account/market/year coverage and censoring. A chosen audit sample containing two liquidations out of four episodes must not become an estimate of the platform's liquidation rate.

Candidate forecast measures remain calibration and loss/event prediction error; path drawdown and margin-buffer measures apply only where their required paths are established. Account return and Sharpe measures require a reconciled equity series. Report how exclusions alter the evaluated population, especially if complex accounts, early periods or volatile intervals are disproportionately removed.

## Intervention assumptions

Even a complete historical dataset does not contain the trader's response to our hypothetical rejection or early closure. The policy replay must define what happens to later instructions, released collateral, order execution, fees, price impact and available liquidity. These are experiment assumptions and must be held constant between agent and baseline. They cannot be recovered by downloading a larger trade table.

An action's input record must contain only information available under the specified replay timing convention. A candle's opening timestamp does not make its eventual high, low or close available at that opening. Retain event time, snapshot boundary and source provenance separately; retrospective availability assumptions need explicit treatment. Derived historical hourly rates are not independent measurements of actual account charges.

Any policy-performance claim is conditional on these replay assumptions. Sensitivity to observation resolution, execution delay, costs and missing observations belongs in the evaluation. A result on reconstructed event-time observations must not be described as uninterrupted live monitoring.

## How limitations are recorded

| Limitation | Treatment |
|---|---|
| Position history not yet fetched completely | Fetch to a verified terminal cursor, compare bounded counts, resolve event-order ties and flag unresolved intervals. |
| Historical table lacks a required period or field | Pursue original events, versioned contract behaviour and selective historical state reads. Record absence in that route; do not replace it with zero or today's value. |
| Chart prices without exact liquidation-oracle provenance | Use as identified market context or a declared price proxy. Keep exact contract-risk calculations conditional on the required oracle evidence. |
| Unknown initial claims, custody balances or other exposure | Retain the unresolved account component. Do not equate a selected position's allocated collateral with the account's whole capital. |
| Small, selected recovery cohort | Use for accounting and access validation. Expand under a declared sampling scheme before statistical performance claims. |
| No observed response to a hypothetical intervention | Define replay rules and report the conditional nature of policy results. |
| Missing data concentrated in older or stressed periods | Report the excluded dates and accounts; preserve the requested five-year window as an acquisition objective rather than claiming it was fully evaluated. |

## Recovery results

### Complete indexed exposure histories

All four address-filtered V2 position histories have now been collected through their selected episode ends. Counts before and after pagination agree, every page advances by unique ID, and each query reaches an empty terminal page. This establishes complete retrieval of those indexed query results; it does not independently certify that the indexer contains every original chain event.

| Selected episode | Position-change rows recovered | Reusable position keys | Other positions before the first request | Open positions after the selected episode |
|---|---:|---:|---:|---:|
| ETH August 2023 | 107 | 10 | 0 | 0 |
| AVAX March–April 2024 | 75 | 11 | 6 | 4 |
| PEPE January 2025 | 2,878 | 55 | 1 | 1 |
| BTC September 2026 | 5,009 | 20 | 1 | 0 |
| Total | **8,069** | **96** | — | — |

Every integer position-size transition reconciles. The two larger histories also have twelve raw-receipt field checks for the other positions' preceding states. One same-key close/reopen in a BTC history block is ordered by the actual transaction indices. The two smaller histories have no same-key, same-block ties. These results repair the earlier arbitrary 301-row truncations and complete the selected V2 exposure inventories.

Before the PEPE request, the account also holds a BTC short with $4,649.8212149477841 stored size and 46.744984 USDC stored collateral. Before the BTC request, that account also holds an ETH short with $4,115.80928510679609 stored size and 41.290443 USDC collateral. The ETH short closes eleven seconds before the selected BTC position. The AVAX account's six other initial positions include an AVAX short. Gross stored size and collateral are retained as separate quantities; they are not current marked equity or a shared liquidation buffer.

The PEPE and BTC histories span April 2024–January 2025 and January 2024–September 2026 respectively and contain **3,370 inferred position lifecycles across two accounts**. The smaller ETH and AVAX histories add 57 inferred openings. These numbers demonstrate repeated activity. They do not expand the seven specifically checked gate candidates into thousands of independently validated training samples. ETH's earliest indexed activity precedes the public V2 beta and must retain that period distinction.

[Account recovery and its scope](../.local/gmx-recovery/accounts/report.md), [earlier-account inventory](../.local/gmx-recovery/experiment/earlier-account-inventory.json), [account timeline](../.local/gmx-recovery/accounts/account-timeline.csv).

### Credited funding and cash context

Initial credited-but-unclaimed funding is reconstructed for all four accounts, with **nineteen positive market/token balances** in total: four for ETH, four for AVAX, nine for PEPE and two for BTC. All 141 claim-reset and raw-delta checks pass. The reconstruction uses observed claim receipts, positive balance updates and complete relevant position-update blocks. Some zero starting values are inferred from the beginning of indexed activity and checked by the subsequent recurrence; they do not have independent historical-storage anchors.

This closes much of the earlier uncertainty about credited funding. It does not include pending funding on open positions, borrowing liabilities, other claimable categories or custody cash. Those components remain distinct. [Initial funding balances](../.local/gmx-recovery/accounts/initial-funding-balances.csv).

The BTC account also has 97 cross-chain funding deposits with matched receive/delivery records before its request, plus twenty same-chain deposits and two withdrawals. These are actual cash-context records. The complete internal custody ledger, including order funding, refunds and proceeds, has not been reconciled to a historical initial cash balance. Full equity, account-return and Sharpe claims therefore remain unsupported by this pass.

### Historical rules and actual charges

The recovery retrieved 696 direct DataStore transactions and identified 27 relevant successful setting writes. Seven selected configuration transactions were separately fetched from the public Arbitrum node, yielding 198 setting events across markets. The combined dataset contains **55 relevant historical rule observations**. The early ETH, AVAX and PEPE examples now have actual configuration evidence for base margin factors, fee factors, borrowing coefficients and related settings.

The early ETH opening reports a 0.07% position-fee factor and its close reports 0.05%, consistent with the recovered positive/negative-impact settings. Its borrowing charge of 713,979,678 wei WETH and funding charge of 253,842,421 wei WETH reconcile from cumulative indices. Missing hourly borrowing snapshots therefore do not invalidate that observed settlement. The hourly funding table's explicit zeros conflict with using those snapshots as the complete charge history; the nonzero actual charge remains authoritative for this accounting check.

Across eleven execution checkpoints, six solvent accrual intervals reproduce their funding and borrowing amounts exactly. The seventh interval is the AVAX insolvent close, which reports nonzero accrued liabilities while finally collected fee fields are zero. Both quantities remain in the data. No unknown intermediate charge curve has been filled by interpolation.

Complete applicable rule coverage remains unresolved. The later BTC execution reports fee factors of 0.06%/0.04%, while the last recovered earlier settings are 0.07%/0.05%. That mismatch demonstrates why an old setting cannot be carried forward indefinitely. All ten targeted BTC historical configuration reads failed on the public node. Configuration-log recovery also reached explorer rate limits, including a further rejection after 170 seconds; collection stopped without bypassing the limit. A truncated response is retained as a failed acquisition, not evidence of completeness.

The external DataStore transaction listing excludes internal writes through authorised controllers. Complete controller/configuration histories, the relevant deployed implementations and intervening utilisation/open-interest/pool state are still needed to calculate exact historical constraints and hypothetical early-exit charges. A source-code revision dated before a trade is not by itself proof of deployment. [Rule and charge recovery](../.local/gmx-recovery/rules-charges/report.md), [observed settings](../.local/gmx-recovery/rules-charges/rule-observations.csv), [accrual intervals](../.local/gmx-recovery/rules-charges/accrual-periods.csv).

### Historical price recovery

The selected V2 windows contain **6,071 chart candles**, of which **6,065 pass a conventional OHLC screen**, and **2,888 deduplicated on-chain oracle observations**, including collateral and ancillary tokens. Six chart rows were set aside by that screen; the correction below explains why they are not proven corrupt. Every oracle observation matches its exact block header's hash and timestamp. All eleven executions match their same-transaction index-token oracle bounds. Chart prices remain a separate market-context series; two BTC execution prices fall outside their corresponding chart candle's range, so the chart cannot be substituted for the actual execution price.

| Selected episode | Index-token chart context passing the conventional screen, including the preceding day | Index-token oracle observations recovered | Largest gap between observations inside the order window |
|---|---|---:|---:|
| ETH, August 2023 | 11 four-hour candles | 17, including 4 inside the window | 40 seconds |
| AVAX, March–April 2024 | 60 four-hour candles; 1 flagged by the screen | 677, including 675 inside the window | 32,095 seconds, about 8 h 55 min |
| PEPE, January 2025 | 7 four-hour candles | 6, including 5 inside the window | 439 seconds |
| BTC, September 2026 | 2,840 minute candles | 198 from the full BTC/ETH scan, including 197 inside the window | 3,109 seconds, about 52 min |

The BTC account's concurrent ETH exposure also has 2,840 minute candles passing the conventional screen and 1,813 emitted observations from that scan, of which 1,767 fall inside the order window. Its largest in-window emission gap is 726 seconds. The AVAX account's other index assets and the PEPE account's concurrent BTC position have separate chart context. These counts concern selected assets and windows; a complete collateral-token oracle process for every position is not established.

The AVAX and BTC/ETH scans cover consecutive block intervals, with exact timestamps retrieved afterwards. A long interval with no matching emission is an observed absence of updates in that route, not a constant market price. The reported largest gaps are between observed rows; they do not certify prices at the window boundaries or between emissions. No intermediate prices were fabricated.

The six flagged rows are one AVAX, four DOGE and one LINK. **Correction, 14 September:** GMX's [current chart documentation](https://docs.gmx.io/docs/trading/order-types/#charts) defines the open as the preceding candle's close, while the high/low come from oracle bounds in the current interval. An open outside the current high/low can therefore follow the documented construction. All six flagged opens exactly match their immediately preceding retained candle's close; the earlier BTC daily example does too. The earlier description of these rows as malformed or corrupt was too strong and is withdrawn. The matching AVAX responses from two HTTP peers and the separate oracle candle route establish agreement, not corruption. The existing screened CSV remains an explicitly filtered view for reproducibility; all original rows are retained. The [complete 6,071-row chart CSV](../.local/gmx-recovery/market-paths/chart-observations.csv) includes the conventional-screen and preceding-close check flags. Current documentation alone does not establish that every historical backend version used identical construction.

Other missing old hourly chart data are constrained by the tested 10,000-candle limit and the absence of a verified historical end-time/cursor route. The recovered older chart resolution is four hours, which cannot establish uninterrupted minute-level risk.

All 35 selected before-decision oracle joins find an earlier observation, and all 60 chart-context joins find a completed candle passing the conventional screen. After the full-day scan, the selected BTC oracle ages are 19–2,344 seconds and the concurrent ETH ages are 2–196 seconds. Chronological availability alone does not establish sufficient freshness. The saved records retain these ages, candle completion times, source-price times where present and unknown original public-release times. [Market recovery report](../.local/gmx-recovery/market-paths/report.md), [screened candles, with the legacy filename retained](../.local/gmx-recovery/market-paths/chart-observations-valid.csv), [oracle observations](../.local/gmx-recovery/market-paths/oracle-observations.csv).

### What can actually be reached in 2021

A separate V1 probe recovered **33 BTC and 53 ETH Chainlink observations for 13 September 2021**, plus one preceding anchor per asset. The official indexer's earliest returned observations are in August 2021. This supplies a real early price-input route for the requested five-year window. It does not establish uninterrupted five-year coverage or identical V1/V2 semantics.

The 2021 observations are irregular: their largest within-day gaps are 10,741 seconds for BTC and 6,205 seconds for ETH. There are no fast-price observations for that particular day; the first returned fast-price observations are on 20 September 2021. Daily funding accumulators exist, but their hour-rounded ending labels must not make the eventual value available prematurely. The V1 price entities can overwrite same-token updates within one second and were not individually verified against raw receipts in this extension. Historical Vault rules are also needed to turn these price inputs into final tradable bounds. [V1 evidence and source semantics](../.local/gmx-recovery/market-paths/v1-report.md), [actual 2021 observations](../.local/gmx-recovery/market-paths/v1-price-observations.csv).

## Usable dataset and descriptive findings

The [combined position-history CSV](../.local/gmx-recovery/experiment/position-history.csv) contains all 8,069 recovered changes with source account case, UTC time, raw integer accounting fields, inferred lifecycle identifiers and transaction order where independently recovered. Its [field and scope notes](../.local/gmx-recovery/experiment/position-history-notes.json) explain the units. The case names identify the four audited accounts; their histories retain activity in other markets as well. Preserve large integer fields as text or exact integers when importing them into analysis software.

| Account case | Inferred lifecycles | Observed closed by the account's collection cutoff | Still open | Median duration of observed closed lifecycles | Distinct markets |
|---|---:|---:|---:|---:|---:|
| ETH | 41 | 41 | 0 | 94 seconds | 6 |
| AVAX | 16 | 12 | 4 | 69,024.5 seconds, about 19 h 10 min | 9 |
| PEPE | 1,336 | 1,335 | 1 | 1,113 seconds, about 18 min 33 s | 32 |
| BTC | 2,034 | 2,034 | 0 | 2,139 seconds, about 35 min 39 s | 10 |
| Total | **3,427** | **3,422** | **5** | — | — |

These are measured summaries of real position-size histories. A lifecycle is inferred from opening positive size through returning to zero; this alone does not identify liquidation, verify cash settlement or establish a training label. The five still-open lifecycles are censored at different case-specific cutoffs and are excluded from these closed-duration medians. Consequently, the table describes this selected sample, not typical GMX users or an unbiased holding-time distribution. It does establish that an individual account can supply many separate episodes, while the four deeply audited cases supply only seven specifically validated candidate inputs. [Descriptive data](../.local/gmx-recovery/experiment/descriptive-summary.csv), [inferred lifecycles](../.local/gmx-recovery/experiment/inferred-lifecycles.json).

## Final readiness judgement

| Component | Result of this recovery | Consequence for the experiment |
|---|---|---|
| Indexed account exposure before and during the four selected episodes | Retrieved and internally reconciled, including concurrent V2 positions | Ready for exposure reconstruction and descriptive analysis within the stated scope. |
| Actual executed fees and selected lifecycle outcomes | Reconciled, with insolvent liabilities distinguished from collected amounts | Ready for the selected accounting checks; final lifecycle outcomes remain outcomes under observed trader actions. |
| Initial credited funding | Recovered for all four accounts, with inferred-zero and storage-anchor qualifications | Useful account component; does not establish pending accrual or complete equity. |
| Historical price context | Recovered, checked and timestamped; resolution and freshness vary | Can support declared observations and price-context analysis. Exact continuous monitoring remains unsupported. |
| Historical rules and charges at hypothetical intervention times | Partially recovered; later BTC settings and intervening market state remain incomplete | Critical for an exact constraints/early-exit replay. Restrict eligibility until recovered; do not insert current rules or interpolate charges. |
| Complete custody/equity/cash-flow series | Unresolved | Critical for account-return, account-drawdown and Sharpe claims. Does not prevent narrower exposure and actual-position accounting results. |
| Representative cohort and fixed-horizon outcomes | Not constructed by this four-account recovery | Required before training/evaluating general predictive performance or reflection benefits. |
| Entire five-year research dataset | Activity reach established previously and a real 2021 price route demonstrated; full joint history not collected | Five years remains a supported acquisition target, not a completed five-year risk evaluation. |

The remaining recovery priorities are specific. Complete authorised-controller setting histories and establish deployed versions; reconcile custody cash from an initial balance through all internal order/refund/proceeds movements; then measure joint position/price/rule coverage across a declared account-and-time sample. A provider purchase would need to resolve a demonstrated endpoint requirement; no paid provider was needed for the evidence collected here. A broader backfill alone cannot supply the unobserved response to a hypothetical intervention.

## Acquisition and reproducibility

This extension used **349 public HTTP attempts and 48,349,513 response-body bytes**, about **48.35 MB**, with **zero paid-service expenditure**. That includes failures and the V1 extension; it excludes previously retained audit inputs, HTTP headers and browser/web-search traffic. Stored derived tables and duplicate representations have a different filesystem size. The [recovery manifest](../.local/gmx-recovery/recovery-manifest.json) records component totals and evidence hashes. All live recovery reads have ended; the platform-wide downloader remains stopped.

| Recovery component | HTTP attempts | Response-body bytes | Offline verification |
|---|---:|---:|---|
| PEPE/BTC histories, four-account funding and cash context | 120 | 11,679,159 | 7,899 exposure/receipt checks; 141 funding checks; saved responses and paginated datasets verified |
| ETH/AVAX indexed histories | 8 | 153,619 | Stable before/after counts, empty terminal pages; 182 size transitions in the combined builder |
| V2 market observations and V1 early-price probe | 183 | 25,564,246 | 6,160 heterogeneous source, arithmetic and temporal checks after the chart-interpretation correction; no failures |
| Rules and actual charges | 38 | 10,952,489 | 435 assertions; 105 frozen inputs and 12 reproduced derived files |

These are different kinds of consistency checks and are not summed into an accuracy score. The combined offline builder reproduces the 8,069-row history, 3,427 inferred lifecycles and seven selected candidate decisions without network access. Raw requests, responses, failures, hashes and source references are retained locally. The completed result is an evidence-backed recovery and accounting experiment, with no trained model, simulated policy return or claimed reflection improvement.
