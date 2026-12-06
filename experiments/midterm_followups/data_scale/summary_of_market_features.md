# Do the 128 market features help, and does more training data change that? Summary at 1x, 2x and 5x

The liquidation model currently uses no market inputs. This experiment adds the 128 shared market features (M) to the
full model (A+S+T) and fits it at 1x, 2x and 5x the July–September 2024 training rows, the same sizes as
`summary_of_datascale.md`. All sizes are scored on the same October–December 2024 test data.

Runs: CIAI jobs 394213 (feature join and fixed-position labels), 394214 (smoke test), 394215 (12 fits, array 0–11) and
394216 (scoring). Full tables with every interval: `results/market/tables.md`; raw numbers: `results/market/*.csv` and
`results.json`; code: `market/`; cluster output: `$DATA_ROOT/scale_tables/market`.

## Short answer

- **The market features carry real information, mostly in the uncertain band.** For the trees, adding them beats a
  shuffled copy by about +0.05 AUROC on decisions with barrier probability 1–30%, at every size.
- **For trees, more data does not increase that gain.** On all test rows the gain is +0.0055 / +0.0041 / +0.0034 AUROC
  at 1x / 2x / 5x; in the band +0.069 / +0.045 / +0.048.
- **For the logistic model, more data is what makes market features safe.** At 1x and 2x they damage it badly
  (fixed-position label: −0.121 and −0.040 AUROC); at 5x the damage almost disappears (−0.002), and in the band they
  help slightly (+0.017).

## Setup

| Size | Training episodes start | Training rows | Traders |
|---|---|---|---|
| 1x | 2024-07-01 | 112,058 | 23,308 |
| 2x | 2024-03-20 | 226,515 | 44,387 |
| 5x | 2023-07-01 | 560,662 | 118,301 |

Training ends 2024-09-30 at every size. Test: 83,857 October–December 2024 decisions from 9,020 traders over 91 days;
18,955 of them are in the band (barrier probability 1–30%).

**Inputs.**

| Set | What it is | Columns |
|---|---|---|
| A+S+T | position arithmetic (A, 14), order and account (S, 16), trader history (T, 9): the current full model without resting orders | 39 |
| A+S+T+M | the same plus the 128 market features | 167 |
| A+S+T+M shuffled | the market block shuffled across decisions within train and within test (seed 11) | 167 |

The 128 market features come in 8 families: price and candle shape (15), trend (24), momentum (18), volatility and
range (20), activity and flow (22), distribution and regime (13), settled funding (8), shared BTC/ETH relationships (8).
They are joined on the decision minute and asset. They are read only up to 2024-12-31, and their alignment was checked
against raw Binance candles on 16 asset-days (exact match on all). 3 columns have missing values, at most 0.17% of rows.

**Labels.** y24 = liquidated within 24 hours as traded (base rate 12.4%). y_frozen24 = liquidated within 24 hours if
the position were held fixed, i.e. price-driven risk (base rate 26.0%).

**Models.** Trees (HGB) and logistic regression, fitted exactly as in the data-scale run.

**How to read the numbers.** Adding 128 columns can help just by giving the model more to fit, so the honest measure
of market information is **"+M minus shuffled"**: the gain from the real market features minus the gain from a shuffled
copy. Intervals are 95%, from 200 whole-trader draws; 200 calendar-day draws (wider, because market conditions are
shared within a day) are in `results/market/tables.md`.

**Check.** The A+S+T fits reproduce the earlier data-scale predictions exactly at every size (largest difference
2.8e-8).

## Trees: market information, true minus shuffled

| Label | Test rows | Measure | 1x | 2x | 5x |
|---|---|---|---|---|---|
| y24 | all | AUROC | +0.0055 [+0.0036, +0.0078] | +0.0041 [+0.0025, +0.0055] | +0.0034 [+0.0021, +0.0048] |
| y24 | all | Brier skill (%) | −0.0 [−0.9, +0.7] | +0.1 [−0.5, +0.7] | +1.5 [+0.8, +2.2] |
| y24 | band | AUROC | +0.0688 [+0.0535, +0.0859] | +0.0450 [+0.0307, +0.0585] | +0.0481 [+0.0365, +0.0617] |
| y24 | band | Brier skill (%) | +6.2 [+4.7, +7.6] | +3.0 [+1.7, +4.5] | +6.3 [+4.8, +7.9] |
| y_frozen24 | all | AUROC | +0.0076 [+0.0064, +0.0087] | +0.0080 [+0.0067, +0.0091] | +0.0033 [+0.0019, +0.0044] |
| y_frozen24 | all | Brier skill (%) | +3.0 [+1.9, +4.0] | +3.6 [+2.5, +4.6] | +2.4 [+1.6, +3.4] |
| y_frozen24 | band | AUROC | +0.0559 [+0.0451, +0.0680] | +0.0520 [+0.0409, +0.0620] | +0.0525 [+0.0418, +0.0625] |
| y_frozen24 | band | Brier skill (%) | +4.0 [+2.2, +6.1] | +8.9 [+7.3, +10.8] | +9.6 [+7.7, +11.5] |

AUROC levels, trees on y24, all test rows:

| Size | A+S+T | +M | +M shuffled |
|---|---|---|---|
| 1x | 0.8867 | 0.8938 | 0.8884 |
| 2x | 0.8882 | 0.8921 | 0.8880 |
| 5x | 0.8877 | 0.8912 | 0.8878 |

- Every AUROC gain excludes 0 over traders. Over days, the all-rows y24 gain is borderline at 1x and 5x.
- In the band the gain is about 10 times larger and robust over both traders and days.
- The only place more data clearly helps trees is probability quality on the fixed-position label in the band
  (Brier skill +4.0 → +8.9 → +9.6).

## Logistic: market information, true minus shuffled

| Label | Test rows | Measure | 1x | 2x | 5x |
|---|---|---|---|---|---|
| y24 | all | AUROC | −0.0225 [−0.0257, −0.0190] | −0.0220 [−0.0248, −0.0191] | −0.0024 [−0.0039, −0.0006] |
| y24 | all | Brier skill (%) | −9.0 [−10.3, −7.5] | −17.9 [−19.9, −16.2] | −2.3 [−3.3, −1.3] |
| y24 | band | AUROC | −0.0489 [−0.0721, −0.0204] | −0.0517 [−0.0685, −0.0304] | +0.0069 [−0.0081, +0.0256] |
| y_frozen24 | all | AUROC | −0.1209 [−0.1274, −0.1151] | −0.0401 [−0.0425, −0.0373] | −0.0022 [−0.0030, −0.0013] |
| y_frozen24 | all | Brier skill (%) | −76.7 [−81.3, −72.3] | −31.9 [−33.8, −29.9] | −5.6 [−6.5, −4.7] |
| y_frozen24 | band | AUROC | −0.1484 [−0.1696, −0.1282] | −0.1151 [−0.1304, −0.1022] | +0.0173 [+0.0070, +0.0263] |

AUROC levels, logistic on y_frozen24, all test rows:

| Size | A+S+T | +M | +M shuffled |
|---|---|---|---|
| 1x | 0.9321 | 0.8115 | 0.9324 |
| 2x | 0.9329 | 0.8928 | 0.9329 |
| 5x | 0.9325 | 0.9302 | 0.9324 |

- The shuffled copy does no harm, so the damage comes from the real market values: the linear model learns
  relationships from a narrow range of market conditions and extrapolates them when October–December looks different.
- With 5x the data (back to July 2023, several market regimes) the damage almost disappears.

## Does the market information grow with the data? Change from 1x

Change in "true minus shuffled" AUROC, with whole-trader intervals (calendar-day intervals in `tables.md`).

| Model | Label | Test rows | 2x vs 1x | 5x vs 1x |
|---|---|---|---|---|
| Trees | y24 | all | −0.0014 [−0.0037, +0.0007] | −0.0020 [−0.0042, +0.0007] |
| Trees | y24 | band | −0.0237 [−0.0415, −0.0053] | −0.0207 [−0.0400, −0.0008] |
| Trees | y_frozen24 | all | +0.0004 [−0.0010, +0.0018] | −0.0044 [−0.0060, −0.0027] |
| Trees | y_frozen24 | band | −0.0040 [−0.0148, +0.0092] | −0.0035 [−0.0190, +0.0107] |
| Logistic | y24 | all | +0.0005 [−0.0023, +0.0033] | +0.0201 [+0.0172, +0.0232] |
| Logistic | y24 | band | −0.0027 [−0.0219, +0.0168] | +0.0558 [+0.0353, +0.0753] |
| Logistic | y_frozen24 | all | +0.0808 [+0.0758, +0.0861] | +0.1187 [+0.1131, +0.1249] |
| Logistic | y_frozen24 | band | +0.0333 [+0.0159, +0.0537] | +0.1657 [+0.1464, +0.1848] |

For trees the change is zero or slightly negative; for the logistic model it is large and positive at 5x.

## Which inputs the trees rely on (A+S+T+M, test rows)

Increase in weighted log loss when a group is shuffled (5 shuffles).

| Group | y24 1x | y24 2x | y24 5x | y_frozen24 1x | y_frozen24 2x | y_frozen24 5x |
|---|---|---|---|---|---|---|
| A (position, 14) | +0.338 | +0.358 | +0.367 | +1.222 | +1.119 | +1.086 |
| S (order and account, 16) | +0.015 | +0.012 | +0.012 | +0.021 | +0.010 | +0.009 |
| T (trader history, 9) | +0.013 | +0.010 | +0.008 | +0.000 | +0.000 | +0.000 |
| M, all 128 | +0.014 | +0.008 | +0.003 | +0.041 | +0.030 | +0.020 |
| M: shared BTC/ETH relationships (8) | +0.012 | +0.003 | +0.001 | +0.031 | +0.012 | +0.002 |

- Position arithmetic dominates at every size.
- The market block matters about as much as S or T on y24, and more than either on y_frozen24.
- The model leans on market features less as training data grows. At 1x most of their weight is in the 8 BTC/ETH
  relationship columns; at 5x it is spread thinly across families (largest: settled funding, +0.003 on y_frozen24).

## Caveats

- **Validation flatters the market features.** On the held-out training traders, adding M cuts the trees' log loss on
  y_frozen24 from 0.168 to 0.103 at 1x, far more than on test. Validation traders share calendar days with training
  traders, so the model can recognise which days had liquidations. The test quarter has no such overlap, which is why
  the shuffled comparison on test is the number to trust.
- **Day-level uncertainty is wider.** Market features are shared by everyone trading on the same day, and the test has
  only 91 days. Several of the small all-rows gains include 0 over calendar days.
- **Sizes differ in more than row count.** More data means older data, so 5x also covers different market regimes.
  This helps the logistic model here, but it is not a pure effect of more rows.

## Conclusion

1. **Market features add real but modest information.** Across all decisions they add +0.003 to +0.008 AUROC for the
   trees beyond a shuffled copy. That is less than the resting-order input adds (about +0.01). Their value is
   concentrated in the uncertain band (about +0.05 AUROC, +3 to +10 Brier-skill points) and in price-driven risk
   (the fixed-position label).
2. **Trees capture that information with one quarter of data.** Five times the data does not increase the market gain
   for trees. It only improves probability quality on the fixed-position label in the band.
3. **A linear model needs data spanning several market regimes.** With one or two quarters, market features make the
   logistic model much worse on the test quarter (down to −0.15 AUROC in the band). With two years of data the harm
   disappears and the features help slightly in the band.
4. **For the paper:** if market features are added, use them with trees, or with a linear model only when training
   covers several regimes. Report the gain in the uncertain band against a shuffled control, and do not rely on
   validation scores, which overstate the gain.
5. **This agrees with the data-scale result:** the model is limited mainly by what its inputs carry, not by the number
   of training rows. More data matters only for the model that extrapolates from limited market conditions.
