
## 8. Verification (adversarial verifier, 2026-10-22)

Everything below was done without editing the builder's scripts or outputs. Copies of `build_rows.py` and `fit_models.py`
with their output paths redirected live in `verify/` (`build_rows_verify.py`, `fit_models_verify.py`); the independent
checks are `verify/check_headline.py`, `verify/check_labels_arith.py`, `verify/check_ci_leak.py`,
`verify/check_fair_baseline.py`; the one corrected table comes from `capture_fixed.py` (section 8.4). Rules kept: one
process per job, one BLAS thread each, development data only.

### 8.1 Re-runs with the builder's seeds

- `build_rows_verify.py 10` (10 shards, 15,863 rows): every column identical to the builder's rows for the same accounts
  (accounts never span shards, so weights and traits are unaffected by the shard subset). `build_rows_verify.py` on all
  107 shards: `rows.parquet` (199,850 rows, 124 columns) and `episode_traits.parquet` identical to the builder's, column
  for column, at 1e-12.
- `fit_models_verify.py` (full, same seeds, reading the builder's `rows.parquet`): `scores.csv`, `gains.csv`,
  `calibration.csv`, `calibration_bins.csv`, `importance.csv`, `placebo.csv` are bit-identical to the builder's (maximum
  absolute difference 0 on every numeric column, text columns identical); so are `fits.csv`, `preds_test.parquet` (every
  model column) and `feature_spec.json`. `capture.csv` / `capture_diffs.csv`: all 48 / 84 rows the current script produces
  are bit-identical; the builder's files carry 6 / 18 extra rows for a ranking named `arithmetic p (first passage)` that
  the script version which ran still had and the saved version no longer has; those rows equal its distance/sigma rows
  (same ranking) to the last digit. Nothing in results.md depends on them.
- `fit_models_verify.py embargo` (same seeds): `scores_embargo.csv`, `gains_embargo.csv`, `calibration_embargo.csv`, `calibration_bins_embargo.csv`, `importance_embargo.csv`, `placebo_embargo.csv`, `capture_embargo.csv`, `capture_diffs_embargo.csv`, `fits_embargo.csv` and `preds_test_embargo.parquet` are bit-identical to the builder's (trait skill +1.6% [+1.0%, +2.3%], placebo -0.6% [-1.1%, -0.0%] reproduced).

### 8.2 Independent recomputation (own code, no shared functions)

| Quantity | Builder | Verifier |
|---|---|---|
| Posted collateral / destroyed / episodes with a recorded liquidation / liquidated tracked legs (trader-capped) | $872.53M / $85.415M / 18.6% / 19,595 | $872.53M / $85.415M / 18.60% / 19,595 |
| Weighted y24 prevalence, train / test | 8.0% / 12.4% | 8.02% / 12.35% |
| Weighted decisions, train / test | 50,434 / 35,056 | 50,434 / 35,056 |
| Test AUROC: raw arithmetic / calibrated / A logistic / A HGB / A+S HGB / A+S+T HGB / A+S+T logistic | 0.879 / 0.879 / 0.882 / 0.874 / 0.881 / 0.885 / 0.885 | 0.8785 / 0.8785 / 0.8818 / 0.8742 / 0.8808 / 0.8855 / 0.8850 |
| Test Brier: calibrated arithmetic / A logistic / A+S HGB / A+S+T HGB / A+S+T logistic | 0.0825 / 0.0810 / 0.0828 / 0.0810 / 0.0804 | 0.0825 / 0.0810 / 0.0828 / 0.0810 / 0.0804 |
| Brier skill, trait over A+S (HGB) / full HGB over calibrated arithmetic | +2.2% / +1.8% | +2.15% / +1.84% |
| Capture at 10% of decisions: model / leverage / distance-sigma / random / oracle | 41.4 / 38.6 / 40.3 / 10.0 / 81.0% | 41.4 / 38.6 / 40.3 / 10.0 / 81.0% |
| Capture at a 10% notional budget: model / leverage / distance-sigma | 45.7 / 33.1 / 27.0% | 45.7 / 33.1 / 27.0% |
| Notional clipped at 10% of decisions: model / leverage / distance-sigma | 8.8 / 12.4 / 15.3% | 8.8 / 12.4 / 15.3% |
| Paired capture at 10% of decisions, model - leverage / model - distance (own bootstrap, seed 123) | +2.8 [+1.7, +3.9] / +1.1 [-0.0, +2.2] | +2.8 [+1.7, +4.1] / +1.15 [+0.14, +2.17] |

For 3 shards (3,762 rows), `y24`, `y_ep`, `y_half` were re-derived from `legs-*.parquet` (zero mismatches; no label uses
a liquidation before the decision's source time), `dist`, `rem_S`, `sigma_day` and `p_arith` from the record's own
size / collateral / entry, the Binance open of the fill minute and an EWMA written from scratch over closes up to the
previous minute (maximum deviation 0.0; `remaining` at the computed liquidation price equals the venue threshold to 2e-10),
`C` equals the ledger's wallet-in on all 2,453 fresh single-increase legs, and `t_n_prev` / `t_share_liq` were re-derived
from `static-*.parquet` (zero mismatches; zero episodes whose previous episode ends after the next starts).

### 8.3 Look-ahead and accounting audit

- **Timing.** `t_dec` is the minute boundary after the record's source time (1-60 s later, median 30 s), the shared
  engine's fill convention; features use that minute's open and the EWMA through the previous minute's close. No future
  price enters any feature. Labels use the source time (`t_liq - t_src <= 24 h`).
- **One small genuine leak, immaterial.** `open_legs`, `acct_coll` and `leg_share_acct` are taken at the end of the
  decision minute (last record of the episode in that minute). In 49 rows (0.02%; 27 in the test set) the leg's own
  liquidation record falls inside that minute, so the account collateral already reflects the liquidation (median
  `acct_coll` 0 against a median leg collateral of $326); all 49 are `y24` positives. Dropping them moves the A+S+T HGB
  test AUROC from 0.8855 to 0.8858. A further 3,697 rows see another leg's non-increase record in the same minute (not a
  label leak, at most 60 s of state). In a replay, take the account state at the order itself.
- **Split and traits.** Train/test by episode start; 17,088 training rows (15%) belong to episodes that end after
  30 September (the embargo variant drops them and the trait gain holds). Trait features of test episodes use training
  episodes of the same trader, which is the intended use of history, not leakage (section 8.5 tests whether it is
  memorisation). `hold_rate_day` comes from the in-sample market-level calibration curve (importance 0.0012, acknowledged).
- **Weights, denominators, arms.** w = min(1, 10 / decisions of the trader in the period) / legs in the decision,
  verified; all rankings and models are scored on the same 86,032 test rows with the same weights; the bootstrap is
  paired; the AUROC code handles ties (checked against an independent implementation to 4 decimals). All 107 shards are
  loaded; 203,107 of 203,107 increase records are covered.
- No silent exceptions: both scripts assert on missing legs, carry-in legs, overlapping episodes and trait coverage.

### 8.4 Material issue 1: the USD capture column counted a leg once per decision row (fixed in `capture_fixed.py`)

In `fit_models.py` the "liquidated-leg collateral captured" column values every decision **row** of a liquidated leg at
the leg's full collateral, so a leg with k decisions is counted k times; 69% of the weighted collateral mass in the test
rows sits on legs with more than one decision row. The specification's quantity is per leg. `capture_fixed.py` recomputes
the capture tables **per leg** (a liquidated leg is caught when any of its decisions is clipped; leg weight = its first
decision's trader-cap weight; USD = the collateral GMX liquidated, and separately the collateral the leg destroyed), with
the same test rows and the same 200 whole-trader draws, and adds the arithmetic-only logistic as a ranking
(`results/capture_per_leg.csv`, `results/capture_per_leg_diffs.csv`). Decision-count captures are unchanged.

| Budget (share of weighted decisions) | Ranking | y24 decisions caught | Liquidated legs caught (any decision) | **Liquidated collateral caught, per leg (USD)** | Destroyed USD caught, per leg | Notional clipped |
|---|---|---|---|---|---|---|
| 10% | HGB A+S+T | 41.4% [40.0, 43.2] | 35.8% [34.6, 37.4] | **18.6% [13.6, 24.9]** | 14.5% | 8.8% |
| 10% | logistic A+S+T | 41.6% | 35.0% | 22.5% [16.8, 30.3] | 18.6% | 9.9% |
| 10% | logistic A (arithmetic only) | 40.6% [39.2, 42.1] | 33.5% | 19.6% [13.9, 25.3] | 16.3% | 7.1% |
| 10% | HGB A | 39.1% | 33.5% | 21.4% [14.9, 27.4] | 17.3% | 9.5% |
| 10% | distance/sigma | 40.3% | 34.6% | 24.6% [17.9, 33.6] | 18.7% | 15.3% |
| 10% | leverage S/C | 38.6% | 34.2% | 19.7% [12.9, 28.4] | 13.8% | 12.4% |
| 10% | random | 10.0% | 12.6% | 16.5% [11.8, 23.2] | 18.1% | 9.4% |
| 10% | oracle (y24) | 81.0% | 59.9% | 68.5% [57.9, 77.4] | 64.9% | 11.0% |
| 5% | HGB A+S+T / logistic A / distance / leverage / random | 23.1 / 22.8 / 22.7 / 20.1 / 5.0% | 20.6 / 19.0 / 20.0 / 18.1 / 6.4% | 11.0 / 13.0 / 17.3 / 9.9 / 11.0% | 8.5 / 10.6 / 12.5 / 7.1 / 12.4% | 4.5 / 3.5 / 8.9 / 5.5 / 4.6% |
| 20% | HGB A+S+T / logistic A / distance / leverage / random | 67.6 / 66.5 / 65.6 / 63.3 / 20.6% | 57.6 / 54.6 / 54.5 / 54.8 / 25.0% | 37.3 / 39.0 / 41.2 / 34.0 / 29.9% | 31.5 / 33.6 / 35.0 / 26.5 / 32.1% | 18.3 / 19.0 / 26.3 / 25.5 / 21.3% |

Paired per-leg USD differences at 10% of decisions: model - distance/sigma **-6.0 [-11.7, -2.4]** points; model -
leverage -1.1 [-6.8, +3.4]; model - logistic A -1.0 [-3.8, +2.3]; model - random +2.1 [-8.9, +10.5]. Under a 10%
**notional** budget the per-leg USD caught is model 23.1% [17.1, 29.5], logistic A 25.1%, HGB A 22.3%, distance 18.7%,
leverage 17.5%, random 17.2% (model - leverage +5.6 [-0.2, +11.5]).

What changes: the builder's per-row USD figures (model 12.1%, distance 15.1%, leverage 11.2%, random 10.1% at 10%) should
be read as decision-weighted and replaced by the per-leg ones above. The qualitative statement in section 4.8 stands (the
model trails the distance ranking in USD, significantly; nothing is far from random below 20%), with two corrections:
random catches 16.5% of liquidated-leg USD at a 10% decision budget (large legs have more decision rows), and the model
is **not** ahead of leverage in USD under either budget definition.

### 8.5 Material issue 2: the headline is framed against the wrong arithmetic baseline

The builder's own table (4.1) contains an arithmetic-only **logistic** model (set A, 14 columns, no state, no trait) with
Brier 0.0810 and AUROC 0.882: +1.8% [+1.0, +2.6] skill over the calibrated score, the same +1.8% the headline attributes
to "the students' hazard model with trader memory". The full HGB A+S+T has the same Brier (0.0810). Paired against the
arithmetic-only logistic (own bootstrap):

| Comparison (y24, test) | dAUROC [CI] | Brier skill [CI] |
|---|---|---|
| HGB A+S+T over logistic A | +0.0037 [+0.0017, +0.0060] | **+0.1% [-1.0%, +1.1%]** |
| logistic A+S+T over logistic A | +0.0032 [+0.0016, +0.0050] | +0.8% [+0.1%, +1.7%] |
| logistic A over calibrated arithmetic | +0.0032 [+0.0014, +0.0051] | +1.8% [+1.0%, +2.6%] |
| HGB A+S+T over calibrated arithmetic | +0.0069 [+0.0045, +0.0101] | +1.8% [+0.9%, +2.9%] |
| HGB A+S+T over HGB A | +0.0113 [+0.0091, +0.0139] | +3.5% [+2.7%, +4.5%] |

The "+2.2% trait skill" is measured on top of HGB A+S, which is itself **worse** than the arithmetic-only logistic (Brier
0.0828 vs 0.0810, AUROC 0.881 vs 0.882): the HGB loses on the Q3 -> Q4 shift what the trait then wins back. In capture,
logistic A catches 40.6% [39.2, 42.1] of 24 h-liquidated decisions at 10% of decisions (model +0.8 [-0.2, +1.9] points; at
20%: 66.5% vs 67.6%, +1.1 [-0.0, +2.4]); under a 10% **notional** budget logistic A catches **49.6%** against the model's
45.7% (-3.9 [-14.2, +2.9]), and at 10% of decisions it clips the least increase notional of any ranking (7.1% vs the
model's 8.8%). So the state and trait blocks, learned, add +0.004 AUROC and 0 to +0.8% Brier skill over a 14-coefficient
logistic on the leg's arithmetic, and nothing measurable in decisions caught at a fixed budget. The headline and section
5.4 should be read with that baseline; the corrected headline is in 8.7.

### 8.6 Nuances that do not change the conclusions

- **Is the trait gain trader-identity memorisation?** Test traders also present in the training rows (2,848 traders, 41%
  of test weight): trait skill +3.3% [+2.1, +4.4]; traders new in Q4 whose history is Q4-only (1,852 traders, 22%): +2.3%
  [+0.7, +3.8]; difference +1.0% [-1.1, +3.1]. The gain exists for traders the model never saw, so it is not (only)
  memorisation; with the seen-trader gain larger, part of it may be.
- **"Without history the trait adds nothing, as it must"** (section 4.1) is right for AUROC (0.8759 vs 0.8763) but not for
  Brier: +0.9% [+0.3, +1.5] on the 21,950 no-history test rows. The trait block carries "no earlier episodes"
  (`log1p_t_n_prev` = 0 and the missing indicators), so the model recalibrates cold traders as a group (train base rate
  6.4% cold vs 11.5% with history; test 12.5% vs 12.3%). Group recalibration, not memory.
- Model - distance/sigma at 10% of decisions is at the edge of significance under either bootstrap seed (+1.1 [-0.0, +2.2]
  builder; +1.15 [+0.14, +2.17] verifier).
- The oracle's notional-budget rows are meaningless, as the builder says; `capture_fixed.py` keeps them only for
  completeness.

### 8.7 Verdict and corrected headline

All numbers in results.md reproduce (re-run and independent code). Two corrections to what they are taken to mean:
the USD-capture column (per leg, 8.4) and the baseline the learned model is compared with (8.5).

**Corrected headline.** The zero-drift first-passage probability of a leg's own liquidation level (no fitted parameter)
ranks 24 h GMX liquidations at AUROC 0.879 [0.873, 0.884]; a logistic regression on 14 arithmetic features of the leg
reaches 0.882 and +1.8% [+1.0, +2.6] Brier skill over the recalibrated score. The students' hazard model (HGB on
arithmetic + state + trader history) reaches 0.885 [0.881, 0.890]: +0.004 [+0.002, +0.006] AUROC and +0.1% [-1.0, +1.1]
Brier skill over that arithmetic-only logistic (its logistic form: +0.8% [+0.1, +1.7]). Within the HGB family the
trader-trait block adds +2.2% [+1.5, +2.8] Brier skill over arithmetic+state (placebo -0.5%, embargo +1.6%, traders
unseen in training +2.3% [+0.7, +3.8]) and more for episode-level labels (+3.3% [+2.5, +4.1]), driven by the trader's own
liquidation record. At 10% of decisions clipped the model catches 41.4% [40.0, 43.2] of 24 h-liquidated decisions against
40.6% for the arithmetic-only logistic (+0.8 [-0.2, +1.9]), 40.3% for distance/sigma (+1.1 [-0.0, +2.2]), 38.6% for
leverage (+2.8 [+1.7, +3.9]), 10% random, 81% oracle. Per liquidated leg in USD it catches 18.6% [13.6, 24.9] of
liquidated collateral against 24.6% for distance/sigma (-6.0 [-11.7, -2.4]), 19.7% leverage, 16.5% random. Under a 10%
notional budget the arithmetic-only logistic catches 49.6% of 24 h liquidations and the model 45.7% [31.7, 57.8]
(leverage 33.1%, distance 27.0%). HGB probabilities under-predict in Q4 (slope 0.79) and must be recalibrated before use as
a threshold. For the paper: the honest pre-trade baseline is a recalibrated arithmetic score, and a plain logistic on the
leg's arithmetic already captures the measurable gain; the learned trader memory is real but second-order at 24 h.
