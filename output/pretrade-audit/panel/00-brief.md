# Audit brief: scaling the real-book data for the pre-trade risk gate

You are one member of an independent review panel. The project lead (Daniel) has rejected a proposed design as not well thought through. He wants finance modellers and technical specialists to critique it before anything is built. Be adversarial, specific and quantitative. If something is wrong, say so plainly. If a claim below is false, show why.

## Project
- MBZUAI CS8001 course project, "Cryptocurrency Agentic Risk Team" (Daniel Koh, Arham Riaz). Midterm report due 23 Oct 2026, 23:59 GST (today is 22 Oct).
- An "agentic risk team" oversees a BTC/ETH perpetual-futures account. Its two parts:
  - a pre-trade gate, the subject of this review;
  - a live monitor agent.
- Repository: /Users/daniel.koh/agentic-risk-team (read-only for you).
- Key docs:
  - docs/risk-mandate-and-scope-2026-09-18.md: the agreed mandate. Read it, especially lines 17-37 on episodes and peaks.
  - docs/pretrade-target-and-data-spec-2026-10-21.md: the current spec, label definition and results.
  - docs/CS8001__Cryptocurrency_Agentic_Risk_Team/sections/*.tex: the submitted proposal.

## Mandate
- Account equity may not fall below 90% of its running peak equity, within a continuous replay episode.
- 15% and 20% are sensitivity settings.
- The mandate doc states: "A new review, position closure, calendar boundary, data-processing batch or forecast horizon does not reset the peak. Each genuinely independent, flat-reset pilot window starts its own episode."

## Gate target (built and tested)
Label: "frozen-book running-peak breach."
- At a decision (a proposed risk-increasing order), take the post-trade book and hold it frozen for h minutes, h in {15, 60, 120, 240}.
- Notation:
  - b = room / equity, where room = equity − 0.9 × running peak;
  - L = gross / equity;
  - delta = b / L;
  - kappa = entry fee as a fraction of gross;
  - x_j = book return at minute close j, net of kappa;
  - M_j = max(−kappa, x_1, …, x_j).
- Breach if x_j ≤ max(−delta, 0.9·M_j − 0.1/L) at any minute within h. Gains after entry raise the peak.
- Variants: no fee; bar extremes ("wick", an upper bound).
- Inputs:
  - book weights (signed BTC/ETH shares of gross);
  - room, leverage, fee;
  - EWMA close and Parkinson-range volatilities at 5 half-lives;
  - 128 market features.
- Baselines:
  - B1: arithmetic;
  - B2: Gaussian-walk breach formula (table over the joint max-drawdown / running-peak statistic);
  - B2+: B2 calibrated, the reference;
  - logistic regression;
  - XGBoost, with feature-group ablations.
- Our model: a multi-horizon monotone MLP (the course requires our own model). The team is "not fanboys" of any predictor; the gate is model-agnostic.
- Evaluation:
  - Brier skill vs B2+, AUROC, beyond-formula AUROC (within B2+ probability bins), decision band (B2+ p in [0.1%, 10%]) and ECE;
  - paired block bootstrap by day and week, plus by replay window for real books.
- Use: approve up to the maximum size whose breach probability is ≤ gamma (sizing, not just reject).

## Data
- Market: Binance USD-M BTC/ETH minute bars and funding, 2021–2026.
- Orders: GMX v1/v2 on-chain BTC/ETH position changes (Arbitrum/Avalanche).
- Date blocks (no sampling: everything in each block):

| Block | Dates | Risk-increasing orders | Traders | Trader-months |
|---|---|---|---|---|
| train | 2021-01→2024-01 | 1,181,286 | 162,716 | 274,613 |
| validation | 2024-01→2024-07 | 241,044 | 38,026 | 54,542 |
| development_test | 2024-07→2025-01 | 275,617 | 33,646 | 47,483 |
| sealed_test | 2025-01→2026-09 | 717,492 | 28,348 | 63,753 |
| all | | 2,422,531 | 232,338 | 441,281 |

17,025 traders appear in more than one block.

## Sampled ("synthetic") books, done
- Real Binance price paths at every 5 minutes. For each, we sample:
  - BTC/ETH book weights;
  - room in [0.5%, 10%];
  - leverage in [1, 20] (log-uniform);
  - a fee share.
- Development test (H2 2024), 60-minute horizon, Brier skill vs B2+:
  - XGBoost +2.7% [2.1, 3.3];
  - MLP +1.9% [1.4, 2.6].
- Ablation: formula inputs alone +0.3% (not significant); adding volatility gives +1.5%; adding market features gives +2.7%.

## Real-book pilot, done
- Tool: the replay engine in scripts/gmx_pilot/ (engine.py, replay.py, sources.py), run by scripts/gmx_accounting_validation.py.
- Design: 74 pilot windows of at most 30 days (72 GMX accounts, hard caps in scripts/gmx_pilot/selection.py) × 10 fixed-dollar starting capitals ($500 to $1M) × 3 margin regimes (initial margin 10% / 5% / 1%, maintenance 0.5%) = 2,220 replays.
- Rows: scripts/pretrade/real_books.py turns each accepted increase into a row.
  - The running peak includes every minute mark.
  - Decisions after a run's first breach are dropped: 136,278 dropped, 200,851 kept.
- Development test: 16,340 rows from only 9 windows. Median leverage 0.13×, because fixed-dollar capitals make leverage meaningless. Breach rates 0.5 / 1.2 / 1.7 / 2.5% at the four horizons.
- No method beats B2+. At 60 minutes, with window-group intervals:
  - XGBoost −1.5% [−7.9, +10.5];
  - MLP +0.0% [−7.3, +15.5].

## Engine facts (verify them yourself; files cited)
- engine.py: shared-margin (cross-margined) account in 60-digit Decimal arithmetic.
- Increases:
  - Size = the trader's real USD size change from the chain (absolute dollars, not scaled to our capital).
  - Fill at the next Binance minute open (sources.py sets decision_time = next minute boundary). Commission 5 bp, no slippage, Binance funding applied.
  - Admission: rejected if equity − commission < initial_margin × (gross + notional).
  - Maintenance: if equity ≤ 0.5% × gross, all legs are force-closed.
- Reductions: the fraction of the trader's real position that was cut, applied to our replayed leg.
- Windows start flat. Positions the trader held before the window ("carry-in") are not simulated, and their later reductions are no-ops.
- The trader's own GMX collateral, P&L and fees are never used. GMX v1 data does contain collateral and a size/collateral ratio (source_v1.py).
- replay.py marks every minute while any position is open, using Binance minute opens, and writes an account snapshot each minute.
- Throughput measured on the cluster:
  - 24.3M account-minutes in 312 s with 14 workers, about 5,560 account-minutes per core-second;
  - output about 6.4 MB per window-scenario (Decimal text columns); 14.9 GB for all 2,220 runs.
- Cluster (MBZUAI DANA HPC):
  - Python only via Slurm (never on login nodes), partition cscc-cpu-p, QoS cscc-cpu-qos;
  - at most 3 concurrent jobs per user;
  - storage on /nfs-stor.

## The design now under review (as proposed to Daniel)
1. **Episodes: every trader-month, no sampling.** Each trader-month with BTC/ETH trades is one episode (about 441k), covering all 2.42M orders. The allocation resets at the start of each calendar month, as a monthly risk budget that matches the start-flat rule. The split is by date.
2. **One replay per episode, not one per capital.** A trader's P&L path doesn't depend on capital unless an order is refused, so equity at any allocation equals allocation + the same P&L path.
   - One unconstrained replay per trader-month records P&L, its running peak and the drawdown at each trade.
   - Every allocation and margin regime is then computed for each trade, with allocations at 1×–20× of the trader's peak exposure in the month (capital = peak_gross / L, L ∈ {1, 2, 3, 5, 10, 20}).
   - Each allocation stops at its first breach or first margin rejection.
   - Formulas: E = c + PnL; peak = c + M with M = max(0, running max PnL); breach iff 0.9·M − PnL ≥ 0.1·c; rejection iff c + PnL_pre − commission < IM × G_post.
   - Claimed savings: 20–30× less compute. Claimed: "margin can't force exits before the 10% boundary unless leverage exceeds about 180×."
3. **Compact output.** One row per trade with account statistics, not per-minute snapshots. "The pilot wrote 22M snapshot rows for 1,110 runs; at this scale that would be terabytes."
4. **Shard by calendar month:** 60 Slurm array tasks. The pilot caps become an explicit "study" profile.
5. **Built-in proof.** The shortcut must reproduce the 2,220 pilot replays trade for trade, up to each run's first rejection or breach.

## Daniel's constraints from earlier in the project
- Use real data, not synthetic-only books.
- No sampling: use everything, split by date.
- Allocations must be meaningful. "We have a total amount of 10 million; we aren't going to risk 10 million on the table" behind one book. Test both a lot of margin and little margin.
- Eventually process millions of actions and 100k+ accounts.

## Daniel's critique of the design (verbatim)
> On "every allocation 1×–20× … each stops at its first breach or first margin rejection": does it make sense to have this? do we want to think? is this reasonable and feasible of real world?
> On "20–30× less compute … margin can't force exits before the 10% boundary unless leverage exceeds about 180×": but does it oversimplify the model of this trading simulator?
> On "compact output, no per-minute snapshots": if we dont have per minute snapshots then how do we even know if during the trade the price did crash or rise and liquidate our position?
> before you do that lets audit and think right. if we do this. so how does it work? how would it affect our results or proposal? does it make sense as a industry project to do this and model our experiments to follow such workflow? is one episode specifically 1 month only? or do we do one week or do we do x amounts of trades. or do we just take one episode as past history that dont affect us too much and just one proposal trade as one data instance or row? or do we mix trader month with trader few months to vary time and results and capital and all sorts? some on days some on weeks some on months some a full trace? i dont think some of your proposals have been well though out. you need to have a lot more finance modelers perspectives and real technical people to judge and critique your choices in design and approach

## Rules for you
- Do not edit any file. Do not ssh to the cluster. Run nothing heavy. Reading code and docs, and small local Python checks, are fine.
- You may use web search for industry practice and protocol documentation. Cite URLs, and summarise in your own words rather than quoting at length.
- Cite code as path:line. Mark anything you did not verify as unverified.
- Report format (at most about 1,500 words):
  1. Verdict on each of the 5 design points: keep / modify / reject, one line each with the reason.
  2. Issues ranked by severity: [invalidates results], [weakens claims] or [minor]. Each needs evidence and a concrete fix.
  3. Answers to Daniel's questions from your specialty (only the ones your role covers well).
  4. Your recommended design: concise, with its cost and what it changes in the results and claims.
  5. Measurements or tests you would require before trusting a full-scale run.
