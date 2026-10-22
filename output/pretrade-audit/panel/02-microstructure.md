# Panel report 2: perpetual-futures microstructure and simulation

Review of the scaled real-book design proposed on 22 Oct 2026; brief in `00-brief.md`. Received 22 Oct 2026. The report is reproduced as delivered. Its check script and output are `scripts/identity_check.py` and `scripts/identity_80.txt`.

---

**Microstructure and simulation review: engine, shortcut and labels**

Daniel was right to push back, though not on the core shortcut. The capital-free identity is exact. The serious problems are in how capital, episodes and breaches are set up.

Basis:
- I read engine.py, replay.py, sources.py, data.py, real_books.py and rows.py.
- I used the cluster evidence in output/pretrade-audit and output/pretrade-peak/label_comparison.json.
- I ran an adversarial test of the real Decimal `Engine`: 80 synthetic BTC/ETH minute paths with jumps and 8-hour funding. The order streams are GMX-like, with pyramiding, hedges, partial and full reductions and source liquidations. That gave 1,440 replays over L ∈ {1,2,3,5,10,20} × initial margin (IM) ∈ {10, 5, 1}%.

### 1. Verdicts
1. **Trader-month episodes: reject.** Calendar starts cut through open positions, and stopping at the first breach leaves most of an active trader's orders without a row.
2. **One capital-free replay: keep the identity, change how it is used.** It is exact, but only up to the first margin rejection. Capital must not come from the month's future peak exposure. The drawdown statistic must be tracked every minute.
3. **Compact output: keep.** Per-decision running statistics are sufficient and exact. Keep minute snapshots only for an audit sample.
4. **Calendar-month shards: modify.** Shard by account hash so allocations can cross months; the compute layout must not set the economics.
5. **Built-in proof: keep and extend.** It proves the arithmetic, not realism. Add the tests in Section 5.

### 2. Issues by severity

**A [invalidates results]. Capital is set with look-ahead.** Capital = month's peak gross / L uses the month's largest exposure, which depends on the trader's later orders.
- The model input L then equals L_target × (this order's gross / month's peak gross). It encodes how much the trader will still add.
- That correlates with subsequent prices for traders who add to winners or average down. No allocator can size this way.
- Fix: set capital from what is known when the allocation starts (trailing 30-day peak gross, or first order / L0), and run test 5.3.

**B [weakens claims]. Stopping at the first breach discards most orders.**
- For a book with no drift, the expected exposure time to a 10% running-peak breach is (0.1/L)²/σ².
- With σ ≈ 3%/day (assumed, not measured for this sample) that is about 11 days at L=1, 1.2 days at L=3, 11 h at L=5, 3 h at L=10 and 40 min at L=20. A local Monte Carlo agrees.
- So at L ≥ 3 a monthly allocation yields rows only from roughly its first day of exposure, mostly with room ≈ 10%.
- The pilot already dropped 40% of decisions (136,278) at a median leverage of 0.13×.
- Fix: model stop-out and re-allocation (Section 4).

**C [weakens claims]. Positions held before the episode start (carry-in).**
- Later increases on a carried-in position extend a separate "carry" leg (sources.py:134). Reductions on a flat replica leg do nothing (engine.py:197).
- So a hedge against a carried-in position replays as a naked position, and the book weights the gate sees are not the trader's.
- Measured spans: 43–50% of the 8.1–10.5B open account-minutes are in account spans longer than 365 days, and 62–69% in spans longer than 90 days.
- So at least 57–64% of open minutes fall in monthly episodes that begin with the trader already positioned. For weekly episodes it is at least 61–68%; daily is worse.
- Fix: start allocations when the trader is flat, or open the trader's existing positions in the replica at the start price.
- Validate the long spans first. They may be vaults or missing close events, and re-opening a phantom position every month would be worse than starting flat.

**D [weakens claims]. Infeasible margin cells and stopping at the first rejection.**
- A rejection before the breach is impossible when post-trade gross/equity ≤ 1/(IM + 5 bp) at every order: 9.95×, 19.8× and 95.2×.
- With capital = peak gross / L, that holds for L ≤ 0.9/(IM + 5 bp): 8.96× at 10% IM, 17.8× at 5% and 85.7× at 1%.
- My replays had rejections before the breach only in three cells: (10%, 10×) 3 of 80, (10%, 20×) 33 of 80 and (5%, 20×) 2 of 80. No other cell had any.
- A real exchange rejects the order and the account carries on. Stopping the run at a rejection removes exactly the margin-constrained states.
- Fix: replay those cells exactly, continuing past rejections.

**E [weakens claims]. Price used to value equity.**
- The engine and label use last-trade minute opens and closes (replay.py:59; rows.py:79-83).
- Binance computes unrealised P&L and liquidation from the mark price: the median of a funding-adjusted index, the index plus a 2.5-minute basis, and the last price.
- On the sampled books (dev test), the bar-extreme upper bound raises positives by 2.4, 3.1, 3.4 and 3.6 percentage points at 15, 60, 120 and 240 minutes.
- Fix: value equity on Binance `markPriceKlines` and report a close-versus-extreme bracket. Use one convention for the label, the post-breach cut-off and the evaluation.

**F [weakens claims]. Funding and entry costs are missing from the label** (spec §3, "Not included").
- A horizon crosses an 8-hour funding settlement with probability h/480: 3%, 12.5%, 25% and 50%.
- The equity hit is L × rate. At L=20 and 0.05% that is 1% of equity, which is all of the room when room ≤ 1%.
- Leaving out the 5 bp fee already misses 15% of 15-minute breaches; 1–3 bp of slippage would act the same way.
- Fix: add known settlements to the book-return path and a spread/impact term to the entry fee.

**G [weakens claims]. Concentration.** The top 1% of accounts place 49% of orders. Fix: bootstrap by account, report account-weighted metrics, and screen out vaults and bots.

**Minor issues**
- The running peak in real_books.py:41-53 leaves out the pre-fill mark at the decision minute, so room can exceed 10%. Use max(peak before, equity before).
- The label's leverage uses net per-asset notional (real_books.py:75-77), but the engine's margin uses the sum of legs (engine.py:60, 155). The shortcut's rejection test must use the sum of legs.
- A GMX liquidation becomes a full close at the next minute open (engine.py:188). That imports the trader's 50–100× isolated collateral. Report how often it happens, and a variant where it is ignored.

### 3. Answers to Daniel's questions

**Is the P&L path independent of capital until the first rejection or forced exit? Yes, verified.** Capital enters only through:
- admission (engine.py:152-157);
- the maintenance forced exit (engine.py:285-294);
- the `exhausted` flag (engine.py:93-94). It needs a flat book with equity ≤ 0, which is below 0.9 × capital, so it always comes after a breach;
- the replay clock and snapshot cadence (replay.py:77-83), which only diverge after one of the above.

Order size (absolute chain USD, sources.py:140), commission (engine.py:152, 214), funding (quantity × price × rate, engine.py:257) and reduction fractions (engine.py:188-216) do not depend on capital.

My replays matched capital + reference P&L to 1e-40 before the first capital-dependent event. The shortcut's breach minute and first rejection matched the engine in all 1,440 runs. The cluster check found a 3.3e-10 USD gap over 32.4M minute marks.

**"Margin can't force exits before the boundary unless leverage exceeds about 180×": correct, measured against the running peak.**
- A forced exit before the breach needs equity ≤ 0.5% of gross while equity > 0.9 × peak. That means gross/equity ≥ 200, or gross ≥ 180 × peak.
- Admission caps gross/equity at 9.95×, 19.8× and 95.2×. Before a breach, losses can raise that only by about 1/0.9; the one exception is a hedged book whose two legs both rally about 100%.
- My highest gross/equity before any breach was 21.5×. On the cluster, 250 runs had forced exits and none came before the breach.

**Does the shortcut oversimplify?**
- (a) Not relative to the engine. In feasible cells it is exact for every retained row, provided the drawdown statistic is checked every minute.
- (b) Relative to reality, ranked by how much each could change 15–240-minute labels:
  1. valuation price (last vs mark, closes vs bar extremes): +2–4 percentage points;
  2. funding, at high leverage and low room;
  3. spread, impact and latency in the entry cost, mostly at 15 minutes;
  4. execution delay of up to 60 s: negligible, because the label starts at the fill;
  5. Binance liquidation tiers: no effect before the breach;
  6. isolated vs shared margin: no effect on the arithmetic; it enters only through imported GMX liquidations;
  7. GMX borrowing fees, v2 price impact and funding, and oracle prices: no effect, because the replica trades on Binance. They matter only for a fidelity check against the trader's own P&L.
- Issues A–C outweigh all of these, because they change which account states become rows.

**"Without per-minute snapshots, how do we know the price crashed?"** We still step through every minute; we just don't write each minute to disk.
- Each minute between decisions:
  - Mark the legs and compute P&L.
  - Update M = max(0, highest P&L so far).
  - Compute Z = 0.9 × M − P&L and keep its running maximum Z*.
  - A crash raises Z and a rally raises M, so both are captured.
- For a given capital, the breach is the first minute where Z* ≥ 0.1 × capital. This is exact, not an approximation.
- Per decision, store:
  - P&L before the order;
  - M, including the pre-fill mark;
  - Z* for each drawdown level and price convention;
  - net and summed-leg notionals;
  - commission.
- Per episode, store the minutes where Z* reached a new high.
- The label needs no account state: the frozen book's return over the next 240 minutes comes from market bars.

Exchange liquidation is not the binding event below 200× gross/equity. Minute valuation is a defensible declared convention, but the check between decisions must use the same convention as the label. For the final report I would make mark-price bar extremes, tested against the peak from earlier bars, the primary. That matches what a real-time risk system would see for single-asset books and is conservative for two-asset books. Last-trade wicks overstate the risk.

**Episode length.** Each decision is one row; the episode only supplies the account's room and leverage at that moment.
- Shorter episodes add carry-in, reset the room more often and pile rows near the peak.
- Longer episodes let one early breach cut off the rest of the trader's history.
- With flat starts and re-allocation, calendar length stops mattering. Report 7-, 30- and 90-day sensitivity rather than mixing lengths.

**Mandate.**
- **Reference point:** the high-water mark since allocation.
  - Multi-manager pods are reportedly cut at about 5% below the high-water mark and closed at 7.5–10%.
  - Topstep's loss limit trails the peak.
  - This reference also produces the "give back gains" breaches that the formula baseline misses.
- **Levels:** 10% as the hard limit, plus a 5% soft limit at which the monitor halves the allocation. Labels at 5, 10, 15 and 20% come free from the running statistics.
- **Reset cadence:** no calendar reset; it is arbitrary in a 24/7 market and creates carry-in. Re-strike the reference only at a new allocation.
- **After a breach:** flatten at the next mark, record the overshoot and cost, then re-allocate at the trader's next flat point, at least 24 hours later.
- **Rejected as the primary:** a starting-capital reference (FTMO-style maximum loss) lets all gains be given back. A daily loss limit suits the monitor, not the gate's label.

**What a professional backtest would add:** sizing from information available at the time, an explicit stop-out process, a faithful starting state, exchange-faithful valuation, reconciliation against the source trader's own P&L, data-integrity screens and cost sensitivity. The first three matter most.

### 4. Recommended design
- **Allocations:** start each allocation when the trader is flat, or re-open existing positions at market once the long spans are validated.
  - Fix capital in advance from trailing exposure, for L0 ∈ {1, 2, 3, 5, 10} × IM ∈ {10, 5, 1}%.
  - With zero market impact only the ratio of capital to order scale matters. So a $250k–$1M slice of the $10M fund is the same experiment, and small absolute order sizes justify the zero-impact assumption.
- **Replay:** an exact float64 event replay per cell, vectorised between events, that continues past rejections and includes stop-out and re-allocation. Keep the Decimal engine as the reference. Use the capital-free identity as a unit test, and as a fast path where it is exact.
- **Prices and labels:** store running statistics only, value equity at the mark price, and keep label variants for close, bar-extreme and funding.
- **Compute:** at most 8.1–10.5B open account-minutes per cell.
  - Pure array maths ran at 96M account-minutes per core-second locally. With per-event overhead (an estimate) that is about 0.3–3 core-hours per cell and 5–45 for 15 cells: three array jobs, under 2 hours wall-clock.
  - Engineering is 1–2 days plus validation, so not before the midterm deadline.
- **What changes:**
  - Results: realistic leverage instead of 0.13×, no look-ahead, replica books equal to the traders' books, and many more retained rows.
  - Claim: becomes "every order within its allocation's pre-breach life", with the retained share reported per cell.

### 5. Tests before a full run
1. Reproduce all 200,851 pilot decision states (room, leverage, fee, weights to 1e-9) and all 2,220 first-breach minutes, and stop exactly where a rejection comes first in the 357 runs.
2. Assert gross/equity < 200 at every minute before the breach, and that rejections occur only in the predicted cells.
3. Look-ahead check: regress B2+ residuals on (order gross / month's peak gross), and compare model skill with capital fixed in advance versus capital from the future peak.
4. Carry-in and phantom audit:
   - share of decisions and minutes with positions held before the episode, for 1-, 7- and 30-day episodes;
   - on-chain check of 100 spans longer than 365 days;
   - screen for contract (vault) accounts.
5. Valuation bracket on the dev block (last close, mark close, mark extreme, last extreme), plus the effect of adding funding to the label, by leverage and room.
6. Fidelity: replica versus GMX realised P&L per closed position (v1 realisedPnl, v2 basePnlUsd).
7. A one-month, one-node run to measure throughput and memory.

Sources:
- [Binance mark price FAQ](https://www.binance.com/en/support/faq/mark-price-in-usd%E2%93%A2-margined-futures-360033525071)
- [Binance public data (markPriceKlines)](https://github.com/binance/binance-public-data/)
- [GMX liquidations](https://docs.gmx.io/docs/trading/liquidations/)
- Pod limits: [eFinancialCareers](https://www.efinancialcareers.com/news/2021/02/how-to-get-a-job-at-hedge-fund-millennium), [AOL/WSJ](https://www.aol.com/strategy-69-billion-hedge-fund-193733084.html)
- [Topstep trailing loss limit](https://intercom.help/topstep-llc/en/articles/8284204)
- [FTMO rules (third-party summary)](https://tradingfunder.com/ftmo-rules/)
