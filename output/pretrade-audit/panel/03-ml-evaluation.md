# Panel report 3: applied ML and statistics (rows, leakage, weighting, power)

Review of the scaled real-book design proposed on 22 Oct 2026; brief in `00-brief.md`. Received 22 Oct 2026. The report is reproduced as delivered. The reviewer's scratch scripts were not kept.

---

# Applied ML / statistics review: pre-trade gate data and evaluation design

**Bottom line:**
- **Keep:** using every decision split by date, the capital-invariant shortcut, and compact output.
- **Change:** how capital is set, how episodes start and end, and how rows are counted.
- **Hard limit on any scale-up:** 26 weeks of dev market paths, not 275k orders. A 2% Brier-skill difference is borderline even at full scale. The in-band gains seen on sampled books (+0.4–0.8%) cannot be detected on real dev data.

This report includes the cluster evidence the coordinator relayed. "Computed" marks my own checks on `output/pretrade-audit/runs.csv` and the results JSONs. I edited no repo file and did not touch the cluster.

## 1. Verdicts

| Point | Verdict | Reason |
|---|---|---|
| 1. Trader-months, monthly reset | Modify | Keep "every decision, split by date". Replace the calendar reset and month-peak capital with allocation lifetimes: causal capital, then stop-out, then renewal. |
| 2. One replay per episode | Keep the shortcut; reject the 6×3 grid and the stop at the first rejection | Capital invariance is exact (3.3e-10 USD). Copies across margin regimes are duplicate rows, and stopping at the first rejection deletes the most stressed hours. |
| 3. Compact output | Keep | Labels come from minute bars, and no forced exit came before a breach in 250 runs. The code must still scan every minute in memory, and should store min/max equity for each interval between trades. |
| 4. Shard by month | Modify | Shard by a hash of the trader within each block, so no allocation lifetime is split across shards. |
| 5. Built-in proof | Keep, extend | The pilot accounts were selected by activity (`selection.py:71`). Add a random full-scale sample and a future-perturbation test. |
| Mandate | Modify | 10% below the high-water mark since allocation, no calendar reset, stop-out then renewal. Sensitivities: a 5% level and a static reference (§3.6). |

## 2. Issues

**[invalidates results]**

1. **Look-ahead capital.**
   - The month's peak gross comes from exposure the trader chose later, partly in reaction to prices, sometimes inside the label window. So leverage at early decisions encodes the future.
   - The median trader places one risk-increasing order in all of 2021–26 (`open_minutes_dust10.json`). So at least 26% of trader-months are a single decision at 10% room with leverage exactly on a grid value.
   - *Fix:* set capital at allocation from information known then, and draw the starting leverage (L0) from a declared continuous distribution.

2. **Rows counted as independent samples.**
   - Regimes differ only at admission (`engine.py:153-157`). In 454 of 740 window×capital cells, no regime had a rejection or forced exit, so all three regimes are identical.
   - Breach is a threshold in capital. Across 1,998 adjacent-capital pairs, the larger capital breached while the smaller did not only 23 times, each with a rejection in the smaller run (computed).
   - So the 30 cells per window carry one ordinal outcome.
   - Resampling only rows, or only traders, is invalid; `evaluate.py:256-257` permits exactly that.
   - *Fix:* make each decision a cluster, and bootstrap traders and weeks jointly (a pigeonhole bootstrap).

3. **The beyond-formula AUROC fails at low base rates.**
   - On real books, the calibrated formula (B2+) scores 0.83, 0.68, 0.59 and 0.62 against its own bins (`results.md:10,35,60,85`). By construction it should score about 0.5.
   - The cause: the 50 equal-count bins (`evaluate.py:49-67`) put nearly every positive in the top bin.
   - *Fix:* use bins with equal numbers of positives, or a likelihood-ratio test of adding the model's logit to B2+'s.

**[weakens claims]**

4. **Stopping at the first rejection.**
   - 357 of 2,220 runs (44% at $500) hit a margin rejection before they breach.
   - 306 of these breach a median 14.9 h later (10th percentile 1.1 h, 90th percentile 119 h; computed), so the stop deletes exactly those stressed hours.
   - *Fix:* build states from the unconstrained path and flag margin infeasibility instead of truncating.

5. **Stopping at the first breach.**
   - This dropped 40% of pilot decisions (136,278 of 337,309), mostly at small capitals.
   - That is why the dev median leverage is 0.13, and why pooled AUROC is 0.99 for every method, the arithmetic-only B1 included.
   - The label is Markov, so truncation shifts the covariates rather than P(y|x). But it decides which market periods get evaluated and discards the decisions that follow stress.
   - *Fix:* renewal after stop-out.

6. **Heavy-tailed activity.**
   - The top 1% of traders place 49% of orders and the top 10% place 83%.
   - I fitted a power law to the measured quantiles. Under order weighting, the effective number of independent traders (Kish) comes out at 0.2–3% of traders, about 300 of the 33.6k dev traders. This is computed from the fit; it should be measured directly from per-trader order counts (Σn²).
   - *Fix:* make each decision's rows sum to weight 1, and cap the weight per trader. Report order-weighted results (bot flow) and trader-weighted results (one-shot entries) separately.

7. **The real-book comparison was unfair to the learned models.**
   - No real rows entered training. I infer this because `sampled-rerun-results.md` is byte-identical to `pretrade-peak/results.md` after line 1.
   - Real leverage (median 0.13, 95th percentile 2.84) lies mostly below the training range of 1–20 (`rows.py:33`). The formula extrapolates there by construction; the trees cannot.
   - In the 60-min decision band, all three methods predict about 2.8%, yet only 9 of 836 rows breach. Observed/expected is 0.28–0.42 at every horizon (computed).
   - *Fix:* train on sampled plus real decisions, recalibrate every method (B2+ included) on real validation rows, and report rows outside the training range separately.

8. **The decision band is chosen by B2+'s own probability** (`evaluate.py:120`). Use a band that does not favour either model being compared.

**[minor]**

9. Orders by the same trader in the same minute share one decision bar (`real_books.py:107,114`); merge them into one decision.
10. The 17,025 traders active in several date blocks cause no label leak, but report a subset of dev traders unseen in train or validation.

## 3. Answers to Daniel's questions

**3.1 Unit of analysis.**
- One row per (decision, hypothetical size) is right for the predictor: the gate is queried per order, and the label does not depend on any policy.
- A trader's sequence is the cluster for inference, and the unit for the system test (time to breach under a policy). As a predictor sample, its label would depend on the policy.
- On history, Daniel is right for the label. The past enters only through room and leverage: breach iff x_j ≤ max(−b/L, 0.9·M_j − 0.1/L) (`rows.py:102-135`).
- History still decides which room and leverage states occur, and so defines the evaluation population.
- Trader-behaviour features would bring in directional "alpha", which the mandate excludes. Allow them only as an ablation evaluated on unseen traders.

**3.2 Real vs imposed.**
- **Real:** decision time (`sources.py:141`), asset, side, USD size, reduction fractions, the Binance price path, and the dollar P&L path.
- **Partly real:** book weights (the flat start drops positions carried in) and the fee share.
- **Imposed:** capital (which sets leverage and room), the episode and breach rules (which set the peak), and the margin regime (which only decides which rows exist).

So room and leverage, the strongest predictors, are imposed in every design; the honest name is "real decisions, declared accounts". The allocation grid is augmentation, not independent samples (issue 2).

**3.3 Episode choice.**
Under continuous exposure, drawdown from the running peak behaves like |W| (Lévy), so the expected time to a 10% breach is (0.1/(Lσ))². At 45–60% annual volatility (computed):

| Leverage | 1× | 3× | 5× | 10× | 20× |
|---|---|---|---|---|---|
| Expected time to breach | 10–18 days | 1.1–2 days | 10–17 h | 2.4–4.3 h | 0.6–1.1 h |

- **Fit to the pilot:** these times are consistent with the pilot's 30-day breach shares (80% at $500, 18% at $1M).
- **Month length:** with a stop at breach, it matters only for leverage below about 2. The 10–20× cells only ever see the first hours of each month.
- **60-min breach probability from full room:** about 0 for leverage ≤ 3, 7–24% at 10× and 59–83% at 20×. Those cells are trivial in both directions.
- **Room distribution:** under renewal, a driftless baseline gives room a density proportional to room on [0, 10%]. The median is 7.1%, and 25% of the time is spent within 5% of the boundary.
- **Mixing episode lengths:** it relabels the same decisions at other room levels. That is augmentation, not new data. Draw room and leverage explicitly from a known distribution instead.
- **Headline population:** deployment-realistic, meaning causal allocation, high-water mark, renewal and capped weights.
- **Stress strata:** report them separately, never pooled into the headline.
- **Per stratum** (room, leverage, book type, volatility tercile, activity tier, new vs seen trader), report:
  - decisions, traders, days and positives;
  - Brier skill with a trader × week interval;
  - observed/expected breaches.

**3.4 Power.**
- **Pilot:** standard errors on Brier skill are 4.3–5.8 percentage points, so the minimum detectable effect is 12–16 pp. The pilot cannot detect anything.
- **Full scale:** it fixes the trader dimension, not the market one. The dev block holds 184 days (26 weeks) of price paths, and the sampled books already cover them every 5 minutes with a standard error of about 0.3 pp.
- **Effective sample:** roughly 26 weeks × a few hundred effective traders, not 275k orders.
- **Expected precision:** my estimate for real books is a standard error of 0.4–0.8 pp and a minimum detectable effect of 1.1–2.2 pp. A 2% difference is therefore borderline (power 0.71–0.98).
- **Decision band:** the in-band gains on sampled books (+0.8% XGBoost, +0.4% MLP) are undetectable on real dev data.
- **Sealed block:** about 608 days, which scales the standard error by about 0.55.
- **Few clusters:** with only 26 week clusters, use t-distribution critical values (25 degrees of freedom) and report how much the top days, such as 2024-08-05, drive the result.

**3.5 What the midterm can claim.**
- **Now:**
  - the target, the gate and the evaluation protocol;
  - on sampled books over real H2-2024 paths: XGBoost +2.7% [2.1, 3.3] and MLP +1.9% [1.4, 2.6] Brier skill against B2+;
  - that this skill comes mostly from rows above the decision band; inside the band it is +0.8% and +0.4%;
  - capital invariance, now verified;
  - the real-book pilot as an inconclusive pipeline test. It must not be worded as "no gain".
- **Only after a scaled run:**
  - real-decision skill with trader × week intervals;
  - results per stratum and sizing curves;
  - results on traders unseen in training;
  - then the sealed block.

**3.6 Mandate (now open to challenge).**
- **Level.**
  - The label depends on the ratio of limit to leverage and on room as a share of the limit (plus a small term). So the level is almost a leverage rescaling: a 5% limit at 2× behaves like a 10% limit at 4×.
  - Keep 10%, but make 5% the main sensitivity. At realistic 1–3× gross, a 10% limit cannot be reached within 60 minutes from full room.
  - Under renewal, 2–30% of rows fall in the decision band at 10%, against 8–68% at 5% (computed).
  - Industry anchors: multi-manager pods reportedly cut capital at −5% and stop out at −7.5% ([eFinancialCareers](https://www.efinancialcareers.com/news/2021/02/how-to-get-a-job-at-hedge-fund-millennium), unattributed). [FTMO](https://ftmo.com/en/trading-objectives/) uses a 10% total and a 5% daily limit.
- **Reference point.**
  - Keep the high-water mark since allocation. It protects the allocator, and its give-back term is the path-dependent part where learning can add something to a barrier formula.
  - Peaks taken at every minute mark are the strictest variant. [Topstep](https://intercom.help/topstep-llc/en/articles/8284204) trails the end-of-day high, and FTMO's 2-Step limit is static from initial capital. Both are cheap relabelling sensitivities.
- **Reset cadence.**
  - No calendar reset; most allocations at leverage ≥ 1 stop out long before a year.
  - Monthly resets add carried-in positions and a sawtooth pattern in room.
  - A daily limit belongs to the monitor, because it would reset inside a 240-min label.
- **After a breach.**
  - Stop out, then make a fresh allocation at the trader's next increase, as with a pod reallocation or a prop-firm account reset.
  - This removes survivorship truncation, keeps the decisions that follow stress, and makes each allocation lifetime a unit for survival analysis.
  - Force a renewal at each date-block boundary.

## 4. Recommended design

1. **Data.**
   - All 2.42M risk-increasing orders, with same-minute orders merged.
   - One capital-invariant pass per trader; infeasible states are flagged, not truncated.
   - Allocation lifetimes with capital = the trader's trailing typical gross (first order if the trader is new) divided by L0. L0 is log-uniform on 1–10×, plus a separate 10–20× stress stratum.
   - Books initialised from on-chain position sizes.
   - Labels at 5%, 10% and 20%.
2. **Training.** Sampled books plus real train decisions. Calibrate every method on real validation rows.
3. **Evaluation.**
   - Capped per-decision weights.
   - A trader × week pigeonhole bootstrap ([Owen](https://arxiv.org/abs/0712.1111); [Cameron, Gelbach and Miller](https://ideas.repec.org/p/cda/wpaper/226.html); [Cameron and Miller](https://jhr.uwpress.org/content/50/2/317.full)).
   - A model-neutral decision band and a fixed beyond-formula test.
   - Sizing curves: the realised breach rate of approved books against γ, and the exposure kept.
4. **System test.** Exact engine replays of a stratified random sample of allocation lifetimes. The dev block alone has 1.2–1.9B open account-minutes, so replaying everything is out of reach.

**Cost and effect.**
- **Compute:** one pass per trader instead of 18 cells, and about 2.4M labelled decisions, roughly twice the sampled-book build.
- **Headline:** an honest real-decision number, probably below the sampled-book skill.
- **In-band claims:** probably need the sealed block.

## 5. Required before trusting a full-scale run

1. A future-perturbation test: delete every order after time t; rows up to t must not change.
2. No unintended duplicate rows within a decision cluster.
3. Per-trader order counts (Σn²) per block, giving the Kish effective number of traders (raw and capped). Also the share of dev decisions from traders already seen in train or validation.
4. Trader × week standard error and minimum detectable effect computed on validation, and pre-registered before dev scoring.
5. The shortcut compared with the engine, minute by minute, on a random sample of traders (not the pilot's selected accounts).
6. The share of decisions affected by carried-in positions, and an audit of position spans longer than 365 days (half of all open minutes) for missing close events.
7. Observed/expected breaches per stratum for every method on real validation; B2+ must score about 0.5 against its own bins.
8. Adversarial validation: can market features tell real decision times from uniform times?
