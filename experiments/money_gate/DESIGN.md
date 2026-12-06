# Money-aware pre-trade gates

Written on 2 December 2026, before any replay of these gates.

## Question

The tree gate of the midterm ranks 24-hour liquidations about as well as the barrier formula, but it saves almost no
money: at 14.9% of orders refused the traders' net profit and loss is -$0.20M against the as-traded replay, while the
24-hour perfect-foresight gate at the same rate gives +$9.40M and the whole-episode one +$16.84M at 19.2%. The model
treats a $200 position and a $50,000 position alike and is trained on a 24-hour label while harm is counted over the
episode. Does a gate that ranks orders by money at risk, or that predicts the episode-level harm, recover part of that
gap?

## Gates (all fitted on July to September 2024 only; the models already exist in liquidation_hazard/work/models.pkl)

Each gate keeps the largest tenth of an order whose score after the order stays within a threshold, as before.
`coll` is the position's remaining collateral after the order at that tenth (the trader posts the order's full
collateral at every tenth), so `p x coll` is the expected collateral liquidated or lost.

| Arm | Score |
|---|---|
| el24 | p(liquidated within 24 h), trees on position, account and history, times coll |
| pep | p(liquidated within the episode), same inputs |
| elep | p(liquidated within the episode) times coll |
| phalf | p(loses half its collateral by the end of the episode), same inputs |
| elhalf | p(loses half) times coll |

Thresholds: for each score, the weighted quantiles of the score on July to September decisions at full size that would
cut 3, 6, 10, 15, 22, 30, 45 and 60% of those decisions, the same eight levels as the midterm gates. Nothing from
October to December is used to set them.

## Replay and scoring

The 19,421 episodes that start and end in October to December 2024, in the same fixed engine (LIQ_FIXES=AB), joined
episode by episode with the midterm's own replay of the as-traded run, the leverage caps, the three midterm gates,
random refusal and both perfect-foresight gates (the engine is deterministic: one shard rerun on 2 December 2026
reproduced every stored value exactly).

Primary measure: the traders' net profit and loss against the as-traded replay (USD), with no limit on orders refused.
Secondary: liquidations avoided, collateral lost, episodes losing half, orders refused, notional refused.
Each trader counts as at most ten episodes. Intervals: 200 draws resampling whole traders and 200 resampling days.

Every threshold of every gate is reported. Picking the best threshold after the replay favours whichever family has the
most arms, so any "best of" statement is flagged as chosen on the scoring quarter and compared with the caps' best
chosen the same way.

## Addendum, 2 December 2026, written after the first replay and before this one

The expected-loss gates above rank orders by dollars at risk, so they pick the largest positions. The normalised
version predicts the share of the position's posted collateral lost by the end of its episode (destroyed / posted, in
[0, 1], from the collateral ledger), which counts ordinary losses as well as liquidations and is in units of the
trader's own stake.

| Arm | Score |
|---|---|
| share | predicted share of the position's posted collateral lost (trees, regression, same inputs) |
| shareacct | that share times the position's share of the account's collateral (`leg_share_acct`) |

Model: HistGradientBoostingRegressor, squared error, the same settings, validation traders (seed 5) and iteration
choice as liquidation_hazard/fit_models.py, fitted on July to September only. Thresholds at the same eight cut levels
from July to September decisions. The primary measure for this addendum is the mean change in net profit and loss per
dollar posted (per_trader.py), with total dollars reported beside it.
