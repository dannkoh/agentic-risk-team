# Reproduction

Written by `reproduce.py`. It compares every published value we could find with the refits in `out/`, one row per value in `reproduction.csv`. A value matches when it is within 1e-6, or within half the last printed digit where the source rounds, which applies to the path log and the isolation fit file.

## Result

5233 published values were compared and 5055 match. 178 differ, and they are differences of definition in two published files. No value remains unexplained.

| Class | Values | What it is |
|---|---|---|
| day definition | 168 | `liquidation_market/results/scores_*.csv` draws its day intervals on the UTC day of the source time (`fit_market.py` line 163), while the harness draws on the day of the episode start as `analyze.py` does. Trader intervals, points, log loss and Brier all match. This is a difference of definition. |
| formula rank | 10 | `liquidation_isolation/results/t4_placebo.csv` ranks the formula by -dist/sigma without the 1e-6 floor (`iso_common.first_passage_rank`), so its first-passage AUROC on all rows is above p_arith and every lead on all rows differs by that same amount. Model AUROCs and every in-band value match. |
| stopping point | 0 | Logistic fits where the L-BFGS stopping point depends on the numerical environment. None remains now that each logistic fit in `out/` comes from its own experiment's environment. See below. |
| unexplained | 0 | None remains. |


The first batch ran every logistic fit on the cluster with OpenBLAS at 1 thread. Those versions are in `reproduction_cluster_versions.csv`, where 148 more values differ, all logistic (hazard_embargo 19, market128 124, stops 5). 8 of them are test AUROCs on all rows, with the largest difference 0.0196.


## The logistic differences are numerically unstable fits and not a harness bug

The published `market128` fits ran through `run_fit.sh` on 4 CPUs with OMP, OpenBLAS and MKL threads all at 4 (`results.md` line 147). The harness batch set `OPENBLAS_NUM_THREADS=1`. We refitted y24 A+S+T+M logistic under both settings on the same cluster and package versions, and the table shows that the published setting gives back every published digit.

|  | Published | OPENBLAS 4 (published setting) | OPENBLAS 1 (harness batch) |
|---|---|---|---|
| C chosen | 1.0 | 1.0 | 10.0 |
| Validation log loss at the chosen C | 0.1624227108500247 | 0.16242271085002477 | 0.162424572460265 |
| L-BFGS iterations, full refit | 188.0 | 188 | 255 |
| Test AUROC | 0.8368431821520893 | 0.8368431821520893 | 0.8172403811347719 |
| Test log loss | 0.3129484708889055 | 0.3129484708889055 | 0.35013279292196176 |


The same four candidate fits show why C flips. Each stops as soon as the largest gradient entry falls below the default tolerance of 1e-4, which on this design is far from the optimum. The tight columns set the tolerance to 1e-9.

| C | Iterations, OPENBLAS 4 | Validation log loss | Iterations, OPENBLAS 1 | Validation log loss | Iterations, tight | Validation log loss, tight | Objective above tight, OPENBLAS 1 | Largest coefficient change |
|---|---|---|---|---|---|---|---|---|
| 0.01 | 65 | 0.164149 | 65 | 0.164149 | 169 | 0.164173 | 2.74e-06 | 0.012 |
| 0.1 | 133 | 0.162825 | 133 | 0.162825 | 456 | 0.163005 | 2.55e-05 | 0.135 |
| 1.0 | 183 | 0.162423 | 202 | 0.162589 | 1443 | 0.162407 | 8.40e-05 | 0.862 |
| 10.0 | 277 | 0.162597 | 337 | 0.162425 | 3778 | 0.162224 | 1.27e-04 | 2.495 |


At C 1 and C 10 the two settings land on different points. Validation log loss at C 10 minus C 1 is +1.74e-04 at OPENBLAS 4 and -1.64e-04 at OPENBLAS 1, so the choice of C flips, while the best value in each is nearly the same. Fully converged, validation log loss keeps falling with C, so a converged search would choose C 10. The full refit at C 10 stops after 255 iterations where convergence takes 4105, and on test rows its logits differ from the converged fit by up to 5.87 (4.86 at the 99th percentile) with a rank correlation of 0.901. That comparison uses test predictions and no test label, and we did not score the converged fits on the test quarter because that would be a new look.

So 0.8368 and 0.8172 are two early stops of one convex problem, and neither is its solution. The harness is right to report a difference, and the published value reproduces exactly when its thread setting is restored.

For contrast, the logistic gate, hazard y24 A+S+T logistic at C 0.1, stops after 69 iterations against 244 when converged, and its test logits move by at most 0.215 (0.074 at the 99th percentile) with rank correlation 0.99995. y24 A+S+T+Mdir_long logistic at C 10.0 stops after 334 against 3216, with logits moving by up to 1.830 (1.147 at the 99th percentile) and rank correlation 0.99458. Flat directions exist in all of these designs, the gate's included, whose condition numbers all exceed 1e18. The results are consistent with the penalty holding them down at C 0.1 and failing to at C 1 or 10 with market columns, where convergence takes thousands of iterations and the default tolerance stops well short. So the instability belongs to the fits with market columns at weak penalties.

Every diagnostic refit is listed here, from `tools/diag_lbfgs.py` with its logs in `diag/`. Iterations are those of the full refit at the C chosen. Tight fits ran once per configuration, and the logit change is against that fit on test rows with no label.

| Study | Target | Features | Environment | C | Iterations | Iterations, tight | Validation log loss | Test AUROC | Largest logit change | Rank correlation |
|---|---|---|---|---|---|---|---|---|---|---|
| hazard | y24 | A+S+T | Mac, Accelerate | 0.1 | 69 | 244 | 0.16903564 | 0.88500937 | 0.215 | 0.99995 |
| liq_market | y24 | A+S+T+Mdir_long | cluster, OpenBLAS 1 | 10.0 | 313 | 3942 | 0.15877470 | 0.80938786 | 1.973 | 0.99387 |
| liq_market | y24 | A+S+T+Mdir_long | cluster, OpenBLAS 4 | 10.0 | 315 |  | 0.15869597 | 0.80799818 |  |  |
| liq_market | y24 | A+S+T+Mdir_long | Mac, Accelerate | 10.0 | 334 | 3216 | 0.15862790 | 0.80639728 | 1.830 | 0.99458 |
| market128 | y24 | A+S+T+M | cluster, OpenBLAS 1 | 10.0 | 255 | 4105 | 0.16242457 | 0.81724038 | 5.866 | 0.90073 |
| market128 | y24 | A+S+T+M | cluster, OpenBLAS 4 | 1.0 | 188 |  | 0.16242271 | 0.83684318 |  |  |
| market128 | y24 | A+M | cluster, OpenBLAS 1 | 1.0 | 195 | 1196 | 0.16720832 | 0.82721469 | 1.639 | 0.98832 |
| market128 | y24 | A+M | cluster, OpenBLAS 4 | 1.0 | 179 |  | 0.16720858 | 0.82910656 |  |  |


## What is in out/ for logistic fits

Because the stopping point depends on the environment, each logistic configuration in `out/` was fitted where its experiment was. `market128` ran on the cluster with OPENBLAS at 4. `hazard`, `hazard_embargo`, `stops`, `isolation`, `persistence` and `liq_market` ran on the Mac with Accelerate, which `HZ` in `model_capacity/score.py` and `KL` in `liquidation_market/prepare_market.py` point to and the exact match confirms. Trees do not depend on this and ran on the cluster. The versions fitted the other way are kept in `diag/market128_blas1/` and `diag/cluster_logistic/`, and the table below sets them against `out/`, which is a direct measure of the numerical noise in each study.

| Study | Fits in both environments | C differs | Largest validation log loss change | Validation AUROC | September AUROC | Test AUROC | Band test AUROC |
|---|---|---|---|---|---|---|---|
| hazard | 16 | 0 | 8.8e-09 | 1.2e-07 | 8.9e-09 | 1.5e-08 | 7.2e-08 |
| hazard_embargo | 12 | 0 | 7.0e-09 | 1.3e-07 |  | 1.4e-04 | 2.2e-04 |
| isolation | 1 | 0 | 3.6e-14 | 0.0e+00 | 0.0e+00 | 0.0e+00 | 0.0e+00 |
| market128 | 12 | 1 | 2.6e-05 | 7.4e-05 | 1.2e-03 | 2.0e-02 | 2.2e-02 |
| persistence | 18 | 0 | 4.4e-11 | 0.0e+00 | 3.0e-07 | 4.6e-07 | 1.8e-06 |
| stops | 6 | 0 | 9.1e-05 | 1.4e-04 | 4.0e-04 | 5.8e-07 | 7.7e-07 |


Every `market128` logistic fit in both settings follows. Fits at C 0.1 move by at most 1.0e-06 in test AUROC, on all rows or in the band, and fits at C 1 or 10 by up to 0.022.

| Label | Features | C at OPENBLAS 4 | C at OPENBLAS 1 | Test AUROC at OPENBLAS 4 | at OPENBLAS 1 | Test AUROC change | Band test change | Validation AUROC change | Test log loss change |
|---|---|---|---|---|---|---|---|---|---|
| y24 | A+M | 1.0 | 1.0 | 0.8291 | 0.8272 | -1.89e-03 | -3.69e-04 | +9.63e-07 | +2.68e-03 |
| y24 | A+M placebo (period x asset) | 0.1 | 0.1 | 0.8800 | 0.8800 | +0.00e+00 | +0.00e+00 | +0.00e+00 | +2.87e-12 |
| y24 | A+M placebo | 0.1 | 0.1 | 0.8729 | 0.8729 | +3.76e-09 | +0.00e+00 | +1.75e-09 | -3.43e-10 |
| y24 | A+Mv | 0.1 | 0.1 | 0.8595 | 0.8595 | +0.00e+00 | +0.00e+00 | +0.00e+00 | -5.85e-13 |
| y24 | A+S+T+M | 1.0 | 10.0 | 0.8368 | 0.8172 | -1.96e-02 | -2.23e-02 | +7.37e-05 | +3.72e-02 |
| y24 | A+S+T+M placebo | 0.1 | 0.1 | 0.8778 | 0.8778 | -6.24e-08 | -1.02e-06 | -7.80e-07 | +7.67e-08 |
| y_frozen24 | A+M | 10.0 | 10.0 | 0.8125 | 0.8240 | +1.15e-02 | +5.01e-03 | -3.69e-06 | -4.78e-02 |
| y_frozen24 | A+M placebo (period x asset) | 1.0 | 1.0 | 0.9281 | 0.9281 | +1.23e-05 | +1.37e-04 | -5.56e-06 | -7.68e-05 |
| y_frozen24 | A+M placebo | 1.0 | 1.0 | 0.9282 | 0.9282 | +9.22e-05 | +6.23e-04 | -3.80e-06 | -1.79e-04 |
| y_frozen24 | A+Mv | 10.0 | 10.0 | 0.8921 | 0.8920 | -1.05e-04 | -4.17e-04 | +1.15e-09 | +6.62e-04 |
| y_frozen24 | A+S+T+M | 10.0 | 10.0 | 0.7943 | 0.7997 | +5.37e-03 | -5.09e-05 | +2.73e-05 | -3.03e-02 |
| y_frozen24 | A+S+T+M placebo | 0.1 | 0.1 | 0.9295 | 0.9295 | +5.17e-08 | +4.26e-07 | +1.20e-05 | -2.13e-07 |


## By source and metric

| Source | Metric | Compared | Match | Differ | Largest difference |
|---|---|---|---|---|---|
| feature_families/crowding/results/fits.csv | iterations | 8 | 8 | 0 | 0.00e+00 |
| feature_families/crowding/results/fits.csv | val_logloss | 8 | 8 | 0 | 2.78e-17 |
| feature_families/crowding/results/scores.csv | auroc | 16 | 16 | 0 | 0.00e+00 |
| feature_families/crowding/results/scores.csv | auroc_trader_hi | 16 | 16 | 0 | 0.00e+00 |
| feature_families/crowding/results/scores.csv | auroc_trader_lo | 16 | 16 | 0 | 0.00e+00 |
| feature_families/crowding/results/scores.csv | brier | 16 | 16 | 0 | 0.00e+00 |
| feature_families/crowding/results/scores.csv | logloss | 16 | 16 | 0 | 0.00e+00 |
| feature_families/crowding/results/scores.csv | rows | 16 | 16 | 0 | 0.00e+00 |
| feature_families/path/work/evaluate.log | iterations | 1 | 1 | 0 | 0.00e+00 |
| feature_families/path/work/evaluate.log | val_logloss | 20 | 20 | 0 | 4.93e-06 |
| feature_families/regime/results/fits.csv | iterations | 9 | 9 | 0 | 0.00e+00 |
| feature_families/regime/results/fits.csv | val_logloss | 9 | 9 | 0 | 2.78e-17 |
| feature_families/regime/results/scores.csv | auroc | 18 | 18 | 0 | 0.00e+00 |
| feature_families/regime/results/scores.csv | auroc_trader_hi | 18 | 18 | 0 | 0.00e+00 |
| feature_families/regime/results/scores.csv | auroc_trader_lo | 18 | 18 | 0 | 0.00e+00 |
| feature_families/regime/results/scores.csv | brier | 18 | 18 | 0 | 0.00e+00 |
| feature_families/regime/results/scores.csv | logloss | 18 | 18 | 0 | 0.00e+00 |
| feature_families/regime/results/scores.csv | rows | 18 | 18 | 0 | 0.00e+00 |
| liquidation_hazard/results/fits.csv | C | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/fits.csv | iterations | 9 | 9 | 0 | 0.00e+00 |
| liquidation_hazard/results/fits.csv | val_logloss | 21 | 21 | 0 | 2.78e-17 |
| liquidation_hazard/results/fits_embargo.csv | C | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/fits_embargo.csv | iterations | 9 | 9 | 0 | 0.00e+00 |
| liquidation_hazard/results/fits_embargo.csv | val_logloss | 21 | 21 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | auroc | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | auroc_trader_hi | 42 | 42 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | auroc_trader_lo | 42 | 42 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | barrier_auroc | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | barrier_brier | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | barrier_logloss | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | brier | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | logloss | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | prevalence | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores.csv | rows | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | auroc | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | auroc_trader_hi | 42 | 42 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | auroc_trader_lo | 42 | 42 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | barrier_auroc | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | barrier_brier | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | barrier_logloss | 12 | 12 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | brier | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | logloss | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | prevalence | 84 | 84 | 0 | 0.00e+00 |
| liquidation_hazard/results/scores_embargo.csv | rows | 84 | 84 | 0 | 0.00e+00 |
| liquidation_isolation/results/t4_placebo.csv | auroc | 18 | 18 | 0 | 5.66e-14 |
| liquidation_isolation/results/t4_placebo.csv | barrier_auroc | 2 | 1 | 1 | 1.33e-04 |
| liquidation_isolation/results/t4_placebo.csv | d_auroc_vs_barrier | 18 | 9 | 9 | 1.33e-04 |
| liquidation_isolation/results/t4_placebo_fits.json | C | 1 | 1 | 0 | 0.00e+00 |
| liquidation_isolation/results/t4_placebo_fits.json | iterations | 3 | 3 | 0 | 0.00e+00 |
| liquidation_isolation/results/t4_placebo_fits.json | val_logloss | 4 | 4 | 0 | 4.67e-11 |
| liquidation_market/results/prepare.json | prevalence | 1 | 1 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | auroc | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | auroc_day_hi | 42 | 0 | 42 | 3.52e-02 |
| liquidation_market/results/scores_y24.csv | auroc_day_lo | 42 | 0 | 42 | 3.95e-02 |
| liquidation_market/results/scores_y24.csv | auroc_trader_hi | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | auroc_trader_lo | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | barrier_auroc | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | barrier_brier | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | barrier_logloss | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | brier | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | logloss | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | prevalence | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y24.csv | rows | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | auroc | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | auroc_day_hi | 42 | 0 | 42 | 1.53e-02 |
| liquidation_market/results/scores_y_ep.csv | auroc_day_lo | 42 | 0 | 42 | 2.37e-02 |
| liquidation_market/results/scores_y_ep.csv | auroc_trader_hi | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | auroc_trader_lo | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | barrier_auroc | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | barrier_brier | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | barrier_logloss | 2 | 2 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | brier | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | logloss | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | prevalence | 42 | 42 | 0 | 0.00e+00 |
| liquidation_market/results/scores_y_ep.csv | rows | 42 | 42 | 0 | 0.00e+00 |
| liquidation_stops/results/fits.csv | C | 18 | 18 | 0 | 0.00e+00 |
| liquidation_stops/results/fits.csv | iterations | 15 | 15 | 0 | 0.00e+00 |
| liquidation_stops/results/fits.csv | val_logloss | 33 | 33 | 0 | 2.78e-17 |
| liquidation_stops/results/scores.csv | auroc | 132 | 132 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | auroc_trader_hi | 66 | 66 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | auroc_trader_lo | 66 | 66 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | barrier_auroc | 12 | 12 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | barrier_brier | 12 | 12 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | barrier_logloss | 12 | 12 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | brier | 132 | 132 | 0 | 1.39e-17 |
| liquidation_stops/results/scores.csv | logloss | 132 | 132 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | prevalence | 132 | 132 | 0 | 0.00e+00 |
| liquidation_stops/results/scores.csv | rows | 132 | 132 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_check.json | auroc | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_check.json | iterations | 1 | 1 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_check.json | logloss | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_check.json | val_logloss | 1 | 1 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_ciai.log | iterations | 1 | 1 | 0 | 0.00e+00 |
| midterm_followups/collateral_gate/work/fit_gc_ciai.log | val_logloss | 1 | 1 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | C | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | auroc | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | auroc_day_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | auroc_day_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | auroc_trader_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | auroc_trader_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | barrier_auroc | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | barrier_brier | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | barrier_logloss | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | brier | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | d_auroc_vs_barrier | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | logloss | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | mean_pred | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/frozen_label/results.json | prevalence | 4 | 4 | 0 | 1.72e-15 |
| midterm_followups/frozen_label/results.json | val_logloss | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/market128/fits.csv | C | 18 | 18 | 0 | 0.00e+00 |
| midterm_followups/market128/fits.csv | iterations | 16 | 16 | 0 | 0.00e+00 |
| midterm_followups/market128/fits.csv | val_logloss | 34 | 34 | 0 | 4.63e-12 |
| midterm_followups/market128/scores.csv | auroc | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | auroc_day_hi | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | auroc_day_lo | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | auroc_trader_hi | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | auroc_trader_lo | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | brier | 68 | 68 | 0 | 5.50e-12 |
| midterm_followups/market128/scores.csv | logloss | 68 | 68 | 0 | 1.30e-11 |
| midterm_followups/market128/scores.csv | mean_pred | 68 | 68 | 0 | 2.62e-08 |
| midterm_followups/market128/scores.csv | prevalence | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/scores.csv | rows | 68 | 68 | 0 | 0.00e+00 |
| midterm_followups/market128/timesplit.csv | auroc | 16 | 16 | 0 | 6.29e-14 |
| midterm_followups/market128/timesplit.csv | logloss | 16 | 16 | 0 | 0.00e+00 |
| midterm_followups/market128/timesplit.csv | mean_pred | 8 | 8 | 0 | 8.59e-12 |
| midterm_followups/market128/timesplit.csv | prevalence | 8 | 8 | 0 | 0.00e+00 |
| midterm_followups/market128/timesplit.csv | rows | 16 | 16 | 0 | 0.00e+00 |
| midterm_followups/market128/timesplit.csv | ts_iterations | 8 | 8 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | C | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | auroc | 10 | 10 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | brier | 10 | 10 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | fit80_logloss | 5 | 5 | 0 | 8.33e-17 |
| midterm_followups/model_capacity/gaps.csv | gap_auroc_day_hi | 5 | 5 | 0 | 6.94e-18 |
| midterm_followups/model_capacity/gaps.csv | gap_auroc_day_lo | 5 | 5 | 0 | 1.39e-17 |
| midterm_followups/model_capacity/gaps.csv | gap_auroc_trader_hi | 5 | 5 | 0 | 6.94e-18 |
| midterm_followups/model_capacity/gaps.csv | gap_auroc_trader_lo | 5 | 5 | 0 | 1.39e-17 |
| midterm_followups/model_capacity/gaps.csv | iterations | 3 | 3 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | logloss | 10 | 10 | 0 | 2.78e-17 |
| midterm_followups/model_capacity/gaps.csv | test_minus_validation_auroc | 5 | 5 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps.csv | train_logloss_full | 5 | 5 | 0 | 8.33e-17 |
| midterm_followups/model_capacity/gaps.csv | val_logloss | 5 | 5 | 0 | 8.33e-17 |
| midterm_followups/model_capacity/gaps_cap3000.csv | C | 2 | 2 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | auroc | 10 | 10 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | brier | 10 | 10 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | fit80_logloss | 5 | 5 | 0 | 6.94e-17 |
| midterm_followups/model_capacity/gaps_cap3000.csv | gap_auroc_day_hi | 5 | 5 | 0 | 6.94e-18 |
| midterm_followups/model_capacity/gaps_cap3000.csv | gap_auroc_day_lo | 5 | 5 | 0 | 1.39e-17 |
| midterm_followups/model_capacity/gaps_cap3000.csv | gap_auroc_trader_hi | 5 | 5 | 0 | 6.94e-18 |
| midterm_followups/model_capacity/gaps_cap3000.csv | gap_auroc_trader_lo | 5 | 5 | 0 | 6.94e-18 |
| midterm_followups/model_capacity/gaps_cap3000.csv | iterations | 3 | 3 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | logloss | 10 | 10 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | test_minus_validation_auroc | 5 | 5 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/gaps_cap3000.csv | train_logloss_full | 5 | 5 | 0 | 8.33e-17 |
| midterm_followups/model_capacity/gaps_cap3000.csv | val_logloss | 5 | 5 | 0 | 8.33e-17 |
| midterm_followups/model_capacity/scores.csv | auroc | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | auroc_day_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | auroc_day_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | auroc_trader_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | auroc_trader_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | brier | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | logloss | 35 | 35 | 0 | 2.78e-17 |
| midterm_followups/model_capacity/scores.csv | prevalence | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores.csv | rows | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | auroc | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | auroc_day_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | auroc_day_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | auroc_trader_hi | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | auroc_trader_lo | 15 | 15 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | brier | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | logloss | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | prevalence | 35 | 35 | 0 | 0.00e+00 |
| midterm_followups/model_capacity/scores_cap3000.csv | rows | 35 | 35 | 0 | 0.00e+00 |
| trader_persistence/results/p3_fits.csv | C | 18 | 18 | 0 | 0.00e+00 |
| trader_persistence/results/p3_fits.csv | iterations | 18 | 18 | 0 | 0.00e+00 |
| trader_persistence/results/p3_fits.csv | val_logloss | 36 | 36 | 0 | 0.00e+00 |
| trader_persistence/results/p3_scores.csv | auroc | 72 | 72 | 0 | 0.00e+00 |
| trader_persistence/results/p3_scores.csv | brier | 72 | 72 | 0 | 1.39e-17 |
| trader_persistence/results/p3_scores.csv | logloss | 72 | 72 | 0 | 5.55e-17 |
| trader_persistence/results/p3_scores.csv | prevalence | 72 | 72 | 0 | 0.00e+00 |
| trader_persistence/results/p3_scores.csv | rows | 72 | 72 | 0 | 0.00e+00 |
| trader_persistence/results/p3_scores.csv | traders | 72 | 72 | 0 | 0.00e+00 |


## Every value that differs, apart from the day intervals

| Source | Line | Study | Target | Features | Model | Where | Metric | Published | Ours | Difference | Class |
|---|---|---|---|---|---|---|---|---|---|---|---|
| liquidation_isolation/results/t4_placebo.csv | 2 | hazard | y24 | A | hgb | y24|test|all | d_auroc_vs_barrier | -0.0045189759 | -0.004385767 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 5 | hazard | y24 | A | logistic | y24|test|all | d_auroc_vs_barrier | 0.0031092979 | 0.0032425067 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 3 | hazard | y24 | A+S | hgb | y24|test|all | d_auroc_vs_barrier | 0.0021589449 | 0.0022921537 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 4 | hazard | y24 | A+S+T | hgb | y24|test|all | d_auroc_vs_barrier | 0.0068058212 | 0.00693903 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 6 | hazard | y24 | A+S+T | logistic | y24|test|all | d_auroc_vs_barrier | 0.0063325749 | 0.0064657837 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 7 | hazard | y24 | arith_cal | logistic | y24|test|all | barrier_auroc | 0.87867679 | 0.87854358 | -1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 8 | isolation | y24 | A+S+T placebo | hgb_seed0 | y24|test|all | d_auroc_vs_barrier | -0.0016818546 | -0.0015486458 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 10 | isolation | y24 | A+S+T placebo | hgb_seed1 | y24|test|all | d_auroc_vs_barrier | 0.0013844093 | 0.0015176181 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 11 | isolation | y24 | A+S+T placebo | hgb_seed2 | y24|test|all | d_auroc_vs_barrier | -0.00090444083 | -0.00077123197 | +1.33e-04 | formula rank |
| liquidation_isolation/results/t4_placebo.csv | 9 | isolation | y24 | A+S+T placebo | logistic_seed0 | y24|test|all | d_auroc_vs_barrier | -0.00074049811 | -0.00060728925 | +1.33e-04 | formula rank |


## Published rows with no harness row

| Source | Rows | Examples |
|---|---|---|
| feature_families/crowding/results/scores.csv | 8 | y24 A before_dec19 (subset not in the harness); y24 A+crowding before_dec19 (subset not in the harness); y24 A+S+T before_dec19 (subset not in the harness) |
| liquidation_hazard/results/scores.csv | 4 | y_sim24 (check) arith_cal logistic all (check label, no harness row); y_sim24 (check) A hgb all (check label, no harness row); y_sim24 (check) A+S+T hgb all (check label, no harness row) |
| liquidation_hazard/results/scores_embargo.csv | 4 | y_sim24 (check) arith_cal logistic all (check label, no harness row); y_sim24 (check) A hgb all (check label, no harness row); y_sim24 (check) A+S+T hgb all (check label, no harness row) |
| liquidation_isolation/results/t4_placebo.csv | 15 | test-time shuffle of S+T, A+S+T HGB, seed 0 (test-time shuffle, no refit); test-time shuffle of S+T, A+S+T HGB, seed 1 (test-time shuffle, no refit); test-time shuffle of S+T, A+S+T HGB, seed 2 (test-time shuffle, no refit) |
| liquidation_market/results/scores_y24.csv | 20 | y24 A+S (ref) hgb all (not refitted in the experiment or copied from hazard); y24 A+S (ref) hgb in_band (not refitted in the experiment or copied from hazard); y24 A+S (ref) logistic all (not refitted in the experiment or copied from hazard) |
| liquidation_market/results/scores_y_ep.csv | 20 | y_ep A+S (ref) hgb all (not refitted in the experiment or copied from hazard); y_ep A+S (ref) hgb in_band (not refitted in the experiment or copied from hazard); y_ep A+S (ref) logistic all (not refitted in the experiment or copied from hazard) |
| liquidation_stops/results/scores.csv | 112 | y24 arith_raw formula v2 (label or subset not in the harness); y24 arith_raw formula sl_live (label or subset not in the harness); y24 arith_raw formula v2_no_sl (label or subset not in the harness) |
| midterm_followups/frozen_label/results.json | 7 | scores.y24.calibrated arithmetic (y_frozen24 fit) (recalibrated output or not scored in the harness); scores.y24.A logistic, recalibrated on train y_frozen24 (recalibrated output or not scored in the harness); scores.y24.A+S+T hgb, recalibrated on train y_frozen24 (recalibrated output or not scored in the harness) |
| midterm_followups/model_capacity/scores.csv | 7 | test const_train all (constant, no harness row); test const_train in_band (constant, no harness row); test const_train with_history (constant, no harness row) |
| midterm_followups/model_capacity/scores_cap3000.csv | 7 | test const_train all (constant, no harness row); test const_train in_band (constant, no harness row); test const_train with_history (constant, no harness row) |


## What cannot be checked

`liquidation_market` kept no fits file, so iterations and C for its market configurations have no published value, and the exact match of AUROC, log loss and Brier is the only evidence. `path` has no published test score, and its check is validation log loss to the five decimals of `work/evaluate.log`. The `persistence` published intervals use seed 17 and the harness seed 0, so its intervals were not compared.
