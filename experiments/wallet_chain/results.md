# Wallet-level harm across episodes, and the capital re-declaration

Development period only (episodes starting 1 July to 31 December 2024; 53,701 episodes, 29,672 traders).
No 2025+ data was read. All numbers below come from the scripts in this folder; the generated tables are in
`chain_tables.md` and `controls_tables.md`, the full numbers in `chain_results.json` and `controls_results.json`.

## 1. Question

The system ladder judges each episode on its own: the 10% running-peak mandate, the stop at the line and the
lock until the episode's recorded end. A trader's harm is the sum over their episodes. Two questions:

1. **How much harm lives across episodes?** Once the per-episode stop is in place, how much of a trader's
   half-year loss, and of the tail across traders, comes from accumulation over several episodes, from
   re-entry after a blow-up, and from the capital convention that declares a trader richer after a bad episode?
2. **Does a cross-episode rule remove it beyond the per-episode stop?** The rules tested: cap the re-declared
   capital, cool-offs after a blow-up, and a rolling 30-day wallet loss budget. Each is compared with the stop
   alone and with matched-chance controls.

## 2. Answer in brief

- **A large share of harm lives across episodes.** With the stop and lock in place:
  - 76% of USD loss falls in a trader's second or later development episode;
  - 55% falls in episodes after the trader's first blow-up, and 44% in episodes that start within 30 days of one;
  - traders with two or more episodes are 23% of traders but carry 88% of USD loss and make up 96% of the
    top 5% of traders by loss in capital units;
  - 25% of the trader-level CVaR95 in capital units (33% in USD) is accumulation beyond each trader's single
    worst episode.

  The stop moves the tail from single blow-ups to accumulation. Without the stop, accumulation is only 12% of
  the CVaR95 in capital units.
- **Cross-episode rules lower wallet-level loss beyond the stop, but mostly because there is less trading.**
  - The 72-hour and 7-day cool-offs cut the CVaR95 of trader loss (× median capital) by 11% and 18%.
  - The 30-day budget with β = 0.1 cuts it by 9%.
  - The intervals exclude zero for all three.
  - Blocking the same number of the same traders' later episodes at random gives most of the same
    reduction. The timed rules keep at most about a fifth of their effect over that control (between nothing and
    20%, by metric).
    - On USD loss and on mean loss the retained part is not detectable (7-day cool-off, CVaR95 USD: rule
      minus chance +42 [−832, +1,101]); for the β = 0.1 budget, random blocking is even better in USD.
    - It is detectable only on the winsorised capital-unit tail and on the serial heavy-loss share.

    So the timing after a blow-up adds little. Who the rule picks carries the information: the rules do beat
    random blocking spread over all traders.
  - The 24-hour cool-off does nothing, by construction of the episode definition (§6.3). The β = 0.25 budget
    almost never fires.
- **The capital re-declaration cap (c) is the best cross-episode change here, and part of its effect is
  selected.**
  - It cuts CVaR95 × median capital by 24% [18%, 33%] and CVaR95 USD by 19% [12%, 25%].
  - It blocks no episodes and does not lower net PnL (+0.0021 × capital [+0.0010, +0.0037] against b).
  - About a third of its effect in capital units (a sixth in USD) is beyond capping the same traders' episodes
    at random.
  - Its cost: more episodes reach the now-lower line (19.2% against 14.9%), and orders cut rise from 23.5% to
    32.2%, through the lock.
- **Everything above depends on the capital unit.** If a trader's *largest* declared capital is taken as the
  bankroll, the per-episode stop already leaves a small tail (CVaR95 0.116 × largest capital). The
  cross-episode rules then remove at most 8% of it (c + 7-day cool-off; the "no episode after the first blow-up"
  bound: 15%), and the cap is no longer selected.

  The cross-episode harm measured here is largely harm *relative to the trader's usual size*. Its size is a
  statement about the capital convention as much as about traders.

## 3. Data, engine and code

- Episodes: `cf/episodes/episodes-*.pkl` (107 shards). Each trader's episodes are all in one shard (checked:
  0 traders split). Prices: Binance BTCUSDT/ETHUSDT minute klines and funding, loaded with
  `MinutePrices([btc, eth], funding, 2024-06-29, 2025-01-02)`.
- Engine: `scripts/pretrade/fast_replay.Replay` with `accounts.EXCHANGE` (initial 1%, maintenance 0.5%),
  fee 5 bp, funding, GMX liquidations replayed as full closes, reductions take their recorded fraction of what
  is held. `system.Policy()` is the stop and lock. One engine variant is subclassed in `replay_arms.py`
  (`EventCool`, §5). The engine file gained an additive counter (`liquidated_notional`) during this work. It
  changes no accounting: re-running every script after the change gave tables byte-identical to the earlier run.
- Trader ids are the integer ids of the anonymised tables (rank of the address among development accounts).
  They join exactly to `dev_episodes` (capital, reached and loss identical on all 53,701 episodes). No wallet
  address is written to this folder.
- Weights: trader-level results weight every trader equally (29,672 traders). Episode-level rates (reached,
  orders cut, episodes blocked) weight each episode min(1, 10/n), n being the trader's number of development
  episodes, as in the system ladder.
- Intervals: 200 bootstrap draws that resample whole traders, shared by every arm (paired). Percentile
  intervals of the statistic, or of the paired difference arm − b.

## 4. Definitions (exact)

**Chain.** A trader's development episodes, sorted by start time. Episodes of one trader never overlap except
for 33 one-minute overlaps; each episode is replayed as its own account, so the order only matters to the rules.

**Per episode, under an arm.**
- pnl = final equity − the declared capital used in that arm (USD).
- loss = max(0, −pnl).
- **Blow-up**: the replay reached the line (`first_breach_ms` set, under the arm's capital), or a recorded GMX
  liquidation was replayed on a leg the arm still held (`liquidations > 0`).
- **Heavy loss**: loss ≥ 10% of the episode's *recorded* declared capital, or a replayed GMX liquidation. This is
  arm-invariant: unlike the line, it does not move when (c) lowers the capital.
- A **blocked** episode holds nothing. pnl = loss = 0, it is never a blow-up, and every increase order in it
  counts as cut.

**Per trader.**
- **Total loss** = the sum of episode losses over the half-year (gains do not offset; net PnL is reported
  separately).
- **Worst 30-day loss** = the largest sum of episode losses booked at episode end in any window (t − 30 d, t].
- **Serial blow-up** = two or more blow-up episodes whose starts are at most 30 days apart. **Serial heavy loss**
  is the same with heavy-loss episodes.
- **Capital units**: divide by the trader's median *recorded* declared capital over their development episodes.
  The same normaliser is used in every arm, including (c).

**Across traders.** Mean, and **CVaR95** = the mean of the worst 5% of traders (1,483.6 traders, fractional
boundary).

**Orders cut** = Σ w × cut increase orders / Σ w × increase orders, with episode weights w. Under the stop, the
lock's refusals count as cut. This is the ladder's definition (b reproduces 23.5%).

## 5. Arms

All arms except (a) use the per-episode stop and lock (`Policy()`).

| Arm | Rule |
|---|---|
| a | As traded: no control. |
| b | Stop and lock with the recorded declared capital (the current system). |
| c | As (b), but an episode's declared capital may not exceed the capital of the trader's previous development episode **when that episode reached the line or ended with a USD loss**. The previous episode is taken *under (c)*: its capped capital and its capped replay's outcome, so the cap chains. Capped episodes are re-replayed at the capped capital, which moves the line and the margin checks. |
| c′ | (sensitivity) As (c), but the cap applies only after an episode that reached the line. |
| d 24h / 72h / 7d | As (b), but after an admitted episode that blew up, every increase is refused in episodes that **start within 24 h / 72 h / 7 days after its recorded end** (the whole episode is blocked). Blocked episodes never trigger. |
| e β | As (b), but an episode is refused when the **sum of losses of admitted episodes that ended in the trailing 30 days** exceeds β × the median recorded capital of the trader's episodes started so far (causal, including the current one), β ∈ {0.1, 0.25}. The check runs at episode start. Losses are booked at episode end. The trader is refused until old losses leave the window. |
| c + d 7d | (extension) (c) and the 7-day cool-off together. The trigger is a blow-up under (c). The cap looks at the last admitted episode. |
| d* 24h / 72h / 7d | (extension, engine subclass `EventCool`) A cool-off **timed from the blow-up event**: after the stop fires (first breach) or a GMX liquidation is replayed on a held leg at time t, every increase before t + X is refused, both in the rest of that episode and in later episodes (partial episodes possible). |
| bound | (reference) No episode at all after the trader's first blow-up. This is the most a rule that blocks whole episodes after a blow-up can remove. |

Arms d, e and bound need no new replay. An admitted episode replays exactly as under (b), because each
episode is its own account, and a blocked one holds nothing. They are built from the (b) rows in `chain.py`.
Arms a, b, c, c′, c + d and d* are replayed in `replay_arms.py`.

**Matched-chance controls** (`controls.py`, `chance_cap_replay.py`). These ask whether a rule picks harmful
episodes or just removes trading.

- **Within traders**: block the same number of each trader's own non-first episodes as the rule did, drawn at
  random (50 seeds). This holds fixed *who* is blocked and *how much*, and randomises *when*. It uses
  hindsight about which traders the rule touches, so it is an attribution control, not a rule.
- **Global**: block the same total number of non-first episodes, drawn at random across all traders (50 seeds).
- **For (c)**: the same capped/recorded ratios applied to random non-first episodes, within traders or
  globally, and re-replayed at the reduced capital (10 seeds each, 202,900 replays).

The rule-minus-chance intervals average the chance arm over seeds inside each trader-bootstrap draw.

## 6. Assumptions

1. **A blocked episode is gone.** The trader does not trade elsewhere (another venue, another wallet), does not
   wait and come back bigger, and does not change behaviour because of the rule. Refused orders vanish, as
   everywhere in the replay.
2. **Losses only.** The harm metric counts losses only, so removing any episode can only lower it. Net PnL and
   gains forgone are reported next to it. In H2 2024 (BTC +50%), the gains forgone are partly price direction.
3. **The 24-hour cool-off is empty by construction.** An episode ends one minute after the book goes flat, but
   only once the trader has stayed flat with no order for 24 hours. A re-entry within 24 hours of going flat is
   part of the same episode, and after a line reach the lock already refuses it. Only 817 of 24,029 consecutive
   pairs (3.4%) start within 24 h of the previous end, mostly after 30-day idle endings or within a minute of
   one. 41.5% start within 72 h, 63.9% within 7 days and 88.6% within 30 days.
4. **The rules use only what is known at the time.** An episode's end and outcome are known before the next
   episode starts. The budget's capital basis is a running median. The spec's full-period median is a
   sensitivity in §8.5.
5. **The chain starts cold on 1 July 2024.** Earlier episodes (H1 2024 and before) are not used, so a trader's
   first development episode is never capped or blocked. In deployment, earlier history would trigger some
   rules sooner. Development episodes that run past 31 December 2024 were excluded upstream, so chains are cut
   at the end of the year.
6. **Declared capital is the pipeline's assumption** (median peak position of episodes that ended in the
   previous 30 days, else the first order's notional), not a wallet balance. (c) changes it; nothing else does.

## 7. Sanity checks

| Check | Expected | Reproduced |
|---|---|---|
| As traded: reached / mean depth past line / p99 max drawdown | 14.93% / 2.72% / 82.2% | 14.93% / 2.72% / 82.2% |
| Stop + lock: reached / depth / p99 / orders cut | 14.93% / 0.10% / 12.0% / 23.5% | 14.93% / 0.10% / 12.0% / 23.5% |
| As-traded total USD loss (§5.1 of the briefing) | $53.9M | $53.89M |
| Per episode against `dev_policies` (as_traded and stop), 3 smoke shards, 1,312 episodes | identical | reached, max drawdown, return, cut orders identical (max abs diff 0) |
| Per episode against `dev_episodes`, all 53,701 | identical | capital, reached, loss_usd identical |
| Replay increase count = fill-eligible increase items | — | 99.3% of episodes (stop); the rest have items outside the episode window |
| d* with no event and no carried cool-off = (b) (3 smoke shards) | identical | identical on every first episode without a liquidation |

## 8. Results

### 8.1 How much harm lives across episodes

| Measure | a: as traded | b: stop + lock |
|---|---|---|
| Traders with 2+ development episodes | 22.8% | 22.8% |
| Share of USD loss from traders with 2+ episodes | 83.6% | 87.7% |
| Share of USD loss in a trader's 2nd or later development episode | 70.2% | 75.7% |
| Share of USD loss outside each trader's single worst episode | 24.9% | 32.5% |
| Same, among the top 5% of traders by loss in USD | 25.2% | 33.3% |
| Same, among the top 5% of traders by loss in × median capital | 13.4% | 29.0% |
| Top 5% by loss × capital: share with 2+ episodes | 69.7% | 96.4% |
| Top 5% by loss × capital: median episodes per trader | 3 | 6 |
| CVaR95 trader loss, × capital: all episodes | 0.626 | 0.310 |
| CVaR95 trader loss, × capital: worst episode only | 0.552 | 0.233 |
| CVaR95 trader loss, USD: all episodes | 34,557 | 22,775 |
| CVaR95 trader loss, USD: worst episode only | 25,915 | 15,259 |
| Mean trader loss, × capital: all episodes | 0.0459 | 0.0284 |
| Mean trader loss, × capital: worst episode only | 0.0394 | 0.0226 |
| Traders with any blow-up | 29.2% | 29.2% |
| Serial blow-up share (all traders) | 6.5% | 6.5% |
| Serial blow-up share (traders with 2+ episodes) | 28.5% | 28.5% |
| Serial heavy-loss share (all traders) | 5.0% | 4.0% |
| USD loss in episodes whose capital was re-declared higher after a reach or a loss | 25.7% | 28.1% |
| Episodes whose capital was re-declared higher after a reach or a loss | 13.8% | 13.8% |
| USD loss (episodes) starting within 24 h after the end of an earlier blow-up | 0.1% (0.1%) | 0.1% (0.1%) |
| … within 72 h | 14.1% (5.9%) | 15.1% (5.9%) |
| … within 7 days | 23.1% (10.8%) | 25.5% (10.8%) |
| … within 30 days | 39.8% (20.4%) | 43.6% (20.4%) |
| … any time after | 49.8% (26.8%) | 54.6% (26.8%) |

Serial blow-up shares are identical in (a) and (b). This is not a coincidence: the stop fires exactly at the
first line reach, so it never changes *whether* an episode blows up, only how deep.

### 8.2 Arms: trader-level outcomes (all 29,672 traders, trader-equal; 95% trader-bootstrap intervals)

| Arm | Mean trader loss, USD | CVaR95 trader loss, USD | Mean loss, × median capital | CVaR95 loss, × median capital | CVaR95 worst 30-day loss, × median capital | Serial blow-up share | Serial heavy-loss share | Total loss, $M | Net PnL, $M | Mean net PnL, × median capital |
|---|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 1,816 [1,562, 2,081] | 34,557 [29,517, 39,775] | 0.0459 [0.0415, 0.0499] | 0.626 [0.545, 0.705] | 0.580 [0.502, 0.656] | 6.52% [6.26%, 6.80%] | 5.01% [4.80%, 5.26%] | 53.89 | 1.82 | +0.0067 |
| b: stop + lock (recorded capital) | 1,209 [1,044, 1,392] | 22,775 [19,501, 26,503] | 0.0284 [0.0255, 0.0317] | 0.310 [0.252, 0.376] | 0.264 [0.207, 0.330] | 6.52% [6.26%, 6.80%] | 4.05% [3.84%, 4.29%] | 35.89 | -0.05 | -0.0033 |
| c: stop + capital cap after a reach or a loss | 989 [873, 1,150] | 18,534 [16,286, 21,770] | 0.0237 [0.0211, 0.0268] | 0.236 [0.186, 0.292] | 0.197 [0.149, 0.251] | 7.71% [7.40%, 8.03%] | 3.53% [3.32%, 3.76%] | 29.36 | 1.18 | -0.0012 |
| c′: stop + capital cap after a reach only | 1,007 [889, 1,155] | 18,860 [16,520, 21,791] | 0.0247 [0.0221, 0.0278] | 0.249 [0.199, 0.304] | 0.208 [0.158, 0.262] | 7.44% [7.14%, 7.74%] | 3.67% [3.46%, 3.91%] | 29.89 | 2.50 | -0.0016 |
| d: stop + cool-off 24h after a blow-up | 1,209 [1,043, 1,391] | 22,764 [19,501, 26,483] | 0.0283 [0.0255, 0.0316] | 0.309 [0.252, 0.376] | 0.263 [0.207, 0.329] | 6.51% [6.26%, 6.79%] | 4.05% [3.84%, 4.29%] | 35.86 | -0.04 | -0.0032 |
| d: stop + cool-off 72h after a blow-up | 1,054 [914, 1,242] | 19,804 [17,121, 23,500] | 0.0261 [0.0232, 0.0293] | 0.277 [0.220, 0.343] | 0.239 [0.183, 0.304] | 5.35% [5.12%, 5.60%] | 3.27% [3.09%, 3.49%] | 31.27 | 2.07 | -0.0023 |
| d: stop + cool-off 7d after a blow-up | 971 [847, 1,127] | 18,238 [15,792, 21,346] | 0.0244 [0.0215, 0.0277] | 0.254 [0.196, 0.320] | 0.221 [0.166, 0.287] | 4.18% [3.98%, 4.41%] | 2.54% [2.37%, 2.74%] | 28.81 | 1.22 | -0.0016 |
| e: stop + 30-day loss budget β=0.1 | 1,147 [993, 1,312] | 21,552 [18,538, 24,944] | 0.0270 [0.0240, 0.0302] | 0.283 [0.225, 0.348] | 0.243 [0.185, 0.308] | 6.24% [6.01%, 6.52%] | 3.83% [3.62%, 4.06%] | 34.02 | 0.33 | -0.0028 |
| e: stop + 30-day loss budget β=0.25 | 1,196 [1,039, 1,366] | 22,502 [19,451, 25,991] | 0.0282 [0.0253, 0.0315] | 0.305 [0.249, 0.373] | 0.260 [0.203, 0.327] | 6.51% [6.26%, 6.79%] | 4.04% [3.84%, 4.29%] | 35.48 | 0.01 | -0.0033 |
| c + d: capital cap after a reach or a loss + cool-off 7d | 812 [726, 927] | 15,172 [13,478, 17,450] | 0.0213 [0.0188, 0.0243] | 0.208 [0.159, 0.262] | 0.182 [0.133, 0.234] | 4.98% [4.76%, 5.23%] | 2.15% [2.00%, 2.33%] | 24.08 | 2.40 | -0.0024 |
| d*: stop + event-timed cool-off 24h (extension) | 1,193 [1,013, 1,370] | 22,514 [18,997, 26,114] | 0.0277 [0.0247, 0.0310] | 0.302 [0.242, 0.367] | 0.258 [0.200, 0.322] | 6.52% [6.26%, 6.80%] | 4.05% [3.84%, 4.29%] | 35.41 | -0.16 | -0.0028 |
| d*: stop + event-timed cool-off 72h (extension) | 1,176 [1,000, 1,361] | 22,207 [18,686, 25,891] | 0.0272 [0.0242, 0.0304] | 0.296 [0.239, 0.363] | 0.255 [0.199, 0.320] | 6.15% [5.90%, 6.44%] | 3.70% [3.51%, 3.92%] | 34.90 | -0.19 | -0.0025 |
| d*: stop + event-timed cool-off 7d (extension) | 1,097 [954, 1,284] | 20,706 [17,808, 24,499] | 0.0259 [0.0228, 0.0292] | 0.279 [0.219, 0.345] | 0.242 [0.183, 0.308] | 5.38% [5.12%, 5.66%] | 3.06% [2.88%, 3.28%] | 32.55 | -0.54 | -0.0021 |
| bound: stop + no episode after the first blow-up | 549 [489, 626] | 10,285 [9,098, 11,824] | 0.0175 [0.0151, 0.0205] | 0.173 [0.126, 0.228] | 0.170 [0.123, 0.225] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 16.28 | -0.02 | -0.0015 |

Under (c) and c′ the serial *blow-up* share rises. The capped capital puts the line closer, so more episodes
reach it: the event is the same in USD but counts as a blow-up. Use the serial *heavy-loss* share, which is
arm-invariant, to compare (c) with the others.

### 8.3 Interference (episode weights cap each trader at 10)

| Arm | Episodes blocked (count) | Episodes blocked (weighted) | Traders with a blocked episode | Episodes with capital capped | Orders cut (weighted) | Reached the line (weighted) | Blow-up rate (weighted) | Heavy-loss rate (weighted) | ΔCVaR95 × capital per point of orders cut |
|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 0 | 0.00% | 0.00% | 0 | 0.00% | 14.93% | 28.09% | 20.80% | |
| b: stop + lock (recorded capital) | 0 | 0.00% | 0.00% | 0 | 23.53% | 14.93% | 28.09% | 15.96% | |
| c: capital cap after a reach or a loss | 0 | 0.00% | 0.00% | 10,145 | 32.22% | 19.22% | 30.81% | 14.33% | −0.0086 |
| c′: capital cap after a reach only | 0 | 0.00% | 0.00% | 4,365 | 29.98% | 17.94% | 30.06% | 14.87% | −0.0095 |
| d: cool-off 24h | 30 | 0.05% | 0.10% | 0 | 23.59% | 14.91% | 28.07% | 15.95% | |
| d: cool-off 72h | 2,683 | 4.59% | 5.94% | 0 | 32.50% | 14.27% | 25.72% | 14.09% | −0.0037 |
| d: cool-off 7d | 4,732 | 8.12% | 8.36% | 0 | 38.01% | 13.75% | 23.95% | 12.69% | −0.0039 |
| e: 30-day loss budget β=0.1 | 1,271 | 1.95% | 2.06% | 0 | 26.46% | 14.59% | 27.35% | 15.47% | −0.0091 |
| e: 30-day loss budget β=0.25 | 133 | 0.17% | 0.26% | 0 | 24.03% | 14.90% | 28.04% | 15.92% | −0.0093 |
| c + d 7d | 5,279 | 9.06% | 8.77% | 6,954 | 43.57% | 16.15% | 25.33% | 11.56% | −0.0051 |
| d* 24h (event-timed) | 0 | 0.00% | 0.00% | 0 | 30.47% | 14.44% | 28.09% | 15.96% | −0.0012 |
| d* 72h (event-timed) | 938 | 1.58% | 2.48% | 0 | 34.28% | 14.16% | 27.21% | 15.17% | −0.0013 |
| d* 7d (event-timed) | 2,742 | 4.57% | 5.38% | 0 | 39.23% | 13.77% | 25.67% | 13.85% | −0.0020 |
| bound | 14,401 | 24.42% | 12.65% | 0 | 58.13% | 10.85% | 16.97% | 8.00% | −0.0039 |

Under (b), (c) and the d* arms, orders cut include the lock's refusals after a stop.

### 8.4 Paired differences against b (arm minus b; 95% trader-bootstrap intervals)

All traders:

| Arm | Δ mean loss, USD | Δ CVaR95 loss, USD | CVaR95 USD, relative | Δ mean loss, × capital | Δ CVaR95 loss, × capital | CVaR95 × capital, relative | Δ CVaR95 worst 30-day, × capital | Δ serial blow-up share | Δ serial heavy-loss share | Δ mean net PnL, × capital |
|---|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 607 [462, 779] | 11,782 [8,884, 15,220] | +52% [+38%, +67%] | 0.0175 [0.0149, 0.0196] | 0.316 [0.263, 0.357] | +102% [+79%, +126%] | 0.315 [0.265, 0.358] | +0.00% [+0.00%, +0.00%] | +0.96% [+0.85%, +1.07%] | 0.0100 [-0.0010, 0.0268] |
| c: capital cap after a reach or a loss | -220 [-315, -139] | -4,241 [-6,136, -2,607] | -19% [-25%, -12%] | -0.0047 [-0.0064, -0.0037] | -0.074 [-0.107, -0.054] | -24% [-33%, -18%] | -0.067 [-0.101, -0.047] | +1.20% [+1.08%, +1.31%] | -0.52% [-0.60%, -0.45%] | 0.0021 [0.0010, 0.0037] |
| c′: capital cap after a reach only | -202 [-288, -121] | -3,916 [-5,619, -2,315] | -17% [-23%, -11%] | -0.0037 [-0.0054, -0.0027] | -0.061 [-0.095, -0.040] | -20% [-28%, -13%] | -0.057 [-0.091, -0.036] | +0.93% [+0.83%, +1.02%] | -0.38% [-0.44%, -0.30%] | 0.0017 [0.0006, 0.0033] |
| d: cool-off 24h | -1 [-2, -0] | -12 [-38, -0] | -0% [-0%, -0%] | -0.0001 [-0.0002, -0.0000] | -0.001 [-0.004, -0.000] | -0% [-1%, -0%] | -0.001 [-0.004, 0.000] | -0.01% [-0.02%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0000 [-0.0000, 0.0002] |
| d: cool-off 72h | -156 [-227, -98] | -2,972 [-4,397, -1,815] | -13% [-18%, -9%] | -0.0023 [-0.0028, -0.0019] | -0.033 [-0.042, -0.026] | -11% [-15%, -8%] | -0.026 [-0.035, -0.020] | -1.17% [-1.31%, -1.04%] | -0.78% [-0.88%, -0.68%] | 0.0010 [0.0005, 0.0016] |
| d: cool-off 7d | -238 [-307, -172] | -4,538 [-5,928, -3,228] | -20% [-24%, -15%] | -0.0040 [-0.0047, -0.0035] | -0.056 [-0.070, -0.047] | -18% [-24%, -14%] | -0.043 [-0.056, -0.034] | -2.34% [-2.52%, -2.15%] | -1.51% [-1.63%, -1.36%] | 0.0017 [0.0011, 0.0025] |
| e: 30-day loss budget β=0.1 | -63 [-96, -40] | -1,223 [-1,885, -762] | -5% [-8%, -4%] | -0.0014 [-0.0017, -0.0011] | -0.027 [-0.032, -0.022] | -9% [-11%, -7%] | -0.022 [-0.027, -0.017] | -0.27% [-0.34%, -0.21%] | -0.22% [-0.28%, -0.16%] | 0.0005 [0.0001, 0.0009] |
| e: 30-day loss budget β=0.25 | -14 [-35, -2] | -273 [-691, -32] | -1% [-3%, -0%] | -0.0002 [-0.0004, -0.0001] | -0.005 [-0.008, -0.002] | -1% [-3%, -1%] | -0.004 [-0.007, -0.002] | -0.01% [-0.02%, +0.00%] | -0.01% [-0.02%, +0.00%] | -0.0000 [-0.0004, 0.0002] |
| c + d 7d | -398 [-502, -296] | -7,603 [-9,696, -5,543] | -33% [-39%, -27%] | -0.0071 [-0.0089, -0.0060] | -0.102 [-0.137, -0.081] | -33% [-42%, -26%] | -0.083 [-0.117, -0.063] | -1.54% [-1.71%, -1.34%] | -1.90% [-2.03%, -1.75%] | 0.0009 [-0.0034, 0.0039] |
| d* 24h (event-timed) | -16 [-34, 6] | -262 [-621, 168] | -1% [-3%, +1%] | -0.0007 [-0.0009, -0.0006] | -0.008 [-0.011, -0.006] | -3% [-4%, -2%] | -0.006 [-0.009, -0.003] | +0.00% [+0.00%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0005 [0.0004, 0.0007] |
| d* 72h (event-timed) | -33 [-58, -0] | -568 [-1,052, 91] | -2% [-5%, +0%] | -0.0013 [-0.0015, -0.0010] | -0.014 [-0.018, -0.010] | -5% [-6%, -3%] | -0.009 [-0.013, -0.005] | -0.36% [-0.42%, -0.30%] | -0.35% [-0.41%, -0.28%] | 0.0008 [0.0005, 0.0011] |
| d* 7d (event-timed) | -113 [-170, -48] | -2,069 [-3,231, -789] | -9% [-13%, -4%] | -0.0025 [-0.0028, -0.0022] | -0.031 [-0.036, -0.025] | -10% [-13%, -7%] | -0.022 [-0.027, -0.017] | -1.14% [-1.26%, -1.01%] | -0.99% [-1.09%, -0.87%] | 0.0012 [0.0007, 0.0015] |
| bound | -661 [-808, -517] | -12,490 [-15,398, -9,668] | -55% [-61%, -47%] | -0.0109 [-0.0126, -0.0098] | -0.137 [-0.171, -0.115] | -44% [-54%, -37%] | -0.095 [-0.129, -0.074] | -6.52% [-6.80%, -6.26%] | -4.05% [-4.29%, -3.84%] | 0.0017 [-0.0027, 0.0049] |

Traders with two or more development episodes (6,780; the only traders a cross-episode rule can touch). The
full table with intervals is in `chain_tables.md`.

| Arm | Mean loss, × capital | CVaR95 loss, × capital | Δ CVaR95 × capital vs b [95% CI] | relative | Serial heavy-loss share |
|---|---|---|---|---|---|
| b | 0.0920 | 0.806 | | | 17.71% |
| c | 0.0714 | 0.560 | -0.246 [-0.386, -0.159] | -30% [-45%, -20%] | 15.43% |
| c′ | 0.0756 | 0.595 | -0.210 [-0.354, -0.120] | -26% [-40%, -15%] | 16.06% |
| d 72h | 0.0819 | 0.713 | -0.093 [-0.126, -0.066] | -12% [-18%, -8%] | 14.32% |
| d 7d | 0.0746 | 0.651 | -0.154 [-0.211, -0.115] | -19% [-29%, -13%] | 11.11% |
| e β=0.1 | 0.0859 | 0.726 | -0.080 [-0.097, -0.058] | -10% [-15%, -6%] | 16.77% |
| c + d 7d | 0.0610 | 0.505 | -0.301 [-0.450, -0.216] | -37% [-54%, -26%] | 9.41% |
| bound | 0.0441 | 0.418 | -0.388 [-0.529, -0.298] | -48% [-65%, -37%] | 0.00% |

### 8.5 Rule against matched chance (stop in every arm)

"Selected" = (rule − chance) / (rule − b): the part of the rule's effect that a random choice of the same
number of episodes (or the same capital cuts) does not give. Intervals are for rule − chance. Full tables,
including the winsorised and largest-capital metrics, are in `controls_tables.md`.

| Arm | Control | CVaR95 × capital: rule − b | chance − b | rule − chance [95% CI] | selected | CVaR95 USD: rule − chance [95% CI] | selected | Mean × capital: rule − chance [95% CI] | Orders cut: rule / chance | Net PnL $M: rule / chance |
|---|---|---|---|---|---|---|---|---|---|---|
| d 72h | within traders | −0.0335 | −0.0320 | −0.0015 [−0.0116, +0.0126] | 4% | −162 [−1,250, +680] | 5% | +0.0000 [−0.0005, +0.0007] | 32.5% / 32.0% | 2.07 / 1.55 |
| d 72h | global | −0.0335 | −0.0262 | −0.0073 [−0.0185, +0.0047] | 22% | −1,047 [−2,263, −59] | 35% | −0.0003 [−0.0009, +0.0003] | 32.5% / 28.8% | 2.07 / 0.24 |
| d 7d | within traders | −0.0564 | −0.0505 | −0.0059 [−0.0173, +0.0078] | 11% | +42 [−832, +1,101] | −1% | −0.0002 [−0.0007, +0.0005] | 38.0% / 37.1% | 1.22 / 1.78 |
| d 7d | global | −0.0564 | −0.0439 | −0.0125 [−0.0265, +0.0019] | 22% | −1,161 [−2,088, −57] | 26% | −0.0006 [−0.0013, +0.0001] | 38.0% / 32.8% | 1.22 / 0.52 |
| e β=0.1 | within traders | −0.0268 | −0.0240 | −0.0027 [−0.0050, −0.0001] | 10% | +390 [+96, +748] | −32% | +0.0000 [−0.0001, +0.0002] | 26.5% / 26.2% | 0.33 / 0.84 |
| e β=0.1 | global | −0.0268 | −0.0130 | −0.0137 [−0.0202, −0.0061] | 51% | −340 [−889, +13] | 28% | −0.0004 [−0.0008, −0.0000] | 26.5% / 26.0% | 0.33 / 0.09 |
| bound | within traders | −0.1366 | −0.1265 | −0.0101 [−0.0147, −0.0061] | 7% | +451 [−71, +1,110] | −4% | −0.0002 [−0.0005, −0.0000] | 58.1% / 58.3% | −0.02 / 1.31 |
| bound | global | −0.1366 | −0.1307 | −0.0059 [−0.0359, +0.0278] | 4% | −2,266 [−3,612, −767] | 18% | −0.0003 [−0.0019, +0.0014] | 58.1% / 51.8% | −0.02 / 1.57 |
| c (cap) | within traders | −0.0745 | −0.0503 | −0.0241 [−0.0376, −0.0127] | 32% | −692 [−1,529, −50] | 16% | −0.0011 [−0.0018, −0.0005] | 32.2% / 31.7% | 1.18 / 1.01 |
| c (cap) | global | −0.0745 | −0.0341 | −0.0403 [−0.0676, −0.0175] | 54% | −1,720 [−3,085, −340] | 41% | −0.0021 [−0.0035, −0.0009] | 32.2% / 28.3% | 1.18 / −0.81 |

Two metrics not in the table:

- **CVaR95 × median capital, winsorised at 2.** The within-trader selected part is detectable but small:
  - d 72h: −0.0066 [−0.0120, −0.0022], 20%;
  - d 7d: −0.0103 [−0.0166, −0.0053], 19%;
  - e β=0.1: −0.0027 [−0.0050, −0.0000], 10%;
  - bound: −0.0084 [−0.0114, −0.0057], 7%;
  - c: −0.0161 [−0.0213, −0.0106], 29%.
- **Serial heavy-loss share, 7-day cool-off.** 8% is selected within traders (−0.12 pp [−0.18, −0.05]) and 56%
  globally (−0.84 pp).

Against within-trader chance, the cap's mean net PnL is +0.0017 × capital [+0.0001, +0.0043] better than random
capping, and +0.0026 [+0.0002, +0.0059] better against global chance.

### 8.6 Robustness of the capital unit

The median-capital ratio is heavy-tailed. When a trader's declared capital moves a lot between episodes, one
episode can lose many times their median capital. Under b, the top 1% of traders hold 57% of the mass inside the
CVaR95 tail (largest values 34.4, 30.5 and 16.7 × median capital).

| Arm | Median capital, winsorised at 2×: CVaR95 | Δ vs b | relative | Largest recorded capital: CVaR95 | Δ vs b | relative | Median capital, without the 10 most extreme traders: CVaR95 | Δ vs b | relative |
|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 0.525 | +0.277 [+0.258, +0.300] | +112% [+102%, +122%] | 0.340 | +0.224 [+0.209, +0.240] | +194% [+181%, +207%] | 0.540 | +0.305 [+0.274, +0.331] | +130% [+116%, +141%] |
| b: stop + lock | 0.247 | | | 0.116 | | | 0.235 | | |
| c | 0.191 | -0.056 [-0.066, -0.047] | -23% [-26%, -20%] | 0.111 | -0.005 [-0.006, -0.004] | -4% [-5%, -3%] | 0.184 | -0.051 [-0.058, -0.043] | -22% [-24%, -19%] |
| c′ | 0.204 | -0.044 [-0.053, -0.034] | -18% [-21%, -14%] | 0.113 | -0.003 [-0.004, -0.002] | -3% [-3%, -2%] | 0.196 | -0.039 [-0.047, -0.030] | -17% [-20%, -13%] |
| d 24h | 0.246 | -0.001 [-0.004, -0.000] | -1% [-2%, -0%] | 0.116 | -0.000 [-0.000, +0.000] | -0% [-0%, +0%] | 0.234 | -0.001 [-0.004, -0.000] | -1% [-2%, -0%] |
| d 72h | 0.215 | -0.033 [-0.040, -0.026] | -13% [-16%, -11%] | 0.112 | -0.004 [-0.005, -0.003] | -3% [-4%, -3%] | 0.204 | -0.031 [-0.038, -0.025] | -13% [-16%, -11%] |
| d 7d | 0.195 | -0.053 [-0.062, -0.045] | -21% [-24%, -19%] | 0.109 | -0.007 [-0.008, -0.006] | -6% [-7%, -5%] | 0.184 | -0.051 [-0.058, -0.043] | -22% [-24%, -19%] |
| e β=0.1 | 0.221 | -0.027 [-0.032, -0.021] | -11% [-13%, -9%] | 0.111 | -0.005 [-0.005, -0.004] | -4% [-5%, -3%] | 0.208 | -0.027 [-0.032, -0.022] | -11% [-13%, -9%] |
| e β=0.25 | 0.243 | -0.005 [-0.008, -0.002] | -2% [-3%, -1%] | 0.115 | -0.000 [-0.001, -0.000] | -0% [-1%, -0%] | 0.230 | -0.005 [-0.008, -0.002] | -2% [-3%, -1%] |
| c + d 7d | 0.164 | -0.084 [-0.093, -0.074] | -34% [-36%, -31%] | 0.106 | -0.010 [-0.011, -0.009] | -8% [-10%, -8%] | 0.157 | -0.078 [-0.087, -0.069] | -33% [-36%, -31%] |
| d* 7d | 0.217 | -0.031 [-0.036, -0.025] | -12% [-15%, -10%] | 0.111 | -0.004 [-0.005, -0.004] | -4% [-4%, -3%] | 0.204 | -0.031 [-0.036, -0.025] | -13% [-15%, -11%] |
| bound | 0.130 | -0.118 [-0.129, -0.105] | -48% [-50%, -45%] | 0.098 | -0.018 [-0.019, -0.016] | -15% [-17%, -14%] | 0.124 | -0.111 [-0.120, -0.100] | -47% [-49%, -44%] |

Winsorising, or dropping the 10 most extreme traders, keeps the relative effects (and narrows the intervals).
Dividing by the largest declared capital shrinks every cross-episode effect to a few percent. Against the
largest capital, the cap (c) no longer beats random capping: within traders, rule − chance is −0.0002
[−0.0005, +0.0002]; globally, random capping is better (+0.0015 [+0.0008, +0.0023]).

### 8.7 Wallet-budget sensitivity (all with the stop)

| Variant | Episodes blocked | Mean loss, × capital | CVaR95 loss, × capital | Δ CVaR95 vs b, × capital [95% CI] | Serial blow-up share | Orders cut | Net PnL, $M |
|---|---|---|---|---|---|---|---|
| β=0.1, gross trailing loss, causal median capital (main) | 1,271 | 0.0270 | 0.283 | -0.027 [-0.032, -0.022] | 6.24% | 26.46% | 0.33 |
| β=0.1, gross trailing loss, full median capital | 1,324 | 0.0269 | 0.279 | -0.031 [-0.038, -0.025] | 6.26% | 26.50% | 0.38 |
| β=0.1, net trailing loss, causal median capital | 948 | 0.0273 | 0.288 | -0.022 [-0.027, -0.018] | 6.32% | 25.73% | 0.02 |
| β=0.1, net trailing loss, full median capital | 1,014 | 0.0271 | 0.284 | -0.026 [-0.033, -0.021] | 6.33% | 25.99% | 0.44 |
| β=0.25, gross trailing loss, causal median capital (main) | 133 | 0.0282 | 0.305 | -0.005 [-0.008, -0.002] | 6.51% | 24.03% | 0.01 |
| β=0.25, gross trailing loss, full median capital | 184 | 0.0280 | 0.302 | -0.008 [-0.012, -0.004] | 6.49% | 24.09% | 0.24 |
| β=0.25, net trailing loss, causal median capital | 103 | 0.0282 | 0.306 | -0.004 [-0.008, -0.002] | 6.51% | 23.96% | 0.02 |
| β=0.25, net trailing loss, full median capital | 164 | 0.0281 | 0.303 | -0.007 [-0.012, -0.004] | 6.49% | 24.04% | 0.24 |

With the stop, one stopped episode at about median capital already loses about 10% of capital. So β = 0.1
amounts to "after a stop-out, wait until it is 30 days old", and β = 0.25 needs about three stop-outs inside 30
days, which is rare.

### 8.8 Where the cap binds, and what the blocking rules block

Episodes whose capital the cap lowered:

| Arm | Episodes | Traders | Median capped / recorded | Loss under b, $M | Loss under arm, $M | Net under b, $M | Net under arm, $M | Reached under b | Reached under arm | Losing under b | Losing under arm | Initial-margin rejections b / arm |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| c (cap_loss) | 10,145 | 4,078 | 0.42 | 13.86 | 7.33 | -2.82 | -1.59 | 12.8% | 35.9% | 64.4% | 67.6% | 46 / 723 |
| c′ (cap_reach) | 4,365 | 2,374 | 0.20 | 9.97 | 3.98 | -2.77 | -0.22 | 18.5% | 55.5% | 57.6% | 64.3% | 17 / 405 |

The cap is often severe: 5% of capped episodes are cut below 1.7% of their recorded capital. It then acts as a
near-immediate stop on an escalated episode. In 118 capped episodes under (c), every increase is refused by the
initial-margin check (an order above 100× the capped capital), so the cap partly acts as a block.

Blocked episodes, had they been admitted (outcomes under b, episode weights):

| Arm | Blocked episodes | Reached the line under b | Reached, admitted episodes | Blow-up under b | Losing under b | Loss avoided, $M | Gains forgone, $M | Net of blocked episodes under b, $M |
|---|---|---|---|---|---|---|---|---|
| d 72h | 2,683 | 14.4% | 15.0% | 51.6% | 62.3% | 4.62 | 2.50 | -2.12 |
| d 7d | 4,732 | 14.6% | 15.0% | 51.0% | 62.9% | 7.07 | 5.80 | -1.27 |
| e β=0.1 | 1,271 | 17.2% | 14.9% | 38.1% | 60.7% | 1.86 | 1.48 | -0.38 |
| e β=0.25 | 133 | 14.2% | 14.9% | 31.2% | 54.6% | 0.41 | 0.35 | -0.06 |
| c + d 7d | 5,279 | 14.5% | 15.0% | 48.4% | 61.7% | 7.59 | 6.43 | -1.16 |
| d* 72h (fully refused only) | 938 | 5.7% | 15.1% | 51.4% | 68.1% | 0.59 | 0.34 | -0.25 |
| d* 7d (fully refused only) | 2,742 | 7.3% | 15.3% | 49.5% | 68.1% | 2.06 | 1.48 | -0.57 |
| bound | 14,401 | 16.7% | 14.4% | 45.5% | 59.9% | 19.60 | 19.57 | -0.03 |

Episodes blocked by a cool-off reach the line no more often than admitted ones (14.6% against 15.0%). They
blow up more often (51%) because GMX liquidations recur for the same traders. They lose money more often than
not, but most of the loss avoided is offset by gains forgone (82% for the 7-day cool-off; all of it for the bound).

## 9. Caveats

1. **Blocking assumes the trader does not trade elsewhere.** A refused trader is assumed not to move to
   another venue or another wallet, not to wait out the cool-off and return larger, and not to change their
   orders. Wallets are not people, and a per-wallet cool-off or budget is easy to evade with a fresh address.
   Every blocking result is an upper bound on what the rule would remove from the *person's* harm.
2. **The harm metric counts losses only**, so any rule that removes trading lowers it mechanically. The matched
   controls exist for this reason. Gains forgone are large (§8.8), and in this +50% BTC half-year they partly
   reflect price direction.
3. **The capital unit decides the size of the effect** (§8.6). Declared capital is an assumption. The
   median-capital unit treats re-declared (escalated) capital as above the trader's means. The largest-capital
   unit treats it as real money. Neither is observed. The USD results need no unit, but whales dominate them.
4. **(c) changes the line, so "reached" and "blow-up" mean less under (c).** Use the heavy-loss and USD
   metrics. The cap's severity comes from the convention itself: a small earlier episode can cap a much larger
   later one.
5. **One half-year, one regime.** Development period only. No replication on validation (H1 2024), and nothing
   on the sealed period.
6. **The chain starts cold on 1 July 2024 and is cut at the end of 2024** (§6.5).
7. **CVaR95 across traders is heavy-tailed.** Trader-bootstrap percentile intervals (200 draws) may understate
   uncertainty in the tail. The paired differences and the winsorised version are more stable.
8. **The within-trader chance control uses hindsight** (which traders a rule touches, and how often). It
   attributes the effect; it is not a deployable rule. No deployable trader-level rule (for example, "after a
   first blow-up, halve all later sizes") was tested.
9. **Bots and humans are not separated.** Trader-equal weighting keeps very active wallets from dominating
   the means, but the tail in capital units is made of multi-episode traders (median 6 episodes).

## 10. What the result decides

1. **Harm across episodes is real and large, and the per-episode stop cannot touch it by construction.** With
   the stop in place:
   - a quarter of the trader-level tail in capital units (a third in USD) is accumulation beyond each trader's
     worst episode;
   - over half of all USD loss falls after a trader's first blow-up;
   - the tail of traders is almost entirely multi-episode traders.

   A risk team that judges one episode at a time leaves this alone.
2. **Cool-offs and wallet loss budgets remove some of it beyond the stop, but they are not a method.**
   - Their effect is mostly what removing the same amount of trading from the same traders at random gives.
     The timing after a blow-up adds at most about a fifth:
     - 4–11% of the raw capital-unit tail, with the interval including zero;
     - −1% to +5% in USD, not detectable;
     - 19–20% of the winsorised tail, detectable.
   - What they exploit is *who* blows up, which they beat global random blocking on.
   - They pay for it in forgone gains and in orders cut: the 7-day cool-off moves orders cut from 23.5% to 38%.
   - The 24-hour cool-off is empty under the current episode definition, and β = 0.25 almost never binds.
   - Do not present a cool-off as the cross-episode contribution.
3. **Fix the capital convention.** The convention re-declares a trader richer after a reach or a loss: 13.8%
   of episodes carry 28% of USD loss under the stop. Capping it (c) is the largest single cross-episode
   improvement here:
   - −24% CVaR95 × capital and −19% in USD, with no episode blocked and no net-PnL cost;
   - c + 7-day cool-off reaches −33%;
   - unlike the cool-offs, part of its effect is selected (it beats random capping of the same traders'
     episodes).

   It is an accounting rule of the mandate, not a learned component, and should be stated that way. Its size
   depends on the capital unit (§8.6). The cleaner next step is a carried wallet bankroll: the next episode's
   capital is the previous capital plus the previous PnL, capped at the recorded capital. That was not tested
   here.
4. **Kill criterion for any learned cross-episode component** (reflection memory, a "comes back bigger"
   predictor, a trader risk score). It must beat the within-trader chance control used here at matched orders
   cut, not just the stop alone. On this data, the timing rules beat it only on the winsorised capital-unit tail
   (by about a fifth of their effect), and not in USD or on mean loss.

## 11. Files and how to rerun

All scripts run with `python3 -B`, with 2 worker processes, from this folder.

| File | What it does |
|---|---|
| `ids.py` | Integer trader ids (the dev tables' ids). The address map is cached in the scratchpad, next to the raw shards. |
| `meta.py meta.parquet` | Episode metadata; checks that no trader is split across shards (about 3 s). |
| `replay_arms.py episode_arms.parquet [N]` | Replays a, b, c, c′, c + d 7d and d* (24h/72h/7d), one row per episode and arm (about 95 s; `N` = first N shards for a smoke test). |
| `chain.py` | Chains, builds d / e / bound and the sensitivities, trader metrics, bootstrap. Writes `chain_tables.md`, `chain_results.json`, `trader_outcomes.parquet` (about 7 s). |
| `chance_cap_replay.py` | Random capping control for (c): 10 seeds × 2 modes, 202,900 replays. Writes `chance_cap.parquet` (about 100 s). |
| `controls.py` | Matched-chance controls for d 72h, d 7d, e β=0.1, bound and c. Writes `controls_tables.md`, `controls_results.json` (about 2 min). |

Order: `meta.py`, `replay_arms.py`, `chain.py`, `chance_cap_replay.py`, `controls.py`.

## Verification (adversarial check, 22 October 2026)

An independent verifier re-read every script and the engine, re-ran the pipeline in part, and recomputed the headline numbers
with separate code. Development data only, at most 2 worker processes. The verifier's scripts and re-run outputs are in
`verify/`. No file outside this folder was changed, and no builder script was edited.

**Verdict: the numbers hold. There is no accounting, look-ahead, weighting or comparability bug, and no `_fixed.py` was
needed.** Four interpretive points below qualify the headline: F1 is a property of the control, F2–F4 are about what the
numbers mean.

### V.1 What was re-run and recomputed

| Check | Result |
|---|---|
| `replay_arms.py` on the first 12 shards (5,539 episodes × 8 arms = 44,312 rows) against `episode_arms.parquet` | every field identical (max abs diff 0) |
| `chance_cap_replay.py` on the first 12 shards (18,667 of the 202,900 replays) against `chance_cap.parquet` | identical |
| Arms (c) and (c′) rebuilt with the verifier's own chain loop, calling the engine directly, on the **last** 12 shards (12,272 rows, 1,773 capped episodes) (`verify/cap_check.py`) | capital, pnl, reached, cut orders, rejections identical |
| `as_traded` and `stop` rows against the group's `dev_policies` table, **all 53,701 episodes** (the builder checked 3 shards) | reached, max drawdown, loss, cut orders identical; return within 1e-15 |
| `chain.py` and `controls.py` re-run | outputs byte-identical (md5) |
| Sanity baselines, own code (`verify/independent.py`) | as traded 14.93% / 2.72% / 82.2%; stop 14.93% / 0.10% / 12.0% / 23.5%: exact |
| Headline numbers, own code: CVaR95 × median capital under b, all episodes against worst episode; USD | 0.310 against 0.233 (24.8%); 22,775 against 15,259 (33.0%): exact |
| Loss after the first blow-up / within 30 d / within 7 d; 2nd+ episodes; serial blow-up / heavy-loss share | 54.6% (26.8% of episodes) / 43.6% / 25.5%; 75.7%; 6.52% (28.5% of multi-episode traders) / 4.05%: exact |
| Arms rebuilt with own loops: d 24h / 72h / 7d, e β = 0.1 / 0.25, bound, c (Δ CVaR95 × median capital) | 30 / 2,683 / 4,732 blocked; −0.0013 / −0.0335 / −0.0564; −0.0268 / −0.0046; −0.1366; c −0.0745 (USD −18.6%, mean net +0.0021): exact |
| Own trader bootstrap (another seed, 200 draws): Δ CVaR95 × capital, c / d 7d | [−0.106, −0.055] / [−0.069, −0.048] (reported [−0.107, −0.054] / [−0.070, −0.047]) |
| Own within-trader random blocking for d 7d (50 other seeds): chance − b, × capital / USD | −0.0501 / −4,575 (reported −0.0505 / −4,580) |
| c minus random capping from `chance_cap.parquet`, own code: within / global | −0.0241 (32%), −692 USD (16%) / −0.0403 (54%), −1,720 USD (41%): exact |
| Largest-capital unit: c / d 7d / c + d 7d / bound | −4.0% / −6% / −8.4% / −15%: exact |
| §6.3 gaps between consecutive episodes | 817 of 24,029 within 24 h; 41.5% / 63.9% / 88.6% within 72 h / 7 d / 30 d: exact |

### V.2 Code review: what was checked and found sound

- **Engine subclass `EventCool`.** A refused increase is counted once as an increase and once as a cut, and it never reaches the
  parent. Legs it never opens make later reductions no-ops, as in the engine. A liquidation on a held leg extends the cool-off.
  The carried breach uses `first_breach_ms`.
- **Cap chain.** The previous episode is taken under the same arm, with its capped capital and capped outcome. An uncapped
  episode reuses the stop row exactly. This was confirmed by an independent rebuild.
- **Look-ahead.** Every rule uses only outcomes of episodes that have ended. The budget books losses only from episodes with
  end ≤ start, and its running median includes the current episode's capital, which is known at its start. The only
  exception is the 33 one-minute overlaps.
- **Weights.** Trader-level metrics weight traders equally. Episode rates use min(1, 10/n).
- **Bootstrap.** The bootstrap is paired: one count matrix serves every arm, and the weighted CVaR has a fractional
  boundary.
- **Comparability.** Every arm has the same 53,701 episodes, which the script asserts. Every arm except (a) has the stop.
- **Completeness.** There are no try/except blocks, and row counts are complete: 8 × 53,701 replay rows, and 10 seeds × 2 modes ×
  10,145 chance replays.
- **Blow-up trigger.** The trigger (`reached` or a liquidation replayed on a held leg) differs from the spec's "contains a
  recorded GMX liquidation" on only 30 episodes. Blow-up flags are identical in (a) and (b) episode by episode.
- **Engine quirk (shared engine, outside this folder, not material here).** When the maintenance check fires inside `run()`,
  at an event minute, the engine returns without re-marking, so `final_equity` is the previous mark rather than the
  post-close cash. Only arm (a) has such exits (456 episodes). **Every stop arm has 0 forced exits**, so no comparison
  against (b) is affected.

### V.3 Findings on interpretation

**F1. For the bound, the within-trader chance control mostly copies the rule by construction.**

For a trader with m non-first episodes, of which a rule blocks k, the control blocks a random k of the same m. When k = m it
is the rule itself, and its expected overlap with the rule is k²/m (`verify/overlap.py`). The figures below are closed-form
expected selected shares on total loss, which is linear, so no seeds are needed.

| Rule | Blocked episodes at traders where k = m | Expected overlap with the rule | Selected share, USD loss: all touched traders / only k < m | Selected share, loss × capital: all / only k < m |
|---|---|---|---|---|
| d 72h | 10.3% | 37.1% | 9.3% / 10.1% | −2.1% / −2.3% |
| d 7d | 11.3% | 47.1% | 0.9% / 0.9% | 3.7% / 4.2% |
| e β = 0.1 | 1.6% | 31.5% | −35% / −35% | 0.9% / 0.9% |
| bound | 62.2% | 90.5% | −3.9% / −12.8% | 2.2% / 5.7% |

- **Cool-offs and budget.** The overlap is modest. Among the traders where the control has a free choice, a blocked episode
  after a blow-up loses about what the trader's other later episodes lose. The "mostly removing trading" conclusion stands.
- **Bound.** The headline figure "93% reproduced by within-trader chance" is mostly mechanical, because 62% of the bound's
  blocked episodes belong to traders whose every later episode is blocked. It is not evidence by itself. The conclusion
  still holds on the traders with a free choice.
- **Cap (c).** The same applies with less force: 67% expected overlap, and 38% of the USD reduction comes from traders
  whose every later episode is capped, although their ratios are permuted. So the cap's selected share of 32% / 16% is a
  lower bound.

**F2. What the cap (c) does: mostly a several-fold tighter USD loss budget, anchored on cold-start capital.**

The figures below come from `verify/cap_anchor.py` and own code.

- **Where the reduction comes from.**
  - 78% of (c)'s USD loss reduction comes from episodes whose capital was cut below 20% of the recorded capital, and 32%
    from cuts below 5%.
  - Episodes cut only to 50–100% of their recorded capital contribute −1% of the reduction and −$0.94M net.
- **The cold-start anchor.** 59.7% of development episodes carry the cold-start capital, the notional of their first order.
  47% of capped episodes, and **58% of the USD reduction**, are capped at the capital of an earlier episode whose own
  capital was that cold-start value. The median ratio for these caps is 0.25, against 0.58 for the others.
- **De facto blocking.** 118 capped episodes have every increase refused by the initial-margin check, and 112 of them trade
  under (b). Margin rejections are not counted as cuts. Counting them raises (c)'s orders cut from 32.2% to 32.8%.

"No episodes blocked" therefore means no episode is blocked by rule. In substance, (c) pins a trader's later loss budget to
an earlier, often first-order-sized, capital, so the stop fires at a much smaller USD loss. The conclusion "fix the capital
convention" stands. The cold-start rule (first order's notional), however, is as much the target as the re-declaration
after a loss.

**F3. "Largest cut" holds in capital units only.**

| Arm | Δ CVaR95 USD | Δ mean loss USD |
|---|---|---|
| d 7d cool-off | −4,538 (−20%) | −238 |
| c cap | −4,241 (−19%) | −220 |

In USD the 7-day cool-off is as large as the cap. The cap remains the best single rule in capital units (−24% against −18%),
and it does this at lower orders cut and without blocking by rule.

**F4. The accumulation share depends on the unit.**

The share of the CVaR95 under (b) that lies beyond each trader's worst episode:

| Unit | Share |
|---|---|
| Median capital | 24.8% |
| Median capital, winsorised at 2 | 30.7% |
| Largest recorded capital | 15.4% |
| USD | 33.0% |

"A quarter" is the median-capital figure.

**Minor wording points.**

- **§2 and §10, "the rules do beat random blocking spread over all traders".** This holds in USD and on the winsorised tail.
  In raw capital units it does not: rule − global chance is −0.0073 [−0.0185, +0.0047] for d 72h and −0.0125 [−0.0265,
  +0.0019] for d 7d, and both intervals include zero.
- **"Detectable only on the winsorised tail and the serial heavy-loss share".** For e β = 0.1 the raw capital-unit
  rule − within-trader chance, −0.0027 [−0.0050, −0.0001], also excludes zero, barely.

### V.4 Corrected headline

With the per-episode stop, accumulation beyond each trader's worst episode is 25% of the trader-level CVaR95 in
median-capital units (33% in USD; 15% if the largest declared capital is the unit).

- **Cool-offs and the budget.** The 72 h and 7 d cool-offs and the 30-day budget with β = 0.1 cut the CVaR95 by 11%, 18%
  and 9% beyond the stop. Blocking the same traders' later episodes at random gives nearly the same cut, so the effect is
  mostly less trading. This is not a mechanical artefact of the control for these rules. It is for the bound's 93%.
- **24 h cool-off.** It is empty by construction.
- **The cap (c).**
  - It gives the largest single-rule cut in capital units: −24% CVaR95 × capital and −19% USD. The 7-day cool-off matches
    it in USD.
  - It blocks no episode by rule and costs no net PnL.
  - Part of its effect is selected (32% in capital units, 16% in USD, within traders).
  - It works mostly as a several-fold tighter USD loss budget on later episodes. 58% of its USD reduction comes from caps
    anchored on an earlier cold-start (first-order) capital.
- **The largest-capital unit.** Every cross-episode rule then removes at most 8% of the tail. The no-re-entry bound
  removes 15%.

### V.5 Verifier's files (`verify/`)

| File | What it does |
|---|---|
| `independent.py` | Sanity baselines, the cross-check against `dev_policies`, and the headline numbers and arms (d, e, bound, c), recomputed without `chain.py` |
| `cap_check.py` | Independent rebuild of (c) and (c′) on the last 12 shards |
| `boot_check.py` | Own bootstrap and own within-trader chance for d 7d |
| `overlap.py` | Mechanical overlap of the within-trader control (F1) |
| `cap_anchor.py` | Cap severity and cold-start anchors (F2) |
| `extra.py` | c minus random capping, and the accumulation share by unit (F4) |
| `episode_arms_12shards.parquet`, `chance_cap_12shards.parquet` | The 12-shard re-runs |
