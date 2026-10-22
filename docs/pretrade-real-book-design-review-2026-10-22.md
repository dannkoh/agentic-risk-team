# Real-book data design: panel review and revised design (22 October 2026)

**Outcome.** The scaled design proposed on 22 October is withdrawn. A five-person review panel examined it, and Daniel challenged it. Several of its choices were wrong:
- **Sizing:** capital was sized with future information.
- **Episodes:** calendar-month resets.
- **Leverage:** an unrealistic 1–20× grid.
- **Refused orders:** each run stopped at the first refused order.

Its central computational claim survives and is now proven three ways. Section 6 gives the revised design and Section 8 the decisions still open.

The evidence and the panel's full reports are in `output/pretrade-audit/`. The brief the panel worked from is `output/pretrade-audit/panel/00-brief.md`.

## 0. Purpose (set by Daniel after the review)

The product is a risk team for retail traders.

**Scope: risk, not profit.**
- The team stops a trader digging a deeper hole than necessary: losses beyond a set limit, and escalation such as doubling down while already underwater.
- Avoiding total wipe-out is not the target. Traders usually stop before losing everything; the harm is how much further they dig first.
- Making money is the trader's strategy and is not scored.
- The gate is one component. The result that matters is what happens to the account.

**Settings, one of each:**
- **Mandate:** equity may not fall more than 10% below the account's peak.
- **Capital:** declared by us.
  - The chain shows neither a trader's wallet nor anything before 2021, so their real capital is unknown.
  - A fixed dollar amount cannot work when orders range from $10 to $10M. So each account is sized to the trader's own orders: it equals their median order size over the previous 30 days, or their first order if they are new.
  - A normal order is then the whole account. Deeper losses come from the trader's own escalation.
- **Capital belongs to the account, not to each proposal.** It is set at the start of an episode. Every later proposal is judged against what the account holds at that moment, the starting money plus P&L so far, and against its distance from the 10% line.
- **Episodes:** one stretch of trading on one declared account.
  - It starts with the trader's first order while they hold no open position ("from flat").
  - It ends once they hold nothing again and place no new order for 24 hours.
  - A quick close-and-reopen therefore stays in the same episode, so earlier losses still count.
  - Capital is set again (re-declared) at the start of each episode, from the trader's recent orders. Traders' order sizes change over years; one account with no deposits would make a trader who simply grew richer look like they had blown up.
  - Starting only from flat means our copy of the trader's book matches theirs exactly, with no older positions we cannot see.
  - The episodes come from the trader's real orders, so all four arms are compared on the same episodes.
  - Trade-off: a new episode starts with a fresh peak, so a loss is not carried across a gap of more than 24 hours. A longer gap catches more come-back-bigger behaviour but sizes the account on older orders.

  **Worked example.**
  - 1 Mar 10:00. The trader holds nothing and opens a $5,000 BTC long, so **episode 1 starts**. Their median order over the past 30 days was $4,000, so the account is $4,000.
  - 1 Mar 14:00. BTC is down 3%, so the account is about $3,850. They add $5,000 (doubling down): $10,000 on $3,850 is 2.6×. The 10% line is $3,600, so the room left is $250. The gate judges the new $5,000 order against that $250.
  - 1 Mar 18:00. They close everything. At 20:00 they reopen: same episode, same account, same peak.
  - 2 Mar 09:00. They close everything, and no order follows within 24 hours. **Episode 1 ends** at 3 Mar 09:00.
  - 6 Mar 11:00. They open an $8,000 ETH short from flat, so **episode 2 starts**. The account is re-declared from their median order over 4 Feb–6 Mar.

**Design.** Each trader's real order history is replayed on Binance prices, with the same orders and the same prices in every arm:

| Arm | What it is |
|---|---|
| A, as traded | No limit. The trader digs as deep as they did, down to exchange liquidation. |
| B, with the team | The gate sizes each order; the monitor reduces or closes. |
| C, chance | Random interventions matched to B's burden. |
| D, simplest rule | Flatten when the account hits the 10% line. |

**Measures:**
- how far accounts fall beyond the 10% limit;
- maximum drawdown at the 50th, 90th and 99th percentiles across episodes;
- exposure added while underwater (doubling down);
- burden: share of orders blocked or cut, and share of the trader's intended exposure removed.

Burden is not a profit measure. It is there because blocking every trade would otherwise score perfectly on risk; this is the proposal's "least intervention necessary".

**The team counts as working only if** it digs less than A and beats C and D at the same burden, on the sealed 2025–26 block.

**Limitation:** traders never saw the team's interventions, so their later orders are applied as recorded, proportionally.

The fund-sleeve leverage strata in §6 remain only for training and testing the gate across leverage levels.

## 1. What was proposed

The design listed in the brief:
- **Episodes:** every trader-month (about 441k), with the account reset flat at each month start.
- **Replays:** one replay per episode with unlimited capital. Allocations of capital = (the month's peak exposure) / L, for L ∈ {1, 2, 3, 5, 10, 20}, and three margin regimes would then be computed analytically, each stopping at its first breach or first refused order.
- **Output:** one row per trade, with no per-minute snapshots.
- **Sharding:** by calendar month.
- **Check:** against the 2,220 pilot replays.

## 2. The panel

Five independent reviewers each received the same brief, the code and the measured evidence. Each was told to be adversarial. Their reports are in `output/pretrade-audit/panel/`.

| File | Seat |
|---|---|
| `01-risk-manager.md` | Buy-side risk manager (multi-manager fund and crypto prop desk) |
| `02-microstructure.md` | Perpetual-futures market microstructure and simulation |
| `03-ml-evaluation.md` | Applied ML and statistics: evaluation under dependence |
| `04-hpc-engineering.md` | Data and HPC engineering for large backtests |
| `05-devils-advocate.md` | Devil's advocate: is this the right research question? |

Midway through, Daniel opened the mandate itself to challenge: the 10% running-peak limit, no calendar resets and continuous episodes. The reviewers were told to treat `docs/risk-mandate-and-scope-2026-09-18.md` as a default, not a rule.

## 3. Evidence measured today

Every figure below was measured on the DANA cluster (Slurm jobs, cscc-cpu-qos) or recomputed from saved results. Scripts and outputs are in `output/pretrade-audit/`.

| Question | Result | Source |
|---|---|---|
| Does the same order flow give the same P&L path at every starting capital? | Yes, until the first refused order or forced exit. Largest gap 3.3e-10 USD over 32,359,078 shared minute marks in 2,220 replays; mark times identical. | `capital_invariance.py`, `capital_invariance_summary.json` |
| The same, checked independently | Reviewers: exact to 1e-40 on 1,440 adversarial Decimal replays (jumps, hedges, funding); a float64 port matches Decimal to 2.2e-9 USD, including a run with 1,648 refusals. | `panel/scripts/identity_check.py`, `float_engine.py` |
| Can margin force an exit before the 10% drawdown limit? | No forced exit came before a breach: 0 of the 250 runs that had one. Theory says it needs gross/equity ≥ 200×. | `runs.csv` |
| Are orders refused before the breach? | In 357 of 2,220 runs (16%), concentrated at small capitals: 97 at $500 against 1 at $1M. Often the trader's first order alone was too big. | `runs.csv` |
| Share of pilot windows (up to 30 days) that breach, by fixed capital | 80% at $500, 57% at $10k, 18% at $1M | `runs.csv` |
| Open-position account-minutes, all GMX BTC/ETH traders 2021–2026 | 10.47B, or 8.05B ignoring positions under $10. Half lie in spans longer than 365 days (possible vaults, hedges or missing close events). The top 1% of accounts hold 29–34%; the top 10% about 88%. | `open_minutes_dust{0,10}.json` |
| Decisions per trader | Median 1, 90th percentile 11, 99th 161. The top 1% of traders place 49% of orders. | `open_minutes_dust0.json` |
| Effective number of independent traders, dev block | 31,505 traders give 540 effective traders when weighted by orders, 13,824 with weight capped at 10 orders and 3,885 at 100. 56% of dev decisions come from traders already seen in train or validation. | `kish.json` |
| Real-book room above 10% (a bug) | 923 of 200,851 pilot rows, up to 19.9%. The running peak leaves out the price mark at the decision minute. | cluster check of `rows_real.parquet` |
| Where the sampled-book gain sits | At 60 min, the decision band (B2+ probability 0.1–10%) holds 24% of rows but only 4.5% of breaches. In-band Brier skill is in the table below. | `output/pretrade-peak/results.json` |
| Does "beyond the formula" AUROC work? | On sampled books B2+ scores 0.51–0.53 against its own bins (near the 0.5 intended). On real books, where 0.5–2.5% of decisions breach, it scores 0.59–0.83, so the metric is not valid there. | both `results.json` files |

In-band Brier skill against B2+ on sampled books ("sig." = the day-block interval excludes zero):

| Horizon | XGBoost | MLP |
|---|---|---|
| 15 min | +1.1%, sig. | +0.2%, not sig. |
| 60 min | +0.8%, sig. | +0.4%, not sig. |
| 120 min | +2.2%, sig. | +1.2%, sig. |
| 240 min | +3.3%, sig. | +1.5%, sig. |

## 4. Verdicts on the proposed design

| Proposed point | Risk mgr | Microstructure | ML/stats | HPC | Devil's adv. | Decision |
|---|---|---|---|---|---|---|
| Trader-month episodes, monthly reset | reject | reject | modify | modify | modify | **Withdrawn** |
| One replay + capital algebra | modify | keep identity | keep identity | keep as test | keep algebra | **Identity kept** as the reference test and fast path |
| Capital = month's peak exposure / L | reject (look-ahead) | reject | reject | reject | reject | **Withdrawn** |
| Stop at first refused order | reject | reject | reject | reject | reject | **Withdrawn**: refuse the order and carry on |
| Compact output, no snapshots | keep | keep | keep | keep paths too | keep | **Kept**, plus a lossless event table |
| Shard by calendar month | modify | modify | modify | reject | modify | **By account**, balanced by cost |
| Proof against the 2,220 pilot runs | extend | extend | extend | extend | not enough | **Kept and extended** (§9) |

## 5. Answers to Daniel's questions

**"Every allocation 1×–20×, each stops at its first breach or refused order: does it make sense in the real world?"**

No, on three counts.
- **It uses the future.** Capital came from the month's largest exposure, which depends on orders the trader had not yet placed, so leverage at early decisions encodes what the trader will do later. No allocator can know this when sizing a book.
- **10–20× is not an allocation under a 10% drawdown limit.** Expected time to breach for a book held continuously at 45–60% annual volatility:

  | Leverage | Expected time to breach |
  |---|---|
  | 1× | 10–18 days |
  | 3× | 1–2 days |
  | 10× | 2.4–4.3 hours |
  | 20× | 0.6–1.1 hours |

  A BTC/ETH book with a 10% limit realistically runs about 0.25–2× on average.
- **Stopping at a refused order is not how accounts work.** An exchange refuses the order and the account carries on. Stopping there deleted the most stressed hours: 306 of the 357 runs breached a median 15 hours later.

The real-world form is a copy-trading allocation (eToro and Binance copy trading, Hyperliquid vaults, Copin.io). A fund sleeve mirrors the trader at a copy ratio fixed in advance from the trader's track record. Prop-firm funded accounts and multi-manager pods impose the same kind of drawdown limits on such sleeves. "Lots of margin vs little margin" becomes the target leverage of the copy ratio.

**"Does it oversimplify the trading simulator?"**

The shortcut does not. It reproduces the full simulator exactly (§3), because capital enters the engine only through order refusal, forced exits and an exhausted-account flag. None of these can act before the drawdown breach at sane leverage. The simplifications are in the simulator itself, compared with reality. In order of how much they could move 15–240-minute labels:
1. **Valuation price.** We use last-trade minute prices; Binance values accounts at its mark price. Bar extremes alone raise breach rates by 2–4 percentage points.
2. **Funding** is left out of the label, which matters at high leverage with little room.
3. **Spread and slippage** at entry are zero.
4. **GMX liquidations** of the trader's own high-leverage positions are imported as full closes.
5. **Carry-in:** positions the trader held before a window are dropped.

Item 5 and the choice of which account states become rows (§6) matter more than fidelity items 1–4.

**"Without per-minute snapshots, how do we know the price crashed during the trade?"**

We still re-price every open book every minute; the proposal only stopped writing each minute to disk. Each minute updates:
- the running maximum of P&L, M;
- the running maximum of 0.9·M − P&L.

For any capital c, the first breach is the first minute that second maximum reaches 0.1·c. That is exact, not an approximation, and it catches a crash between trades.

Storage:
- "Terabytes" was true only for the pilot's Decimal-text snapshots: 2.6–3.4 TB per copy at full scale.
- A lossless event table (under 1 GB) plus the shared Binance minute prices regenerates any account's minute-by-minute equity in milliseconds.
- Float32 minute paths for audit would take 150–200 GB.

The label after a decision never needed snapshots: it comes from the next 240 minute bars. Exchange liquidation cannot come before the 10% breach unless gross leverage exceeds about 200×.

**"Is one episode a month, a week, x trades, a mix of lengths, or a full trace?"**

One proposed trade is one row; all five reviewers agree. The episode only decides that row's state: room left, peak and leverage.

| Episode choice | Problem |
|---|---|
| Calendar months or weeks | Cut through open positions (more than half of open minutes are in positions held across a month boundary). Push most rows to full room. A monthly peak reset allows about −70% a year. |
| A fixed number of trades | Ties the episode to how often a trader trades. |
| A mix of lengths | Relabels the same decisions at different room levels: augmentation, not new data, and pooled results cannot be interpreted. |

The panel's answer is the **allocation lifetime**. An allocation starts, lives until its first breach, is flattened, and is renewed. Room then spans 0–10% naturally. Leverage and room are varied explicitly and reported by stratum. Episode length remains only as a cheap sensitivity.

**"Does this make sense as an industry project?"**

Yes, framed honestly as a pre-trade risk overlay for a fund sleeve that copies public GMX order flow under declared allocation rules.

The industry workflow has three parts:
1. Risk of the static post-trade book over a horizon; our frozen-book label is a path-dependent "VaR against remaining room".
2. A coverage backtest at the operating threshold (Kupiec, Christoffersen, Basel traffic light).
3. A simulation of the limit's effect: breaches avoided against exposure kept.

A pooled Brier score on a sampled grid is only part of that, so the evaluation in §6 adds the other two.

The dataset's honest name is "real decisions, declared accounts". Timing, book composition and P&L paths are real. Capital, and therefore leverage and room, is set by design in every variant.

## 6. Revised design

1. **One row per real decision.** All 2.42M risk-increasing GMX orders, with same-minute orders by one trader merged: 2.27M decisions. Split by date as before. No sampling.
2. **Account model: a copy-trading sleeve.**
   - Each trader is mirrored by a fund sleeve, presented as $100k of a $10M fund. The dollar figure is presentational, since everything is scale-free.
   - The copy ratio is fixed when an allocation starts: s = L0 × sleeve / K, where K is the trader's largest exposure in the previous 30 days (first order for newcomers).
   - The target leverage L0 is drawn per allocation, log-uniform on 0.5–10×. Results are reported in strata:
     - realistic, up to 2× (headline);
     - elevated, 2–5×;
     - stress, 5–10×;
     - a separate 10–20× stress set, never pooled.
   - One margin regime (initial 10%, maintenance 0.5%); the other two only matter above 20×.
   - Orders that exceed margin are refused, and the account continues.
3. **Mandate, re-specified.**
   - Equity may not fall more than 10% below its high-water mark since the allocation started.
   - No calendar reset.
   - On a breach: flatten at the next minute, record the overshoot past the limit, and start a new allocation at the trader's next order at least 24 hours later, with a freshly set copy ratio.
   - Labels at 5%, 10% and 20% come from the same statistics. The level is nearly interchangeable with leverage, so 5% is the main sensitivity.
   - A daily loss limit is an open decision (§8).
4. **Simulation.**
   - Each trader's whole history is replayed once, continuously, so nothing is lost at month boundaries. Allocations are applied exactly on top.
   - A float64 engine, vectorised between events, does the work. The Decimal engine stays the reference: it must reproduce all 2,220 pilot runs event by event, and a seeded 1% of accounts is re-run in Decimal after the full run.
   - Sharded by account into three cost-balanced Slurm array tasks, within DANA's limit of three concurrent jobs.
5. **Before choosing episodes, audit the long spans.** Half of all open minutes sit in positions open for over a year. Sample the top accounts and check:
   - vault or contract accounts;
   - hedges;
   - missing close events;
   - then declare a dust rule.
6. **Labels.**
   - The frozen-book running-peak label as now.
   - A realised-path label: the account continuing the trader's real orders breaches within h. It is reported beside the frozen label, not trained on.
   - Variants: mark price, bar extremes, funding included.
7. **Training.** Sampled books plus real training decisions. Every method, B2+ included, is recalibrated on real validation rows.
8. **Evaluation.**
   - Headline: in-band and per-stratum results (leverage, room, book type, volatility tercile, activity tier, new or seen trader).
   - A decision band that does not favour one model.
   - Beyond-formula score fixed: bins with equal numbers of breaches, or a likelihood-ratio test.
   - Intervals: a two-way bootstrap over trader × week, with per-trader weight caps. Results reported both order-weighted and trader-weighted.
   - Sizing curves: the realised breach rate of approved books against γ (Kupiec test), and the exposure kept.
   - New baselines:
     - B0, "99% VaR over h must not exceed room", as the industry-style rule;
     - filtered historical simulation as a stronger formula.
9. **What scale buys.** The dev block covers 26 weeks of market paths shared by every trader. A census adds coverage of trader behaviour and strata, not independent market outcomes.
   - Expected precision on real dev decisions: standard error 0.4–0.8 percentage points of Brier skill.
   - In-band claims will probably need the sealed block (about 608 days).

**Cost** (HPC reviewer's estimates; DANA core speed is extrapolated from one comparison):

| Option | Core-hours | Wall-clock |
|---|---|---|
| Decimal engine, current grid | 7,200–15,700 | 7–16 days |
| One Decimal pass | 400–520 | 10–13 h |
| Float engine, all allocation settings replayed exactly | 50–220 | 1–5 h |

**Engineering effort is about a day, not a week.** An earlier draft of this note said a week. That figure came from the HPC reviewer's plan for a human team and was not checked.

| Piece | State today | Estimate |
|---|---|---|
| Fast engine | The reviewer's 127-line float64 port already covers funding, refused orders and forced exits. It matches the exact engine to 2.2e-9 USD. Allocation lifetimes, running statistics and collateral cash flows remain. | 2–4 h |
| Extraction for all 232k accounts | The pilot adapters have hard caps and loops that compare every record with every window. That is fine for 74 windows but not for 232k accounts. Group by account first; lift the caps with census checks. | 2–3 h |
| Proof against the 2,220 pilot runs | — | 1–2 h |
| Slurm sharding and manifests | — | 1 h |
| Rows and labels for 2.27M decisions | Code exists | 1 h plus minutes of compute |

The least-tested piece is extraction at full scale, so a 1,000-account smoke run comes first.

## 7. Effect on results and the proposal

- **Sampled-book results stand, but the headline changes.** Pooled Brier skill (XGBoost +2.7%, MLP +1.9%) comes mostly from rows outside the decision band. The in-band numbers in §3 should lead.
- **The real-book pilot is an underpowered pipeline test, not a negative result.**
  - 16,340 dev rows are about 545 distinct decisions copied 30 times.
  - Leverage sat mostly below the training range.
  - No real decisions were in training.
- **Evaluation fixes, needed before any new number is quoted:**
  - beyond-formula metric;
  - neutral decision band;
  - trader × week bootstrap;
  - duplicate rows across margin regimes;
  - room bug;
  - same-minute merge.
- **The proposal** already says each account is kept as one chronological trajectory, so the revised design returns to it. Changes the midterm must state:
  - the data source (GMX orders replayed on Binance prices);
  - the label (account-level, path-dependent, frozen book);
  - capital, leverage and room as declared design variables;
  - the re-specified mandate;
  - per-stratum, in-band and coverage evaluation.

## 8. Open decisions

Daniel has since settled these: one mandate preset only (10% below the peak), no daily tier for now, and capital declared by us (§0). Episodes start from flat, which also settles item 3. The notes below are kept as the record of the panel's split.

1. **A daily loss limit tier.** Proposed: 3% of start-of-day (00:00 UTC) equity; on a breach, flatten and accept no new risk until the next day.
   - *For* (risk manager, devil's advocate):
     - At realistic leverage, the 10% high-water-mark limit is almost never at risk within 4 hours unless room is already low. A daily limit makes the gate's 15–240-minute horizons informative.
     - Prop firms pair exactly these two limits.
   - *Against* (microstructure, ML/stats):
     - The midnight reset is arbitrary in a 24/7 market.
     - It falls inside 17% of 240-minute labels.
     - It is better enforced by the live monitor.
   - *Recommendation:* add it as a second label from the same paths, ending each label at midnight, which costs one extra label column. Decide which limit the gate enforces after seeing base rates on validation.
2. **Monthly reset as primary (HPC reviewer only).** Its argument: with no reset, a breach is near-certain over long periods. Renewal after stop-out answers that, and the other four reviewers reject monthly resets. Recommendation: a sensitivity only. Resetting the peak without flattening is pure post-processing, so it is cheap.
3. **Starting state of a renewed allocation:**
   - flat, at the trader's next flat point;
   - or opening the trader's current positions at market, as copy-trading platforms allow.

   Recommendation: open at market once the long-span audit has cleared phantom positions. Otherwise wait for a flat point.

## 9. Required before a full-scale run

1. The float engine reproduces all 2,220 pilot runs: every event, every minute mark to 1e-6 USD, and first breach, refusal and forced exit exactly. Property tests:
   - cash identity;
   - capital invariance;
   - first events monotone in capital;
   - shard-count invariance.
2. Future-perturbation test: changing anything after time t leaves every row at t unchanged.
3. Long-span and dust audit; contract-account screen.
4. Share of decisions affected by carried-in positions, by episode convention.
5. Census and conservation check: every source action lands in one allocation or in an exclusion ledger with a reason.
6. Pre-registered minimum detectable effects (trader × week) on validation before dev is scored.
7. B2+ scores about 0.5 against its own bins with the fixed metric.
8. Overlay placebo: shifting decision times by ±1 day removes any real-vs-sampled gap.
9. A one-shard throughput and memory measurement; a 1% Decimal cross-check after the run.

## 10. Plan

**Now: the work that waits on no open decision.**
- P&L does not depend on capital until an order is refused. So replaying every account's order flow as traded (arm A) does not wait on the capital, mandate or daily-limit decisions. Those are applied afterwards, except where an order is refused.
- Steps:
  - fast engine;
  - full-scale extraction;
  - proof against the pilot runs;
  - sharded replay of all 232k accounts.

**By the midterm (23 Oct):**
- Fix the evaluation code: metric, band, bootstrap, duplicates, room bug.
- Re-score the existing sampled and pilot results.
- If the full replay succeeds in time, add:
  - how deep traders dig as traded, and how often they double down while underwater;
  - real-decision rows and labels;
  - re-scored models.
- The report must not depend on the full replay.

**Next:**
- Closed-loop runs of the team (arm B) against chance (C) and simple rules (D) on validation and dev.
- The LLM monitor runs on a stratified sample because of model-call cost; deterministic policies run on every account.
- The sealed block comes last.
