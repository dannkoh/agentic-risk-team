# Panel report 1: buy-side risk manager (allocation, episodes, mandate)

Review of the scaled real-book design proposed on 22 Oct 2026; brief in `00-brief.md`. Received 22 Oct 2026. The report is reproduced as delivered. Scripts it mentions are in `scripts/`.

---

**Allocation, episodes and mandate review (buy-side risk manager)**

I read all the code I cite. "MC" means my own Monte Carlo: driftless geometric Brownian motion, 5-minute steps, a static BTC book, 1,200 paths (`scripts/dd_mc.py`). The cluster evidence comes from `output/pretrade-audit/` and `output/pretrade-real/real-rows-summary.json`.

## 1. Verdicts
1. **Trader-month episodes: reject.**
   - A peak that resets every month does not bound cumulative loss: losing 9.9% a month compounds to about −70% a year.
   - It parks most rows at full room, where labels at realistic leverage are about 0.
   - It drops every trader's carry-in positions every month.
2. **One replay per episode: modify.**
   - The invariance is proven: largest P&L gap 3.3e-10 USD over 32.4M marks, and none of the 250 forced-exit runs exited before the breach. Keep it as the fast path.
   - But "capital = the month's peak gross / L" uses future information.
   - Stopping at the first rejection (357 of 2,220 runs) is not how any copy-trading or prop account behaves.
3. **Compact output: keep, with conditions.** The engine still marks every minute. Store the running statistics that make every capital exact, and keep full snapshots for an audit sample.
4. **Monthly shards: modify.** Shard by a hash of the trader within each block, because allocations cross months.
5. **Built-in proof: keep.** Extend it to clipped orders, renewed allocations and a no-future-data test.

## 2. Issues by severity

**[invalidates results]**

a. **Capital is set with future information.**
   - Peak gross over the month depends on later orders and later prices, since gross is marked to market. So L and room at an early decision encode whether the trader adds later.
   - The median account has 1 increase in its whole life (`open_minutes_dust10.json`). So at least 116k of the 441k trader-months come from accounts with a single increase.
   - Each of those rows sits at about L by construction. It is a sampled book on a 6-point grid, not a real allocation.
   - Fix: an ex-ante copy ratio (Section 4).

b. **Phantom or hedge positions.**
   - Half of the 10.47B open account-minutes come from spans longer than 365 days.
   - If close events are missing, the replay marks positions the trader no longer holds.
   - If these are vault or GLP-hedge legs, it marks one naked leg of a hedged book.
   - Fix:
     - audit 50 such spans against on-chain state;
     - end an allocation after 30 days with no instruction from the trader;
     - flag contract accounts.

**[weakens claims]**

c. **Monthly reset.**
   - In the pilot (calendar-month windows, `selection.py:113,150-152`), 136,278 of 337,309 decisions (40%) came after the window's first breach and were discarded.
   - Carry-in is dropped at every month start (`sources.py:74-76`), so traders who hold across month-ends are only partly copied.
   - Fix: continuous allocations with renewal after a stop-out.

d. **L of 10 or 20, and margin regimes B and C, are not allocations under a 10% drawdown.**
   - MC at 60% volatility, book held continuously: median time to breach is 3.0 h at 10× and 1.0 h at 20× (0.8–5.2 h across volatility 45–80%).
   - Pilot: 80% of windows breach at $500 and 18% at $1M.
   - Initial margin of 5% or 1% only binds above 20× or 100× leverage.
   - Fix: L* ∈ {0.5, 1, 2, 4}, with 8 as a stress case, and one regime (initial margin 10%, maintenance 0.5%).

e. **Stopping at the first rejection is censoring that tracks capital size.**
   - It hit 97 runs at $500 against 1 at $1M, and some books never open.
   - Fix: clip the order to the largest admissible size and continue. The engine currently rejects (`engine.py:152-163`), so this needs a clip branch, with exact engine fallback after any clip.

f. **The gate threshold γ and the decision band do not match any allocation-level risk appetite.**
   - At room 10% and volatility 60%, a 60-minute breach probability of 0.1–10% corresponds to about 4.7–9.5× leverage (Gaussian).
   - Held for a day, those books breach 83–99% of the time (MC).
   - The spec's own table approves 8.9× at γ = 1% (spec line 20).
   - Fix: derive γ from an allocation-level appetite, for example at most 15% of allocation-months stopped out, by replaying gate plus monitor on development data.

g. **Effective sample size is small.**
   - Every trader shares one market path, and the development test has about 184 days.
   - The top 1% of accounts place 49% of orders.
   - Fix: bootstrap with two-way blocks (week × trader), and report by activity stratum.

h. **The 15% and 20% sensitivities duplicate the leverage axis.**
   - A 20% mandate at 2L equals a 10% mandate at L until the first new high: breach iff L(0.8R − r) ≥ 0.1 versus L(0.9R − r) ≥ 0.1.
   - Fix: vary L*, not the drawdown level.

**[minor]**

i. **B2+ is a formula reference, not industry practice.**
   - Industry pre-trade checks are fixed thresholds: SEC 15c3-5(c)(1)(i)–(ii) credit/capital and price/size limits, and FIA 2024 (order size, intraday position, price tolerance).
   - Fix:
     - add a B0 baseline: post-trade 99% VaR over h must not exceed the room, which by the reflection principle is about a 2% first-passage probability;
     - test exceptions at the operating γ with the Kupiec and Christoffersen tests.

j. **Fills at the next minute open with zero slippage.** Copy-trading platforms cap slippage (Binance copy trading: 0.3% for BTC/ETH). Add 2–5 bp and a 1-minute delay as sensitivities for stop-out overshoot.

## 3. Answers

**Q1: what an allocation is.**
- An allocation is the capital a manager answers for. P&L, drawdown and exposure limits are all percentages of it.
- Allocators set it before trading starts, from:
  - the track record (prop firms run an evaluation phase first);
  - a volatility budget;
  - gross-exposure caps;
  - drawdown cuts: at Millennium, a 5% loss halves capital and a further 2.5% usually ends the mandate (WSJ).
- "Peak gross / L" cannot be known when the allocation is made.
- Realistic leverage for a BTC/ETH directional book under a 10% drawdown (MC, held continuously, volatility 45–60%):
  - the 30-day breach probability is 1–21% at 0.25–0.5× gross and 80–95% at 1×;
  - so average gross should be about 0.25–0.5×, with peaks of 1–3× for hours to days, and 5× only briefly and through the gate.
- The pilot agrees: at a median peak leverage of 0.45× ($100k), 30% of windows still breach.
- Represent "lots versus little margin" as capital-to-exposure, L*. Fixed dollar capitals turn leverage into a detector of large traders: median peak leverage is 0.045× at $1M and 10× at $500.

**Q2: episode options.**

| Option | Room and peak | Row breach rate | Orders used | Real-world analogue |
|---|---|---|---|---|
| Calendar month | Every month restarts at room 10%; deep-drawdown states rare | Low at realistic L, so positives need L ≥ 5 | About 60% (pilot) | Bank month-to-date loss limit, but never used alone |
| Full trace, truncated at first breach | Early-life, survivor states only | Similar per row | Lowest; most of active traders' history is lost (not measured) | Funded account with no reset (Topstep's Express Funded Account is closed for good) |
| Renewal after stop-out | Full range of room from 0 to 10%, both fresh and deep states | Realistic; stop-outs per trader-year can be reported | Nearly all, except during cool-off | Prop-firm reset or Topstep's "Back2Funded", pod re-allocation, re-copying a trader |
| Fixed number of trades | Duration varies inversely with trading frequency | Confounded with frequency | All | None |
| Mix of lengths | The state mix is a design artifact | Pooled metrics cannot be interpreted | All | None |

**Q3: what happens after a breach.**
- Prop firms liquidate the account and fail or close it. A paid reset restarts it with a fresh balance and a fresh limit.
- Pods cut capital at the soft limit and stop the manager at the hard limit.
- On eToro, a copy stop-loss closes every copied position and ends the copy.
- The data should do the same:
  - flatten at the next minute open, with the fee;
  - log the overshoot past the boundary;
  - skip the trader's orders until renewal;
  - start the next allocation flat with a fresh peak.

**Q4: is the frozen-book probability a recognised measure?**
- Holding the portfolio fixed over the horizon is the standard VaR assumption. The label is therefore a path-dependent form of "VaR against remaining room".
- It is not a regulatory pre-trade control.
- B2+ is the right strongest-formula reference, but it should not be called "industry". Add B0 as the industry-style baseline.
- Sizing exposure in proportion to room / volatility is the drawdown-constrained optimum of Grossman and Zhou (1993): invest in proportion to W − αM. Use it as the theory anchor for the sizing gate.

**Q5: is replaying GMX order flow an industry-style experiment?**
- The closest real analogue is on-chain copy trading. Copin.io copies perpetual-DEX traders, with GMX among its venues, and since a March 2024 broker deal executes on BingX liquidity. That GMX orders are routed to a centralised exchange this way is my inference and is unverified.
- Hyperliquid vaults, where the leader must hold at least 5%, are proportional copying.
- The honest claim: a risk overlay for a follower account that mirrors public GMX order flow under declared allocation rules.
- Limits:
  - open loop: the traders never saw our limits;
  - no copy lag or slippage;
  - the scale mapping is an assumption;
  - the GMX trader population is self-selected;
  - GMX and Binance prices differ;
  - carry-in positions are dropped.

**Q6: should the trader's on-chain collateral set capital?**
- Pros: it is known at decision time, it reveals the trader's own risk appetite, and it gives a natural copy ratio.
- Cons:
  - GMX collateral is held per position, not as account equity, and the wallet balance is unseen (`source_v1.py:31` says the ratio is "not … equity leverage").
  - Implied leverage would be the trader's own, often 10× or more, so a 10% mandate would breach within hours.
  - Deposits and withdrawals are cash flows the mandate does not handle.
  - GMX v1 long positions are collateralised in the index token.
- Recommendation: use size / collateral as a model feature and as a sanity bound on K, not as capital.

**Mandate (now open to challenge).**
- **Level:** keep 10%. It matches FTMO's maximum loss, and pods stop at about 7.5%. Vary L* rather than the level.
- **Reference point:** the running peak since the allocation started.
  - A static reference (starting capital) lets a winning book give back all its gains.
  - A monthly reset does not bound cumulative loss.
- **How the peak is set:**
  - Primary: keep the minute-mark peak, for continuity with existing results. It is the harshest form used in practice.
  - Sensitivity: an end-of-day peak, as FTMO's 1-Step and Topstep use. Under it, intraday labels become the existing fixed-boundary variant, with closes and fee.
- **Reset cadence:** never within an allocation.
- **Daily loss limit (final report):** add FTMO's 1-Step pairing, a 3% loss limit from 00:00 UTC equity that resets daily.
  - It is the standard short-horizon layer.
  - It puts realistic leverage inside the gate's band every day: at L = 2, the room-to-book ratio is 1.5%, about 2.3 one-hour volatilities, giving a 60-minute breach probability of about 2%.
  - Cost: one extra label column. The fast path also breaks at each daily lockout.
- **After a breach:**
  - daily limit: flatten, and accept no new risk until 00:00 UTC;
  - overall limit: stop out, then renew after 24 h.

## 4. Recommended design
- **Allocation size:** $100k per allocation, 1% of a $10M fund. Because the replay is scale-invariant, the dollar figure is presentational.
- **Copy ratio, fixed per allocation:** s = L*·c / K.
  - K is the trader's largest gross exposure in the 30 days before the allocation starts.
  - With no history, K is the first order's notional.
- **Leverage targets:** L* ∈ {0.5, 1, 2, 4}, with 8 as stress. Initial margin 10%, maintenance 0.5%. Clip orders rather than stopping the allocation.
- **An allocation ends at:**
  - the first breach: flatten at the next minute open and log the overshoot;
  - 30 days with no instruction from the trader (FTMO's inactivity rule);
  - the block boundary.
- **Renewal:**
  - The next allocation starts at the trader's first increase at least 24 h after a stop-out, flat, with a fresh peak.
  - Sensitivities: cool-off of 0 or 7 days; renewal at half capital; a pod-style soft limit at 5% that halves s.
- **Strata:**
  - "tracked": at least 30 days of history and 10 increases before the allocation;
  - "newcomer": everyone else.
  - Everything is kept, so there is no sampling.
- **Output:**
  - Per decision: P&L, M (running maximum P&L including minute marks), the running maximum of 0.9M − P&L, gross before and after, and the fee.
  - Per allocation: start and end, the end reason, and the overshoot.
  - Full minute snapshots only for all pilot windows plus a 1% stratified sample.
- **Cost:**
  - One unscaled pass serves every L* until the first clip. The exact engine runs after clips, and renewals get their own short passes.
  - Upper bound: 8.05B open account-minutes at 5,560 per core-second is about 400 core-hours per pass, before the inactivity rule truncates the long spans.
- **What changes in results and claims:**
  - Leverage is realistic and set before trading, and room spans 0 to 10%.
  - New system metrics: stop-outs per trader-year, time to stop-out, and overshoot.
  - Midterm: keep the sampled-book results as the headline. Present real books as the pilot result (nothing beats B2+, wide intervals) plus this plan.

## 5. Required tests
1. No-future-data test: perturb everything after time t and check that the row at t is unchanged.
2. The shortcut matches the full engine trade for trade on the 2,220 pilot runs, and on clipped and renewed allocations.
3. Coverage:
   - share of increases kept, by block, L* and stratum;
   - share of rows at room 10%;
   - histograms of room, leverage and room/leverage compared with the sampled books.
4. Stop-out table by L*: stop-outs per trader-year, median time to stop-out, and overshoot at the median and 99th percentile.
5. Audit 50 spans longer than 365 days, and flag contract accounts.
6. Check whether the Brier-skill-vs-B2+ ranking survives changes to:
   - cool-off;
   - inactivity window;
   - K window;
   - strata;
   - removing the top 1% of accounts.
7. Exception backtest at the operating γ (Kupiec, Christoffersen).
8. Hand-check 10 allocations through the 5 August 2024 crash.

## Sources
- FTMO trading objectives: https://ftmo.com/en/trading-objectives/
- FTMO inactivity FAQ: https://ftmo.oanda.com/faq/how-long-does-it-take-to-become-an-ftmo-verified-prop-trader/
- Topstep Maximum Loss Limit: https://intercom.help/topstep-llc/en/articles/8284204
- Millennium drawdown rules (WSJ via eFinancialCareers): https://www.efinancialcareers.com/news/pratik-madhvani-glen-scheinberg
- eToro CopyTrader: https://www.etoro.com/en/copytrader/how-it-works/
- Binance copy-trading modes (secondary sources): https://www.binance.com/en/feed/post/287989505321 and https://www.financemagnates.com/cryptocurrency/binance-bets-on-copy-trading-to-expand-crypto-futures-offering/
- BingX–Copin.io partnership: https://bingx.com/en/blog/article/bingx-partners-with-copin-io-to-elevate-trading-experience
- Copin.io description: https://vote.optimism.io/retropgf/3/application/0x2f13f29404a2aa8725336f24fcda2eadd5f15ef510db6063b5b0e5b49968c40d
- Hyperliquid vault leaders: https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/vaults/for-vault-leaders
- SEC Rule 15c3-5: https://www.law.cornell.edu/cfr/text/17/240.15c3-5
- FIA 2024 automated trading risk controls (I saw only its table of contents): https://fia.org/sites/default/files/2024-07/FIA_WP_AUTOMATED%20TRADING%20RISK%20CONTROLS_FINAL_0.pdf
- Basel traffic-light backtest zones: https://www.mathworks.com/help/risk/risk.validation.trafficlightvartest.html
- Grossman and Zhou (1993): https://ideas.repec.org/a/bla/mathfi/v3y1993i3p241-276.html
