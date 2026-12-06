# Model capacity: does a coarser tree keep its validation edge over the logistic on the test quarter?

**Answer: no, at no leaf size.** On validation (held-out training traders, same quarter as the fit) every HGB beats the
logistic A+S+T on AUROC, log loss and Brier, with intervals that exclude zero. On the test quarter (2024-10-01 .. 2024-12-31)
none of the trees beats the logistic on any whole-quarter metric, at leaf 100, 500 or 5,690, with a 600 or a 3,000
iteration cap. The validation-to-test loss of advantage is +0.016 to +0.022 in log loss at every leaf size, and larger
leaves do not shrink it. Larger leaves also leave the trees' test overconfidence where it was: calibration slope 0.76 to 0.79
against 0.96 for the logistic. The only tree edge that survives is ranking inside the 1-30% first-passage band (dAUROC
+0.029 to +0.037, intervals excluding zero at every leaf size). It also held for the leaf-100 model in the paper, and in
that band log loss and Brier are indistinguishable from the logistic's.

## Method

- **Fits** (`fit.py`, logs `work/fit.log`, `work/fit_cap3000.log`): these copy `liquidation_hazard/fit_models.py` exactly
  except for `min_samples_leaf`. Same rows (`liquidation_hazard/work/rows.parquet`: train 2024-07-01 .. 2024-09-30,
  113,818 rows; test 86,032 rows), same weights `w`, target `y24`, feature set A+S+T. 20% of training traders (4,668 of
  23,344, seed 5; 23,615 rows) are held out to choose the iteration count (weighted validation log loss, up to 600 iterations,
  at least 10). Other settings: learning rate 0.05, 15 leaves, L2 1.0, native categoricals, random_state 0. The model is then
  refitted on all training rows at the chosen count. Leaf sizes: 100 (the paper model, refitted as a reproduction check), 500
  and 5,690 (5.0% of the 113,818 training rows, 6.3% of the 90,203 rows fitted during selection). The logistic A+S+T (C chosen
  from 0.01 / 0.1 / 1 / 10 on the same validation traders) and the recalibrated first-passage score `arith_cal` (a one-input
  logistic on logit `p_arith`) are refitted the same way. Nothing from the test quarter enters any choice.
- **Iteration-cap sensitivity** (`fit.py cap3000`): at a 600 cap, leaf 5,690 chose 599 of 600 iterations, so the cap
  effectively bound. The same fits were rerun with up to 3,000 iterations, again chosen on validation.
- **Scoring** (`score.py`, `extra.py`, `make_results.py`): all metrics are weighted by `w`. AUROC, log loss and Brier use
  `fit_models.Scorer` arithmetic. Brier skill is measured against `arith_cal`. Calibration slope and intercept come from a
  weighted unpenalised logistic of y on logit p, and ECE from 10 equal-weight bins. Intervals: 200 trader-bootstrap draws (on
  test these are exactly fit_models' draws, seed 0) and 200 calendar-day draws (seed 1), with the wider 95% percentile interval
  reported, as analyze.py does. Validation uses seeds 2 and 3. Paired differences reuse the same draws. Gap intervals pair
  test draw b with validation draw b. Day is the wider interval for almost every quantity, so the intervals here are wider
  than the trader-only intervals in `liquidation_hazard/results.md`. For example, the paper's HGB-over-logistic log-loss
  difference is +0.0033 [+0.0008, +0.0057] with traders only and [-0.0011, +0.0081] with days.
- **Reproduction** (`work/reproduction_checks.json`): the refits of leaf 100, the logistic and `arith_cal` reproduce the paper
  exactly: 490 iterations; C 0.1 and 10; identical validation log loss; maximum absolute difference in test predictions 0.0.
  The test trader-bootstrap intervals, calibration slopes and ECE match `liquidation_hazard/results/*.csv` to floating-point
  precision.

## Test quarter (86,032 rows, 9,176 traders, 92 days; weighted prevalence 12.4%, training 8.0%)

Main fits, 600-iteration cap. Source: `scores.csv`, `calibration.csv`, `gaps.csv`, `work/fits.csv`.

| model | iters / total leaves | AUROC | log loss | Brier | Brier skill vs arith_cal | calib. slope | ECE | mean pred |
|---|---|---|---|---|---|---|---|---|
| arith_cal (recalibrated first passage) | - | 0.8785 [0.8683, 0.8876] | 0.2612 [0.2427, 0.2837] | 0.0825 [0.0762, 0.0903] | - | 1.173 [1.062, 1.271] | 0.020 | 0.114 |
| logistic A+S+T | C 0.1 | 0.8850 [0.8760, 0.8934] | **0.2537 [0.2377, 0.2734]** | **0.0804 [0.0748, 0.0872]** | **+2.6% [+1.2%, +4.0%]** | **0.962 [0.914, 1.006]** | **0.010** | 0.129 |
| HGB leaf 100 (paper) | 490 / 7,350 | 0.8855 [0.8763, 0.8937] | 0.2570 [0.2375, 0.2820] | 0.0810 [0.0750, 0.0883] | +1.8% [+0.8%, +3.1%] | 0.789 [0.743, 0.834] | 0.020 | 0.110 |
| HGB leaf 500 | 544 / 8,160 | 0.8849 [0.8756, 0.8932] | 0.2588 [0.2385, 0.2845] | 0.0814 [0.0754, 0.0886] | +1.3% [+0.2%, +2.6%] | 0.762 [0.717, 0.808] | 0.022 | 0.110 |
| HGB leaf 5,690 | 599 / 8,680 | 0.8849 [0.8767, 0.8926] | 0.2571 [0.2398, 0.2762] | 0.0814 [0.0761, 0.0878] | +1.3% [-0.4%, +3.0%] | 0.762 [0.724, 0.803] | 0.020 | 0.123 |

The test base rate is 0.124. On validation every model's calibration slope is close to 1: logistic 1.007, leaf 100 1.002,
leaf 500 0.978, leaf 5,690 1.014 (`calibration.csv`). The trees' slope below 1 (overconfidence) therefore appears only in
the next quarter, and coarser leaves do not remove it. Leaf 5,690 matches the test base rate in mean (0.123), but its slope
is no better.

## Tree minus logistic, paired (same draws)

Source: `paired.csv`. Negative log loss and positive AUROC or Brier skill favour the tree.

| | validation dAUROC | validation dlog loss | test dAUROC | test dlog loss | test Brier skill over logistic |
|---|---|---|---|---|---|
| leaf 100 | +0.0150 [+0.0102, +0.0220] | -0.0144 [-0.0212, -0.0100] | +0.0005 [-0.0017, +0.0029] | +0.0033 [-0.0011, +0.0081] | -0.8% [-2.0%, +0.4%] |
| leaf 500 | +0.0148 [+0.0095, +0.0215] | -0.0142 [-0.0206, -0.0093] | -0.0002 [-0.0026, +0.0022] | +0.0051 [-0.0002, +0.0110] | -1.3% [-2.7%, -0.0%] |
| leaf 5,690 | +0.0124 [+0.0076, +0.0192] | -0.0121 [-0.0186, -0.0075] | -0.0001 [-0.0031, +0.0026] | +0.0034 [+0.0005, +0.0062] | -1.3% [-2.5%, -0.2%] |

On validation the trees' Brier skill over the logistic is +7.9% [+5.1%, +10.7%], +7.7% [+4.7%, +10.5%] and +7.1% [+4.2%,
+10.1%]. On test it is zero or negative at every leaf size.

Subsets of the test quarter (`paired.csv`):
- **First-passage band 1-30% (19,741 rows, prevalence 4.7%):** the trees rank better than the logistic. dAUROC is +0.0352
  [+0.0119, +0.0601] (leaf 100), +0.0369 [+0.0136, +0.0601] (500) and +0.0286 [+0.0060, +0.0501] (5,690). Log loss
  (-0.0024, -0.0021, -0.0014) and Brier skill (-0.7%, -0.2%, -1.7%) are indistinguishable from zero.
- **Rows with trader history (64,082):** no tree beats the logistic. Leaf 500 is worse on log loss: +0.0067 [+0.0003, +0.0142].
- **Rows without history (21,950):** leaf 5,690 is worse than the logistic: dlog loss +0.0065 [+0.0023, +0.0109], Brier skill
  -2.8% [-4.9%, -0.9%].

## Validation-to-test log-loss gap

Source: `gaps.csv` (gap = test minus validation) and `extra.json` (leaf contrasts).

| model | validation log loss | test log loss | gap | gap minus the logistic's gap |
|---|---|---|---|---|
| constant at the training prevalence | 0.2804 | 0.3850 | +0.1046 [+0.0597, +0.1499] | +0.0198 [+0.0029, +0.0380] |
| arith_cal | 0.1830 | 0.2612 | +0.0783 [+0.0428, +0.1097] | -0.0065 [-0.0124, -0.0013] |
| logistic A+S+T | 0.1690 | 0.2537 | +0.0847 [+0.0544, +0.1120] | - |
| HGB leaf 100 | 0.1546 | 0.2570 | +0.1024 [+0.0724, +0.1327] | **+0.0177 [+0.0109, +0.0254]** |
| HGB leaf 500 | 0.1549 | 0.2588 | +0.1039 [+0.0735, +0.1355] | **+0.0192 [+0.0117, +0.0275]** |
| HGB leaf 5,690 | 0.1569 | 0.2571 | +0.1002 [+0.0715, +0.1284] | **+0.0155 [+0.0103, +0.0217]** |

Most of each gap is the shift in base rate (validation 8.1%, test 12.4%): a constant predictor loses 0.105. The column that
isolates model behaviour is the difference from the logistic's gap. Every tree loses 0.016 to 0.019 more than the logistic,
which is all of its 0.012 to 0.014 validation advantage and more.

Leaf size does not change that loss (test difference minus validation difference, from `extra.json`):
- leaf 500 minus leaf 100: log loss +0.0015 [-0.0003, +0.0036]; AUROC -0.0004 [-0.0020, +0.0010].
- leaf 5,690 minus leaf 100: log loss -0.0022 [-0.0064, +0.0015]; AUROC +0.0020 [-0.0008, +0.0051].

Why larger leaves do not act as a capacity control here (`work/fits.csv`):
- When the minimum leaf grows, the validation-chosen iteration count grows too: 490, then 544, then 599 iterations, and
  total leaves rise from 7,350 to 8,160 to 8,680.
- On the selection fit (80% of training rows), the in-sample log loss is 0.117, 0.116 and 0.131, against validation losses of
  0.155, 0.155 and 0.157. The in-sample-to-validation gap stays at 0.026 or more even at a leaf of 5% of the rows.
- For the logistic, the same gap is 0.1666 against 0.1690.

The trees' extra fit carries over to new traders in the same quarter, but not to the next quarter.

Iteration selection does not explain the validation edge (`extra.json`, `selection_optimism`). Within +-50 iterations of the
chosen count, the validation curve rises by at most 0.0003 (leaf 100), 0.0004 (500) and 0.0001 (5,690). That is about 3% of
the 0.012 to 0.014 validation advantage.

## Sensitivity: 3,000-iteration cap

Sources: `scores_cap3000.csv`, `paired_cap3000.csv`, `gaps_cap3000.csv`, `calibration_cap3000.csv`, `extra_cap3000.json`.

With the higher cap, validation picks more trees for leaf 100 (688 iterations, validation log loss 0.15448 against 0.15462)
and for leaf 5,690 (869 iterations, 0.15664 against 0.15693). Leaf 500 keeps 544. Both longer fits are worse on test:

| | test AUROC | test log loss | Brier skill vs arith_cal | calib. slope | test dlog loss vs logistic | Brier skill over logistic | gap minus logistic gap |
|---|---|---|---|---|---|---|---|
| leaf 100, 688 iters | 0.8838 [0.8745, 0.8923] | 0.2612 [0.2408, 0.2878] | +0.8% [-0.3%, +2.2%] | 0.742 [0.699, 0.785] | +0.0075 [+0.0020, +0.0134] | -1.8% [-3.0%, -0.4%] | +0.0221 [+0.0143, +0.0303] |
| leaf 5,690, 869 iters | 0.8836 [0.8753, 0.8915] | 0.2607 [0.2425, 0.2807] | +0.3% [-1.6%, +2.1%] | 0.713 [0.678, 0.753] | +0.0069 [+0.0033, +0.0102] | -2.4% [-3.6%, -1.2%] | +0.0193 [+0.0135, +0.0259] |

So more boosting that validation prefers is worse on the next quarter, which strengthens the main result. The in-band
ranking edge persists: dAUROC +0.0316 [+0.0085, +0.0572] (leaf 100) and +0.0273 [+0.0047, +0.0480] (leaf 5,690).

## Caveats

- **One split and one seed.** There is one validation split (seed 5) and one random_state for each tree. Tree-against-tree
  differences of about 0.002 in log loss are within what a different split or seed could produce. Tree-against-logistic
  conclusions rest on differences 5 to 10 times larger.
- **Validation shares the training quarter.** Validation rows are held-out traders from the training quarter. The
  validation-to-test gap therefore mixes a change of traders, a change of quarter and a 1.5x rise in base rate. The
  difference from the logistic's gap removes the shared part, but not any model-specific way a model reacts to the shift.
- **Validation numbers are minima.** Validation losses are minima over the selection curve, and therefore slightly
  optimistic (at most about 0.0004, see above). Validation intervals come from 4,668 traders and 92 days and are independent
  of the test draws.
- **Leaf size counts rows.** `min_samples_leaf` counts rows, not weight. Weights are trader-capped, so the weight held in a
  minimum-size leaf varies.
- **Scope.** Only y24 and A+S+T are covered, at three leaf sizes (100, 500, 5,690). The `*_smoke*` files in `work/` are a
  10%-of-traders pipeline check and are not reported. No policy replay was run, so this note does not say whether a
  coarser-leaf gate would move the G1 frontier. Because every leaf size ranks the same as leaf 100 overall (test AUROC within
  0.0006) and slightly better in the band, any effect on the frontier is expected to be small, but it is untested.
- **Provenance.** The fits (`work/fit.log`, `work/fit_cap3000.log`, both exit 0) and the main scoring were produced by the
  earlier builder run with the scripts in this folder. This pass added `score.py cap3000` (scoring only, about 20 s), `extra.py`
  and `make_results.py`. No refit or replay was rerun, and no 2025 data is used.
