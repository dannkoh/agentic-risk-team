# Go/no-go check on 2025: can anything predict whether the rule's cut helps?

5 December 2026. No LLM. Code: `veto_check.py` (replays, CIAI job 459330, 281 s), `score_veto.py` (scoring), `job_veto_check.sbatch`.
Data: the 62,121 episodes starting in 2025 (the agents' memory year). No 2026 episode is read. Rows on CIAI in
`$DATA_ROOT/veto_check/out`.

Why: in the final test the agent's vetoes were no better than chance. A better memory can only help if, at the moment the
rule first flags a position, something known then says whether the rule's cuts will help or hurt.

Each episode is replayed four ways (gamma 0.05, review every 120 min, exit stop 0.5): as traded, the stop alone ("veto
every cut"), the rule with the stop, and close at the first flag with the stop. 28,243 episodes are flagged. Memory: the
13,879 flagged episodes whose outcome was known by 1 July 2025. Test: the 13,812 that start on or after it (5,628 traders),
weighted min(1, 10 / the trader's episodes), whole-trader bootstrap.

Decision rule, written before the run: GO if similar past cases or the trader's own record reach AUC 0.60 and acting on
their top quarter beats the rule with the 95% interval above zero. NO-GO if nothing reaches 0.55, boosted trees included.

## Result: no case for a memory (the written rule returns "in between")

Corrected after the panel review at the end of this note. The rule's own probability (0.607) counted towards the 0.55
bar in `score_veto.py`, so "no-go" could not be reached and the coded verdict is "in between". The substance stands.

| Predictor of "the stop alone beat the rule" | AUC | Net vs rule, acting on its top quarter |
|---|---|---|
| The rule's own probability | 0.607 [0.597, 0.617] | +$0.35M [-0.45, +1.08] |
| 25 nearest past cases | 0.592 [0.584, 0.601] | -$0.33M [-1.77, +0.67] |
| The trader's own record | 0.526 [0.516, 0.535] | +$0.44M [-1.32, +2.10] |
| Cases with the trader's record | 0.588 [0.578, 0.597] | +$0.22M [-0.55, +1.13] |
| Boosted trees on everything | 0.612 [0.603, 0.622] | +$0.53M [-0.21, +1.63] |

"Closing beat the rule" is not predictable at all: every predictor is between 0.50 and 0.54.

The only signal is the rule's own probability. Past cases, market state, the last order and the trader's history add
0.005 AUC on top of it. The trader's record alone reaches 0.55 for traders with three or more flagged episodes.

## What the four replays show (flagged test episodes, weighted)

| Replay | Liquidations | Collateral lost | Net P&L |
|---|---|---|---|
| As traded | 13,480 | $63.5M | -$6.0M |
| Stop alone | 5,836 | $58.4M | -$3.4M |
| Rule with stop | 3,109 | $49.0M | -$5.9M |
| Close at first flag, with stop | 3,755 | $41.8M | -$5.0M |

Per dollar posted, vetoing every cut loses 2.3% [1.9, 2.7] against the rule and closing at the first flag gains 2.5%
[2.1, 2.9]. In summed dollars neither differs from the rule (a few large accounts dominate). These two lines were not
planned before the run.

## Limits

One decision per episode, taken at the first flag. Labels are net profit and loss. Inputs are what the agent's tools
showed: the position, the account, the market, the last order and the trader's past episodes.

Cross-check: all 62,121 episodes match `memory.sqlite`; as-traded liquidations agree exactly (30,783).

# Stress test of the check (same day)

Code: `stress_veto.py` (output in `stress.log`, `stress.json`), later-review replays from `veto_check.py --later` (CIAI job
459368, 19,041 episodes with two or more flagged reviews; the switch at the first flag reproduces the stop and close arms
to the dollar on 117 smoke episodes). "Beyond p" is the AUC within tenths of the rule's probability, so 0.50 means a
predictor only repeats the rule's own number.

## On net profit and loss the no-go holds

| Variant | Rule's p | Nearest cases | Boosted trees | Best beyond p |
|---|---|---|---|---|
| Memory to 1 April | 0.609 | 0.581 | 0.591 | 0.55 |
| Memory to 1 July (the check) | 0.607 | 0.592 | 0.612 | 0.56 |
| Memory to 1 October | 0.613 | 0.589 | 0.621 | 0.56 |
| Memory grows month by month | 0.607 | 0.584 | 0.610 | 0.55 |
| 10 / 100 neighbours | | 0.568 / 0.609 | | 0.55 |
| At a later flagged review | 0.568 | 0.572 | 0.599 | 0.58 |
| Close instead of the rule's trim (all splits, first and later) | 0.48 to 0.50 | 0.51 to 0.53 | 0.52 to 0.54 | 0.54 |

No group of inputs matters: removing the market state, the last order, the account or the trader's record moves the
trees by at most 0.006, and what happened since the first flag adds 0.01. Vetoing the top quarter of any predictor never
gains per dollar posted.

## On liquidations there is signal beyond the rule's probability

Read with the panel review below. This signal is the position's leverage, and the label depends on a one-minute
replay convention.

Label: vetoing the rule's cuts causes no extra liquidation (86% of flagged test episodes).

| Predictor | AUC, first flag | Beyond p | AUC, later review | Beyond p |
|---|---|---|---|---|
| The rule's own probability | 0.799 | 0.53 | 0.766 | 0.54 |
| 25 nearest past cases | 0.818 | 0.64 | 0.821 | 0.70 |
| The trader's own record | 0.699 | 0.65 | 0.659 | 0.64 |
| Cases with the trader's record | 0.833 | 0.68 | 0.830 | 0.71 |
| Boosted trees on everything | 0.860 | 0.74 | 0.867 | 0.79 |

What that is worth: waive the rule's cuts in the flagged episodes a predictor calls safest, and count the share of the
rule's avoided liquidations that are lost (memory to 1 July; the rule avoids 10,371; waiving every cut loses 26.3%).

| Episodes waived | Ranked by the rule's p | Cases with trader's record | Difference | Boosted trees | Difference |
|---|---|---|---|---|---|
| Safest 10% | 0.51% | 0.40% | -0.11 [-0.30, +0.07] | 0.14% | -0.37 [-0.55, -0.20] |
| Safest 25% | 1.53% | 0.88% | -0.65 [-0.96, -0.34] | 0.80% | -0.72 [-1.03, -0.41] |
| Safest 50% | 3.84% | 2.85% | -0.99 [-1.62, -0.36] | 2.21% | -1.63 [-2.19, -1.06] |

The April and October splits give the same signs, with intervals below zero at 25% and 50% for both columns. The trader's
record alone is worse than the rule's p (5.8% lost at 50%). Nearest cases alone do not differ from it.

Limits of this part. It was not the planned measure. Measured by exposure given back the difference is not clear, because
a few large accounts carry most of the exposure (`exposure_frontier.py`: giving back 10% of the exposure the rule removes
loses 2.7% [1.4, 9.1] of avoided liquidations by the rule's p and 1.0% [0.4, 9.4] by cases with the trader's record).
Waived episodes lose up to about 1% of posted collateral in net profit and loss on average.

# Panel review of the check and of two proposed follow-ups (same day)

Five independent reviewers (risk manager, perpetual-futures microstructure, statistics, cluster engineering, devil's
advocate) read a brief of the check. Their main claims were re-derived on the rows above and on three more replays of the
2025 episodes: CIAI jobs 459431 (pool shortfall logged), 459432 (venue check at the minute open) and 459440 (reopened
positions counted), rows in `$DATA_ROOT/veto_check/out_sf`, `out_open` and `out_re`. Jobs 459431 and 459440
reproduce every column of `out` exactly. Scripts in `panel/`. Numbers are flagged episodes starting from 1 July 2025,
weighted, unless stated.

## What the review changes

1. The signal beyond the rule's probability is leverage. Sorting by the flagged position's leverage alone gives 0.678
   beyond p (cases with the trader's record 0.680) and loses 1.01% of avoided liquidations at 25% waived. Cases with
   the trader's record minus leverage is -0.13 [-0.45, +0.15] and is clear of zero on none of the three splits. Only
   the boosted trees keep an edge over leverage (at 50% waived -0.69, -1.02 and -1.39 points on the three splits).
2. The label is mechanical. The exit stop fires when the remaining collateral is 50% of the collateral and the venue
   liquidates a V2 position when it is 0.5% of the size, both net of the closing fee. The stop therefore lies
   0.5/L - 0.5% of the price ahead of the liquidation price at leverage L: half a percent at 50x and nothing at 100x
   (the "88x" two reviewers gave counts the fee twice). Episodes flagged above 50x are 24% of episodes and hold 67% of
   the extra liquidations a veto causes; above 90x they are 10% and hold 44%.
3. Liquidation counts depend on a one-minute convention and dollars do not. The engine checks the venue's rule at the
   minute's worst price and the exit stop at the minute's open.

   | Venue check at | Stop alone avoids | Rule avoids | Vetoing every cut costs | Collateral lost: as traded / stop / rule / close |
   |---|---|---|---|---|
   | The minute's worst price (the report) | 56.7% | 76.9% | 2,727 [2,465, 2,998] liquidations | $63.5M / $58.4M / $49.0M / $41.8M |
   | The minute's open (as the stop) | 98.6% | 99.5% | 106 [65, 157] liquidations | $63.2M / $58.3M / $49.0M / $41.8M |

4. Counting liquidations flatters a waiver. Waiving every cut loses 26% of the liquidations the rule avoids and 65% of
   the collateral it saves ($9.4M of $14.5M). Of the 10,371 liquidations "the rule avoids", the stop alone avoids
   7,644 and the trims 2,727.
5. Dollars rest on few accounts. The 20 largest of 5,628 traders hold 54% of the collateral the rule saves (Kish
   effective number 21) and 58% of the exposure it removes (29). Liquidations avoided are spread (843).
6. The close arm counts positions the engine reopens. After the monitor or the stop closes a position, the trader's
   next recorded add opens a new one with that order's collateral alone (`sim_engine_fixed.py`, `_apply_increase`).

   | Replay | Reopened positions | Liquidations on them | Collateral lost on them |
   |---|---|---|---|
   | As traded | 1,524 | 545 of 13,480 | $1.5M of $63.5M |
   | Stop alone | 4,246 | 457 of 5,836 | $6.0M of $58.4M |
   | Rule with stop | 1,691 | 148 of 3,109 | $1.7M of $49.0M |
   | Close at first flag | 13,096 | 834 of 3,755 | $9.2M of $41.8M |

   On original positions closing at the first flag has 40 fewer liquidations than the rule [28, 52], not 646 more.
   Vetoing every cut still costs 2,419 on original positions, so the veto results do not depend on this.
7. The pool is barely short. Remaining collateral below zero at the price the venue check used sums to 0.66%
   [0.45, 0.94] of collateral lost as traded and about 0.1% under the stop or the rule. This is an upper bound.
8. The check is not strictly inside 2025. 641 episodes that start in 2025 run past 1 January 2026 (366 of the test
   set, 18.5% of its posted collateral). Without them the AUCs move by at most 0.004.
9. The limit is predictability and not the action set. Picking the best of veto, rule and close per episode with
   hindsight would lift net profit and loss from -$5.9M to +$11.4M.

## Verdicts on the two proposals

| Seat | A: resting stop-loss orders as input | B: sweep of the rule's settings |
|---|---|---|
| Risk manager | Do not build | Build, about twelve arms, dollars first |
| Microstructure | Do not build | Build, with reopened positions handled |
| Statistics | Only after a cheap check on 2024 orders | Build, four contrasts fixed in advance |
| Cluster engineering | Second, behind gates | Build first |
| Devil's advocate | Do not build | Not as proposed |

Against A: a stop was live on 8.6% of 2024 decisions, 39% of stops were cancelled with a median life of 2.5 hours, an
input the trader controls can be gamed, and a stop the trader cannot cancel is the exit stop every arm already has.
The microstructure seat's replay of half the 2024 development shards found the label 91% true with a live stop and 88%
without (not re-derived here).

Not run: the statistics seat's confirmation of the trees' edge on untouched data (memory second half of 2024, test
first quarter of 2025) and the cluster seat's completeness check of the 2025 order partitions, which needs
`liquidation_stops/orders/cluster/stops.py` ported past 2025-01-01.
