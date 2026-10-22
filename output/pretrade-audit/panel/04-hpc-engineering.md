# Panel report 4: data and HPC engineering (cost, storage, sharding, correctness)

Review of the scaled real-book design proposed on 22 Oct 2026; brief in `00-brief.md`. Received 22 Oct 2026. The report is reproduced as delivered. Its benchmark scripts, including the float64 engine port, are in `scripts/` (`float_engine.py`, `bench_*.py`, `toy.py`).

---

## Data/HPC review (role: data and HPC engineer)

**Evidence.** I used the code (cited), the coordinator's audit (output/pretrade-audit/) and my own toy benchmarks on one laptop core.
- The Decimal `replay_window` runs at 18–31k account-minutes per second.
- A float64 port of about 150 lines runs at 0.43–6.1M per second, 23–194× faster. Its equity matches Decimal to within 2.2e-9 USD, including on a run with 1,648 rejections and 5 forced exits.
- DANA cores run the Decimal path about 4× slower than the laptop (5,560 per second), so I divided the float rates by 4.

### 1. Verdicts
1. **Trader-month episodes: modify.** Replay each account's full trace once and apply resets afterwards. Start-flat months drop the positions carried in from the previous month.
2. **Analytic expansion: modify.**
   - The identity is now verified: 3.3e-10 USD over 32.4M marks, and none of the 250 forced exits came before a breach. Keep it as a test.
   - For production, replay every allocation exactly in float. That costs less than one Decimal pass and needs no stop at the first rejection.
3. **Compact output: modify.** Keep the per-decision rows and keep the minute paths too. "Terabytes" is true only for Decimal text.
4. **Month shards: reject.** They cut traces, they are unbalanced, and DANA runs only 3 jobs at once.
5. **Built-in proof: keep and extend.** Check every event and every minute mark, including after the first divergence, and add Decimal spot checks at scale.

### 2. Issues by severity
**[invalidates results] Checking only at trade times misses breaches between trades.**
- The design stores P&L, peak and drawdown "at each trade".
- On toy paths, trade-only checks found 94% of minute-level first breaches late (median 138 minutes, 90th percentile about a day) and missed 0.6% entirely.
- The engine marks every minute for exactly this reason (replay.py:49-85; real_books.py:41-53).
- **Fix:** keep three running statistics at minute resolution:
  - M, the running maximum of P&L;
  - R, the running maximum of 0.9M − P&L;
  - the margin staircases.

  Capital c first breaches when R ≥ 0.1c. That is one searchsorted per capital, and it matched brute force for 1,000 capitals.

**[invalidates results] Phantom positions.**
- Half of the 10.47B open account-minutes are in account spans longer than 365 days. Positions under $10 account for 23%.
- If close events are missing, a full-trace replay marks phantom exposure for years.
- **Fix:** audit the top 1,000 accounts before choosing episodes. Check for later close or liquidation evidence, whether the account is a contract or a wallet, and the on-chain size at a later block for a sample. Then declare a dust rule.

**[invalidates results] Start-flat months drop carried positions.**
- Carried exposure is never simulated, and its later reductions become no-ops (sources.py:131-135; engine.py:196-199).
- open_minutes.py measures full traces only, so how much is lost is unknown.
- **Fix:** clip each position's lifecycle at the end of the month it opened in (one DuckDB job).

**[weakens claims] Stopping at the first rejection.**
- 357 of the 2,220 pilot runs (16%) hit a rejection before any breach. Those runs lose a median 99.9% of their minutes, usually because the first order is refused.
- 17.4% of all pilot minutes come after a divergence (rejection or forced exit).
- With capital = peak_gross/L, three of the 18 cells — (10%, 10×), (10%, 20×) and (5%, 20×) — have IM·L ≥ 1. Their peak-exposure order is refused by construction.
- peak_gross also uses future information.
- **Fix:** continue past rejections, as the engine already does, and set allocations from trailing information.

**[weakens claims] Lifting the caps does not make the code scale.**
- O(N²) loops: sources.py:68-69 and 156-163; source_v1.py:350 and 421-423.
- There is one job per (window, capital, regime), each writing about 6 files (gmx_accounting_validation.py:181-200; streaming.py:24). At full scale that is about 8M jobs and 48M files on NFS, and the parent process holds every summary.
- Decimal candles take 759 B each, so 4.5 GB per process for 2021–2026 (data.py:104-110). Copy-on-write combined with reference counting duplicates this across 14 workers, against a --mem=60G limit.
- A Python loop checks candles minute by minute (gmx_accounting_validation.py:175-177).

**[weakens claims] Clustering.**
- The top 1% of traders place 49% of orders, and the top 1% of accounts hold 29–34% of open minutes.
- Bootstrap by account, not by window (run_ciai.sbatch:43-44).

**[minor] Provenance gaps.**
- pretrade/*.py is not hashed into the run manifest (gmx_accounting_validation.py:221).
- real_books does not check part sha256 (real_books.py:147-153).

### 3. Answers
**Cost.** A is the number of open account-minutes over full traces: 8.05B with a $10 dust rule, 10.47B without. Start-flat trader-months would give a lower A, not yet measured. Wall-clock assumes 3 concurrent 16-core jobs.

| Option | Core-hours | Wall-clock | Output |
|---|---|---|---|
| (a) Decimal, 18 cells (6 L × 3 IM) / 30 cells (pilot grid) | 7,200–9,400 / 12,100–15,700 | 7–9 / 12–16 days | 47–103 TB in pilot format |
| (b) One Decimal pass + analytic expansion | 400–520 | 10–13 h | 2.6–3.4 TB of Decimal text |
| (c) Float64, one pass | 2–9 | 15–30 min | paths, see Storage |
| (c) Float64, all 30 cells exactly | 50–220 | 1–5 h | decision rows |

Before committing, extend open_minutes.py with three measurements, each one 8-core job:
- open minutes with month clipping;
- per-account cost weights (minutes and events);
- the long-span audit.

**Storage.**
- "Terabytes" is right only for Decimal text: 2.6–3.4 TB per copy, or 47–103 TB for one copy per capital.
- A capital-independent path serves every allocation. Per minute it stores P&L, gross, four side notionals and two int32 keys.

| Bytes per minute (measured) | Raw | Parquet zstd |
|---|---|---|
| float64 | 56 | 30 |
| float32 | 32 | 19 |

- Total: 150–200 GB in float32, or 240–310 GB in float64.
- A lossless segment table takes about 31 B per position change or funding posting, under 1 GB in all. Together with the shared prices, it regenerates any minute path in milliseconds.
- So per-minute paths can be kept for auditability: the segment table as the record, and float32 paths for audit.

**Sharding.**
- **Unit:** the account, with its whole history in one task.
- **Balancing:** pack accounts heaviest first by cost weight into `--array=0-2`, which uses all 3 job slots. Inside each task, a dynamic pool also takes the heaviest accounts first. The largest account (1.6–3M minutes) takes seconds in float.
- **Market data:** BTC/ETH open and close as float64 .npy files, 95 MB in total, memory-mapped read-only and shared through fork. Market.load's month selection only matters for the Decimal cache.
- **Memory:** under 1 GB per worker.
- **Output:**
  - 128–256 MB parts (about 2,000 files) under /nfs-stor/daniel.koh/risk-baselines/study/<run>/<table>/block=/shard=/;
  - atomic renames;
  - a manifest per shard;
  - a verify job that runs after the array succeeds.
- **Source rows:** one DuckDB pass splits them by shard.
- **Cluster rules:** Slurm only, cscc-cpu-p with cscc-cpu-qos.

**Correctness.**
- **Golden runs:** all 2,220 pilot runs must reproduce the exact journal, and money within 1e-6 USD at every event and mark. The first breach, rejection and forced exit must match exactly, and so must the real_books rows.
- **Property tests (hypothesis):**
  - the cash identity;
  - capital invariance until divergence;
  - first-event times that rise monotonically with capital;
  - the staircase method agreeing with brute force;
  - scaling size and capital together;
  - splitting at flat points;
  - byte-identical output for any shard count.
- **Near-ties:** recompute in Decimal any margin test within 1e-6 × gross, and report how many occur.
- **At scale:** re-run a seeded, stratified 1% of accounts in Decimal, plus the 100 costliest accounts and all near-ties (70–160 core-hours). Require 100% agreement on discrete events.
- **New conventions:** add Decimal golden runs for full-trace and renewal conventions, which the pilot never exercised.
- **Manifests:** input pins, code hashes including pretrade, git commit, environment lock, profile and shard-plan hashes, the sample seed and the equivalence report. A run is marked complete only after all checks pass.

**Caps.**
- The pilot profile stays the default, so pilot runs reproduce bit for bit.
- An explicit, hashed study profile replaces the ceilings with exact counts from an independent DuckDB census of the pinned inputs: 232,338 accounts and 2,422,531 increases, broken down by block.
- A conservation check requires every source action to land in exactly one episode or in an exclusion ledger with its reason.
- Delete the truncation at the 2,001st action (selection.py:188-190).
- Per-shard resource limits come from the cost table and measured memory use.
- Keep memory_watch, fail-closed behaviour, and the cost and margin checks.

**Mandate** (what keeps the experiment informative):
- **Reset cadence: monthly.**
  - With no reset, a breach is near-certain. Man Group puts the chance of a 10% drawdown over 10 years at 97%, for 10% volatility and a Sharpe of 0.5 (https://www.man.com/insights/youre-fired). Half of our open minutes are in spans longer than a year.
  - A monthly reset of the high-water mark mirrors the cumulative monthly stop-loss used in risk practice (https://analystprep.com/study-notes/cfa-level-2/explain-constraints-used-in-managing-market-risks-including-risk-budgeting-position-limits-scenario-limits-and-stop-loss-limits/). It gives about 441k episodes.
  - A 240-minute label straddles a monthly reset for 0.6% of decisions, against 17% with a daily reset.
  - A daily limit, as in FTMO's rules (https://ftmo.com/en/trading-objectives/), can be added as an extra layer.
- **Level: two tiers.** Halve the allocation at 5% and stop at 10%. Multi-manager funds are reported to halve capital at 5% and dismiss at 7.5% (https://www.hedgeweek.com/millennium-posts-rare-monthly-loss-amid-index-rebalancing-trades/; secondary reporting, and the reference point is not stated).
- **Reference point:** the trailing high-water mark, because the label and B2 assume it. Run a static reference from starting capital (as in FTMO's 2-Step) and 15%/20% levels as sensitivities.
- **After a breach:** flatten at the breach minute, renew with a fresh allocation, and report the first breach per episode.
- **Cost of these variants:**
  - Everything except renewal is post-processing of the same paths.
  - Renewal changes the book, so it needs the cheap per-cell float replays.
  - Episode length (day, week, month or full trace) is post-processing too, so several can be reported.
- **Industry practice:** this follows the standard pattern of an event-sourced ledger with vectorised marks, reconciled against an exact ledger.

**Plan.**
- **By the midterm:**
  - No full-scale run.
  - Report the pilot results, the verified identity, the measured scale, the cost table and this design.
  - If time allows, add the month-clip and long-span queries (under 30 minutes each).
  - Stretch goal: run the float engine against the golden runs.
- **After the midterm:**
  - Week 1: engine, golden runs, tests, study profile, and source extraction rewritten without the O(N²) loops.
  - Week 2: the full run (about a day), the cross-check and the decision rows.
  - Week 3: models and system evaluation.

### 4. Recommended design
- **Engine:** a float64 replay of each account's full trace, with Decimal kept as the reference.
- **Outputs:** the segment table, per-decision rows and float32 minute paths.
- **Allocations:** every cell replayed exactly, continuing past rejections, with allocations set from trailing information.
- **Mandate:** the monthly-reset rule above.
- **Sharding:** three balanced account shards.

**Cost:** about 150–450 core-hours, roughly a day of wall-clock.

**What changes:**
- Claims cover all 2.42M increases at meaningful leverage.
- Censoring is exact to the minute.
- Intervals are clustered by account.
- The pilot stays labelled as a pilot.

### 5. Required before a full run
1. Open minutes with month clipping, and per-account cost weights.
2. A long-span and dust audit.
3. All 2,220 golden runs pass.
4. The property suite passes, with near-ties counted.
5. The census and conservation check passes.
6. Shard-count invariance holds on a 5% sample.
7. Throughput, memory use and NFS write rate measured on one shard.
8. The 1% Decimal cross-check after the run.

**Unverified:** DANA node sizes; NFS throughput and quota; the number of reductions; and the 4× laptop-to-DANA speed factor, which rests on a single comparison.
