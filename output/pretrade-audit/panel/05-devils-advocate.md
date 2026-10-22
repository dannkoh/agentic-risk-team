# Panel report 5: devil's advocate (research question, base rates, what to scale)

Review of the scaled real-book design proposed on 22 Oct 2026; brief in `00-brief.md`. Received 22 Oct 2026. The report is reproduced as delivered. Its check scripts are in `scripts/` (`gauss.py`, `daily.py`, `runs_check.py`).

---

## Devil's-advocate review (PI / senior quant seat), with the 22 Oct cluster evidence and the open mandate folded in

**Bottom line:** the design answers mostly questions we set ourselves. The breach rate comes from our leverage, room and capital choices. Almost all of the "model beats formula" gain sits outside the region where the gate makes decisions. The real-book pilot can say nothing either way. And the 10% month-scale mandate barely matters within a 15–240-minute gate horizon at sensible leverage.

### 1. Verdicts on the five design points

1. **Trader-month episodes, no sampling: modify.**
   - The median account places 1 order and has 123–231 open minutes in total, so most "episodes" are a single trade at full room.
   - Room paths come from accounts with 11 or more orders (about the top 10%), which place 83% of orders.
   - Calendar flat-resets drop carry-in legs (sources.py:131–134, engine.py:196–199).
   - Replay accounts continuously and reset the *budget*, not the book (see the mandate in §3).
2. **One replay plus capital algebra: keep the algebra, modify the allocation and stop rules.**
   - The new evidence confirms the algebra: P&L is the same at every capital, to within 3.3e-10 USD.
   - Setting capital = the month's peak gross / L uses future exposure, so the allocation looks ahead.
   - "Stop at first rejection" would cut off 357 runs before any breach, including 97 of the 222 runs at $500.
3. **Compact output: keep, with a fix.** Mark equity every minute, but store only sufficient statistics (Daniel's question (c) below).
4. **Monthly shards: modify.** Continuous traces need shards by account, balanced by open minutes, because the top 1% of accounts hold about 30% of them.
5. **Built-in proof: keep, but it is not enough.** It proves the arithmetic, not the design. Add cases with rejections, forced exits, carry-in and long spans.

### 2. Issues by severity

**[invalidates results] A. The headline "beats B2+ by +2.7%" is earned where the gate never decides.**
- At 60 min, the decision band (B2+ probability 0.1–10%) holds 24.4% of rows but only 4.5% of the breaches.
- Only 2.6% (XGBoost) and 1.7% (MLP) of the pooled Brier gain lies inside the band (computed from output/pretrade-peak/results.json).
- In-band gain at 60 min: XGBoost +0.8% (day interval excludes 0), MLP +0.4% (includes 0). At 120 min: +2.2% and +1.2%, both excluding 0.
- The pair-weighted beyond-formula AUROC probably puts about 90% of its weight on bins with probability above 10%. This is my estimate, unverified; recompute it.
- **Fix:** make the in-band and per-stratum results the headline, declared before the sealed block is scored.

**[invalidates results] B. The real-book result "no method beats B2+" is uninformative, not negative.**
- The development test has 9 windows, too few for a window-group bootstrap.
- It has 9 in-band breaches at 60 min (4 at 15 min, 15 at 240 min).
- Median leverage is 0.13×, so at least half the rows lie outside the [1, 20] training range.
- The three margin regimes give identical rows whenever no order is rejected, because initial margin only enters admission (engine.py:153–157). The 16,340 rows hide as few as 545 distinct decisions.
- **Fix:** report it as an underpowered pilot.

**[weakens claims] C. Our choices set the breach rate.**
- Sampled books, 60 min: 2.2% at L ≤ 2 against 42% at L > 10.
- Pilot windows breaching within 30 days: 80% at $500 against 18% at $1M. At $500, some accounts never open at all.
- Gaussian check (50% annual volatility, account at its peak), probability of breach within 60 min: below 0.02% for L ≤ 5, 8% at L = 10, 51% at L = 20.
- The cause is structural. A breach happens exactly when R_h ≥ δ − κ or Q_h ≥ 0.1/L − 0.1κ (baselines.py:47–50). Room and leverage only choose which threshold of two path statistics we ask about.

**[weakens claims] D. The mandate's time scale does not match the gate's.** A month-scale 10% running-peak budget is almost never at risk within 15–240 min at L ≤ 5, unless room is already depleted. So the gate matters only in a corner that the sampling grid creates.

**[weakens claims] E. The frozen book is not the account's real risk.**
- The median account's total open time (123–231 min) is shorter than the 240-min frozen horizon.
- The frozen label is still the right training target: VaR also assumes a static book, and the trader's later adds are gated. But a realised label must be reported beside it.

**[weakens claims] F. "Real" is narrower than claimed.**
- The pilot deliberately over-samples months with 300 or more actions: 40 of the 64 slots (selection.py:71, 176).
- Dropping decisions after the first breach removed 40.4% of accepted increases, mostly at small capitals.

**[weakens claims] G. The formula baseline is weak.** Add filtered historical simulation ([Barone-Adesi et al. 1999](https://ideas.repec.org/a/wly/jfutmk/v19y1999i5p583-602.html)): draw bootstrapped, volatility-standardised one-minute book returns instead of the Gaussian draws at baselines.py:57.

**[minor] H.**
- The replay marks at minute opens (replay.py:59), while labels use minute closes.
- 15-min breaches are mostly fee and thin-room arithmetic, which the hard checks already cover.
- 23% of open minutes come from positions under $10.

### 3. Answers

**Q1. What real order flow adds.**
- Genuinely real, independent of capital:
  - decision times;
  - signed BTC/ETH composition and the order's share of the book;
  - direction relative to recent moves;
  - the shape of exposure and P&L over time, for example low room arriving after adverse moves, when volatility is high.
- Imposed by us:
  - the *level* of leverage and room;
  - cross-margin pooling and the admission regime;
  - fees;
  - the reset and stop rules.
- At fixed room and leverage, real and sampled rows can differ only if traders' timing or composition predicts the price path beyond our features. That is the one question real flow answers for the gate, and it needs no capital and no replay.
- So yes, the hybrid is cleaner and more honest:
  - for every real decision, sweep room and leverage over the training range;
  - take room paths from continuous replays and report them per allocation.

**Q2. Is the breach rate set by our grid?** Yes. "The model beats the formula" means something only inside the decision band and within each room/leverage stratum.
- A grid-proof metric: for each decision and room level, each method picks the largest leverage whose breach probability is at most γ. Then report:
  - the realised breach frequency against γ, with a day-clustered [Kupiec proportion-of-failures test](https://www.mathworks.com/help/risk/varbacktest.pof.html);
  - the exposure each method keeps at a matched realised breach frequency.
- Leverage then becomes an output of the method, not a sampled input.

**Q3. Horizons and the 10% level.**
- Keep 60 and 120 min; 120 matches the monitor's two-hour review gap. Demote 15 min.
- Report every result by stratum.
- Change the mandate's fast tier (below).

**Q4. Realised-path label.** Yes, report it.
- Realised label = the run's first breach falls within (t, t+h]. The existing runs already contain it at no replay cost.
- Report a 2×2 table of frozen against realised, by stratum and by the trader's next action (add, reduce, none).
- Use it to set γ and in the system replay, not to train the predictor.

**Q5. What is worth scaling.** Information is capped by market time, not by row count.
- The development test has 184 days: about 4,400 non-overlapping 60-min paths and 1,100 240-min paths. Day- and week-block intervals already coincide.
- The 441k trader-months share only 68 calendar months (6 in the development test). A census narrows naive intervals, not honest ones.
- A census replay costs about 400–520 core-hours per pass, and 43–50% of that is spans longer than 365 days that may be vaults or missing close events.
- Worth scaling:
  - the replay-free overlay over all 2.42M orders;
  - the heavy tail of active accounts.
- Not worth it:
  - census replays;
  - per-minute snapshot storage;
  - copies at many capitals.

**Mandate (now open): recommend two tiers, one for each control.**
- **Gate tier: a daily loss limit**, for example 3% of start-of-day (00:00 UTC) equity. It resets daily while the book carries on. On a breach, flatten at the next open and halt until the next day.
  - Prop firms use exactly this structure; FTMO sets a 5% daily limit from the midnight balance plus a 10% overall limit ([FTMO-hosted page](https://ftmo.oanda.com/how-to-pass-ftmo-challenge/)).
  - It makes the gate informative at sensible leverage. Gaussian, at the start of a day, L = 2–3, 60–240 min: breach probability 0.4–33%, against at most 0.26% under the 10% running peak.
  - It yields about 2,070 daily budget periods without the flat-reset or carry-in problem.
- **Account tier: high-water mark since allocation.**
  - A soft limit at 5% halves the admissible size.
  - A hard limit at 10% flattens the book and ends the episode. A new episode starts only when the trader is next flat on-chain.
  - This matches multi-manager pods ([indicative, informal source](https://youngandcalculated.substack.com/p/what-senior-pms-at-multi-managers)) and [Bailey & López de Prado on stop-outs](https://ideas.repec.org/a/rsk/journ4/2435335.html).
  - Never reset it within an allocation: a 10% limit reset every month allows a 72% loss over a year.
  - Keep 15% and 20% only as system sensitivities; for the gate they make breaches rarer still.

**Q6. Midterm.** State plainly:
- the proposal's Hyperliquid account trajectories became GMX orders replayed on Binance prices;
- the position-level adverse-move label became the account-level running-peak frozen-book label, with a sizing gate;
- on-chain data do not reveal a mandated account's capital, so leverage and room are design variables we set;
- results are reported per stratum and inside the decision band;
- the real-book pilot is underpowered, not negative;
- the mandate is being re-specified in two tiers.

**Daniel's questions.**
- **(a) Stop at first breach or rejection?** Stopping at a breach is a legitimate stop-out. Stopping at a rejection is not: drop that one order and continue.
- **(b) Does it oversimplify the simulator?** The margin model is fine: in 250 runs with a forced exit, none came before the breach. The real simplifications are discarding GMX's per-position collateral and the carry-in legs.
- **(c) Without per-minute snapshots, how do we see crashes?** Still mark every minute, but don't store it. The first breach at capital c is the first time the running maximum of (0.9·M − P&L) reaches 0.1c. Storing the times that maximum rises gives every capital's first breach exactly. The same works for rejections.
- **(d) Is this an industry workflow?** Industry practice is static-book risk over a horizon, a coverage backtest at the operating point, and a simulation of the limit's impact. A pooled Brier score on a sampled grid is not that.
- **(e) What is an episode?** For the gate, one proposed trade is one row, with its history carried by room, leverage and composition. Sweep room directly instead of mixing episode lengths.

### 4. Recommended design

1. **Sampled benchmark (done):** re-score in band, per stratum and by sizing coverage, and add filtered historical simulation. Hours.
2. **Real-decision overlay:** take all risk-increasing orders, build books from on-chain position sizes, and compute labels on a fixed room/leverage grid inside the training range. Score them with the existing models. This is the full-scale timing test. Hours.
3. **Continuous full-trace replays (no carry-in):**
   - who: every account with 11 or more orders, plus a weighted 5% random sample of the rest;
   - capital: set causally at L_target 2, 5 and 10, plus the trader's own collateral;
   - rules: the two-tier mandate, with sufficient-statistic output;
   - output: realised and frozen labels, and the system replay;
   - cost: at most about 520 core-hours, the census bound.
4. **Final report:** the MLP predicts quantiles of the two path statistics R_h and Q_h per horizon. Any mandate then becomes a threshold rule, with no retraining.
5. **Drop:**
   - calendar flat resets;
   - the fixed-dollar capital grid;
   - stopping at the first rejection;
   - snapshot storage.

The claims then become:
- in-band and per-stratum gain against B2+ and filtered historical simulation;
- whether real decision timing changes calibration;
- the gap between frozen and realised risk;
- system results per mandate tier.

### 5. Required before a full-scale run

1. Audit a sample of the spans longer than 365 days: vault, hedge or missing close?
2. Overlay placebo: shift decision times by ±1 day; the real-versus-sampled gap must vanish.
3. The frozen-against-realised table, plus the order-weighted time from each increase to the next order or close.
4. Exactness of the shortcut for first-breach and first-rejection times on all 2,220 runs.
5. The minimum detectable in-band gain per stratum under day blocks.
6. Labels-only breach rates under daily limits of 2%, 3% and 5% against the 10% running peak, on the development block.
7. The Kupiec coverage test at γ of 1% and 5%.

**Not verified:**
- the ~90% AUROC weight estimate;
- what the long spans actually are;
- the cost of the stratified replay;
- that 11 or more orders corresponds to about the top 10% of accounts.

The runs check also found 23 window-regime groups where a larger capital breaches but a smaller one does not. This is consistent with rejection-induced path divergence, but I have not fully attributed it.
