# Train, validation and test scores for every liquidation model

Every number on this page is read by `make_results.py` from `side_by_side.csv`, `scores_long.csv` and `reproduction.csv`, which come from the fits in `out/`. `reproduction.md` holds the comparison with published values and the cause of the logistic differences. `recorded.md` holds the drawdown-line models, which have no train or validation AUROC and no barrier.

## What was run

We refitted 237 configurations with each experiment's own procedure and scored every one on every split beside the barrier probability on the same rows. Trees ran on the cluster, in Slurm jobs 365498 and 365917 and a few gate runs through srun, and they match across machines. Logistic fits ran where their experiment ran, because their stopping point depends on the numerical environment (`reproduction.md`). So `market128` logistic fits ran on the cluster with OpenBLAS at 4 threads and all other logistic fits ran on the Mac. No row from 2025 onwards was read.

| Study | Source | Configurations | Scored on test | Published values compared | Differ by more than 1e-6 |
|---|---|---|---|---|---|
| hazard | liquidation_hazard/fit_models.py | 28 | 28 | 1971 | 6 |
| hazard_embargo | liquidation_hazard/fit_models.py embargo | 21 | 21 | 582 | 0 |
| capacity | model_capacity/fit.py | 5 | 5 | 310 | 0 |
| collateral | collateral_gate/fit_gc.py | 1 | 1 | 4 | 0 |
| stops | liquidation_stops/fit_models.py | 12 | 12 | 312 | 0 |
| market128 | market128/fit.py | 24 | 24 | 582 | 0 |
| liq_market | liquidation_market/fit_market.py | 75 | 42 | 769 | 168 |
| regime | feature_families/regime/evaluate.py | 6 | 6 | 84 | 0 |
| crowding | feature_families/crowding/evaluate.py | 5 | 5 | 70 | 0 |
| isolation | liquidation_isolation/t4_placebo.py | 4 | 4 | 24 | 4 |
| path | feature_families/path/evaluate.py, confirm fits | 19 | 0 | 19 | 0 |
| path_base | feature_families/path/evaluate.py, base fit | 1 | 0 | 2 | 0 |
| persistence | trader_persistence/p3_predict.py | 36 | 36 | 504 | 0 |


Across all sources 5233 published values were compared and 178 differ. All of those are differences of definition explained in `reproduction.md`, and none is a harness bug. Values that an earlier study carries are counted under that study in the table, so the counts are attributions and not one row per experiment.

## How to read the columns

Train is the 80% model on its own rows, so it is an in-sample score of the model that chose the iterations or C and not of the model the paper scores. The full refit on all training rows is `train_refit` in `scores_long.csv`.

Validation is the 80% model on the held-out 20% of training traders, on the same calendar days as the fit. Iterations and C are chosen on it, so it is mildly optimistic for the model and not for the barrier, which has no fitted parameter.

September (`ts_september`) is a model fitted on all July and August traders at the iterations or C chosen there and scored on every September row. `ts_same_days`, in `scores_long.csv`, is the July and August fit scored on its held-out traders. Test is the full refit on the October to December quarter, which is the score the paper reports, and `test_fit80` in `scores_long.csv` is the 80% model on the same quarter.

The barrier is p_arith, a closed-form first-passage probability with no fitted parameter, scored on exactly the same rows, so any change in its score between splits is a change of population. Its AUROC is on the published clip at 1e-6. Lead is the model minus the barrier on one split. `in_band` keeps rows with p_arith in [1%, 30%], which removes the rows the barrier sorts easily, so band scores are lower and band leads larger by construction.

Train minus validation, validation minus test and the barrier's validation minus test are AUROC differences. Excess decay is the model's validation minus test less the barrier's, which is the validation lead minus the test lead, so a positive value says validation overstated the lead on test. Its interval pairs test draw b with validation draw b as `model_capacity/score.py` does, and since the two draws resample different rows that pairing only combines them. Intervals are the 2.5 and 97.5 percentiles of 200 whole-trader draws (t) and 200 calendar-day draws (d). Test uses the seeds of the published runs.

Accuracy is the weighted share correct at p >= 0.5 and Majority is always predicting the larger class on those rows. The barrier is not calibrated, so its accuracy at 0.5 mostly measures that, and AUROC does not. All metrics are weighted by w. `test_scored` says whether a row has a test column at all and `test_published` whether a published test AUROC exists for it.

## Main table

These are the paper's models. All rows.

| Model | AUROC train | validation | September | test | Barrier train | validation | September | test | Lead validation | September | test | Lead test, 95% trader and day |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tree gate | 0.973 | 0.940 | 0.924 | 0.885 | 0.909 | 0.908 | 0.919 | 0.879 | +0.032 | +0.004 | +0.007 | t +0.004, +0.010; d +0.004, +0.010 |
| logistic gate | 0.926 | 0.925 | 0.924 | 0.885 | 0.909 | 0.908 | 0.919 | 0.879 | +0.017 | +0.004 | +0.006 | t +0.004, +0.009; d +0.004, +0.009 |
| position-only gate | 0.916 | 0.915 | 0.923 | 0.882 | 0.909 | 0.908 | 0.919 | 0.879 | +0.007 | +0.004 | +0.003 | t +0.001, +0.005; d +0.001, +0.006 |
| barrier gate | 0.909 | 0.908 | 0.919 | 0.879 | 0.909 | 0.908 | 0.919 | 0.879 | +0.000 | +0.000 | +0.000 |  |
| half-loss gate on the half-loss label | 0.933 | 0.874 | 0.852 | 0.787 | 0.782 | 0.790 | 0.836 | 0.782 | +0.084 | +0.016 | +0.006 | t +0.000, +0.012; d -0.004, +0.014 |
| barrier on the half-loss label | 0.782 | 0.790 | 0.836 | 0.782 | 0.782 | 0.790 | 0.836 | 0.782 | +0.000 | +0.000 | +0.000 |  |
| collateral-weighted | 0.942 | 0.925 | 0.912 | 0.876 | 0.909 | 0.908 | 0.919 | 0.879 | +0.017 | -0.007 | -0.002 | t -0.005, +0.001; d -0.007, +0.002 |
| tree gate on the fixed-position label | 0.960 | 0.953 | 0.939 | 0.915 | 0.949 | 0.950 | 0.950 | 0.929 | +0.003 | -0.011 | -0.013 | t -0.015, -0.011; d -0.017, -0.010 |
| logistic gate on the fixed-position label | 0.948 | 0.947 | 0.941 | 0.914 | 0.949 | 0.950 | 0.950 | 0.929 | -0.002 | -0.009 | -0.014 | t -0.016, -0.013; d -0.017, -0.011 |
| position-only gate on the fixed-position label | 0.950 | 0.951 | 0.949 | 0.920 | 0.949 | 0.950 | 0.950 | 0.929 | +0.001 | -0.001 | -0.008 | t -0.010, -0.007; d -0.011, -0.006 |
| barrier on the fixed-position label | 0.949 | 0.950 | 0.950 | 0.929 | 0.949 | 0.950 | 0.950 | 0.929 | +0.000 | +0.000 | +0.000 |  |


The band, p_arith in [1%, 30%].

| Model | AUROC train | validation | September | test | Barrier train | validation | September | test | Lead validation | September | test | Lead test, 95% trader and day |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tree gate | 0.964 | 0.853 | 0.755 | 0.748 | 0.632 | 0.631 | 0.667 | 0.662 | +0.222 | +0.088 | +0.086 | t +0.053, +0.116; d +0.053, +0.126 |
| logistic gate | 0.777 | 0.746 | 0.727 | 0.713 | 0.632 | 0.631 | 0.667 | 0.662 | +0.115 | +0.060 | +0.051 | t +0.024, +0.081; d +0.016, +0.082 |
| position-only gate | 0.689 | 0.698 | 0.726 | 0.700 | 0.632 | 0.631 | 0.667 | 0.662 | +0.067 | +0.059 | +0.039 | t +0.014, +0.059; d +0.011, +0.068 |
| barrier gate | 0.632 | 0.631 | 0.667 | 0.662 | 0.632 | 0.631 | 0.667 | 0.662 | +0.000 | +0.000 | +0.000 |  |
| half-loss gate on the half-loss label | 0.876 | 0.740 | 0.667 | 0.656 | 0.540 | 0.570 | 0.565 | 0.571 | +0.171 | +0.103 | +0.084 | t +0.064, +0.102; d +0.062, +0.107 |
| barrier on the half-loss label | 0.540 | 0.570 | 0.565 | 0.571 | 0.540 | 0.570 | 0.565 | 0.571 | +0.000 | +0.000 | +0.000 |  |
| collateral-weighted | 0.888 | 0.830 | 0.708 | 0.732 | 0.632 | 0.631 | 0.667 | 0.662 | +0.199 | +0.041 | +0.070 | t +0.040, +0.096; d +0.032, +0.103 |
| tree gate on the fixed-position label | 0.834 | 0.782 | 0.695 | 0.703 | 0.655 | 0.665 | 0.674 | 0.662 | +0.117 | +0.020 | +0.041 | t +0.022, +0.058; d +0.013, +0.073 |
| logistic gate on the fixed-position label | 0.713 | 0.701 | 0.647 | 0.649 | 0.655 | 0.665 | 0.674 | 0.662 | +0.036 | -0.028 | -0.013 | t -0.029, +0.004; d -0.035, +0.011 |
| position-only gate on the fixed-position label | 0.684 | 0.691 | 0.680 | 0.655 | 0.655 | 0.665 | 0.674 | 0.662 | +0.026 | +0.005 | -0.006 | t -0.021, +0.008; d -0.027, +0.017 |
| barrier on the fixed-position label | 0.655 | 0.665 | 0.674 | 0.662 | 0.655 | 0.665 | 0.674 | 0.662 | +0.000 | +0.000 | +0.000 |  |


Gaps and accuracy, all rows.

| Model | Train minus validation | Validation minus test | Barrier validation minus test | Excess decay | Excess decay, 95% trader and day | Accuracy validation | Barrier | Majority | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tree gate | +0.033 | +0.054 | +0.030 | +0.025 | t +0.016, +0.031; d +0.016, +0.036 | 0.929 | 0.851 | 0.919 | 0.883 | 0.797 | 0.876 |
| logistic gate | +0.001 | +0.040 | +0.030 | +0.010 | t +0.004, +0.015; d +0.005, +0.016 | 0.923 | 0.851 | 0.919 | 0.883 | 0.797 | 0.876 |
| position-only gate | +0.001 | +0.033 | +0.030 | +0.004 | t -0.000, +0.007; d -0.001, +0.009 | 0.923 | 0.851 | 0.919 | 0.883 | 0.797 | 0.876 |
| barrier gate | +0.001 | +0.030 | +0.030 | +0.000 |  | 0.851 | 0.851 | 0.919 | 0.797 | 0.797 | 0.876 |
| half-loss gate on the half-loss label | +0.058 | +0.087 | +0.008 | +0.079 | t +0.061, +0.094; d +0.058, +0.101 | 0.863 | 0.807 | 0.846 | 0.806 | 0.757 | 0.803 |
| barrier on the half-loss label | -0.008 | +0.008 | +0.008 | +0.000 |  | 0.807 | 0.807 | 0.846 | 0.757 | 0.757 | 0.803 |
| collateral-weighted | +0.016 | +0.049 | +0.030 | +0.020 | t +0.012, +0.027; d +0.009, +0.031 | 0.922 | 0.851 | 0.919 | 0.879 | 0.797 | 0.876 |
| tree gate on the fixed-position label | +0.007 | +0.038 | +0.021 | +0.017 | t +0.012, +0.021; d +0.009, +0.025 | 0.836 | 0.900 | 0.805 | 0.781 | 0.865 | 0.740 |
| logistic gate on the fixed-position label | +0.001 | +0.033 | +0.021 | +0.012 | t +0.008, +0.015; d +0.007, +0.018 | 0.831 | 0.900 | 0.805 | 0.786 | 0.865 | 0.740 |
| position-only gate on the fixed-position label | -0.001 | +0.031 | +0.021 | +0.010 | t +0.007, +0.012; d +0.006, +0.014 | 0.826 | 0.900 | 0.805 | 0.779 | 0.865 | 0.740 |
| barrier on the fixed-position label | -0.000 | +0.021 | +0.021 | +0.000 |  | 0.900 | 0.900 | 0.805 | 0.865 | 0.865 | 0.740 |


Gaps and accuracy, the band.

| Model | Train minus validation | Validation minus test | Barrier validation minus test | Excess decay | Excess decay, 95% trader and day | Accuracy validation | Barrier | Majority | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tree gate | +0.111 | +0.105 | -0.031 | +0.136 | t +0.073, +0.206; d +0.053, +0.200 | 0.955 | 0.949 | 0.949 | 0.951 | 0.953 | 0.953 |
| logistic gate | +0.031 | +0.034 | -0.031 | +0.064 | t +0.001, +0.121; d -0.004, +0.124 | 0.949 | 0.949 | 0.949 | 0.952 | 0.953 | 0.953 |
| position-only gate | -0.010 | -0.002 | -0.031 | +0.029 | t -0.026, +0.080; d -0.039, +0.090 | 0.949 | 0.949 | 0.949 | 0.953 | 0.953 | 0.953 |
| barrier gate | +0.001 | -0.031 | -0.031 | +0.000 |  | 0.949 | 0.949 | 0.949 | 0.953 | 0.953 | 0.953 |
| half-loss gate on the half-loss label | +0.136 | +0.085 | -0.002 | +0.086 | t +0.044, +0.134; d +0.029, +0.149 | 0.812 | 0.802 | 0.802 | 0.814 | 0.831 | 0.831 |
| barrier on the half-loss label | -0.029 | -0.002 | -0.002 | +0.000 |  | 0.802 | 0.802 | 0.802 | 0.831 | 0.831 | 0.831 |
| collateral-weighted | +0.058 | +0.098 | -0.031 | +0.129 | t +0.067, +0.201; d +0.047, +0.194 | 0.951 | 0.949 | 0.949 | 0.951 | 0.953 | 0.953 |
| tree gate on the fixed-position label | +0.052 | +0.079 | +0.003 | +0.075 | t +0.030, +0.120; d -0.010, +0.154 | 0.855 | 0.845 | 0.845 | 0.879 | 0.880 | 0.880 |
| logistic gate on the fixed-position label | +0.012 | +0.053 | +0.003 | +0.049 | t +0.012, +0.087; d -0.006, +0.108 | 0.845 | 0.845 | 0.845 | 0.880 | 0.880 | 0.880 |
| position-only gate on the fixed-position label | -0.007 | +0.035 | +0.003 | +0.032 | t -0.003, +0.066; d -0.018, +0.082 | 0.845 | 0.845 | 0.845 | 0.880 | 0.880 | 0.880 |
| barrier on the fixed-position label | -0.010 | +0.003 | +0.003 | +0.000 |  | 0.845 | 0.845 | 0.845 | 0.880 | 0.880 | 0.880 |


## What the table shows for the question asked

On all rows the edge over the barrier is small, and it is already small before the test quarter. The tree gate leads by +0.032 on validation, +0.004 on September and +0.007 on test (t +0.004, +0.010; d +0.004, +0.010). The logistic gate leads by +0.006 on test and the position-only logistic by +0.003. Most of the validation lead has gone by September, the first split scored away from the fit's episode starts, so the fall is not a fourth-quarter effect alone. A fit of the same size shows this directly, since the July and August tree leads by +0.037 on its held-out traders on the same days and by +0.004 on September. The excess decay of the tree gate is +0.025 (t +0.016, +0.031; d +0.016, +0.036), which says validation overstates its lead, and 34 of the 37 models below have an excess decay with both intervals above zero. At p >= 0.5 the tree gate is right on 0.883 of test weight against 0.876 for the majority class, and the logistic gate on 0.883.

The picture differs inside the band, where the barrier has little range. There the tree gate has AUROC 0.748 against 0.662 for the barrier, a lead of +0.086 (t +0.053, +0.116; d +0.053, +0.126), and September agrees at +0.088. The position-only logistic has +0.039 there. That lead is ranking inside the band and does not become accuracy at 0.5, where the tree gate scores 0.951 against a majority rate of 0.953.

On the fixed-position label, which removes what the trader did afterwards, the barrier is hard to beat. The tree gate scores 0.915 against 0.929, a lead of -0.013, and a tree fitted directly on that label scores 0.925. Only the market blocks fitted on that label pass it, with A+S+T+M trees at 0.936 on test and 0.991 on validation and their shuffled copy at 0.927 on test and 0.971 on validation.

Among the 37 distinct non-placebo y24 models fitted on the decision rows, 21 have a test lead whose trader and day intervals both lie above zero on all rows, and 31 in the band. The largest all-row lead is +0.016 (stops, A+S+T+O, hgb) and the largest band lead is +0.147 (market128, A+S+T+M, hgb). No interval on this page is adjusted for the number of rows.

More capacity does not move the test score. The trees already overfit, with train minus validation at +0.033 for the tree gate against +0.001 for the logistic gate, and larger leaves or a longer cap change the test AUROC by at most 0.0019. The table below is y24 on A+S+T. The learning curve is a separate study and is not on this page.

| Trees | Iterations | AUROC train | validation | September | test | Lead test | Band test | Band lead test |
|---|---|---|---|---|---|---|---|---|
| leaf 100, cap 600, the tree gate | 490 | 0.973 | 0.940 | 0.924 | 0.885 | +0.007 | 0.748 | +0.086 |
| leaf 100, cap 3000 | 688 | 0.980 | 0.940 | 0.924 | 0.884 | +0.005 | 0.744 | +0.082 |
| leaf 500, cap 600 | 544 | 0.974 | 0.939 | 0.923 | 0.885 | +0.006 | 0.750 | +0.088 |
| leaf 5690, cap 600 | 599 | 0.961 | 0.937 | 0.923 | 0.885 | +0.006 | 0.741 | +0.079 |
| leaf 5690, cap 3000 | 869 | 0.968 | 0.937 | 0.923 | 0.884 | +0.005 | 0.740 | +0.078 |


The feature blocks are not all alike, and the placebos are the check. Position alone on trees scores -0.004 against the barrier on test. Adding S+T gives +0.007, and the same fit with S+T shuffled in training gives -0.002, or +0.086 against +0.048 in the band, so S+T carries something. Resting orders over A+S+T give the largest all-row lead at +0.016 and +0.100 in the band. Crowding, regime and the directional market block score about the same as their shuffled copies on test or below them, even though validation mostly favours the real block, which would fit a block that mostly identifies dates, although this page does not test that. The 128-feature block over A+S+T is the exception, above its shuffled copy on test as well. The table below sets these side by side.

| y24, trees | Iterations | AUROC validation | September | test | Lead test | Day interval | Band validation | Band September | Band test | Band lead test | Day interval |
|---|---|---|---|---|---|---|---|---|---|---|---|
| crowding, real block | 594 | 0.943 | 0.917 | 0.881 | +0.003 | -0.001, +0.006 | 0.896 | 0.731 | 0.741 | +0.079 | +0.041, +0.118 |
| crowding, shuffled within day, asset and side | 413 | 0.938 | 0.920 | 0.887 | +0.009 | +0.005, +0.012 | 0.899 | 0.711 | 0.782 | +0.121 | +0.077, +0.163 |
| crowding, shuffled within period, asset and side | 130 | 0.926 | 0.922 | 0.884 | +0.005 | +0.002, +0.008 | 0.799 | 0.719 | 0.738 | +0.077 | +0.051, +0.108 |
| regime, real block | 581 | 0.941 | 0.922 | 0.883 | +0.005 | +0.002, +0.008 | 0.895 | 0.757 | 0.757 | +0.095 | +0.056, +0.141 |
| regime, shuffled | 177 | 0.922 | 0.924 | 0.883 | +0.004 | +0.001, +0.007 | 0.766 | 0.752 | 0.737 | +0.075 | +0.044, +0.105 |
| directional market block over A+S+T | 471 | 0.939 | 0.926 | 0.887 | +0.009 | +0.006, +0.012 | 0.843 | 0.741 | 0.750 | +0.088 | +0.056, +0.125 |
| the same, shifted 7 days | 545 | 0.941 | 0.925 | 0.885 | +0.007 | +0.002, +0.011 | 0.863 | 0.747 | 0.731 | +0.069 | +0.039, +0.106 |
| the same, shuffled within day, asset and side | 350 | 0.938 | 0.927 | 0.891 | +0.012 | +0.009, +0.015 | 0.856 | 0.744 | 0.770 | +0.108 | +0.079, +0.142 |
| 128 market features over A+S+T | 575 | 0.948 | 0.930 | 0.892 | +0.013 | +0.008, +0.019 | 0.909 | 0.800 | 0.808 | +0.147 | +0.098, +0.192 |
| the same, shuffled | 320 | 0.937 | 0.924 | 0.887 | +0.009 | +0.006, +0.012 | 0.837 | 0.736 | 0.749 | +0.088 | +0.055, +0.126 |
| A+S+T, the tree gate | 490 | 0.940 | 0.924 | 0.885 | +0.007 | +0.004, +0.010 | 0.853 | 0.755 | 0.748 | +0.086 | +0.053, +0.126 |
| A+S+T with S+T shuffled in training, seed 0 | 551 | 0.930 | 0.919 | 0.877 | -0.002 | -0.005, +0.002 | 0.852 | 0.735 | 0.710 | +0.048 | +0.014, +0.084 |
| resting orders O over A+S+T | 523 | 0.943 | 0.930 | 0.894 | +0.016 | +0.012, +0.019 | 0.858 | 0.750 | 0.761 | +0.100 | +0.064, +0.140 |
| resting orders O over A | 491 | 0.932 | 0.930 | 0.890 | +0.011 | +0.007, +0.014 | 0.817 | 0.777 | 0.738 | +0.077 | +0.041, +0.109 |
| A alone, trees | 574 | 0.927 | 0.923 | 0.874 | -0.004 | -0.008, -0.001 | 0.822 | 0.761 | 0.706 | +0.044 | +0.004, +0.075 |


At the episode level, on `persistence` with the liq label, the barrier at the first decision scores 0.800 on test and the best row is S0H hgb at 0.833, a lead of +0.032 (t +0.027, +0.038; d +0.025, +0.040). This scores an episode from its first decision, so it answers a different question from the decision rows.


These are single fits, and this page has no interval on the difference between a real block and its shuffled copy. The stored draws are paired across fits, so that table can be built without refitting. This page does not cover what a gate does to liquidations or collateral, which the replay reports.

## Per-experiment tables

Each study has one row per configuration and label. `side_by_side.md` has the same rows with both subsets in full and `side_by_side.csv` has every column.

### hazard

`liquidation_hazard/fit_models.py`. y24, y_ep and y_half on A, A+S and A+S+T with logistic and trees, plus the one-input recalibrated barrier, and the fixed-position label fitted directly as market128 did. Models fitted on y24 are also scored on the fixed-position label, as the paper's model table does.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T | hgb | 490 | 0.973 | 0.940 | 0.924 | 0.885 | 0.908 | 0.919 | 0.879 | +0.032 | +0.007 | t +0.004, +0.010; d +0.004, +0.010 | +0.025 | +0.016, +0.036 | 0.853 | 0.748 | 0.662 | +0.086 | +0.053, +0.126 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb | 490 | 0.960 | 0.953 | 0.939 | 0.915 | 0.950 | 0.950 | 0.929 | +0.003 | -0.013 | t -0.015, -0.011; d -0.017, -0.010 | +0.017 | +0.009, +0.025 | 0.782 | 0.703 | 0.662 | +0.041 | +0.013, +0.073 | 0.781 | 0.865 | 0.740 |
| y24 | A+S+T | logistic | 0.1 | 0.926 | 0.925 | 0.924 | 0.885 | 0.908 | 0.919 | 0.879 | +0.017 | +0.006 | t +0.004, +0.009; d +0.004, +0.009 | +0.010 | +0.005, +0.016 | 0.746 | 0.713 | 0.662 | +0.051 | +0.016, +0.082 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | logistic | 0.1 | 0.948 | 0.947 | 0.941 | 0.914 | 0.950 | 0.950 | 0.929 | -0.002 | -0.014 | t -0.016, -0.013; d -0.017, -0.011 | +0.012 | +0.007, +0.018 | 0.701 | 0.649 | 0.662 | -0.013 | -0.035, +0.011 | 0.786 | 0.865 | 0.740 |
| y24 | A+S | hgb | 556 | 0.973 | 0.938 | 0.920 | 0.881 | 0.908 | 0.919 | 0.879 | +0.030 | +0.002 | t -0.000, +0.006; d -0.001, +0.005 | +0.028 | +0.020, +0.039 | 0.855 | 0.743 | 0.662 | +0.081 | +0.041, +0.124 | 0.881 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S | hgb | 556 | 0.961 | 0.954 | 0.940 | 0.916 | 0.950 | 0.950 | 0.929 | +0.004 | -0.013 | t -0.015, -0.011; d -0.017, -0.009 | +0.017 | +0.009, +0.026 | 0.792 | 0.709 | 0.662 | +0.048 | +0.022, +0.081 | 0.778 | 0.865 | 0.740 |
| y24 | A+S | logistic | 0.1 | 0.923 | 0.922 | 0.920 | 0.880 | 0.908 | 0.919 | 0.879 | +0.014 | +0.002 | t -0.000, +0.004; d -0.001, +0.005 | +0.012 | +0.007, +0.018 | 0.764 | 0.700 | 0.662 | +0.038 | +0.006, +0.072 | 0.881 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S | logistic | 0.1 | 0.950 | 0.949 | 0.942 | 0.916 | 0.950 | 0.950 | 0.929 | -0.001 | -0.013 | t -0.014, -0.011; d -0.016, -0.009 | +0.012 | +0.007, +0.017 | 0.715 | 0.652 | 0.662 | -0.009 | -0.032, +0.015 | 0.781 | 0.865 | 0.740 |
| y24 | A | hgb | 574 | 0.959 | 0.927 | 0.923 | 0.874 | 0.908 | 0.919 | 0.879 | +0.019 | -0.004 | t -0.007, -0.002; d -0.008, -0.001 | +0.024 | +0.016, +0.032 | 0.822 | 0.706 | 0.662 | +0.044 | +0.004, +0.075 | 0.880 | 0.797 | 0.876 |
| y24 on y_frozen24 | A | hgb | 574 | 0.958 | 0.954 | 0.947 | 0.915 | 0.950 | 0.950 | 0.929 | +0.004 | -0.013 | t -0.015, -0.012; d -0.017, -0.010 | +0.017 | +0.012, +0.023 | 0.763 | 0.689 | 0.662 | +0.028 | +0.004, +0.053 | 0.779 | 0.865 | 0.740 |
| y24 | A | logistic | 0.1 | 0.916 | 0.915 | 0.923 | 0.882 | 0.908 | 0.919 | 0.879 | +0.007 | +0.003 | t +0.001, +0.005; d +0.001, +0.006 | +0.004 | -0.001, +0.009 | 0.698 | 0.700 | 0.662 | +0.039 | +0.011, +0.068 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A | logistic | 0.1 | 0.950 | 0.951 | 0.949 | 0.920 | 0.950 | 0.950 | 0.929 | +0.001 | -0.008 | t -0.010, -0.007; d -0.011, -0.006 | +0.010 | +0.006, +0.014 | 0.691 | 0.655 | 0.662 | -0.006 | -0.027, +0.017 | 0.779 | 0.865 | 0.740 |
| y24 | arith_cal | logistic | 10.0 | 0.909 | 0.908 | 0.919 | 0.879 | 0.908 | 0.919 | 0.879 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.631 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.880 | 0.797 | 0.876 |
| y24 on y_frozen24 | arith_cal | logistic | 10.0 | 0.949 | 0.950 | 0.950 | 0.929 | 0.950 | 0.950 | 0.929 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, -0.000 | -0.000 | -0.000, +0.000 | 0.665 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.748 | 0.865 | 0.740 |
| y_ep | A+S+T | hgb | 591 | 0.941 | 0.886 | 0.859 | 0.809 | 0.806 | 0.850 | 0.795 | +0.081 | +0.014 | t +0.009, +0.020; d +0.005, +0.022 | +0.067 | +0.046, +0.087 | 0.782 | 0.677 | 0.574 | +0.103 | +0.078, +0.128 | 0.834 | 0.765 | 0.828 |
| y_ep | A+S+T | logistic | 1.0 | 0.857 | 0.861 | 0.865 | 0.792 | 0.806 | 0.850 | 0.795 | +0.055 | -0.004 | t -0.010, +0.004; d -0.015, +0.008 | +0.059 | +0.040, +0.080 | 0.721 | 0.629 | 0.574 | +0.055 | +0.028, +0.085 | 0.808 | 0.765 | 0.828 |
| y_ep | A+S | hgb | 588 | 0.933 | 0.881 | 0.848 | 0.795 | 0.806 | 0.850 | 0.795 | +0.076 | -0.000 | t -0.006, +0.006; d -0.012, +0.009 | +0.076 | +0.054, +0.096 | 0.775 | 0.654 | 0.574 | +0.080 | +0.050, +0.107 | 0.827 | 0.765 | 0.828 |
| y_ep | A+S | logistic | 1.0 | 0.850 | 0.854 | 0.856 | 0.779 | 0.806 | 0.850 | 0.795 | +0.048 | -0.017 | t -0.023, -0.010; d -0.028, -0.005 | +0.065 | +0.045, +0.088 | 0.704 | 0.600 | 0.574 | +0.026 | -0.003, +0.056 | 0.803 | 0.765 | 0.828 |
| y_ep | A | hgb | 595 | 0.908 | 0.866 | 0.851 | 0.785 | 0.806 | 0.850 | 0.795 | +0.060 | -0.010 | t -0.015, -0.006; d -0.018, -0.003 | +0.071 | +0.049, +0.089 | 0.730 | 0.622 | 0.574 | +0.048 | +0.014, +0.077 | 0.831 | 0.765 | 0.828 |
| y_ep | A | logistic | 1.0 | 0.840 | 0.843 | 0.859 | 0.776 | 0.806 | 0.850 | 0.795 | +0.037 | -0.020 | t -0.025, -0.014; d -0.030, -0.008 | +0.057 | +0.038, +0.077 | 0.688 | 0.583 | 0.574 | +0.009 | -0.023, +0.039 | 0.798 | 0.765 | 0.828 |
| y_ep | arith_cal | logistic | 10.0 | 0.795 | 0.806 | 0.850 | 0.795 | 0.806 | 0.850 | 0.795 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.567 | 0.574 | 0.574 | +0.000 | +0.000, +0.000 | 0.828 | 0.765 | 0.828 |
| y_frozen24 | A+S+T | hgb | 600 | 0.987 | 0.974 | 0.952 | 0.925 | 0.950 | 0.950 | 0.929 | +0.024 | -0.004 | t -0.005, -0.002; d -0.008, +0.000 | +0.028 | +0.020, +0.039 | 0.899 | 0.729 | 0.662 | +0.067 | +0.033, +0.106 | 0.859 | 0.865 | 0.740 |
| y_frozen24 | A+S+T | logistic | 10.0 | 0.959 | 0.959 | 0.951 | 0.931 | 0.950 | 0.950 | 0.929 | +0.009 | +0.003 | t +0.001, +0.004; d +0.001, +0.005 | +0.007 | +0.002, +0.011 | 0.774 | 0.737 | 0.662 | +0.075 | +0.056, +0.102 | 0.868 | 0.865 | 0.740 |
| y_frozen24 | A+S | hgb | 600 | 0.987 | 0.976 | 0.953 | 0.925 | 0.950 | 0.950 | 0.929 | +0.026 | -0.003 | t -0.005, -0.002; d -0.007, +0.000 | +0.029 | +0.021, +0.040 | 0.905 | 0.732 | 0.662 | +0.070 | +0.038, +0.107 | 0.859 | 0.865 | 0.740 |
| y_frozen24 | A+S | logistic | 10.0 | 0.959 | 0.959 | 0.951 | 0.932 | 0.950 | 0.950 | 0.929 | +0.009 | +0.003 | t +0.002, +0.004; d +0.001, +0.005 | +0.006 | +0.002, +0.011 | 0.773 | 0.738 | 0.662 | +0.077 | +0.057, +0.103 | 0.868 | 0.865 | 0.740 |
| y_frozen24 | A | hgb | 599 | 0.977 | 0.965 | 0.950 | 0.917 | 0.950 | 0.950 | 0.929 | +0.016 | -0.012 | t -0.013, -0.010; d -0.015, -0.008 | +0.027 | +0.021, +0.035 | 0.840 | 0.699 | 0.662 | +0.037 | +0.010, +0.069 | 0.851 | 0.865 | 0.740 |
| y_frozen24 | A | logistic | 10.0 | 0.955 | 0.955 | 0.953 | 0.931 | 0.950 | 0.950 | 0.929 | +0.006 | +0.002 | t +0.001, +0.003; d -0.000, +0.005 | +0.004 | +0.000, +0.008 | 0.727 | 0.727 | 0.662 | +0.066 | +0.047, +0.090 | 0.868 | 0.865 | 0.740 |
| y_frozen24 | arith_cal | logistic | 10.0 | 0.949 | 0.950 | 0.950 | 0.929 | 0.950 | 0.950 | 0.929 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, -0.000 | -0.000 | -0.000, +0.000 | 0.665 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.865 | 0.865 | 0.740 |
| y_half | A+S+T | hgb | 589 | 0.933 | 0.874 | 0.852 | 0.787 | 0.790 | 0.836 | 0.782 | +0.084 | +0.006 | t +0.000, +0.012; d -0.004, +0.014 | +0.079 | +0.058, +0.101 | 0.740 | 0.656 | 0.571 | +0.084 | +0.062, +0.107 | 0.806 | 0.757 | 0.803 |
| y_half | A+S+T | logistic | 10.0 | 0.849 | 0.854 | 0.851 | 0.768 | 0.790 | 0.836 | 0.782 | +0.063 | -0.014 | t -0.019, -0.008; d -0.026, -0.003 | +0.077 | +0.056, +0.099 | 0.697 | 0.609 | 0.571 | +0.038 | +0.006, +0.064 | 0.775 | 0.757 | 0.803 |
| y_half | A+S | hgb | 600 | 0.927 | 0.870 | 0.841 | 0.774 | 0.790 | 0.836 | 0.782 | +0.080 | -0.007 | t -0.013, -0.001; d -0.019, +0.002 | +0.088 | +0.067, +0.109 | 0.737 | 0.633 | 0.571 | +0.062 | +0.040, +0.086 | 0.799 | 0.757 | 0.803 |
| y_half | A+S | logistic | 10.0 | 0.843 | 0.847 | 0.843 | 0.756 | 0.790 | 0.836 | 0.782 | +0.057 | -0.025 | t -0.031, -0.019; d -0.038, -0.014 | +0.082 | +0.063, +0.105 | 0.684 | 0.585 | 0.571 | +0.013 | -0.017, +0.041 | 0.769 | 0.757 | 0.803 |
| y_half | A | hgb | 568 | 0.896 | 0.850 | 0.833 | 0.761 | 0.790 | 0.836 | 0.782 | +0.060 | -0.020 | t -0.026, -0.016; d -0.030, -0.012 | +0.080 | +0.061, +0.100 | 0.695 | 0.607 | 0.571 | +0.036 | +0.007, +0.062 | 0.803 | 0.757 | 0.803 |
| y_half | A | logistic | 10.0 | 0.831 | 0.834 | 0.842 | 0.752 | 0.790 | 0.836 | 0.782 | +0.043 | -0.030 | t -0.035, -0.025; d -0.043, -0.019 | +0.073 | +0.054, +0.094 | 0.665 | 0.566 | 0.571 | -0.005 | -0.039, +0.022 | 0.767 | 0.757 | 0.803 |
| y_half | arith_cal | logistic | 10.0 | 0.782 | 0.790 | 0.836 | 0.782 | 0.790 | 0.836 | 0.782 | -0.000 | -0.000 | t -0.000, +0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.570 | 0.571 | 0.571 | +0.000 | +0.000, +0.000 | 0.803 | 0.757 | 0.803 |


### hazard_embargo

`liquidation_hazard/fit_models.py embargo`. The same fits with training episodes that end after 2024-09-30 dropped. There is no time split here.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T | hgb | 514 | 0.975 | 0.937 |  | 0.884 | 0.908 |  | 0.879 | +0.030 | +0.005 | t +0.002, +0.008; d +0.002, +0.008 | +0.024 | +0.016, +0.032 | 0.885 | 0.732 | 0.662 | +0.070 | +0.033, +0.110 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb | 514 | 0.960 | 0.951 |  | 0.912 | 0.947 |  | 0.929 | +0.005 | -0.017 | t -0.019, -0.014; d -0.020, -0.014 | +0.021 | +0.014, +0.029 | 0.834 | 0.689 | 0.662 | +0.027 | +0.001, +0.058 | 0.783 | 0.865 | 0.740 |
| y24 | A+S+T | logistic | 1.0 | 0.925 | 0.925 |  | 0.884 | 0.908 |  | 0.879 | +0.018 | +0.005 | t +0.003, +0.008; d +0.002, +0.008 | +0.013 | +0.006, +0.020 | 0.783 | 0.708 | 0.662 | +0.046 | +0.010, +0.077 | 0.882 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | logistic | 1.0 | 0.948 | 0.945 |  | 0.912 | 0.947 |  | 0.929 | -0.002 | -0.017 | t -0.019, -0.015; d -0.020, -0.013 | +0.015 | +0.009, +0.020 | 0.729 | 0.644 | 0.662 | -0.017 | -0.040, +0.006 | 0.787 | 0.865 | 0.740 |
| y24 | A+S | hgb | 467 | 0.970 | 0.936 |  | 0.879 | 0.908 |  | 0.879 | +0.028 | +0.000 | t -0.002, +0.003; d -0.004, +0.004 | +0.028 | +0.021, +0.036 | 0.878 | 0.728 | 0.662 | +0.067 | +0.026, +0.112 | 0.880 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S | hgb | 467 | 0.960 | 0.952 |  | 0.913 | 0.947 |  | 0.929 | +0.005 | -0.016 | t -0.018, -0.014; d -0.021, -0.012 | +0.021 | +0.014, +0.030 | 0.834 | 0.696 | 0.662 | +0.035 | +0.004, +0.068 | 0.779 | 0.865 | 0.740 |
| y24 | A+S | logistic | 1.0 | 0.922 | 0.923 |  | 0.879 | 0.908 |  | 0.879 | +0.016 | +0.001 | t -0.002, +0.003; d -0.003, +0.004 | +0.015 | +0.010, +0.022 | 0.783 | 0.696 | 0.662 | +0.034 | +0.001, +0.067 | 0.880 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S | logistic | 1.0 | 0.949 | 0.947 |  | 0.914 | 0.947 |  | 0.929 | -0.000 | -0.015 | t -0.017, -0.013; d -0.018, -0.012 | +0.015 | +0.009, +0.020 | 0.738 | 0.648 | 0.662 | -0.014 | -0.036, +0.009 | 0.782 | 0.865 | 0.740 |
| y24 | A | hgb | 278 | 0.947 | 0.925 |  | 0.876 | 0.908 |  | 0.879 | +0.018 | -0.003 | t -0.005, -0.000; d -0.007, +0.000 | +0.021 | +0.014, +0.027 | 0.835 | 0.722 | 0.662 | +0.060 | +0.015, +0.093 | 0.879 | 0.797 | 0.876 |
| y24 on y_frozen24 | A | hgb | 278 | 0.957 | 0.950 |  | 0.915 | 0.947 |  | 0.929 | +0.004 | -0.014 | t -0.016, -0.012; d -0.018, -0.011 | +0.018 | +0.012, +0.024 | 0.789 | 0.697 | 0.662 | +0.035 | +0.013, +0.062 | 0.776 | 0.865 | 0.740 |
| y24 | A | logistic | 10.0 | 0.914 | 0.916 |  | 0.882 | 0.908 |  | 0.879 | +0.009 | +0.003 | t +0.001, +0.005; d +0.001, +0.006 | +0.005 | +0.000, +0.011 | 0.736 | 0.706 | 0.662 | +0.044 | +0.017, +0.071 | 0.882 | 0.797 | 0.876 |
| y24 on y_frozen24 | A | logistic | 10.0 | 0.950 | 0.949 |  | 0.920 | 0.947 |  | 0.929 | +0.002 | -0.009 | t -0.010, -0.008; d -0.011, -0.006 | +0.011 | +0.007, +0.014 | 0.723 | 0.661 | 0.662 | -0.001 | -0.022, +0.019 | 0.778 | 0.865 | 0.740 |
| y24 | arith_cal | logistic | 10.0 | 0.907 | 0.908 |  | 0.879 | 0.908 |  | 0.879 | +0.000 | -0.000 | t -0.000, -0.000; d -0.000, +0.000 | +0.000 | -0.000, +0.000 | 0.660 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.880 | 0.797 | 0.876 |
| y24 on y_frozen24 | arith_cal | logistic | 10.0 | 0.949 | 0.947 |  | 0.929 | 0.947 |  | 0.929 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, -0.000 | +0.000 | -0.000, +0.000 | 0.686 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.748 | 0.865 | 0.740 |
| y_ep | A+S+T | hgb | 493 | 0.939 | 0.884 |  | 0.794 | 0.796 |  | 0.795 | +0.088 | -0.001 | t -0.008, +0.007; d -0.012, +0.009 | +0.089 | +0.071, +0.108 | 0.767 | 0.661 | 0.574 | +0.087 | +0.059, +0.112 | 0.828 | 0.765 | 0.828 |
| y_ep | A+S+T | logistic | 10.0 | 0.865 | 0.862 |  | 0.786 | 0.796 |  | 0.795 | +0.066 | -0.009 | t -0.016, -0.001; d -0.021, +0.004 | +0.075 | +0.056, +0.094 | 0.709 | 0.630 | 0.574 | +0.056 | +0.028, +0.085 | 0.802 | 0.765 | 0.828 |
| y_ep | A+S | hgb | 532 | 0.936 | 0.881 |  | 0.780 | 0.796 |  | 0.795 | +0.085 | -0.016 | t -0.022, -0.009; d -0.029, -0.005 | +0.101 | +0.084, +0.121 | 0.763 | 0.641 | 0.574 | +0.068 | +0.034, +0.096 | 0.824 | 0.765 | 0.828 |
| y_ep | A+S | logistic | 1.0 | 0.857 | 0.857 |  | 0.773 | 0.796 |  | 0.795 | +0.061 | -0.022 | t -0.029, -0.016; d -0.034, -0.010 | +0.083 | +0.066, +0.104 | 0.693 | 0.602 | 0.574 | +0.029 | -0.000, +0.057 | 0.797 | 0.765 | 0.828 |
| y_ep | A | hgb | 441 | 0.907 | 0.866 |  | 0.769 | 0.796 |  | 0.795 | +0.070 | -0.026 | t -0.033, -0.020; d -0.036, -0.017 | +0.096 | +0.080, +0.116 | 0.721 | 0.603 | 0.574 | +0.030 | -0.002, +0.062 | 0.824 | 0.765 | 0.828 |
| y_ep | A | logistic | 10.0 | 0.845 | 0.846 |  | 0.773 | 0.796 |  | 0.795 | +0.051 | -0.022 | t -0.028, -0.016; d -0.033, -0.011 | +0.073 | +0.054, +0.092 | 0.686 | 0.588 | 0.574 | +0.014 | -0.016, +0.042 | 0.796 | 0.765 | 0.828 |
| y_ep | arith_cal | logistic | 0.01 | 0.798 | 0.796 |  | 0.795 | 0.796 |  | 0.795 | +0.000 | -0.000 | t -0.000, +0.000; d -0.000, +0.000 | +0.000 | -0.000, +0.000 | 0.533 | 0.574 | 0.574 | +0.000 | +0.000, +0.000 | 0.828 | 0.765 | 0.828 |
| y_half | A+S+T | hgb | 599 | 0.939 | 0.883 |  | 0.762 | 0.785 |  | 0.782 | +0.098 | -0.020 | t -0.027, -0.012; d -0.031, -0.009 | +0.118 | +0.098, +0.142 | 0.757 | 0.627 | 0.571 | +0.056 | +0.029, +0.080 | 0.796 | 0.757 | 0.803 |
| y_half | A+S+T | logistic | 10.0 | 0.858 | 0.860 |  | 0.762 | 0.785 |  | 0.782 | +0.075 | -0.020 | t -0.026, -0.013; d -0.032, -0.007 | +0.095 | +0.076, +0.121 | 0.706 | 0.610 | 0.571 | +0.039 | +0.008, +0.064 | 0.769 | 0.757 | 0.803 |
| y_half | A+S | hgb | 577 | 0.932 | 0.879 |  | 0.747 | 0.785 |  | 0.782 | +0.094 | -0.035 | t -0.042, -0.027; d -0.048, -0.024 | +0.129 | +0.108, +0.154 | 0.749 | 0.607 | 0.571 | +0.036 | +0.004, +0.064 | 0.789 | 0.757 | 0.803 |
| y_half | A+S | logistic | 10.0 | 0.852 | 0.855 |  | 0.749 | 0.785 |  | 0.782 | +0.071 | -0.032 | t -0.039, -0.026; d -0.046, -0.020 | +0.103 | +0.084, +0.128 | 0.700 | 0.586 | 0.571 | +0.015 | -0.014, +0.041 | 0.764 | 0.757 | 0.803 |
| y_half | A | hgb | 597 | 0.906 | 0.860 |  | 0.730 | 0.785 |  | 0.782 | +0.075 | -0.052 | t -0.058, -0.045; d -0.064, -0.040 | +0.127 | +0.108, +0.150 | 0.702 | 0.581 | 0.571 | +0.009 | -0.023, +0.035 | 0.782 | 0.757 | 0.803 |
| y_half | A | logistic | 10.0 | 0.839 | 0.841 |  | 0.746 | 0.785 |  | 0.782 | +0.056 | -0.036 | t -0.042, -0.030; d -0.050, -0.024 | +0.092 | +0.074, +0.116 | 0.682 | 0.568 | 0.571 | -0.003 | -0.037, +0.025 | 0.760 | 0.757 | 0.803 |
| y_half | arith_cal | logistic | 0.01 | 0.787 | 0.785 |  | 0.782 | 0.785 |  | 0.782 | -0.000 | -0.000 | t -0.000, +0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.545 | 0.571 | 0.571 | +0.000 | +0.000, +0.000 | 0.803 | 0.757 | 0.803 |


### capacity

`model_capacity/fit.py`. y24 trees on A+S+T with larger leaves and a 3,000-iteration cap. Leaf 100 at cap 600 is the hazard tree. Leaf 500 stops below 600 iterations, so its two caps are one fit.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T | hgb_leaf100_cap3000 | 688 | 0.980 | 0.940 | 0.924 | 0.884 | 0.908 | 0.919 | 0.879 | +0.032 | +0.005 | t +0.003, +0.008; d +0.003, +0.008 | +0.026 | +0.018, +0.038 | 0.855 | 0.744 | 0.662 | +0.082 | +0.049, +0.122 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb_leaf100_cap3000 | 688 | 0.961 | 0.952 | 0.939 | 0.914 | 0.950 | 0.950 | 0.929 | +0.003 | -0.015 | t -0.017, -0.013; d -0.018, -0.012 | +0.018 | +0.010, +0.026 | 0.780 | 0.700 | 0.662 | +0.038 | +0.010, +0.071 | 0.781 | 0.865 | 0.740 |
| y24 | A+S+T | hgb_leaf500_cap3000 | 544 | 0.974 | 0.939 | 0.923 | 0.885 | 0.908 | 0.919 | 0.879 | +0.031 | +0.006 | t +0.004, +0.009; d +0.003, +0.010 | +0.025 | +0.016, +0.036 | 0.846 | 0.750 | 0.662 | +0.088 | +0.058, +0.125 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb_leaf500_cap3000 | 544 | 0.961 | 0.953 | 0.939 | 0.915 | 0.950 | 0.950 | 0.929 | +0.004 | -0.014 | t -0.016, -0.012; d -0.017, -0.011 | +0.018 | +0.010, +0.025 | 0.779 | 0.704 | 0.662 | +0.042 | +0.015, +0.075 | 0.781 | 0.865 | 0.740 |
| y24 | A+S+T | hgb_leaf500_cap600 | 544 | 0.974 | 0.939 | 0.923 | 0.885 | 0.908 | 0.919 | 0.879 | +0.031 | +0.006 | t +0.004, +0.009; d +0.003, +0.010 | +0.025 | +0.016, +0.036 | 0.846 | 0.750 | 0.662 | +0.088 | +0.058, +0.125 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb_leaf500_cap600 | 544 | 0.961 | 0.953 | 0.939 | 0.915 | 0.950 | 0.950 | 0.929 | +0.004 | -0.014 | t -0.016, -0.012; d -0.017, -0.011 | +0.018 | +0.010, +0.025 | 0.779 | 0.704 | 0.662 | +0.042 | +0.015, +0.075 | 0.781 | 0.865 | 0.740 |
| y24 | A+S+T | hgb_leaf5690_cap3000 | 869 | 0.968 | 0.937 | 0.923 | 0.884 | 0.908 | 0.919 | 0.879 | +0.029 | +0.005 | t +0.002, +0.008; d +0.001, +0.009 | +0.024 | +0.016, +0.036 | 0.841 | 0.740 | 0.662 | +0.078 | +0.042, +0.117 | 0.881 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb_leaf5690_cap3000 | 869 | 0.962 | 0.956 | 0.940 | 0.913 | 0.950 | 0.950 | 0.929 | +0.007 | -0.016 | t -0.018, -0.014; d -0.021, -0.012 | +0.022 | +0.016, +0.031 | 0.791 | 0.699 | 0.662 | +0.037 | +0.009, +0.064 | 0.792 | 0.865 | 0.740 |
| y24 | A+S+T | hgb_leaf5690_cap600 | 599 | 0.961 | 0.937 | 0.923 | 0.885 | 0.908 | 0.919 | 0.879 | +0.029 | +0.006 | t +0.004, +0.009; d +0.003, +0.010 | +0.023 | +0.015, +0.034 | 0.835 | 0.741 | 0.662 | +0.079 | +0.042, +0.118 | 0.881 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T | hgb_leaf5690_cap600 | 599 | 0.961 | 0.956 | 0.940 | 0.914 | 0.950 | 0.950 | 0.929 | +0.007 | -0.015 | t -0.017, -0.013; d -0.020, -0.011 | +0.022 | +0.015, +0.030 | 0.786 | 0.700 | 0.662 | +0.038 | +0.007, +0.065 | 0.791 | 0.865 | 0.740 |


### collateral

`collateral_gate/fit_gc.py`. y24 trees on A+S+T fitted with weights w times collateral. Selection uses the collateral weights and scoring here uses w like every other row.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T | hgb_collateral_weighted | 432 | 0.942 | 0.925 | 0.912 | 0.876 | 0.908 | 0.919 | 0.879 | +0.017 | -0.002 | t -0.005, +0.001; d -0.007, +0.002 | +0.020 | +0.009, +0.031 | 0.830 | 0.732 | 0.662 | +0.070 | +0.032, +0.103 | 0.879 | 0.797 | 0.876 |


### stops

`liquidation_stops/fit_models.py`. The resting-order block O over A and over A+S+T.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+O | hgb | 491 | 0.961 | 0.932 | 0.930 | 0.890 | 0.908 | 0.919 | 0.879 | +0.024 | +0.011 | t +0.009, +0.014; d +0.007, +0.014 | +0.013 | +0.005, +0.021 | 0.817 | 0.738 | 0.662 | +0.077 | +0.041, +0.109 | 0.883 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+O | hgb | 491 | 0.951 | 0.947 | 0.934 | 0.905 | 0.950 | 0.950 | 0.929 | -0.003 | -0.024 | t -0.027, -0.021; d -0.028, -0.021 | +0.022 | +0.015, +0.029 | 0.735 | 0.669 | 0.662 | +0.007 | -0.016, +0.033 | 0.781 | 0.865 | 0.740 |
| y24 | A+O | logistic | 1.0 | 0.923 | 0.920 | 0.930 | 0.893 | 0.908 | 0.919 | 0.879 | +0.012 | +0.015 | t +0.012, +0.017; d +0.012, +0.018 | -0.003 | -0.008, +0.002 | 0.705 | 0.729 | 0.662 | +0.067 | +0.038, +0.092 | 0.886 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+O | logistic | 1.0 | 0.941 | 0.943 | 0.935 | 0.905 | 0.950 | 0.950 | 0.929 | -0.006 | -0.024 | t -0.026, -0.021; d -0.027, -0.020 | +0.017 | +0.013, +0.022 | 0.669 | 0.633 | 0.662 | -0.029 | -0.050, -0.001 | 0.784 | 0.865 | 0.740 |
| y24 | A+S+T+O | hgb | 523 | 0.976 | 0.943 | 0.930 | 0.894 | 0.908 | 0.919 | 0.879 | +0.035 | +0.016 | t +0.013, +0.019; d +0.012, +0.019 | +0.019 | +0.010, +0.029 | 0.858 | 0.761 | 0.662 | +0.100 | +0.064, +0.140 | 0.885 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T+O | hgb | 523 | 0.955 | 0.949 | 0.932 | 0.906 | 0.950 | 0.950 | 0.929 | -0.001 | -0.022 | t -0.025, -0.020; d -0.026, -0.019 | +0.021 | +0.014, +0.030 | 0.777 | 0.692 | 0.662 | +0.030 | +0.002, +0.063 | 0.784 | 0.865 | 0.740 |
| y24 | A+S+T+O | logistic | 1.0 | 0.931 | 0.928 | 0.928 | 0.894 | 0.908 | 0.919 | 0.879 | +0.020 | +0.015 | t +0.013, +0.018; d +0.012, +0.019 | +0.005 | -0.002, +0.011 | 0.750 | 0.734 | 0.662 | +0.073 | +0.039, +0.105 | 0.885 | 0.797 | 0.876 |
| y24 on y_frozen24 | A+S+T+O | logistic | 1.0 | 0.940 | 0.940 | 0.929 | 0.901 | 0.950 | 0.950 | 0.929 | -0.010 | -0.028 | t -0.030, -0.025; d -0.032, -0.023 | +0.018 | +0.011, +0.025 | 0.683 | 0.631 | 0.662 | -0.031 | -0.056, -0.001 | 0.789 | 0.865 | 0.740 |
| y_ep | A+O | hgb | 585 | 0.919 | 0.879 | 0.866 | 0.809 | 0.806 | 0.850 | 0.795 | +0.073 | +0.014 | t +0.008, +0.019; d +0.006, +0.020 | +0.059 | +0.037, +0.080 | 0.753 | 0.661 | 0.574 | +0.087 | +0.060, +0.111 | 0.832 | 0.765 | 0.828 |
| y_ep | A+O | logistic | 10.0 | 0.853 | 0.854 | 0.869 | 0.798 | 0.806 | 0.850 | 0.795 | +0.048 | +0.003 | t -0.004, +0.009; d -0.007, +0.015 | +0.046 | +0.024, +0.066 | 0.710 | 0.626 | 0.574 | +0.052 | +0.024, +0.081 | 0.804 | 0.765 | 0.828 |
| y_ep | A+S+T+O | hgb | 404 | 0.933 | 0.891 | 0.866 | 0.825 | 0.806 | 0.850 | 0.795 | +0.086 | +0.030 | t +0.024, +0.036; d +0.020, +0.038 | +0.056 | +0.036, +0.078 | 0.792 | 0.697 | 0.574 | +0.123 | +0.096, +0.148 | 0.835 | 0.765 | 0.828 |
| y_ep | A+S+T+O | logistic | 1.0 | 0.866 | 0.869 | 0.872 | 0.808 | 0.806 | 0.850 | 0.795 | +0.063 | +0.013 | t +0.006, +0.020; d +0.001, +0.025 | +0.051 | +0.031, +0.072 | 0.739 | 0.657 | 0.574 | +0.083 | +0.057, +0.112 | 0.812 | 0.765 | 0.828 |
| y_half | A+O | hgb | 557 | 0.907 | 0.864 | 0.851 | 0.784 | 0.790 | 0.836 | 0.782 | +0.074 | +0.003 | t -0.002, +0.008; d -0.006, +0.011 | +0.071 | +0.050, +0.090 | 0.732 | 0.650 | 0.571 | +0.079 | +0.054, +0.102 | 0.804 | 0.757 | 0.803 |
| y_half | A+O | logistic | 10.0 | 0.842 | 0.844 | 0.853 | 0.768 | 0.790 | 0.836 | 0.782 | +0.054 | -0.014 | t -0.020, -0.008; d -0.025, -0.003 | +0.067 | +0.048, +0.088 | 0.699 | 0.602 | 0.571 | +0.031 | -0.005, +0.058 | 0.771 | 0.757 | 0.803 |
| y_half | A+S+T+O | hgb | 588 | 0.937 | 0.882 | 0.862 | 0.800 | 0.790 | 0.836 | 0.782 | +0.092 | +0.018 | t +0.012, +0.024; d +0.010, +0.026 | +0.074 | +0.054, +0.096 | 0.760 | 0.674 | 0.571 | +0.102 | +0.080, +0.125 | 0.809 | 0.757 | 0.803 |
| y_half | A+S+T+O | logistic | 10.0 | 0.857 | 0.861 | 0.859 | 0.779 | 0.790 | 0.836 | 0.782 | +0.071 | -0.003 | t -0.008, +0.004; d -0.014, +0.009 | +0.074 | +0.053, +0.096 | 0.721 | 0.633 | 0.571 | +0.062 | +0.030, +0.088 | 0.776 | 0.757 | 0.803 |


### market128

`market128/fit.py`. The 128 shared market features and their shuffled copies on y24 and the fixed-position label. The logistic rows are the unstable fits discussed in reproduction.md.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+M | hgb | 599 | 0.981 | 0.943 | 0.926 | 0.881 | 0.908 | 0.919 | 0.879 | +0.035 | +0.002 | t -0.000, +0.006; d -0.004, +0.009 | +0.032 | +0.021, +0.046 | 0.918 | 0.799 | 0.662 | +0.137 | +0.096, +0.178 | 0.878 | 0.797 | 0.876 |
| y24 | A+M | logistic | 1.0 | 0.931 | 0.927 | 0.904 | 0.829 | 0.908 | 0.919 | 0.879 | +0.019 | -0.049 | t -0.055, -0.044; d -0.070, -0.031 | +0.069 | +0.048, +0.090 | 0.844 | 0.621 | 0.662 | -0.041 | -0.101, +0.038 | 0.866 | 0.797 | 0.876 |
| y24 | A+M placebo (period x asset) | hgb | 268 | 0.952 | 0.924 | 0.922 | 0.882 | 0.908 | 0.919 | 0.879 | +0.016 | +0.004 | t +0.002, +0.006; d +0.001, +0.006 | +0.012 | +0.006, +0.019 | 0.777 | 0.742 | 0.662 | +0.080 | +0.050, +0.113 | 0.880 | 0.797 | 0.876 |
| y24 | A+M placebo (period x asset) | logistic | 0.1 | 0.917 | 0.915 | 0.923 | 0.880 | 0.908 | 0.919 | 0.879 | +0.007 | +0.001 | t -0.000, +0.003; d -0.001, +0.004 | +0.005 | +0.001, +0.010 | 0.699 | 0.688 | 0.662 | +0.026 | -0.011, +0.060 | 0.882 | 0.797 | 0.876 |
| y24 | A+M placebo | hgb | 100 | 0.935 | 0.923 | 0.923 | 0.884 | 0.908 | 0.919 | 0.879 | +0.015 | +0.005 | t +0.003, +0.007; d +0.002, +0.008 | +0.010 | +0.004, +0.016 | 0.776 | 0.740 | 0.662 | +0.078 | +0.049, +0.108 | 0.882 | 0.797 | 0.876 |
| y24 | A+M placebo | logistic | 0.1 | 0.917 | 0.915 | 0.922 | 0.873 | 0.908 | 0.919 | 0.879 | +0.007 | -0.006 | t -0.008, -0.003; d -0.008, -0.003 | +0.013 | +0.008, +0.017 | 0.692 | 0.659 | 0.662 | -0.002 | -0.036, +0.026 | 0.881 | 0.797 | 0.876 |
| y24 | A+Mv | hgb | 596 | 0.978 | 0.942 | 0.925 | 0.873 | 0.908 | 0.919 | 0.879 | +0.034 | -0.005 | t -0.009, -0.001; d -0.010, -0.000 | +0.039 | +0.029, +0.049 | 0.911 | 0.749 | 0.662 | +0.087 | +0.052, +0.125 | 0.878 | 0.797 | 0.876 |
| y24 | A+Mv | logistic | 0.1 | 0.924 | 0.921 | 0.919 | 0.859 | 0.908 | 0.919 | 0.879 | +0.013 | -0.019 | t -0.023, -0.015; d -0.027, -0.010 | +0.032 | +0.022, +0.045 | 0.810 | 0.694 | 0.662 | +0.032 | -0.011, +0.077 | 0.876 | 0.797 | 0.876 |
| y24 | A+S+T+M | hgb | 575 | 0.986 | 0.948 | 0.930 | 0.892 | 0.908 | 0.919 | 0.879 | +0.040 | +0.013 | t +0.010, +0.017; d +0.008, +0.019 | +0.027 | +0.016, +0.042 | 0.909 | 0.808 | 0.662 | +0.147 | +0.098, +0.192 | 0.883 | 0.797 | 0.876 |
| y24 | A+S+T+M | logistic | 1.0 | 0.937 | 0.932 | 0.914 | 0.837 | 0.908 | 0.919 | 0.879 | +0.024 | -0.042 | t -0.047, -0.037; d -0.064, -0.024 | +0.066 | +0.046, +0.087 | 0.841 | 0.613 | 0.662 | -0.049 | -0.109, +0.024 | 0.871 | 0.797 | 0.876 |
| y24 | A+S+T+M placebo | hgb | 320 | 0.968 | 0.937 | 0.924 | 0.887 | 0.908 | 0.919 | 0.879 | +0.029 | +0.009 | t +0.007, +0.011; d +0.006, +0.012 | +0.020 | +0.011, +0.031 | 0.837 | 0.749 | 0.662 | +0.088 | +0.055, +0.126 | 0.883 | 0.797 | 0.876 |
| y24 | A+S+T+M placebo | logistic | 0.1 | 0.927 | 0.925 | 0.923 | 0.878 | 0.908 | 0.919 | 0.879 | +0.017 | -0.001 | t -0.004, +0.002; d -0.003, +0.003 | +0.017 | +0.012, +0.024 | 0.745 | 0.685 | 0.662 | +0.023 | -0.015, +0.060 | 0.881 | 0.797 | 0.876 |
| y_frozen24 | A+M | hgb | 600 | 0.995 | 0.988 | 0.964 | 0.934 | 0.950 | 0.950 | 0.929 | +0.038 | +0.005 | t +0.004, +0.007; d +0.002, +0.009 | +0.033 | +0.024, +0.043 | 0.975 | 0.791 | 0.662 | +0.129 | +0.097, +0.161 | 0.866 | 0.865 | 0.740 |
| y_frozen24 | A+M | logistic | 10.0 | 0.967 | 0.967 | 0.946 | 0.812 | 0.950 | 0.950 | 0.929 | +0.017 | -0.116 | t -0.122, -0.110; d -0.138, -0.095 | +0.134 | +0.109, +0.157 | 0.884 | 0.635 | 0.662 | -0.027 | -0.069, +0.021 | 0.797 | 0.865 | 0.740 |
| y_frozen24 | A+M placebo (period x asset) | hgb | 589 | 0.980 | 0.963 | 0.952 | 0.925 | 0.950 | 0.950 | 0.929 | +0.013 | -0.004 | t -0.005, -0.002; d -0.007, -0.001 | +0.017 | +0.011, +0.023 | 0.834 | 0.723 | 0.662 | +0.062 | +0.027, +0.094 | 0.859 | 0.865 | 0.740 |
| y_frozen24 | A+M placebo (period x asset) | logistic | 1.0 | 0.956 | 0.955 | 0.954 | 0.928 | 0.950 | 0.950 | 0.929 | +0.006 | -0.001 | t -0.002, +0.000; d -0.003, +0.002 | +0.006 | +0.003, +0.010 | 0.736 | 0.704 | 0.662 | +0.043 | +0.023, +0.067 | 0.865 | 0.865 | 0.740 |
| y_frozen24 | A+M placebo | hgb | 351 | 0.974 | 0.961 | 0.951 | 0.924 | 0.950 | 0.950 | 0.929 | +0.012 | -0.005 | t -0.007, -0.004; d -0.008, -0.002 | +0.017 | +0.011, +0.023 | 0.813 | 0.708 | 0.662 | +0.047 | +0.017, +0.077 | 0.856 | 0.865 | 0.740 |
| y_frozen24 | A+M placebo | logistic | 1.0 | 0.955 | 0.955 | 0.952 | 0.928 | 0.950 | 0.950 | 0.929 | +0.005 | -0.001 | t -0.002, +0.000; d -0.003, +0.002 | +0.006 | +0.002, +0.010 | 0.720 | 0.711 | 0.662 | +0.050 | +0.031, +0.075 | 0.864 | 0.865 | 0.740 |
| y_frozen24 | A+Mv | hgb | 600 | 0.995 | 0.987 | 0.961 | 0.927 | 0.950 | 0.950 | 0.929 | +0.038 | -0.002 | t -0.004, +0.000; d -0.007, +0.003 | +0.039 | +0.030, +0.050 | 0.973 | 0.754 | 0.662 | +0.092 | +0.051, +0.133 | 0.861 | 0.865 | 0.740 |
| y_frozen24 | A+Mv | logistic | 10.0 | 0.961 | 0.963 | 0.951 | 0.892 | 0.950 | 0.950 | 0.929 | +0.013 | -0.037 | t -0.040, -0.034; d -0.046, -0.026 | +0.050 | +0.039, +0.061 | 0.849 | 0.657 | 0.662 | -0.005 | -0.038, +0.039 | 0.820 | 0.865 | 0.740 |
| y_frozen24 | A+S+T+M | hgb | 600 | 0.997 | 0.991 | 0.967 | 0.936 | 0.950 | 0.950 | 0.929 | +0.041 | +0.007 | t +0.005, +0.008; d +0.003, +0.010 | +0.035 | +0.026, +0.046 | 0.984 | 0.792 | 0.662 | +0.131 | +0.098, +0.163 | 0.867 | 0.865 | 0.740 |
| y_frozen24 | A+S+T+M | logistic | 10.0 | 0.968 | 0.968 | 0.948 | 0.794 | 0.950 | 0.950 | 0.929 | +0.019 | -0.134 | t -0.141, -0.127; d -0.161, -0.111 | +0.153 | +0.128, +0.179 | 0.888 | 0.586 | 0.662 | -0.076 | -0.116, -0.022 | 0.787 | 0.865 | 0.740 |
| y_frozen24 | A+S+T+M placebo | hgb | 600 | 0.987 | 0.971 | 0.952 | 0.927 | 0.950 | 0.950 | 0.929 | +0.021 | -0.001 | t -0.003, +0.000; d -0.004, +0.002 | +0.022 | +0.015, +0.032 | 0.883 | 0.731 | 0.662 | +0.069 | +0.038, +0.104 | 0.862 | 0.865 | 0.740 |
| y_frozen24 | A+S+T+M placebo | logistic | 0.1 | 0.959 | 0.958 | 0.951 | 0.929 | 0.950 | 0.950 | 0.929 | +0.009 | +0.001 | t -0.001, +0.002; d -0.001, +0.003 | +0.008 | +0.004, +0.012 | 0.771 | 0.728 | 0.662 | +0.066 | +0.047, +0.091 | 0.863 | 0.865 | 0.740 |


### liq_market

`liquidation_market/fit_market.py`. The market blocks over the hazard features with the time-shift, day-open and shuffle placebos. Its y_frozen24 is its own Binance touch label with censored rows dropped, and never met the test quarter. The logistic rows ran on the Mac that produced the published run.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+Mdir | hgb | 365 | 0.963 | 0.929 | 0.922 | 0.879 | 0.908 | 0.919 | 0.879 | +0.021 | +0.001 | t -0.002, +0.003; d -0.002, +0.004 | +0.020 | +0.012, +0.030 | 0.815 | 0.727 | 0.662 | +0.065 | +0.034, +0.097 | 0.882 | 0.797 | 0.876 |
| y24 | A+Mdir | logistic | 0.1 | 0.919 | 0.918 | 0.923 | 0.882 | 0.908 | 0.919 | 0.879 | +0.009 | +0.003 | t +0.001, +0.005; d +0.001, +0.006 | +0.006 | +0.002, +0.011 | 0.737 | 0.711 | 0.662 | +0.049 | +0.020, +0.081 | 0.883 | 0.797 | 0.876 |
| y24 | A+S+T+Mall | hgb | 393 | 0.978 | 0.945 | 0.929 | 0.884 | 0.908 | 0.919 | 0.879 | +0.037 | +0.005 | t +0.003, +0.008; d -0.001, +0.011 | +0.032 | +0.021, +0.045 | 0.895 | 0.737 | 0.662 | +0.075 | +0.027, +0.123 | 0.884 | 0.797 | 0.876 |
| y24 | A+S+T+Mall | logistic | 0.1 | 0.929 | 0.926 | 0.922 | 0.878 | 0.908 | 0.919 | 0.879 | +0.018 | -0.000 | t -0.004, +0.003; d -0.006, +0.005 | +0.018 | +0.011, +0.027 | 0.773 | 0.704 | 0.662 | +0.042 | -0.001, +0.088 | 0.855 | 0.797 | 0.876 |
| y24 | A+S+T+Mall | shift 7d | hgb | 576 | 0.986 | 0.946 | 0.931 | 0.885 | 0.908 | 0.919 | 0.879 | +0.038 | +0.006 | t +0.004, +0.009; d +0.001, +0.010 | +0.032 | +0.022, +0.044 | 0.905 | 0.769 | 0.662 | +0.107 | +0.068, +0.147 | 0.882 | 0.797 | 0.876 |
| y24 | A+S+T+Mall | shift 7d | logistic | 0.1 | 0.931 | 0.927 | 0.922 | 0.876 | 0.908 | 0.919 | 0.879 | +0.019 | -0.003 | t -0.005, +0.000; d -0.007, +0.002 | +0.022 | +0.015, +0.030 | 0.775 | 0.677 | 0.662 | +0.015 | -0.014, +0.056 | 0.881 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | hgb | 471 | 0.979 | 0.939 | 0.926 | 0.887 | 0.908 | 0.919 | 0.879 | +0.031 | +0.009 | t +0.006, +0.012; d +0.006, +0.012 | +0.022 | +0.013, +0.033 | 0.843 | 0.750 | 0.662 | +0.088 | +0.056, +0.125 | 0.885 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | logistic | 0.1 | 0.927 | 0.926 | 0.924 | 0.885 | 0.908 | 0.919 | 0.879 | +0.018 | +0.007 | t +0.004, +0.009; d +0.004, +0.010 | +0.011 | +0.005, +0.018 | 0.758 | 0.718 | 0.662 | +0.056 | +0.020, +0.093 | 0.884 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | day-open | hgb | 585 | 0.985 | 0.949 | 0.928 |  | 0.908 | 0.919 |  | +0.041 |  |  |  |  | 0.914 |  |  |  |  |  |  |  |
| y24 | A+S+T+Mdir | day-open | logistic | 10.0 | 0.938 | 0.935 | 0.915 |  | 0.908 | 0.919 |  | +0.027 |  |  |  |  | 0.852 |  |  |  |  |  |  |  |
| y24 | A+S+T+Mdir_long | hgb | 588 | 0.987 | 0.951 | 0.928 | 0.886 | 0.908 | 0.919 | 0.879 | +0.043 | +0.007 | t +0.004, +0.011; d +0.001, +0.012 | +0.036 | +0.026, +0.050 | 0.924 | 0.776 | 0.662 | +0.114 | +0.071, +0.155 | 0.881 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir_long | logistic | 10.0 | 0.940 | 0.937 | 0.915 | 0.806 | 0.908 | 0.919 | 0.879 | +0.029 | -0.072 | t -0.079, -0.066; d -0.092, -0.054 | +0.101 | +0.084, +0.121 | 0.868 | 0.645 | 0.662 | -0.017 | -0.074, +0.045 | 0.845 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir_long | shift 7d | hgb | 492 | 0.983 | 0.950 | 0.930 |  | 0.908 | 0.919 |  | +0.042 |  |  |  |  | 0.915 |  |  |  |  |  |  |  |
| y24 | A+S+T+Mdir_long | shift 7d | logistic | 1.0 | 0.937 | 0.934 | 0.914 |  | 0.908 | 0.919 |  | +0.026 |  |  |  |  | 0.845 |  |  |  |  |  |  |  |
| y24 | A+S+T+Mdir | shift 7d | hgb | 545 | 0.982 | 0.941 | 0.925 | 0.885 | 0.908 | 0.919 | 0.879 | +0.033 | +0.007 | t +0.005, +0.009; d +0.002, +0.011 | +0.026 | +0.017, +0.039 | 0.863 | 0.731 | 0.662 | +0.069 | +0.039, +0.106 | 0.884 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | shift 7d | logistic | 0.1 | 0.928 | 0.925 | 0.921 | 0.884 | 0.908 | 0.919 | 0.879 | +0.017 | +0.005 | t +0.003, +0.007; d +0.002, +0.008 | +0.012 | +0.007, +0.019 | 0.755 | 0.702 | 0.662 | +0.040 | +0.008, +0.073 | 0.882 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | shuffled in day x asset x side | hgb | 350 | 0.971 | 0.938 | 0.927 | 0.891 | 0.908 | 0.919 | 0.879 | +0.030 | +0.012 | t +0.009, +0.015; d +0.009, +0.015 | +0.018 | +0.009, +0.028 | 0.856 | 0.770 | 0.662 | +0.108 | +0.079, +0.142 | 0.885 | 0.797 | 0.876 |
| y24 | A+S+T+Mdir | shuffled in day x asset x side | logistic | 0.1 | 0.929 | 0.927 | 0.926 | 0.888 | 0.908 | 0.919 | 0.879 | +0.019 | +0.010 | t +0.007, +0.012; d +0.007, +0.013 | +0.009 | +0.004, +0.015 | 0.798 | 0.741 | 0.662 | +0.079 | +0.043, +0.110 | 0.884 | 0.797 | 0.876 |
| y24 | A+S+T+Mmag | hgb | 503 | 0.982 | 0.945 | 0.929 | 0.885 | 0.908 | 0.919 | 0.879 | +0.037 | +0.006 | t +0.004, +0.009; d +0.001, +0.011 | +0.031 | +0.021, +0.044 | 0.892 | 0.753 | 0.662 | +0.091 | +0.046, +0.139 | 0.882 | 0.797 | 0.876 |
| y24 | A+S+T+Mmag | logistic | 0.1 | 0.928 | 0.925 | 0.922 | 0.877 | 0.908 | 0.919 | 0.879 | +0.017 | -0.001 | t -0.005, +0.002; d -0.007, +0.004 | +0.019 | +0.012, +0.027 | 0.770 | 0.694 | 0.662 | +0.032 | -0.009, +0.077 | 0.854 | 0.797 | 0.876 |
| y24 | A+S+T | hgb | 490 | 0.973 | 0.940 | 0.924 | 0.885 | 0.908 | 0.919 | 0.879 | +0.032 | +0.007 | t +0.004, +0.010; d +0.004, +0.010 | +0.025 | +0.016, +0.036 | 0.853 | 0.748 | 0.662 | +0.086 | +0.053, +0.126 | 0.883 | 0.797 | 0.876 |
| y24 | A+S+T | logistic | 0.1 | 0.926 | 0.925 | 0.924 | 0.885 | 0.908 | 0.919 | 0.879 | +0.017 | +0.006 | t +0.004, +0.009; d +0.004, +0.009 | +0.010 | +0.005, +0.016 | 0.746 | 0.713 | 0.662 | +0.051 | +0.016, +0.082 | 0.883 | 0.797 | 0.876 |
| y24 | A | hgb | 574 | 0.959 | 0.927 | 0.923 | 0.874 | 0.908 | 0.919 | 0.879 | +0.019 | -0.004 | t -0.007, -0.002; d -0.008, -0.001 | +0.024 | +0.016, +0.032 | 0.822 | 0.706 | 0.662 | +0.044 | +0.004, +0.075 | 0.880 | 0.797 | 0.876 |
| y24 | A | logistic | 0.1 | 0.916 | 0.915 | 0.923 | 0.882 | 0.908 | 0.919 | 0.879 | +0.007 | +0.003 | t +0.001, +0.005; d +0.001, +0.006 | +0.004 | -0.001, +0.009 | 0.698 | 0.700 | 0.662 | +0.039 | +0.011, +0.068 | 0.883 | 0.797 | 0.876 |
| y24 | arith_cal | logistic | 10.0 | 0.909 | 0.908 | 0.919 | 0.879 | 0.908 | 0.919 | 0.879 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.631 | 0.662 | 0.662 | +0.000 | +0.000, +0.000 | 0.880 | 0.797 | 0.876 |
| y_ep | A+Mdir | hgb | 551 | 0.933 | 0.867 | 0.850 | 0.790 | 0.806 | 0.850 | 0.795 | +0.062 | -0.005 | t -0.010, +0.000; d -0.013, +0.002 | +0.067 | +0.047, +0.085 | 0.733 | 0.629 | 0.574 | +0.056 | +0.023, +0.081 | 0.832 | 0.765 | 0.828 |
| y_ep | A+Mdir | logistic | 1.0 | 0.843 | 0.844 | 0.858 | 0.778 | 0.806 | 0.850 | 0.795 | +0.038 | -0.017 | t -0.023, -0.011; d -0.027, -0.007 | +0.055 | +0.037, +0.074 | 0.687 | 0.590 | 0.574 | +0.016 | -0.013, +0.045 | 0.800 | 0.765 | 0.828 |
| y_ep | A+S+T+Mall | hgb | 600 | 0.960 | 0.894 | 0.864 | 0.816 | 0.806 | 0.850 | 0.795 | +0.088 | +0.021 | t +0.016, +0.027; d +0.011, +0.030 | +0.067 | +0.048, +0.088 | 0.800 | 0.682 | 0.574 | +0.109 | +0.082, +0.137 | 0.833 | 0.765 | 0.828 |
| y_ep | A+S+T+Mall | logistic | 0.1 | 0.861 | 0.862 | 0.863 | 0.791 | 0.806 | 0.850 | 0.795 | +0.057 | -0.004 | t -0.009, +0.003; d -0.014, +0.007 | +0.061 | +0.041, +0.082 | 0.724 | 0.624 | 0.574 | +0.051 | +0.022, +0.084 | 0.786 | 0.765 | 0.828 |
| y_ep | A+S+T+Mall | shift 7d | hgb | 562 | 0.957 | 0.897 | 0.862 | 0.805 | 0.806 | 0.850 | 0.795 | +0.092 | +0.010 | t +0.005, +0.017; d +0.002, +0.020 | +0.081 | +0.061, +0.102 | 0.816 | 0.675 | 0.574 | +0.102 | +0.074, +0.131 | 0.834 | 0.765 | 0.828 |
| y_ep | A+S+T+Mall | shift 7d | logistic | 1.0 | 0.860 | 0.862 | 0.862 | 0.787 | 0.806 | 0.850 | 0.795 | +0.056 | -0.008 | t -0.014, -0.002; d -0.020, +0.005 | +0.065 | +0.045, +0.086 | 0.724 | 0.622 | 0.574 | +0.049 | +0.022, +0.078 | 0.814 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | hgb | 574 | 0.951 | 0.885 | 0.861 | 0.813 | 0.806 | 0.850 | 0.795 | +0.079 | +0.018 | t +0.012, +0.024; d +0.009, +0.026 | +0.061 | +0.042, +0.082 | 0.777 | 0.680 | 0.574 | +0.107 | +0.080, +0.131 | 0.837 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | logistic | 0.1 | 0.859 | 0.861 | 0.866 | 0.795 | 0.806 | 0.850 | 0.795 | +0.056 | -0.000 | t -0.007, +0.006; d -0.011, +0.011 | +0.056 | +0.038, +0.076 | 0.721 | 0.632 | 0.574 | +0.058 | +0.032, +0.088 | 0.811 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | day-open | hgb | 586 | 0.954 | 0.902 | 0.866 |  | 0.806 | 0.850 |  | +0.097 |  |  |  |  | 0.832 |  |  |  |  |  |  |  |
| y_ep | A+S+T+Mdir | day-open | logistic | 10.0 | 0.873 | 0.873 | 0.854 |  | 0.806 | 0.850 |  | +0.068 |  |  |  |  | 0.774 |  |  |  |  |  |  |  |
| y_ep | A+S+T+Mdir_long | hgb | 599 | 0.960 | 0.906 | 0.877 | 0.823 | 0.806 | 0.850 | 0.795 | +0.100 | +0.027 | t +0.022, +0.034; d +0.016, +0.037 | +0.073 | +0.052, +0.094 | 0.835 | 0.708 | 0.574 | +0.135 | +0.107, +0.162 | 0.834 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir_long | logistic | 10.0 | 0.880 | 0.882 | 0.859 | 0.750 | 0.806 | 0.850 | 0.795 | +0.076 | -0.045 | t -0.054, -0.037; d -0.060, -0.027 | +0.121 | +0.096, +0.142 | 0.806 | 0.648 | 0.574 | +0.074 | +0.040, +0.115 | 0.804 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir_long | shift 7d | hgb | 594 | 0.958 | 0.905 | 0.875 |  | 0.806 | 0.850 |  | +0.100 |  |  |  |  | 0.832 |  |  |  |  |  |  |  |
| y_ep | A+S+T+Mdir_long | shift 7d | logistic | 10.0 | 0.878 | 0.879 | 0.861 |  | 0.806 | 0.850 |  | +0.074 |  |  |  |  | 0.787 |  |  |  |  |  |  |  |
| y_ep | A+S+T+Mdir | shift 7d | hgb | 596 | 0.952 | 0.888 | 0.855 | 0.812 | 0.806 | 0.850 | 0.795 | +0.082 | +0.017 | t +0.011, +0.023; d +0.008, +0.025 | +0.066 | +0.046, +0.086 | 0.784 | 0.681 | 0.574 | +0.108 | +0.081, +0.134 | 0.837 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | shift 7d | logistic | 1.0 | 0.859 | 0.860 | 0.862 | 0.791 | 0.806 | 0.850 | 0.795 | +0.054 | -0.004 | t -0.011, +0.003; d -0.015, +0.007 | +0.059 | +0.039, +0.081 | 0.713 | 0.626 | 0.574 | +0.052 | +0.026, +0.082 | 0.809 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | shuffled in day x asset x side | hgb | 294 | 0.924 | 0.883 | 0.863 | 0.816 | 0.806 | 0.850 | 0.795 | +0.078 | +0.021 | t +0.016, +0.027; d +0.012, +0.029 | +0.057 | +0.038, +0.077 | 0.778 | 0.681 | 0.574 | +0.107 | +0.082, +0.133 | 0.839 | 0.765 | 0.828 |
| y_ep | A+S+T+Mdir | shuffled in day x asset x side | logistic | 1.0 | 0.860 | 0.863 | 0.867 | 0.796 | 0.806 | 0.850 | 0.795 | +0.057 | +0.001 | t -0.006, +0.008; d -0.010, +0.011 | +0.057 | +0.037, +0.076 | 0.729 | 0.641 | 0.574 | +0.068 | +0.042, +0.097 | 0.811 | 0.765 | 0.828 |
| y_ep | A+S+T+Mmag | hgb | 554 | 0.952 | 0.896 | 0.864 | 0.810 | 0.806 | 0.850 | 0.795 | +0.090 | +0.014 | t +0.009, +0.021; d +0.003, +0.023 | +0.076 | +0.057, +0.097 | 0.806 | 0.672 | 0.574 | +0.099 | +0.069, +0.128 | 0.831 | 0.765 | 0.828 |
| y_ep | A+S+T+Mmag | logistic | 1.0 | 0.859 | 0.862 | 0.863 | 0.788 | 0.806 | 0.850 | 0.795 | +0.057 | -0.007 | t -0.013, +0.000; d -0.017, +0.006 | +0.063 | +0.043, +0.085 | 0.727 | 0.622 | 0.574 | +0.048 | +0.020, +0.081 | 0.779 | 0.765 | 0.828 |
| y_ep | A+S+T | hgb | 591 | 0.941 | 0.886 | 0.859 | 0.809 | 0.806 | 0.850 | 0.795 | +0.081 | +0.014 | t +0.009, +0.020; d +0.005, +0.022 | +0.067 | +0.046, +0.087 | 0.782 | 0.677 | 0.574 | +0.103 | +0.078, +0.128 | 0.834 | 0.765 | 0.828 |
| y_ep | A+S+T | logistic | 1.0 | 0.857 | 0.861 | 0.865 | 0.792 | 0.806 | 0.850 | 0.795 | +0.055 | -0.004 | t -0.010, +0.004; d -0.015, +0.008 | +0.059 | +0.040, +0.080 | 0.721 | 0.629 | 0.574 | +0.055 | +0.028, +0.085 | 0.808 | 0.765 | 0.828 |
| y_ep | A | hgb | 595 | 0.908 | 0.866 | 0.851 | 0.785 | 0.806 | 0.850 | 0.795 | +0.060 | -0.010 | t -0.015, -0.006; d -0.018, -0.003 | +0.071 | +0.049, +0.089 | 0.730 | 0.622 | 0.574 | +0.048 | +0.014, +0.077 | 0.831 | 0.765 | 0.828 |
| y_ep | A | logistic | 1.0 | 0.840 | 0.843 | 0.859 | 0.776 | 0.806 | 0.850 | 0.795 | +0.037 | -0.020 | t -0.025, -0.014; d -0.030, -0.008 | +0.057 | +0.038, +0.077 | 0.688 | 0.583 | 0.574 | +0.009 | -0.023, +0.039 | 0.798 | 0.765 | 0.828 |
| y_ep | arith_cal | logistic | 10.0 | 0.795 | 0.806 | 0.850 | 0.795 | 0.806 | 0.850 | 0.795 | -0.000 | -0.000 | t -0.000, -0.000; d -0.000, +0.000 | -0.000 | -0.000, +0.000 | 0.567 | 0.574 | 0.574 | +0.000 | +0.000, +0.000 | 0.828 | 0.765 | 0.828 |
| y_frozen24 | A+Mdir | hgb | 598 | 0.984 | 0.967 | 0.952 |  | 0.950 | 0.950 |  | +0.018 |  |  |  |  | 0.856 |  |  |  |  |  |  |  |
| y_frozen24 | A+Mdir | logistic | 10.0 | 0.956 | 0.956 | 0.952 |  | 0.950 | 0.950 |  | +0.007 |  |  |  |  | 0.744 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mall | hgb | 600 | 0.994 | 0.983 | 0.956 |  | 0.950 | 0.950 |  | +0.033 |  |  |  |  | 0.950 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mall | logistic | 10.0 | 0.961 | 0.961 | 0.950 |  | 0.950 | 0.950 |  | +0.011 |  |  |  |  | 0.813 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mall | shift 7d | hgb | 600 | 0.995 | 0.985 | 0.960 |  | 0.950 | 0.950 |  | +0.035 |  |  |  |  | 0.958 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mall | shift 7d | logistic | 0.1 | 0.963 | 0.962 | 0.951 |  | 0.950 | 0.950 |  | +0.012 |  |  |  |  | 0.826 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | hgb | 599 | 0.989 | 0.974 | 0.952 |  | 0.950 | 0.950 |  | +0.025 |  |  |  |  | 0.900 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | logistic | 10.0 | 0.960 | 0.959 | 0.950 |  | 0.950 | 0.950 |  | +0.010 |  |  |  |  | 0.783 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | day-open | hgb | 600 | 0.997 | 0.991 | 0.964 |  | 0.950 | 0.950 |  | +0.041 |  |  |  |  | 0.979 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | day-open | logistic | 10.0 | 0.973 | 0.972 | 0.942 |  | 0.950 | 0.950 |  | +0.022 |  |  |  |  | 0.900 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir_long | hgb | 600 | 0.998 | 0.993 | 0.967 |  | 0.950 | 0.950 |  | +0.044 |  |  |  |  | 0.990 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir_long | logistic | 10.0 | 0.974 | 0.975 | 0.951 |  | 0.950 | 0.950 |  | +0.026 |  |  |  |  | 0.918 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir_long | shift 7d | hgb | 600 | 0.998 | 0.992 | 0.964 |  | 0.950 | 0.950 |  | +0.043 |  |  |  |  | 0.987 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir_long | shift 7d | logistic | 10.0 | 0.971 | 0.970 | 0.942 |  | 0.950 | 0.950 |  | +0.020 |  |  |  |  | 0.888 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | shift 7d | hgb | 599 | 0.990 | 0.976 | 0.953 |  | 0.950 | 0.950 |  | +0.027 |  |  |  |  | 0.910 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | shift 7d | logistic | 0.1 | 0.960 | 0.959 | 0.949 |  | 0.950 | 0.950 |  | +0.010 |  |  |  |  | 0.795 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | shuffled in day x asset x side | hgb | 600 | 0.989 | 0.973 | 0.955 |  | 0.950 | 0.950 |  | +0.024 |  |  |  |  | 0.895 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mdir | shuffled in day x asset x side | logistic | 10.0 | 0.962 | 0.961 | 0.954 |  | 0.950 | 0.950 |  | +0.012 |  |  |  |  | 0.811 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mmag | hgb | 599 | 0.994 | 0.983 | 0.957 |  | 0.950 | 0.950 |  | +0.033 |  |  |  |  | 0.952 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T+Mmag | logistic | 0.1 | 0.960 | 0.960 | 0.950 |  | 0.950 | 0.950 |  | +0.010 |  |  |  |  | 0.803 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T | hgb | 600 | 0.986 | 0.973 | 0.952 |  | 0.950 | 0.950 |  | +0.024 |  |  |  |  | 0.899 |  |  |  |  |  |  |  |
| y_frozen24 | A+S+T | logistic | 10.0 | 0.959 | 0.959 | 0.950 |  | 0.950 | 0.950 |  | +0.009 |  |  |  |  | 0.772 |  |  |  |  |  |  |  |
| y_frozen24 | A | hgb | 600 | 0.977 | 0.965 | 0.950 |  | 0.950 | 0.950 |  | +0.016 |  |  |  |  | 0.843 |  |  |  |  |  |  |  |
| y_frozen24 | A | logistic | 10.0 | 0.955 | 0.955 | 0.952 |  | 0.950 | 0.950 |  | +0.006 |  |  |  |  | 0.726 |  |  |  |  |  |  |  |
| y_frozen24 | arith_cal | logistic | 10.0 | 0.949 | 0.950 | 0.950 |  | 0.950 | 0.950 |  | -0.000 |  |  |  |  | 0.663 |  |  |  |  |  |  |  |


### regime

`feature_families/regime/evaluate.py`. The regime block. A, A+S+T and y_ep A are the hazard rows and are not refitted.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+R | hgb | 581 | 0.985 | 0.941 | 0.922 | 0.883 | 0.908 | 0.919 | 0.879 | +0.033 | +0.005 | t +0.002, +0.008; d +0.002, +0.008 | +0.029 | +0.019, +0.041 | 0.895 | 0.757 | 0.662 | +0.095 | +0.056, +0.141 | 0.883 | 0.797 | 0.876 |
| y24 | A+R placebo | hgb | 177 | 0.947 | 0.922 | 0.924 | 0.883 | 0.908 | 0.919 | 0.879 | +0.014 | +0.004 | t +0.002, +0.006; d +0.001, +0.007 | +0.010 | +0.004, +0.016 | 0.766 | 0.737 | 0.662 | +0.075 | +0.044, +0.105 | 0.881 | 0.797 | 0.876 |
| y24 | A+S+T+R | hgb | 573 | 0.988 | 0.947 | 0.928 | 0.889 | 0.908 | 0.919 | 0.879 | +0.039 | +0.010 | t +0.007, +0.013; d +0.007, +0.014 | +0.029 | +0.018, +0.041 | 0.896 | 0.758 | 0.662 | +0.097 | +0.060, +0.139 | 0.886 | 0.797 | 0.876 |
| y24 | A+sa+R | hgb | 551 | 0.984 | 0.942 | 0.921 | 0.883 | 0.908 | 0.919 | 0.879 | +0.034 | +0.004 | t +0.002, +0.007; d +0.001, +0.008 | +0.029 | +0.019, +0.042 | 0.899 | 0.753 | 0.662 | +0.091 | +0.055, +0.134 | 0.882 | 0.797 | 0.876 |
| y24 | A+sa | hgb | 521 | 0.959 | 0.930 | 0.921 | 0.880 | 0.908 | 0.919 | 0.879 | +0.022 | +0.002 | t -0.001, +0.004; d -0.002, +0.004 | +0.021 | +0.013, +0.031 | 0.840 | 0.725 | 0.662 | +0.063 | +0.032, +0.098 | 0.881 | 0.797 | 0.876 |
| y_ep | A+R | hgb | 593 | 0.952 | 0.881 | 0.851 | 0.799 | 0.806 | 0.850 | 0.795 | +0.075 | +0.003 | t -0.003, +0.009; d -0.005, +0.010 | +0.072 | +0.054, +0.090 | 0.774 | 0.642 | 0.574 | +0.068 | +0.036, +0.100 | 0.835 | 0.765 | 0.828 |


### crowding

`feature_families/crowding/evaluate.py`. The crowding block and its two shuffles. A, A+S+T and y_ep A are the hazard rows and are not refitted.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T+crowding | hgb | 582 | 0.986 | 0.946 | 0.923 | 0.886 | 0.908 | 0.919 | 0.879 | +0.038 | +0.007 | t +0.005, +0.011; d +0.004, +0.011 | +0.030 | +0.020, +0.043 | 0.892 | 0.741 | 0.662 | +0.079 | +0.044, +0.121 | 0.885 | 0.797 | 0.876 |
| y24 | A+crowding | hgb | 594 | 0.982 | 0.943 | 0.917 | 0.881 | 0.908 | 0.919 | 0.879 | +0.035 | +0.003 | t +0.000, +0.006; d -0.001, +0.006 | +0.032 | +0.021, +0.045 | 0.896 | 0.741 | 0.662 | +0.079 | +0.041, +0.118 | 0.881 | 0.797 | 0.876 |
| y24 | A+crowding shuffled (day x asset x side) | hgb | 413 | 0.971 | 0.938 | 0.920 | 0.887 | 0.908 | 0.919 | 0.879 | +0.030 | +0.009 | t +0.006, +0.012; d +0.005, +0.012 | +0.022 | +0.015, +0.033 | 0.899 | 0.782 | 0.662 | +0.121 | +0.077, +0.163 | 0.881 | 0.797 | 0.876 |
| y24 | A+crowding shuffled (period x asset x side) | hgb | 130 | 0.940 | 0.926 | 0.922 | 0.884 | 0.908 | 0.919 | 0.879 | +0.018 | +0.005 | t +0.003, +0.007; d +0.002, +0.008 | +0.013 | +0.007, +0.021 | 0.799 | 0.738 | 0.662 | +0.077 | +0.051, +0.108 | 0.881 | 0.797 | 0.876 |
| y_ep | A+crowding | hgb | 600 | 0.947 | 0.887 | 0.842 | 0.786 | 0.806 | 0.850 | 0.795 | +0.082 | -0.009 | t -0.015, -0.002; d -0.017, -0.001 | +0.091 | +0.070, +0.109 | 0.783 | 0.612 | 0.574 | +0.038 | +0.016, +0.064 | 0.831 | 0.765 | 0.828 |


### isolation

`liquidation_isolation/t4_placebo.py`. A+S+T with the S+T block of the training rows shuffled within formula decile and day. Test rows keep their own S+T, while train, validation and September rows are the shuffled ones.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+S+T placebo | hgb_seed0 | 551 | 0.972 | 0.930 | 0.919 | 0.877 | 0.908 | 0.919 | 0.879 | +0.022 | -0.002 | t -0.004, +0.001; d -0.005, +0.002 | +0.024 | +0.017, +0.033 | 0.852 | 0.710 | 0.662 | +0.048 | +0.014, +0.084 | 0.879 | 0.797 | 0.876 |
| y24 | A+S+T placebo | hgb_seed1 | 425 | 0.965 | 0.929 | 0.920 | 0.880 | 0.908 | 0.919 | 0.879 | +0.021 | +0.002 | t -0.001, +0.004; d -0.002, +0.004 | +0.019 | +0.012, +0.028 | 0.834 | 0.722 | 0.662 | +0.060 | +0.027, +0.098 | 0.880 | 0.797 | 0.876 |
| y24 | A+S+T placebo | hgb_seed2 | 456 | 0.967 | 0.929 | 0.922 | 0.878 | 0.908 | 0.919 | 0.879 | +0.021 | -0.001 | t -0.003, +0.002; d -0.003, +0.002 | +0.022 | +0.015, +0.031 | 0.822 | 0.720 | 0.662 | +0.059 | +0.022, +0.098 | 0.879 | 0.797 | 0.876 |
| y24 | A+S+T placebo | logistic_seed0 | 0.1 | 0.920 | 0.918 | 0.919 | 0.878 | 0.908 | 0.919 | 0.879 | +0.010 | -0.001 | t -0.003, +0.001; d -0.003, +0.003 | +0.010 | +0.006, +0.015 | 0.745 | 0.684 | 0.662 | +0.022 | -0.004, +0.059 | 0.880 | 0.797 | 0.876 |


### path

`feature_families/path/evaluate.py, confirm fits`. y24 trees on A, the base path columns and one screened composite. The experiment stopped before scoring any on the test quarter, so these have no test column.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+path+pathx_div__acct_h_since_dec__logit_p_arith | hgb | 510 | 0.967 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.027 |  |  |  |  | 0.811 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_div__acct_h_since_red__logit_p_arith | hgb | 598 | 0.971 | 0.936 | 0.932 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.818 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_div__dist_post__acct_dec_24h | hgb | 503 | 0.967 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.809 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_div__dist_post__ep_posted_post | hgb | 424 | 0.964 | 0.936 | 0.934 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.812 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_div__ep_gross_over_posted__ep_hours | hgb | 532 | 0.968 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.815 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_div__ep_liq_coll_share__esc_newcoll_hist | hgb | 494 | 0.967 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.817 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__acct_dec_24h__esc_newcoll_hist | hgb | 599 | 0.971 | 0.936 | 0.934 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.819 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__acct_h_since_dec__acct_dec_24h | hgb | 539 | 0.968 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.814 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__acct_h_since_dec__ep_legs_opened | hgb | 556 | 0.969 | 0.936 | 0.932 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.814 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__acct_liqs_7d__esc_newcoll_hist | hgb | 550 | 0.969 | 0.936 | 0.932 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.815 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__ep_hours__logit_p_arith | hgb | 505 | 0.968 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.815 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__ep_legs_opened__log_dist_sigma | hgb | 597 | 0.970 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.816 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_mul__order_lev_marginal__logit_p_arith | hgb | 455 | 0.966 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.810 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__dist_post__acct_h_since_dec | hgb | 573 | 0.970 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.812 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__dist_post__ep_hours | hgb | 440 | 0.965 | 0.935 | 0.934 |  | 0.908 | 0.919 |  | +0.027 |  |  |  |  | 0.806 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__dist_post__ep_legs_opened | hgb | 543 | 0.969 | 0.936 | 0.932 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.817 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__dist_post__log_dist_sigma | hgb | 436 | 0.965 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.812 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__dist_post__logit_p_arith | hgb | 555 | 0.969 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.812 |  |  |  |  |  |  |  |
| y24 | A+path+pathx_zdiff__ep_gross_over_posted__ep_hours | hgb | 596 | 0.971 | 0.936 | 0.932 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.819 |  |  |  |  |  |  |  |


### path_base

`feature_families/path/evaluate.py, base fit`. The A+path fit the confirm fits are measured against. No test column.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y24 | A+path base | hgb | 592 | 0.970 | 0.936 | 0.933 |  | 0.908 | 0.919 |  | +0.028 |  |  |  |  | 0.821 |  |  |  |  |  |  |  |


### persistence

`trader_persistence/p3_predict.py`. Three episode labels on six trader-history feature sets. One row per episode, and the barrier is p_arith at the first decision, so it only speaks to liq. Its lead on reached and big_loss is not model edge over a forecast of that event.

| Label | Features | Model | Iterations or C | AUROC train | validation | September | test | Barrier validation | September | test | Lead validation | Lead test | Lead test intervals | Excess decay | Day interval | Band AUROC validation | Band test | Band barrier test | Band lead test | Band day interval | Accuracy test | Barrier | Majority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| big_loss | S0H | hgb | 149 | 0.890 | 0.824 | 0.681 | 0.731 | 0.541 | 0.507 | 0.431 | +0.283 | +0.300 | t +0.277, +0.325; d +0.270, +0.326 | -0.018 | -0.068, +0.034 | 0.757 | 0.699 | 0.497 | +0.202 | +0.153, +0.257 | 0.937 | 0.731 | 0.938 |
| big_loss | S0H | logistic | 1.0 | 0.757 | 0.757 | 0.677 | 0.683 | 0.541 | 0.507 | 0.431 | +0.215 | +0.253 | t +0.230, +0.275; d +0.226, +0.274 | -0.038 | -0.085, +0.011 | 0.731 | 0.676 | 0.497 | +0.178 | +0.128, +0.234 | 0.937 | 0.731 | 0.938 |
| big_loss | S0 | hgb | 116 | 0.859 | 0.810 | 0.667 | 0.708 | 0.541 | 0.507 | 0.431 | +0.269 | +0.277 | t +0.251, +0.304; d +0.242, +0.302 | -0.008 | -0.056, +0.045 | 0.739 | 0.669 | 0.497 | +0.172 | +0.112, +0.230 | 0.938 | 0.731 | 0.938 |
| big_loss | S0 | logistic | 10.0 | 0.736 | 0.746 | 0.671 | 0.643 | 0.541 | 0.507 | 0.431 | +0.204 | +0.212 | t +0.185, +0.237; d +0.185, +0.235 | -0.008 | -0.054, +0.037 | 0.714 | 0.636 | 0.497 | +0.139 | +0.087, +0.191 | 0.937 | 0.731 | 0.938 |
| big_loss | S1H | hgb | 394 | 0.949 | 0.839 | 0.669 | 0.724 | 0.541 | 0.507 | 0.431 | +0.297 | +0.293 | t +0.270, +0.316; d +0.260, +0.318 | +0.004 | -0.042, +0.049 | 0.772 | 0.707 | 0.497 | +0.210 | +0.156, +0.267 | 0.936 | 0.731 | 0.938 |
| big_loss | S1H | logistic | 10.0 | 0.764 | 0.771 | 0.679 | 0.684 | 0.541 | 0.507 | 0.431 | +0.229 | +0.253 | t +0.231, +0.276; d +0.227, +0.277 | -0.024 | -0.072, +0.026 | 0.743 | 0.678 | 0.497 | +0.181 | +0.126, +0.234 | 0.937 | 0.731 | 0.938 |
| big_loss | S1L | hgb | 250 | 0.922 | 0.834 | 0.651 | 0.720 | 0.541 | 0.507 | 0.431 | +0.293 | +0.289 | t +0.265, +0.313; d +0.255, +0.313 | +0.004 | -0.043, +0.054 | 0.753 | 0.691 | 0.497 | +0.194 | +0.140, +0.246 | 0.937 | 0.731 | 0.938 |
| big_loss | S1L | logistic | 10.0 | 0.753 | 0.765 | 0.668 | 0.671 | 0.541 | 0.507 | 0.431 | +0.223 | +0.240 | t +0.217, +0.265; d +0.213, +0.262 | -0.017 | -0.064, +0.033 | 0.726 | 0.662 | 0.497 | +0.165 | +0.107, +0.220 | 0.937 | 0.731 | 0.938 |
| big_loss | S1T | hgb | 268 | 0.926 | 0.829 | 0.655 | 0.716 | 0.541 | 0.507 | 0.431 | +0.287 | +0.285 | t +0.260, +0.309; d +0.250, +0.311 | +0.002 | -0.047, +0.054 | 0.740 | 0.686 | 0.497 | +0.189 | +0.128, +0.244 | 0.936 | 0.731 | 0.938 |
| big_loss | S1T | logistic | 10.0 | 0.751 | 0.765 | 0.677 | 0.670 | 0.541 | 0.507 | 0.431 | +0.224 | +0.240 | t +0.216, +0.264; d +0.212, +0.261 | -0.016 | -0.062, +0.033 | 0.723 | 0.663 | 0.497 | +0.166 | +0.109, +0.221 | 0.937 | 0.731 | 0.938 |
| big_loss | S1 | hgb | 163 | 0.892 | 0.823 | 0.663 | 0.706 | 0.541 | 0.507 | 0.431 | +0.281 | +0.275 | t +0.250, +0.300; d +0.240, +0.304 | +0.006 | -0.040, +0.058 | 0.760 | 0.680 | 0.497 | +0.182 | +0.121, +0.244 | 0.938 | 0.731 | 0.938 |
| big_loss | S1 | logistic | 10.0 | 0.745 | 0.763 | 0.676 | 0.648 | 0.541 | 0.507 | 0.431 | +0.222 | +0.217 | t +0.192, +0.242; d +0.188, +0.241 | +0.004 | -0.040, +0.049 | 0.724 | 0.645 | 0.497 | +0.148 | +0.096, +0.196 | 0.937 | 0.731 | 0.938 |
| liq | S0H | hgb | 183 | 0.917 | 0.896 | 0.891 | 0.833 | 0.842 | 0.864 | 0.800 | +0.054 | +0.032 | t +0.027, +0.038; d +0.025, +0.040 | +0.022 | +0.008, +0.036 | 0.700 | 0.690 | 0.583 | +0.107 | +0.083, +0.130 | 0.804 | 0.781 | 0.747 |
| liq | S0H | logistic | 10.0 | 0.888 | 0.890 | 0.899 | 0.829 | 0.842 | 0.864 | 0.800 | +0.048 | +0.028 | t +0.024, +0.033; d +0.021, +0.035 | +0.020 | +0.007, +0.033 | 0.691 | 0.677 | 0.583 | +0.095 | +0.073, +0.118 | 0.802 | 0.781 | 0.747 |
| liq | S0 | hgb | 332 | 0.908 | 0.884 | 0.877 | 0.806 | 0.842 | 0.864 | 0.800 | +0.043 | +0.006 | t +0.001, +0.011; d -0.000, +0.013 | +0.037 | +0.022, +0.052 | 0.638 | 0.615 | 0.583 | +0.033 | +0.006, +0.059 | 0.786 | 0.781 | 0.747 |
| liq | S0 | logistic | 10.0 | 0.874 | 0.877 | 0.884 | 0.806 | 0.842 | 0.864 | 0.800 | +0.035 | +0.006 | t +0.002, +0.010; d +0.000, +0.012 | +0.029 | +0.015, +0.044 | 0.638 | 0.617 | 0.583 | +0.034 | +0.012, +0.059 | 0.787 | 0.781 | 0.747 |
| liq | S1H | hgb | 469 | 0.948 | 0.903 | 0.885 | 0.832 | 0.842 | 0.864 | 0.800 | +0.061 | +0.032 | t +0.026, +0.037; d +0.024, +0.039 | +0.029 | +0.014, +0.045 | 0.735 | 0.695 | 0.583 | +0.113 | +0.092, +0.134 | 0.805 | 0.781 | 0.747 |
| liq | S1H | logistic | 1.0 | 0.889 | 0.889 | 0.898 | 0.829 | 0.842 | 0.864 | 0.800 | +0.048 | +0.029 | t +0.024, +0.034; d +0.022, +0.036 | +0.018 | +0.006, +0.032 | 0.694 | 0.679 | 0.583 | +0.096 | +0.074, +0.119 | 0.803 | 0.781 | 0.747 |
| liq | S1L | hgb | 458 | 0.944 | 0.902 | 0.882 | 0.831 | 0.842 | 0.864 | 0.800 | +0.060 | +0.030 | t +0.025, +0.036; d +0.023, +0.038 | +0.030 | +0.014, +0.046 | 0.725 | 0.690 | 0.583 | +0.108 | +0.087, +0.130 | 0.804 | 0.781 | 0.747 |
| liq | S1L | logistic | 0.1 | 0.887 | 0.889 | 0.897 | 0.830 | 0.842 | 0.864 | 0.800 | +0.047 | +0.029 | t +0.025, +0.034; d +0.023, +0.036 | +0.017 | +0.006, +0.030 | 0.689 | 0.679 | 0.583 | +0.096 | +0.074, +0.120 | 0.803 | 0.781 | 0.747 |
| liq | S1T | hgb | 572 | 0.951 | 0.901 | 0.881 | 0.829 | 0.842 | 0.864 | 0.800 | +0.059 | +0.029 | t +0.024, +0.034; d +0.021, +0.036 | +0.031 | +0.015, +0.048 | 0.723 | 0.687 | 0.583 | +0.105 | +0.082, +0.127 | 0.803 | 0.781 | 0.747 |
| liq | S1T | logistic | 0.1 | 0.887 | 0.889 | 0.896 | 0.830 | 0.842 | 0.864 | 0.800 | +0.047 | +0.029 | t +0.025, +0.034; d +0.023, +0.036 | +0.017 | +0.006, +0.030 | 0.690 | 0.679 | 0.583 | +0.096 | +0.075, +0.120 | 0.803 | 0.781 | 0.747 |
| liq | S1 | hgb | 418 | 0.931 | 0.894 | 0.869 | 0.805 | 0.842 | 0.864 | 0.800 | +0.052 | +0.005 | t +0.000, +0.010; d -0.002, +0.011 | +0.047 | +0.032, +0.064 | 0.677 | 0.618 | 0.583 | +0.035 | +0.008, +0.061 | 0.787 | 0.781 | 0.747 |
| liq | S1 | logistic | 1.0 | 0.875 | 0.877 | 0.883 | 0.808 | 0.842 | 0.864 | 0.800 | +0.035 | +0.007 | t +0.003, +0.011; d +0.001, +0.014 | +0.028 | +0.014, +0.043 | 0.645 | 0.618 | 0.583 | +0.035 | +0.013, +0.059 | 0.788 | 0.781 | 0.747 |
| reached | S0H | hgb | 338 | 0.879 | 0.810 | 0.754 | 0.779 | 0.503 | 0.441 | 0.399 | +0.307 | +0.380 | t +0.365, +0.393; d +0.361, +0.401 | -0.073 | -0.111, -0.029 | 0.743 | 0.741 | 0.449 | +0.293 | +0.256, +0.324 | 0.821 | 0.635 | 0.816 |
| reached | S0H | logistic | 0.1 | 0.741 | 0.726 | 0.748 | 0.728 | 0.503 | 0.441 | 0.399 | +0.223 | +0.329 | t +0.314, +0.342; d +0.311, +0.348 | -0.106 | -0.140, -0.059 | 0.700 | 0.697 | 0.449 | +0.248 | +0.218, +0.278 | 0.818 | 0.635 | 0.816 |
| reached | S0 | hgb | 542 | 0.874 | 0.804 | 0.734 | 0.754 | 0.503 | 0.441 | 0.399 | +0.301 | +0.355 | t +0.338, +0.369; d +0.334, +0.379 | -0.054 | -0.091, -0.006 | 0.734 | 0.716 | 0.449 | +0.267 | +0.229, +0.300 | 0.822 | 0.635 | 0.816 |
| reached | S0 | logistic | 0.1 | 0.712 | 0.707 | 0.714 | 0.685 | 0.503 | 0.441 | 0.399 | +0.204 | +0.286 | t +0.272, +0.300; d +0.267, +0.307 | -0.082 | -0.117, -0.036 | 0.679 | 0.653 | 0.449 | +0.204 | +0.174, +0.235 | 0.820 | 0.635 | 0.816 |
| reached | S1H | hgb | 598 | 0.923 | 0.828 | 0.755 | 0.776 | 0.503 | 0.441 | 0.399 | +0.325 | +0.377 | t +0.362, +0.390; d +0.356, +0.400 | -0.053 | -0.095, -0.010 | 0.752 | 0.740 | 0.449 | +0.291 | +0.253, +0.323 | 0.822 | 0.635 | 0.816 |
| reached | S1H | logistic | 1.0 | 0.751 | 0.739 | 0.754 | 0.728 | 0.503 | 0.441 | 0.399 | +0.235 | +0.329 | t +0.315, +0.342; d +0.311, +0.348 | -0.094 | -0.131, -0.048 | 0.711 | 0.700 | 0.449 | +0.251 | +0.220, +0.280 | 0.819 | 0.635 | 0.816 |
| reached | S1L | hgb | 529 | 0.915 | 0.826 | 0.740 | 0.773 | 0.503 | 0.441 | 0.399 | +0.323 | +0.374 | t +0.358, +0.387; d +0.352, +0.399 | -0.052 | -0.090, -0.008 | 0.754 | 0.741 | 0.449 | +0.292 | +0.254, +0.322 | 0.823 | 0.635 | 0.816 |
| reached | S1L | logistic | 0.1 | 0.739 | 0.724 | 0.732 | 0.715 | 0.503 | 0.441 | 0.399 | +0.220 | +0.316 | t +0.303, +0.330; d +0.298, +0.336 | -0.096 | -0.133, -0.049 | 0.698 | 0.686 | 0.449 | +0.238 | +0.204, +0.266 | 0.818 | 0.635 | 0.816 |
| reached | S1T | hgb | 326 | 0.889 | 0.821 | 0.736 | 0.774 | 0.503 | 0.441 | 0.399 | +0.318 | +0.375 | t +0.360, +0.389; d +0.353, +0.398 | -0.057 | -0.097, -0.013 | 0.745 | 0.740 | 0.449 | +0.291 | +0.254, +0.321 | 0.823 | 0.635 | 0.816 |
| reached | S1T | logistic | 10.0 | 0.737 | 0.724 | 0.733 | 0.713 | 0.503 | 0.441 | 0.399 | +0.220 | +0.314 | t +0.301, +0.328; d +0.296, +0.333 | -0.094 | -0.132, -0.047 | 0.701 | 0.686 | 0.449 | +0.237 | +0.204, +0.267 | 0.818 | 0.635 | 0.816 |
| reached | S1 | hgb | 289 | 0.873 | 0.814 | 0.736 | 0.757 | 0.503 | 0.441 | 0.399 | +0.311 | +0.358 | t +0.342, +0.371; d +0.335, +0.382 | -0.048 | -0.085, -0.005 | 0.742 | 0.722 | 0.449 | +0.274 | +0.236, +0.304 | 0.823 | 0.635 | 0.816 |
| reached | S1 | logistic | 0.1 | 0.726 | 0.721 | 0.724 | 0.690 | 0.503 | 0.441 | 0.399 | +0.218 | +0.291 | t +0.277, +0.304; d +0.273, +0.311 | -0.072 | -0.107, -0.025 | 0.690 | 0.662 | 0.449 | +0.213 | +0.181, +0.244 | 0.820 | 0.635 | 0.816 |


## Caveats

1. Validation selection. Iterations and C are chosen on the validation rows, so validation scores are mildly optimistic for the fitted models and not for the barrier. Part of any validation lead is this selection.
2. Train is the 80% model on its own rows, not the model the paper scores. `train_refit` in `scores_long.csv` is that model in sample.
3. Validation and test use different models. Validation is the 80% model and test the full refit, so validation minus test mixes the refit with the change of quarter. `test_fit80` separates them, and for the tree gate it scores 0.884 on test against 0.885 for the refit.
4. Validation shares calendar days with the fit. Market, regime and crowding features are largely shared across traders at a given time, so a model can learn dates and a held-out trader on the same day does not stop it. September is the date check on the training quarter, and it is not clean either, because periods are set by episode start. `market128/verify/v_misc.json` counts 7,296 July and August fit rows with decisions in September and 99.9% of September rows on a day also present in the fit rows, so September still flatters date identification.
5. Training rows can reach into the test quarter. `market128/verify/v_misc.json` counts 7,463 training rows with a source time in the fourth quarter and 2,848 traders in both periods. `hazard_embargo` drops the former.
6. The September fit is smaller. It uses episodes from July and August, 62,877 fit rows and 16,941 held-out rows against 113,818 training rows for the full refit, so a lower September lead can also reflect less data. `ts_same_days` has the same size of fit and removes that part.
7. Band scores are selected on the barrier. Removing the rows the barrier sorts easily lowers its score by construction, so band leads are larger than all-row leads without implying the model found more. Each study's band uses its own barrier, and `persistence` uses the first decision.
8. The barrier is not calibrated. Its mean prediction on y24 test rows is 0.269 against a base rate of 0.124, so its accuracy at 0.5 is low for that reason. The one-input recalibration `arith_cal` has nearly the same AUROC and is the calibrated comparison.
9. Intervals are not adjusted for the number of rows, and 200 draws make the tails coarse. The day interval is usually the wider one and is the fairer one for market features, because the test quarter has 92 days. Excess-decay intervals combine resamples of different rows.
10. Label differs across rows. `y_frozen24` in `hazard`, `stops`, `capacity` and `market128` is `frozen_label/work/frozen_labels.parquet`, the engine replay on all rows. In `liq_market` it is that experiment's own Binance touch label with censored rows dropped, so the two are not one column.
11. New looks at the test quarter. The rule was no new looks, and 81 side-by-side rows have a test score with no published test AUROC to match, counted by study and subset in the table below. Most are the y_frozen24 scores of y24 models and band scores of `persistence`. `test_fit80` and the history subsets are also new test slices for several studies. Those test columns should be read as added looks. 53 configurations have no test column at all, which are liq_market 33, path 19, path_base 1.
12. Logistic fits with market columns are numerically loose. The same convex problem stops at different points under different thread counts or machines, by up to 0.022 in test AUROC in `market128`, and the chosen C can flip, so those rows should be read as bands and not digits. `out/` holds the version from each experiment's own environment, which reproduces the published value, and `reproduction.md` gives the size of the noise study by study. Neither version is the converged fit, and the converged fits were not scored on the test quarter. The logistic gate itself is stable. Trees are not affected.
13. `liq_market` published day intervals use the UTC day of the source time, and the harness uses the day of the episode start, so its day intervals differ from the published ones. `isolation` t4 ranks the barrier by -dist/sigma without the 1e-6 floor, which is why its formula AUROC and leads differ by 1.3e-04.
14. `persistence` is one row per episode, weights are p3's, and the barrier at the first decision is a 24-hour first passage to liquidation, so its large leads on `reached` and `big_loss` are not edge over a forecast of those events. Only `liq` is comparable. Its published intervals use seed 17 and these use seed 0.
15. `isolation` rows report train, validation and September on shuffled rows, and test on the rows' own S+T.
16. `path` has no test column, its reproduction is on validation log loss to the five decimals logged, and the 19 composites were screened on validation from 504.
17. `regime` and `crowding` do not refit A, A+S+T or y_ep A, which are the hazard rows. `liq_market` refits A and A+S+T and they match hazard.
18. One test quarter. Every test score is one quarter, with a y24 base rate of 0.124 against 0.080 on training rows, and the barrier also drops from validation to test on all rows, so part of every model's decay is shared.


Test scores with no published value, counted by study and subset.

| Study | Subset | Rows |
|---|---|---|
| barrier | in_band | 1 |
| capacity | all | 5 |
| capacity | in_band | 5 |
| collateral | in_band | 1 |
| hazard | all | 2 |
| hazard | in_band | 9 |
| hazard_embargo | all | 7 |
| hazard_embargo | in_band | 7 |
| persistence | in_band | 36 |
| stops | all | 4 |
| stops | in_band | 4 |


## Files

`scores_long.csv` has every label, split, subset and metric. `side_by_side.csv` and `side_by_side.md` have one row per study, target, features, model, label and subset. `reproduction.csv` and `reproduction.md` compare published values. `reproduction_cluster_versions.csv` is the same comparison for the logistic versions first fitted on the cluster, which are kept in `diag/market128_blas1/` and `diag/cluster_logistic/`. `out/` holds the JSON scores and the npz predictions and draws, `collect.py`, `reproduce.py` and `make_results.py` rebuild the tables, and `tools/diag_lbfgs.py` with `diag/*.log` is the logistic diagnostic. The order is collect, reproduce, collect, make_results.
