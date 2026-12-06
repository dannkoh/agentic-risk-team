# Recorded scores outside the decision rows

Compiled on 2026-11-03 from files already on disk. Nothing was fitted or rescored for this page, and every number in the tables was copied by script from the cited file. Run paths are relative to `` on DANA.

## What the record holds

- These models have AUROC on one block only, `development_test`, whose decisions run from 2024-07-01 to 2024-12-31. **No train AUROC, no validation AUROC and no accuracy exist for any of them.** The string `accuracy` occurs in none of the five JSON files or the job logs, and `baselines.py` and `mlp.py` write scores for the development block only.
- Validation is recorded as log loss, and only for some models (table below).
- **No side-by-side with `p_arith` is possible**, because `p_arith` does not exist on these rows and is not defined for them (see Barrier probability). The rows carry their own drawdown formula, `B2_close` and `B2_range`, which is the only formula comparison the record supports.
- **`development_test` is not the decision rows' test quarter.** It covers July to December 2024, so it contains the quarter on which the decision-row models were trained. These models trained on 2021 to 2023. The columns should not be merged with the decision-row table without saying so.
- No metric covering 2025 or later is included, and none exists in these files.

## The two runs

Both predict the same label, whether a frozen book reaches 90% of its running equity peak within 15, 60, 120 or 240 minutes, marked at minute closes with the entry fee. Both use 266 inputs at most and the same settings: XGBoost at learning rate 0.05, depth 6, subsample 0.8, column sample 0.5, minimum child weight 50, up to 3000 trees with early stopping after 100 on validation log loss; logistic regression with C in 0.01, 0.1 and 1 chosen on validation log loss.

| | Sampled portfolio run | Real account run (drawdown pipeline) |
|---|---|---|
| Directory | `runs/peak` | `runs/real`, rows in `runs/accounts/rows_real.parquet` |
| Rows | Two sampled BTC and ETH books per five-minute decision time, with room and leverage sampled | One row per trader decision, replayed as traded on a 100x exchange with declared capital |
| Row weights | None | `weight`, each trader at most 10 decisions per block, used in fitting and scoring |
| Jobs | 331644 rows, 331645 baselines, 331646 MLP, 331647 evaluation, 2026-10-21 | 335651 accounts, 335671 baselines and evaluation, 2026-10-22 |
| Interval columns | Day and week blocks | Day and trader (`group`) blocks |
| Saved models | None | `baselines/models.pkl`, `B2_plus` and all-input XGBoost only |
| Git copy | Identical by SHA-256 to `output/pretrade-peak/` at commit cdc7f54 (results, notes) | Not in git |

| Block | Nominal period, UTC | Sampled rows | Sampled first to last decision | Sampled positive rate, 120 min | Real rows | Real weighted rows | Real accounts | Real weighted positive rate, 120 min |
|---|---|---|---|---|---|---|---|---|
| `train` | 2021-01-01 to 2024-01-01 | 630,482 | 2021-01-01 02:41 to 2023-12-31 19:56 | 0.280116 | 903,100 | 393,154 | 162,706 | 0.031159 |
| `validation` | 2024-01-01 to 2024-07-01 | 104,736 | 2024-01-01 00:01 to 2024-06-30 19:56 | 0.241035 | 173,100 | 89,110 | 36,127 | 0.032569 |
| `development_test` | 2024-07-01 to 2025-01-01 | 105,844 | 2024-07-01 00:01 to 2024-12-31 19:56 | 0.252815 | 176,144 | 76,692 | 30,188 | 0.036157 |

Sources: `logs/pretrade-331644.out` for the sampled blocks and `runs/accounts/manifest.json`, key `splits`, for the real blocks. A row belongs to a block when its decision bar is inside the block and its 240-minute path ends by the block's end (`split_of` in `scripts/pretrade/rows.py`; the file's SHA-256 matches `code_sha256` in the manifest). The real rows start later than the nominal period: the first decision in `rows_real.parquet` is 2021-08-31 08:42. Parquet footers of the score files confirm the test block: real 176,144 rows from 2024-07-01 00:01 to 2024-12-31 19:58, sampled 105,844 rows from 2024-07-01 00:01 to 2024-12-31 19:56.

## What is recorded for each model

| Model | Runs | Train AUROC or accuracy | Validation AUROC or accuracy | Validation log loss | Test AUROC | Test accuracy |
|---|---|---|---|---|---|---|
| `B1_arithmetic` | both | not recorded | not recorded | not recorded | recorded | not recorded |
| `B2_close`, `B2_range` | both | no fitted coefficients, not recorded | not recorded | recorded for every half-life | recorded | not recorded |
| `B2_plus` | both | not recorded | not recorded | not recorded, and it is calibrated on this block | recorded | not recorded |
| `B3_logistic` | both | not recorded | not recorded | not recorded, only the chosen C | recorded | not recorded |
| `B3_xgboost` | both | not recorded | not recorded | real run only, in `models.pkl`; sampled run not recorded | recorded | not recorded |
| `B3_xgboost_formula_inputs`, `B3_xgboost_volatility` | sampled | not recorded | not recorded | not recorded | recorded | not recorded |
| `MLP_monotone`, `MLP_free`, `MLP_separate` | sampled | not recorded | not recorded | recorded as a mean over horizons | recorded | not recorded |

## Sampled portfolio run: test AUROC

Block `development_test`, 105,844 rows, unweighted. Source `runs/peak/evaluation/results.json`, keys `results.<horizon>.methods.<method>.auroc`.

| Method | 15 min | 60 min | 120 min | 240 min |
|---|---|---|---|---|
| `B1_arithmetic` | 0.91759257 | 0.88324642 | 0.87373572 | 0.86949422 |
| `B2_close` | 0.94700501 | 0.92003969 | 0.90910992 | 0.90333707 |
| `B2_range` | 0.94648514 | 0.91879275 | 0.90842558 | 0.90166547 |
| `B2_plus` | 0.94749963 | 0.92024686 | 0.90990269 | 0.90550643 |
| `B3_logistic` | 0.94836346 | 0.92171824 | 0.91155568 | 0.90671479 |
| `B3_xgboost_formula_inputs` | 0.94565957 | 0.92004644 | 0.91020492 | 0.90558751 |
| `B3_xgboost_volatility` | 0.94868197 | 0.92223550 | 0.91205711 | 0.90719614 |
| `B3_xgboost` | 0.94955100 | 0.92420299 | 0.91604197 | 0.91261256 |
| `MLP_monotone` | 0.94854077 | 0.92286753 | 0.91380820 | 0.90996524 |
| `MLP_monotone_temp` | 0.94854076 | 0.92286753 | 0.91380820 | 0.90996524 |
| `MLP_free_temp` | 0.94898720 | 0.92297233 | 0.91396831 | 0.91008801 |
| `MLP_separate_temp` | 0.94841141 | 0.92252042 | 0.91361335 | 0.91020353 |

At 120 minutes, with the other recorded metrics. Skill intervals are paired; AUROC intervals are not.

| Method | AUROC | Day CI | Week CI | Brier | Brier skill vs `B2_plus` [day] [week] | Log loss | Within-formula-bin AUROC | ECE |
|---|---|---|---|---|---|---|---|---|
| `B1_arithmetic` | 0.87373572 | [0.868359, 0.878424] | [0.867266, 0.879762] | 0.122362 | -0.177552 [-0.202351, -0.157454] [-0.203576, -0.156058] | 0.379868 | 0.483792 | 0.029049 |
| `B2_close` | 0.90910992 | [0.905693, 0.912541] | [0.905973, 0.912225] | 0.105651 | -0.016727 [-0.022646, -0.010189] [-0.024071, -0.009135] | 0.335826 | 0.534522 | 0.029973 |
| `B2_range` | 0.90842558 | [0.904961, 0.911870] | [0.905255, 0.911538] | 0.104982 | -0.010288 [-0.015960, -0.004017] [-0.017379, -0.003518] | 0.340822 | 0.539304 | 0.021356 |
| `B2_plus` | 0.90990269 | [0.906843, 0.912943] | [0.906965, 0.912847] | 0.103912 | reference | 0.324561 | 0.518862 | 0.012507 |
| `B3_logistic` | 0.91155568 | [0.908303, 0.914672] | [0.908565, 0.914553] | 0.102891 | +0.009833 [+0.005798, +0.014004] [+0.006149, +0.013659] | 0.322490 | 0.573008 | 0.012648 |
| `B3_xgboost_formula_inputs` | 0.91020492 | [0.906914, 0.913462] | [0.907087, 0.913285] | 0.103462 | +0.004332 [+0.000888, +0.008258] [+0.000317, +0.008605] | 0.321802 | 0.544533 | 0.004408 |
| `B3_xgboost_volatility` | 0.91205711 | [0.908870, 0.915296] | [0.908992, 0.915005] | 0.102420 | +0.014365 [+0.010057, +0.019022] [+0.009902, +0.019252] | 0.318700 | 0.579588 | 0.005182 |
| `B3_xgboost` | 0.91604197 | [0.912781, 0.919324] | [0.913029, 0.919113] | 0.100219 | +0.035544 [+0.030341, +0.041117] [+0.030354, +0.041235] | 0.312085 | 0.622425 | 0.002580 |
| `MLP_monotone` | 0.91380820 | [0.910580, 0.917014] | [0.910902, 0.916667] | 0.101508 | +0.023139 [+0.018086, +0.028598] [+0.017395, +0.028799] | 0.315777 | 0.603486 | 0.005806 |
| `MLP_monotone_temp` | 0.91380820 | [0.910580, 0.917014] | [0.910902, 0.916667] | 0.101509 | +0.023125 [+0.018053, +0.028573] [+0.017406, +0.028803] | 0.315781 | 0.603486 | 0.005809 |
| `MLP_free_temp` | 0.91396831 | [0.910741, 0.917203] | [0.911108, 0.916850] | 0.101396 | +0.024217 [+0.019153, +0.029759] [+0.018945, +0.029313] | 0.315453 | 0.605423 | 0.003814 |
| `MLP_separate_temp` | 0.91361335 | [0.910432, 0.916834] | [0.910859, 0.916413] | 0.101611 | +0.022145 [+0.017713, +0.026887] [+0.018431, +0.026175] | 0.316610 | 0.600778 | 0.006261 |

The within-formula-bin column is `beyond_formula_auroc`: AUROC inside 50 equal-count bins of `B2_plus`, averaged by pairs. It does not start from 0.5, as `B2_plus` itself shows.

### The input ablation

This is the only recorded test of what the market features add, and it exists on the sampled rows only (`pairs` in the same file; the real run was fitted with `SETS=all`). Inputs are 8 account and volatility-scaled room inputs, then 44 with the volatility features, then all 266.

| Horizon, min | 8 inputs | 44 inputs | 266 inputs | 44 minus 8, paired day CI | 266 minus 44, paired day CI | Brier skill, 8 | Brier skill, 44 | Brier skill, 266 |
|---|---|---|---|---|---|---|---|---|
| 15 | 0.94565957 | 0.94868197 | 0.94955100 | [+0.002463, +0.003606] | [+0.000480, +0.001264] | -0.005815 | +0.010200 | +0.016085 |
| 60 | 0.92004644 | 0.92223550 | 0.92420299 | [+0.001645, +0.002746] | [+0.001451, +0.002468] | +0.003345 | +0.015500 | +0.026524 |
| 120 | 0.91020492 | 0.91205711 | 0.91604197 | [+0.001307, +0.002436] | [+0.003253, +0.004726] | +0.004332 | +0.014365 | +0.035544 |
| 240 | 0.90558751 | 0.90719614 | 0.91261256 | [+0.001033, +0.002198] | [+0.004507, +0.006352] | +0.001119 | +0.009321 | +0.038444 |

### MLP

Chosen configuration width 128, depth 3, dropout 0.1, out of four searched (`runs/peak/mlp/notes.json`, key `search`). There is no MLP in the real run, and `output/panel/deepseek/briefing.md:97` records it as dropped.

| Seed | Fit | Test AUROC, 120 min | Validation loss, mean of four horizons |
|---|---|---|---|
| 20261021 | main fit | 0.91380820 | 0.26027924 |
| 20261022 | 4 epochs | 0.91376210 | 0.26097926 |
| 20261023 | 5 epochs | 0.91357546 | 0.26111943 |

Validation loss in `notes.json` is the binary cross-entropy averaged over the four horizons, before temperature: `MLP_monotone` 0.26027924, `MLP_free` 0.26028234, `MLP_separate` 0.26116404. Only `MLP_separate` has a per-horizon figure, in `logs/pretrade-331646.out`: 0.13493763 at 15 minutes, 0.25114733 at 60, 0.30886137 at 120 and 0.34970993 at 240.

## Real account run: test AUROC

Block `development_test`, 176,144 rows, 76,692 weighted rows, 30,188 accounts, weighted by `weight`. Source `runs/real/evaluation/results.json`.

| Method | 15 min | 60 min | 120 min | 240 min |
|---|---|---|---|---|
| `B1_arithmetic` | 0.98461242 | 0.98046820 | 0.97637141 | 0.97364571 |
| `B2_close` | 0.98720524 | 0.98508120 | 0.98257104 | 0.97994411 |
| `B2_range` | 0.98488038 | 0.98385611 | 0.98152187 | 0.97905122 |
| `B2_plus` | 0.99072168 | 0.98797642 | 0.98385237 | 0.98114914 |
| `B3_logistic` | 0.99207568 | 0.98827051 | 0.98448843 | 0.98133185 |
| `B3_xgboost` | 0.99300541 | 0.98871254 | 0.98543315 | 0.98310000 |

At 120 minutes. The interval columns are day blocks and whole traders.

| Method | AUROC | Day CI | Group CI | Brier | Brier skill vs `B2_plus` [day] [group] | Log loss | Within-formula-bin AUROC | ECE |
|---|---|---|---|---|---|---|---|---|
| `B1_arithmetic` | 0.97637141 | [0.963907, 0.985742] | [0.973901, 0.978702] | 0.017319 | -0.111330 [-0.140320, -0.085445] [-0.124337, -0.099040] | 0.061424 | 0.514784 | 0.001991 |
| `B2_close` | 0.98257104 | [0.976669, 0.987544] | [0.980562, 0.984391] | 0.016140 | -0.035698 [-0.057921, -0.012434] [-0.050769, -0.021528] | 0.058881 | 0.616258 | 0.006827 |
| `B2_range` | 0.98152187 | [0.974830, 0.986939] | [0.979356, 0.983585] | 0.015956 | -0.023890 [-0.044312, -0.003800] [-0.038384, -0.010786] | 0.060201 | 0.619987 | 0.005875 |
| `B2_plus` | 0.98385237 | [0.977956, 0.988811] | [0.982111, 0.985438] | 0.015584 | reference | 0.053272 | 0.601587 | 0.001748 |
| `B3_logistic` | 0.98448843 | [0.979993, 0.988354] | [0.983020, 0.985879] | 0.015647 | -0.004027 [-0.021488, +0.011549] [-0.015942, +0.008665] | 0.053903 | 0.640225 | 0.001794 |
| `B3_xgboost` | 0.98543315 | [0.981250, 0.989108] | [0.984157, 0.986697] | 0.015163 | +0.027003 [+0.006907, +0.048143] [+0.016200, +0.037987] | 0.051454 | 0.670861 | 0.000585 |

### The drawdown pipeline's breach estimators in the register

Trial rows T0980 to T0982 in `trial_register/trials.csv`, study `drawdown_pipeline`, came through `output/panel/deepseek/briefing.md:90-94`, whose values match this run. The primary source is `runs/real/evaluation/results.json`.

| Trial | Name in the register and briefing | Key in results.json | AUROC in register | AUROC recorded | Brier | Log loss | Within-formula-bin AUROC |
|---|---|---|---|---|---|---|---|
| T0980 | Calibrated Gaussian first-passage formula | `B2_plus` | 0.984 | 0.98385237 | 0.015584 | 0.053272 | 0.601587 |
| T0981 | Logistic regression | `B3_logistic` | 0.984 | 0.98448843 | 0.015647 | 0.053903 | 0.640225 |
| T0982 | XGBoost (266 inputs incl. 2×128 market features) | `B3_xgboost` | 0.985 | 0.98543315 | 0.015163 | 0.051454 | 0.670861 |

The register's calibrated formula is `B2_plus`, which is fitted on the validation block. It is not parameter-free.

## Validation log loss and selection

Sources: `runs/peak/baselines/notes.json` and `runs/real/baselines/notes.json`, keys `per_horizon.<h>.B2_validation_log_loss` and `B2_*_choice`. Real `B3_xgboost` is the booster attribute `best_score` in `runs/real/baselines/models.pkl`, read with `strings` so no Python ran; its `best_iteration` values of 190, 188, 184 and 141 match the recorded tree counts less one. Real figures are weighted and sampled figures are unweighted, so the two runs' figures are not comparable with each other.

| Horizon, min | Sampled `B2_close` half-life | Log loss | Sampled `B2_range` half-life | Log loss | Real `B2_close` half-life | Log loss | Real `B2_range` half-life | Log loss | Real `B3_xgboost` log loss |
|---|---|---|---|---|---|---|---|---|---|
| 15 | close_hl15 | 0.14179960 | range_hl15 | 0.14404013 | close_hl15 | 0.02183105 | range_hl15 | 0.02226989 | 0.01877969 |
| 60 | close_hl30 | 0.26719174 | range_hl60 | 0.27107496 | close_hl15 | 0.04283465 | range_hl15 | 0.04350205 | 0.03578039 |
| 120 | close_hl60 | 0.33123285 | range_hl60 | 0.33654108 | close_hl60 | 0.06033475 | range_hl60 | 0.06114949 | 0.04897345 |
| 240 | close_hl60 | 0.37993837 | range_hl240 | 0.38272732 | close_hl240 | 0.08645756 | range_hl240 | 0.08790487 | 0.06747237 |

| Horizon, min | Sampled `B2_plus` base | Sampled logistic C | Sampled trees, formula inputs | Sampled trees, volatility | Sampled trees, all | Real `B2_plus` base | Real logistic C | Real trees, all |
|---|---|---|---|---|---|---|---|---|
| 15 | close_hl15 | 0.1 | 197 | 399 | 291 | close_hl15 | 0.01 | 191 |
| 60 | close_hl30 | 1.0 | 307 | 375 | 268 | close_hl15 | 0.01 | 189 |
| 120 | close_hl60 | 0.1 | 253 | 341 | 427 | close_hl60 | 0.01 | 185 |
| 240 | close_hl60 | 0.1 | 297 | 337 | 567 | close_hl240 | 0.01 | 142 |

In the real run C = 0.01, the lowest value in the grid, was chosen at all four horizons.

## Barrier probability

**`p_arith` is not on these rows, and no side-by-side with it is possible.** It is `2 Φ(-dist / sigma_day)` (`liquidation_hazard/build_rows.py:135`), the zero-drift chance of a leg's price reaching its liquidation price within 24 hours. `dist` comes from one GMX leg's collateral, size, fees and liquidation threshold.

- The footers of the three score files, `rows_real.parquet` and `rows_development_test.parquet` contain no `p_arith`, `dist`, `sigma_day`, `leg_id` or `decision_id` column.
- The sampled rows have no trader, leg or collateral, so `p_arith` is undefined for them.
- The real rows have traders, but each row is a net book on an account with declared capital on a 100x exchange. There is no GMX collateral or liquidation price in the row.
- The targets also differ, a 90% running-peak line at 15 to 240 minutes against liquidation within 24 hours. A score computed by joining the two would be new work against a label `p_arith` was not derived for, not a record.

**What the rows do hold** is their own formula for their own barrier, so the comparison below is a formula against models on the same rows, but not against `p_arith`.

- `B2_close` and `B2_range` are first-passage probabilities for the drawdown line under a Gaussian walk with EWMA volatility. They have no fitted coefficients, but they are read from a simulated table (200,000 paths), not a closed form, and the half-life is chosen on validation log loss.
- `B2_plus` is `B2_close` or `B2_range` recalibrated on validation with the room and book variables.
- `B1_arithmetic` is a fitted logistic regression on room, leverage, delta and fee with no market data. **Despite its name it is not `p_arith`.**

The differences below are arithmetic on recorded values. No paired AUROC interval against a formula is recorded; the paired intervals against `B2_plus` are for Brier and log loss.

Sampled portfolio run:

| Horizon, min | `B2_close` | `B2_plus` | `B3_xgboost` | XGBoost minus `B2_close` | XGBoost minus `B2_plus` | Within-bin `B2_plus` | Within-bin XGBoost |
|---|---|---|---|---|---|---|---|
| 15 | 0.94700501 | 0.94749963 | 0.94955100 | +0.002546 | +0.002051 | 0.529456 | 0.591870 |
| 60 | 0.92003969 | 0.92024686 | 0.92420299 | +0.004163 | +0.003956 | 0.514562 | 0.602459 |
| 120 | 0.90910992 | 0.90990269 | 0.91604197 | +0.006932 | +0.006139 | 0.518862 | 0.622425 |
| 240 | 0.90333707 | 0.90550643 | 0.91261256 | +0.009275 | +0.007106 | 0.513969 | 0.630263 |

Real account run:

| Horizon, min | `B2_close` | `B2_plus` | `B3_xgboost` | XGBoost minus `B2_close` | XGBoost minus `B2_plus` | Within-bin `B2_plus` | Within-bin XGBoost |
|---|---|---|---|---|---|---|---|
| 15 | 0.98720524 | 0.99072168 | 0.99300541 | +0.005800 | +0.002284 | 0.718278 | 0.736076 |
| 60 | 0.98508120 | 0.98797642 | 0.98871254 | +0.003631 | +0.000736 | 0.639627 | 0.663252 |
| 120 | 0.98257104 | 0.98385237 | 0.98543315 | +0.002862 | +0.001581 | 0.601587 | 0.670861 |
| 240 | 0.97994411 | 0.98114914 | 0.98310000 | +0.003156 | +0.001951 | 0.576860 | 0.678296 |

Feature importance at 120 minutes (`B3_xgboost_top_features`), first three: sampled `log_delta_over_sigma` 0.1999, `log_delta_over_sigma_range` 0.1972, `log_leverage` 0.0479; real `log_delta_over_sigma_range` 0.3154, `log_delta_over_sigma` 0.0748, `log_leverage` 0.0457.

## Differences from the register and the paper

Nothing was changed in these files.

1. **T0980 to T0982 give `n_scored` as 53,701 episodes.** They were scored on 176,144 decision rows. The 53,701 is the ladder replay's count of episodes starting in the half-year. Rows are assigned by decision bar, so they include decisions from episodes started before July, and they leave out rows already at or below the line.
2. **T0980 to T0982 give first scored as commit cdc7f54, 2026-10-22T00:36.** That commit holds the sampled run, whose 120-minute AUROC values are 0.90990269, 0.91155568 and 0.91604197, not 0.984, 0.984 and 0.985. The real run's evaluation started at 2026-10-22T13:11:31Z (`logs/pretrade-system-335671.out:52`).
3. **The sampled run is not in the register**, although the register's header covers configurations scored on development-period data. That is 48 score columns (12 methods at 4 horizons), and matching `B2_`, `B3_`, `MLP`, `sampled` or `peak/` in `trials.csv` gives no rows. The real run's other 21 score columns (other methods and horizons) are also absent.
4. **The quoted interval is the narrower one.** `output/midterm-v2/appendix/C_diagnosis.tex:4` quotes the XGBoost Brier improvement as 2.7% [1.6, 3.8], the trader interval. The day interval in `runs/real/evaluation/results.json` is [+0.006907, +0.048143], about [0.7, 4.8]%. The register's convention for policy arms reports the wider of trader and day. In midterm-v3 this appendix paragraph is commented out.
5. **`briefing.md:43` says periods are by episode start.** That holds for episodes, but model rows go by decision bar.

## Left out because the period is sealed

- `sealed_test` in `runs/peak/rows/manifest.json` (`splits`, `summary`) and in `runs/accounts/manifest.json` (`splits`) was stripped before reading. `logs/pretrade-331644.out` prints that block's row counts and dates with no label statistics, and they are not repeated here.
- `runs/peak/rows/rows_sealed_test.parquet` was not opened. `rows_real.parquet` holds a sealed block in the same file, and only its footer was read, for column names and the earliest decision time.
- The string `sealed` occurs in none of the five JSON result and notes files, so no AUROC, log loss or other metric here covers 2025 or later.

## What filling the gaps would take

None of this was done.

- **Test accuracy** needs no refit, since `scores.parquet` holds predictions and labels for the test block in both runs. It would be a new metric on an already used block.
- **Train and validation AUROC, real run:** `B2_plus` and all-input XGBoost could be scored from `models.pkl` without refitting, and `B2_close` and `B2_range` need no fit. `B1_arithmetic` and `B3_logistic` were not saved and would need a refit.
- **Train and validation AUROC, sampled run:** no model was saved, so every method except the unfitted `B2_close` and `B2_range` would need a refit. This includes the MLP.
