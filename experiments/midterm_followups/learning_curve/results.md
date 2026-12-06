# Learning curves: what they show after independent checks

Tables: `learning_curve.md` and `learning_curve.csv`. Checks: `verify/` (`verify_results.json`, `sensitivity.json`, `out/*.txt`). Reproduction: 44 of 44 endpoints match the core refits exactly, and two independent refits match within 8e-14.

## Reading the tables
- Validation at x = 1.25 is in sample, because the held-out traders are in that fit. Do not read it.
- Intervals resample test or September rows only and leave out fit noise. The curve's level also moves with the 80/20 trader pool (y_half logistic at x = 1.0 is 0.7648 on the seed-5 pool, 0.7660 to 0.7698 on five others).
- The split is by episode start. At x = 1.0, 6,432 of 90,203 fit rows (2.8% of weight) are decided on or after 1 October. The project's embargo fits at x = 1.25 give trees 0.8855 to 0.8836 on all rows and 0.7478 to 0.7321 in band, logistic 0.8850 to 0.8837 and 0.7126 to 0.7081. These are single fits, and the embargo also removes rows.
- September is a later-days holdout, not strictly unseen: 9.2% of the fit rows (2.8% of weight) at x = 1.0 are decided on or after 1 September. Dropping rows whose label reaches September moved September's all-row score by at most 0.0013 across four fits.
- Sampling traders also raises overlap with test traders (32.3% of test weight at x = 1.0, 41.0% at x = 1.25).

## Claims after the checks
| Claim | Verdict | Evidence |
|---|---|---|
| Logistic stops improving by 25% of fit traders on all rows | Holds, with a small later gain | 25% to all training traders +0.0012 [+0.0005, +0.0020]; in band it still rises, +0.0121 [+0.0060, +0.0176] |
| Trees flatten at the same point on all rows | Wrong | The plateau is a cancellation: chosen iterations grow with size and test AUROC falls with iterations. At 200 iterations, 0.8801 at 25% to 0.8885 at all. At selected iterations, 25% to all is +0.0037 [+0.0024, +0.0048] |
| Trees keep improving in the 1% to 30% band | Holds on the test quarter | 25% to all +0.0216 [+0.0111, +0.0317], but the last step is flat, September does not replicate (100% minus 25% +0.0028 [-0.0258, +0.0280]) and the test band has only 843 positive rows |
| Half-loss trees are still rising, the one place this happens | Rise holds, "one place" is wrong | 50% to all +0.0107 [+0.0086, +0.0124]; y24 trees also gain +0.0038 [+0.0029, +0.0047] |
| Logistic on the last 14 days matches the quarter and beats the first 28, so recency matters | Wrong | Selection artefact: last 14 chose C = 0.01 and first 28 chose C = 1. At every common C, first 28 beats last 14; the choice is a coin flip on 2,338 validation rows |
| Trees gain more from spreading rows across days than concentrating them | Direction holds on all rows, small | 56 random days minus first 56: +0.0029 [+0.0012, +0.0044], day [+0.0004, +0.0055]; reverses in band against the last 56 days |

## Side finding, from reading test scores and so not a selectable result
Regularisation moves test AUROC more than any data step past 25%. Logistic at all fit traders scores 0.8842 at the chosen C = 0.1 and 0.8876 at C = 0.001. Trees score best on test at 100 to 200 iterations at every size, against about 490 chosen at x = 1.0. Same-days validation appears to choose too much complexity, which a later-days selection could test without touching the test quarter.

## What this cannot say
Everything stays inside one quarter with trader histories starting cold on 1 July 2024, so it says nothing about 2021 to 2023 or long histories.
