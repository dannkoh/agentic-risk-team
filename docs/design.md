# Design

The one document for the project's design and current results. Updated 22 October 2026.

## 1. Goal

A risk team for retail perpetual-futures traders. The trader's strategy decides what to trade; the team decides how much risk the account takes on.

**Scope is risk, not profit.** The team stops a trader digging a deeper hole than necessary: losses beyond the account's limit, and escalation such as doubling down while already underwater. Making money is the trader's job and is not scored. What is scored, besides risk, is how much the team interferes, because blocking every order would otherwise look perfectly safe.

The team has two members:
- **The pre-trade gate** sizes each proposed order. It approves the order up to the largest size whose estimated breach probability is at most γ.
- **The live monitor** manages exposure already held.

**The predictor in the gate is pluggable.** Any calibrated model can sit there. Our multi-horizon MLP is the team's own model, as the course requires. XGBoost and the formulas are baselines and candidates.

## 2. Mandate (one preset)

- **The limit.** Equity may not fall more than 10% below its running peak.
- **The peak.** It is the highest equity since the episode (Section 4) began. It is never reset by a calendar boundary, a review or a closed position.
- **Names, as in the proposal:** the loss budget is `B = ρ C`, with capital basis `C` (the running peak) and tolerance `ρ = 0.10`.
- **Notation:**
  - equity `E`, drawdown `D = C − E`, line `0.9 C`;
  - remaining budget `B − D = E − 0.9 C`, as a fraction of equity `b = (B − D) / E` (the `room` column);
  - gross exposure `G` after the order, leverage `L = G / E`, and `δ = b / L`, the adverse book move that uses up the budget;
  - entry fee `κ`.
- **Stop-out (decided 22 October).** When the budget is used up, the book is flattened and no new risk is admitted until the episode's recorded end. The next episode starts with fresh capital. Restarting at once is the sensitivity, because the lock favours the gate.

What the gate does at an order:

| Question | Known at the order? | Handled by |
|---|---|---|
| Is the account already past the boundary, or would the order break size or margin limits? | Yes | Hard check |
| How much room is left, how big is the book, what does the fill cost? | Yes | Arithmetic, passed to the model |
| Will the book with this order reach the boundary within the horizon? | No | Model |

## 3. Data

| Data | Where (DANA, readable by cscc-users) | Coverage |
|---|---|---|
| GMX orders: V1 vault events (2021–23) and V2 position changes (2023–) | `/nfs-stor/daniel.koh/Datasets/gmx-arbitrum` | 232,338 traders; 2,422,531 risk-increasing BTC/ETH orders |
| Binance USD-M funding settlements | the same folder | BTC, ETH |
| Binance USD-M 1-minute klines and the 128 features per symbol | `/nfs-stor/daniel.koh/ML815/MarketData` | 2021-01-01 to 2026-08-31, 2,979,360 minutes per symbol |

Replayed as traded (build of 22 October, commit `0b1b104`), the histories form 530,985 episodes with 2,072,029 accepted risk-increasing orders. Orders by the same trader in the same minute count as one decision, giving 1,996,099 decisions. 306,588 of them (15.4%) add risk to an account already at or past its line and are left out, with 459 more that leave no net position, lack market inputs or cross a block; 1,689,052 labelled rows remain:

| Block | Dates | Rows | Traders | Breach rate, 120 min (traders capped at 10) |
|---|---|---|---|---|
| Train | 2021-01 to 2023-12 | 903,100 | 162,706 | 3.1% |
| Validation | 2024-01 to 2024-06 | 173,100 | 36,127 | 3.3% |
| Development test | 2024-07 to 2024-12 | 176,144 | 30,188 | 3.6% |
| Sealed test | 2025-01 to 2026-08 | 436,708 | 23,036 | not computed |

No label path crosses a block boundary.

**Candles.** The preparation code (`ML815_Project/extractor`) fails the whole run on any missing, duplicate, out-of-order or inconsistent candle; it never fills or drops one. The published data has none.

**Features.** They are computed per symbol from completed candles only, using trailing windows with no filling, and are stamped at the candle's close. Warm-up minutes stay missing and are never decisions. The row builder refuses to run unless BTC and ETH share identical minute timestamps with no gaps.

**Timing.** A decision is made at the close of minute t. The fill is at the open of minute t+1, and labels use only minutes t+1 onwards. Each GMX order fills at the Binance open of the first minute after it appears on chain.

## 4. Real accounts: the test environment

Every GMX trader's history is replayed **as traded** on Binance prices. The dataset is **real decisions on declared accounts**:
- **Real:** the timing, assets, sides and sizes of orders, and the price paths.
- **Declared by us:** the account's capital, and therefore its leverage and room, because the chain shows neither a trader's wallet nor anything before 2021.

### Episodes

An episode is one stretch of trading on one declared account.
- **Start:** a risk-increasing order when no episode is open.
- **End:** once the trader holds nothing and places no order for 24 hours, or after 30 days without an order. Positions under $10 count as closed.
- **Same episode:** if the trader closes and reopens within 24 hours, so earlier losses still count.
- **Flag:** an episode that starts while the trader still holds older positions is flagged `flat_start = False`. Those older positions are not in the replayed book.

### Capital

Capital is declared when an episode starts, from the trader's own recent behaviour:
- It equals their typical position: the median peak position of their episodes that ended in the previous 30 days.
- If there are none, it equals the episode's first order.
- A normal order is then the whole account, so a deeper hole comes from the trader's own escalation.
- Only earlier episodes are used, so there is no look-ahead.

Example:
1. The trader holds nothing and opens a $5,000 BTC long; their typical position is $4,000, so the account is $4,000 and its line is $3,600.
2. BTC falls 3% and the account is about $3,850, with $250 of room left.
3. They add another $5,000. The gate judges that order against the $250: on $10,000 of exposure, a further 2.5% fall would cross the line.

### Replay

Code: `scripts/pretrade/fast_replay.py`, a float64 port of the exact Decimal engine in `scripts/gmx/engine.py`. Tests check it against the engine on account states, peak equity, refused orders and forced exits.
- **Prices.** Fills and minute marks use Binance minute opens. Funding is applied at settlement; the 6,622 settlements that fall slightly off the minute mark move to their minute.
- **Costs.** 5 bp commission, no slippage.
- **Exchange.** It allows 100× (1% initial margin, 0.5% maintenance). An over-limit order is refused and the account carries on; the episode stops if the exchange closes the account.
- **Rows.** A trader's accepted risk-increasing fills in one minute form one decision and give one row: the account just before them, labelled as in Section 6. Rows whose account is already at or below its line are left out.
- **Weights.** Each row's `weight` counts a trader as at most 10 decisions per period, in training and in every metric.

To build everything, run `STAGES=accounts` in `scripts/pretrade/run.sbatch`. It is one job that resumes if stopped, and it writes:
- `rows_real.parquet`;
- `episodes.parquet`, one row per episode, as traded:
  - depth, first breach, refusals and forced exits;
  - GMX liquidations, and orders added while already past the line;
  - the breach capital: the largest starting capital at which the same fills still breach, exact while no order is refused;
  - the period the episode starts in. The sealed period's outcomes are not summarised before the final report.
- `manifest.json`.

## 5. Sampled books: the controlled benchmark

Real Binance price paths every 5 minutes. At each time, two books are drawn from a fixed menu: four single-asset books and twelve BTC/ETH mixes. Each is paired with:
- room `b ~ U(0.5%, 10%)`;
- leverage `L` log-uniform on [1, 20];
- an entry-fee share.

This tests whether a method can tell, from the market, which book and account will breach. Its pooled scores depend on the sampling ranges, which is why Section 9 leads with in-band results.

The models read one row file with a `split` column, whichever builder wrote it. The run script points them at the real-account rows; the sampled books are built only on request (`STAGES=rows`).

## 6. Label: running-peak breach of a frozen book

Hold the post-order book unchanged and mark it at each minute close. With book return `x_j = Σ_a w_a (C_a,t+j / p_a,0 − 1) − κ` and `x_0 = −κ`:

```
breach at minute j  ⇔  x_j ≤ max(−δ, 0.9 M_j − 0.1 / L),   M_j = max(x_0, …, x_j)
y_h = 1 if a breach happens within h minutes,   h ∈ {15, 60, 120, 240}
```

- The first term is today's boundary. The second is the raised boundary after new highs: giving gains back can breach the limit while the trade is still in profit.
- Labels are nested (`y_15 ≤ y_60 ≤ y_120 ≤ y_240`) and do not depend on any policy.
- The label is the standard static-book assumption of risk measures, applied to a path-dependent limit.
- Funding, slippage and maintenance margin are left out of the label. Maintenance cannot bind before the 10% line below about 200× gross/equity.

Three variants are stored for comparison:
- `y_nofee`: no entry fee;
- `y_wick`: bar extremes, an upper bound;
- `y_fixed`: today's boundary only, which has been superseded.

## 7. Inputs

| Group | Columns |
|---|---|
| Market | 128 kline features for BTC and for ETH, plus 20- and 80-minute BTC–ETH return correlation |
| Book | `w_BTC`, `w_ETH` (signed shares of gross) |
| Arithmetic | `log δ`, `b`, `log L`, `κ` |
| Volatility-scaled room | `log(δ / σ_book)` from a 60-minute EWMA of close-to-close returns, and the same from high–low ranges |

All inputs are known at the decision and do not depend on the horizon.

## 8. Methods

| ID | Method |
|---|---|
| B1 | Logistic regression on the arithmetic inputs only |
| B2 | Exact breach probability if one-minute book returns were Gaussian with the EWMA volatility (close-to-close or high–low), from a table of Gaussian walk paths |
| B2+ | The better B2, recalibrated on validation: the reference |
| B3 | Logistic regression and XGBoost on all inputs; XGBoost also on smaller input groups (formula inputs, then adding volatility) |
| MLP | One network for all horizons. Each longer horizon adds a non-negative increment, so `p_15 ≤ p_60 ≤ p_120 ≤ p_240` by construction. Width {128, 256} × depth {2, 3}, chosen on validation, with one shared temperature for calibration. Ablations: free heads, and separate networks |

## 9. Evaluation

**Forecasts (does the gate's number hold?):**
- Brier skill against B2+, inside the decision band of formula probability 0.1–10%, where the gate's threshold sits, and by stratum: leverage, room, book type, volatility, and new or returning trader.
- Calibration.
- At the operating γ, the share of approved books that breach must be at most γ, tested with Kupiec's coverage test.
- Sizing curves: the exposure kept at a given breach rate, compared with formula sizing and a fixed leverage cap.
- Weights and intervals: each trader counts as at most 10 decisions per period, and intervals resample whole days and, separately, whole traders. The top 1% of traders place 49% of orders. Weighted by orders, the development block counts as only about 540 independent traders; with each trader capped at 10 orders it counts as about 13,800.

**The team (does it stop the hole?):** each episode is replayed four ways, with the same orders and the same prices.

| Version | What happens |
|---|---|
| As traded | No limit; the trader digs as deep as they did |
| Risk team | The gate sizes each order; the monitor reduces or closes |
| Chance | Random interventions at the team's rate and size |
| Plain stop | Flatten when the account hits the line; no new risk until the episode ends |

Measures:
- how far each episode falls past the line;
- worst drawdowns at the 50th, 90th and 99th percentiles;
- exposure added while underwater;
- interference: orders cut and exposure removed.

The team works only if it digs less than as traded and beats chance and the plain stop at the same interference, on the sealed block.

**The sealed block.** It (2025-01 onward) is scored once, for the final report, with the protocol fixed beforehand. No label statistics are computed on it before then.

## 10. Results so far (22 October)

**Sampled books, development test (Jul–Dec 2024).** Breach rates are 7.8%, 17.7%, 25.3% and 34.8% at 15, 60, 120 and 240 minutes. Brier skill against B2+, with 95% day-block intervals:

| Horizon | XGBoost, all rows | MLP, all rows | XGBoost, decision band | MLP, decision band |
|---|---|---|---|---|
| 15 min | +1.6% [1.1, 2.1] | +0.9% [0.4, 1.5] | +1.1% (sig.) | +0.2% (n.s.) |
| 60 min | +2.7% [2.1, 3.3] | +1.9% [1.4, 2.6] | +0.8% (sig.) | +0.4% (n.s.) |
| 120 min | +3.6% [3.0, 4.1] | +2.3% [1.8, 2.9] | +2.2% (sig.) | +1.2% (sig.) |
| 240 min | +3.8% [3.2, 4.5] | +2.4% [1.7, 3.0] | +3.3% (sig.) | +1.5% (sig.) |

- **Where the gain is.** Most of the pooled gain comes from rows outside the decision band; at 60 minutes, the band holds 24% of rows but 4.5% of breaches. The decision-band numbers are the headline.
- **Feature groups** (60 minutes, all rows): formula inputs alone give +0.3% (not significant), adding volatility gives +1.5%, and all features give +2.7%.
- **Models.** XGBoost beats the MLP at every horizon. The monotone head costs nothing measurable.
- **Label choices:**
  - The superseded fixed-boundary label misses 5–9% of breaches, and 24–27% near the peak.
  - Ignoring the fee misses 15% of 15-minute breaches.

**Checks on the replay:**
- **Same orders at different capitals.** On the 2,220 pilot replays, profit and loss is identical at every capital to within 3.3e-10 USD over 32 million minute marks, up to the first refused order.
- **Margin never closed an account first.** No forced exit came before the 10% line (0 of 250).
- **Fast replay against the exact engine.** The float64 replay matches the exact engine in tests.

**Real-book pilot (74 windows, fixed-dollar capital): inconclusive, not negative.**
- The development rows are about 545 distinct decisions, each repeated across 30 capital and margin settings.
- Median leverage was 0.13×, outside the training range.
- No real rows were in training.

The real-account build in Section 4 replaces it.

## 11. Running on DANA

- Python runs only on compute nodes through Slurm: partition `cscc-cpu-p`, QoS `cscc-cpu-qos`, at most three jobs at once.
- Every stage, with its resources, is in the header of `scripts/pretrade/run.sbatch`.
- Each person or agent writes to their own `RUN` and `ACCOUNTS` folders; `ROWS` picks the row file the models use.
- The environment is Python 3.12, pinned in `requirements.txt`.

## 12. Open

1. Run the real-account build, then train and score on its rows (`STAGES=baselines`, `mlp`, `evaluate`).
2. Summarise the as-traded episodes of the development period, per trader, for the midterm.
3. Fix the evaluation code:
   - the beyond-formula test fails at low breach rates, so use bins with equal numbers of breaches or a likelihood-ratio test;
   - the decision band should not be chosen by one of the models being compared.
4. Replay the team against chance and the plain stop: `STAGES=system` does this for the development period. Every rung but as traded has the stop and its lock:
   - as traded; stop only; a 2× leverage cap on declared equity; no new risk more than 5% down;
   - a real-leverage cap: each order cut so the leg's notional stays within 10×, 20× or 50× the collateral the trader posted on GMX (`collateral_usd` on the record). Declared capital is about 8× the posted collateral at the median, so the 2× cap above is a ~17× real-leverage cap; the summary also reports GMX liquidations per episode and the notional the rung still held at the recorded liquidation minutes, relative to as traded;
   - the formula gate and the XGBoost gate, which cut each order to the largest tenth whose 120-minute breach probability is at most γ, for γ of 1%, 2%, 5% and 10%;
   - the XGBoost gate with a deterministic monitor that cuts the held book the same way every 120 minutes;
   - chance: random cuts at the XGBoost gate's rate and sizes, over 20 seeds.

   Only episodes that start and end in the development period are replayed. The LLM monitor is still to be built on these episodes; the September draft is preserved on `codex/gmx-mac-studio-handoff`.
5. Score the sealed block once.

## 13. Changes from the proposal

| | Proposal | Now |
|---|---|---|
| Data | Hyperliquid archives, a one-hour pilot | GMX orders 2021–26 replayed on Binance prices: the proposal's caveats about unknown balances and missing positions led here |
| Capital | A capital basis to be specified | Declared from each trader's own recent positions |
| Target | Loss-tolerance probabilities, horizons open | Running-peak breach of the frozen book at 15, 60, 120 and 240 minutes |
| Gate | Hard checks, then forecast tolerances | The same, sizing rather than rejecting |
| Evaluation | Forecast scores; replay against a deterministic monitor | Adds in-band and per-stratum results, the coverage test, and the four-version replay with chance and plain-stop controls |
| Unchanged | Gate → monitor → reflection; splits by date; baselines; our multi-horizon model | |
