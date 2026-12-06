# Money-aware pre-trade gates: results (2 December 2026)

Design fixed before the replay: DESIGN.md. Thresholds from July to September only (thresholds.py). Replay of the 19,421
October to December episodes on the Mac (run.py, 601 s on 6 cores), joined episode by episode with liquidation_policy's
stored replay. Tables: results.md (dollars), per_trader.md (per dollar posted), all_arms.csv.

    ~/agentic-risk-data/.venv/bin/python -B thresholds.py && ~/agentic-risk-data/.venv/bin/python -B run.py all
    ~/agentic-risk-data/.venv/bin/python -B analyze.py && ~/agentic-risk-data/.venv/bin/python -B per_trader.py && ~/agentic-risk-data/.venv/bin/python -B per_trader_ci.py

## Findings

1. In dollars, nothing beats the 10x leverage cap (+$2.14M [-0.55, 4.25] against the as-traded replay). The
   expected-loss gates (probability x collateral) are the worst learned arms, -$4M to -$9M: they refuse the large
   positions, which removes their losses (75 to 78% of collateral lost "saved" at about 27% of orders refused) and
   their profits, and in this quarter the large positions were net winners. Collateral lost alone is therefore a
   misleading measure; it has to be read with net profit and loss.
2. Per dollar posted, with every trader counted alike (episodes that posted at least $10), every gate and cap helps the
   typical trader and random refusal does not. The learned gates sit on the cap's curve at most refusal rates. The
   exception is at low refusal rates, where the episode-label gate beats the cap curve by +0.58 points of posted
   collateral at 15.8% of orders refused [+0.21, +0.87] traders [+0.08, +1.04] days, the half-loss gate by +0.45 at
   14.3%, and the midterm's 24-hour tree gate by +0.19 to +0.26. These arms were picked after seeing the point table.
3. Perfect foresight stays far ahead on both views (+$9.4M and +8.8% per dollar posted for the 24-hour gate at 15% of
   orders refused). Its advantage is knowing which positions will move against the trader.

One quarter in which BTC rose by about half; a few large traders dominate the dollar view.

## Addendum: normalised loss-share gates (DESIGN.md addendum)

The loss-share model (trees predicting the share of the position's posted collateral lost by the end of its episode,
fitted on July to September) explains 12% of the variance on October to December and ranks "loses half" at AUROC 0.764,
below the barrier formula's 0.782 (work/share_fit.json).

4. Normalising fixes the dollar gates' failure but finds nothing new. In dollars the share gates cost traders $0.1M to
   $1.5M (intervals include zero) instead of $4M to $9M. Per dollar posted they beat the cap curve only at low refusal
   rates, by +0.50 points at 7.6% of orders refused [+0.12, +0.86] traders [+0.02, +0.93] days, and +0.69 for the
   account-share version at 12.2% (day interval includes zero), about the same as the plain episode-probability gate
   (+0.58 at 15.8%). Above about a fifth of orders refused they fall below the cap. Every learned gate's advantage for
   the typical trader is about half a point of posted collateral at low refusal rates, against 8.8 points for the
   24-hour perfect-foresight gate.
