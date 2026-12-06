# Inference follow-up: resampling schemes, power, multiple thresholds, model table, label overlap

All numbers come from existing per-episode arm outputs and the hazard model's stored test predictions. Nothing was
replayed. Test quarter only: 19,421 episodes that start and end between 2024-10-01 and 2025-01-01, from 9,176 traders,
with episode starts on 92 calendar days. Training rows are from the development period, H2 2024. Nothing from 2025 or
later is read; `uniqueness.py` asserts this, and so does `model_table.py`.

Files in this folder:

| File | What it holds |
|---|---|
| `build_panel.py` -> `work/panel.npz` | A per-episode panel of 47 arms: R0; 14 caps (100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5); G1 at 8 thresholds; the monitor alone; 14 cap + monitor arms; and G1 + monitor at 8 thresholds. It reads `liquidation_policy/work/arms_main-*`, `arms_team-*`, `verify/work/arms_extra-*` and `arms_capmonx-*`, and asserts that every arm covers all 19,421 episodes. |
| `headline.py` -> `work/headline.json`, `work/draws_<scheme>.npz` | Parts (1) and (2) |
| `model_table.py` -> `work/model_table.json` | Part (3) |
| `uniqueness.py` -> `work/uniqueness.json` | Part (4) |
| `report.py` -> `results.json`, `work/tables.md` | Collects the three JSON files. `work/tables.md` holds every table in full. |

**State of `work/` when this task began, and what was rerun.** `panel.npz` was complete and valid, and is reused
unchanged. Its R0 rate is 0.5334 liquidations per episode, and G1 at q = 0.10 cuts 14.90% of orders and avoids 20.40% of
liquidations, both as in the paper.

Three outputs were stale and were rerun. Together they took about 95 seconds of local CPU. They are analysis passes over
stored outputs, not replays, and the old files are kept in `work/old_partial/`.

- `headline.json` came from an earlier version of `headline.py`. That version had no end-extrapolation guard and an older
  SPA layout. Its trader-bootstrap reality check had also silently dropped 520 of 2,000 draws as NaN.
- `draws_trader.npz` had been overwritten by a 100-draw test run.
- `model_table.json` was a 40-draw test run.

`uniqueness.py` is new.

## Method

**Conventions copied from `liquidation_policy/analyze.py`:**

- Weights are w = min(1, 10 / the trader's test-quarter episodes).
- In each bootstrap draw, w is multiplied by the number of times the episode's cluster was drawn. Every measure of every
  arm is then recomputed on that same draw, so all comparisons are paired.
- Liquidations avoided = 1 - Σ w L_arm / Σ w L_R0. Destroyed = Σ w D_arm / Σ w D_R0. Orders cut = Σ w cut / Σ w R0 increases.
- Matched comparison: within each draw, the frontier's harm is interpolated linearly at the gate's orders cut in that
  same draw.
  - The cap frontier is R0 plus the 14 caps. That is the dense frontier from `frontier.csv` together with `frontier_extra.csv`.
  - The team frontier is the monitor alone plus the 14 cap + monitor arms.
- Intervals are 2.5 and 97.5 percentiles. No draw needed extrapolation: G1 at q = 0.60 cuts 79.26% of orders, and cap 5x
  cuts 79.43%. No draw was NaN.

**Resampling schemes.** Each scheme uses 2,000 draws.

| Scheme | What is resampled | Clusters | Seed |
|---|---|---|---|
| trader | traders | 9,176 | 101 |
| day | calendar days of episode start | 92 | 102 |
| mbb3, mbb5 | moving blocks of 3 or 5 consecutive days (Künsch), concatenated and truncated to 92 days | — | 103, 104 |
| twoway | Owen's product bootstrap: the episode's multiplicity is the trader count times the day count | — | 105, 106 |
| twoway_cgm | Cameron-Gelbach-Miller: V = V_trader + V_day - V_trader×day cell, normal interval. The cell bootstrap uses seed 107; V was positive in every row reported, so no fallback was used. | — | 107 |
| episode | episodes, ignoring clustering (naive reference) | 19,421 | 108 |

**Minimum detectable effect (MDE80).** MDE80 = (z_0.975 + z_0.80) × bootstrap SD = 2.80 × SD. This is the true
difference that a two-sided 5% test would detect with 80% power under that scheme's sampling variance.

**Reality check and SPA.** White's reality check (RC, unstudentized) and Hansen's SPA (studentized, with lower,
consistent and upper recentring) test H0: max over thresholds k of μ_k ≤ 0. Here μ_k is G1 minus the interpolated cap at
G1 threshold q_k, signed so that positive means G1 is better.

- The bootstrap replicate of each paired difference serves as the recentred bootstrap mean.
- ω_k is the bootstrap SD.
- The consistent recentring threshold is sqrt(2 log log n), where n is the number of clusters.
- A p-value of "<0.0005" means 0 of 2,000 draws.

## (1) Headline paired differences

### Liquidations avoided: gate minus the interpolated frontier

Values are percentage points of R0 liquidations, with 95% intervals.

| Comparison | Orders cut | Point | Trader | Day | 3-day blocks | 5-day blocks | Trader x day (product) | Trader x day (CGM) | Episode (naive) |
|---|---|---|---|---|---|---|---|---|---|
| G1 - cap | 9.1% | +3.43 | [+2.60, +4.25] | [+2.56, +4.35] | [+2.63, +4.25] | [+2.54, +4.31] | [+2.04, +4.87] | [+2.43, +4.44] | [+2.73, +4.13] |
| **G1 - cap** | **14.9%** | **+4.33** | [+3.06, +5.66] | [+3.17, +5.45] | [+3.15, +5.43] | [+3.23, +5.41] | [+2.27, +6.39] | [+2.99, +5.67] | [+3.26, +5.36] |
| G1 - cap | 22.4% | +4.09 | [+2.90, +5.25] | [+2.83, +5.35] | [+2.53, +5.24] | [+2.50, +5.20] | [+2.11, +6.19] | [+2.72, +5.45] | [+3.02, +5.14] |
| G1 - cap | 33.5% | +1.18 | [-0.89, +3.27] | [-0.72, +3.15] | [-1.07, +3.21] | [-1.08, +3.08] | [-2.20, +4.61] | [-1.08, +3.44] | [-0.50, +3.01] |
| G1 - cap | 47.2% | -0.09 | [-2.15, +1.86] | [-2.00, +1.89] | [-2.40, +2.19] | [-2.52, +2.35] | [-3.33, +3.15] | [-2.31, +2.13] | [-1.84, +1.61] |
| **G1+mon - cap+mon** | **12.9%** | **+0.78** | [+0.38, +1.18] | [+0.37, +1.15] | [+0.35, +1.11] | [+0.37, +1.04] | [+0.12, +1.43] | [+0.33, +1.23] | [+0.42, +1.11] |
| G1+mon - cap+mon | 30.0% | +0.22 | [+0.06, +0.39] | [+0.09, +0.35] | [+0.11, +0.34] | [+0.11, +0.36] | [-0.04, +0.52] | [+0.10, +0.34] | [+0.05, +0.39] |
| G1+mon - cap+mon | 45.0% | +0.93 | [+0.66, +1.21] | [+0.58, +1.36] | [+0.51, +1.55] | [+0.46, +1.66] | [+0.46, +1.54] | [+0.53, +1.33] | [+0.67, +1.20] |

### MDE80 for the same rows

Values are percentage points of liquidations avoided.

| Comparison | Orders cut | Point | Trader | Day | 3-day | 5-day | Product two-way | CGM two-way | Episode |
|---|---|---|---|---|---|---|---|---|---|
| G1 - cap | 9.1% | +3.43 | 1.19 | 1.28 | 1.13 | 1.27 | 2.01 | 1.43 | 0.99 |
| G1 - cap | 14.9% | +4.33 | 1.81 | 1.65 | 1.65 | 1.57 | 2.99 | 1.91 | 1.53 |
| G1 - cap | 22.4% | +4.09 | 1.66 | 1.82 | 1.99 | 1.90 | 2.88 | 1.96 | 1.51 |
| G1 - cap | 33.5% | +1.18 | 2.96 | 2.82 | 3.06 | 3.02 | 4.80 | 3.23 | 2.59 |
| G1 - cap | 47.2% | -0.09 | 2.84 | 2.76 | 3.28 | 3.50 | 4.52 | 3.17 | 2.46 |
| G1+mon - cap+mon | 12.9% | +0.78 | 0.58 | 0.56 | 0.55 | 0.48 | 0.94 | 0.64 | 0.49 |
| G1+mon - cap+mon | 30.0% | +0.22 | 0.24 | 0.19 | 0.17 | 0.18 | 0.40 | 0.17 | 0.24 |
| G1+mon - cap+mon | 45.0% | +0.93 | 0.39 | 0.56 | 0.75 | 0.89 | 0.78 | 0.57 | 0.38 |

### Reading the headline results

**G1's advantage at 9–22% of orders cut is robust to every resampling scheme.** That includes the conservative product
two-way bootstrap.

- The paper's +4.3 [3.1, 5.6] at 14.9% reproduces exactly with 2,000 draws, and it is the trader interval.
- The two-way CGM interval is [+2.99, +5.67], about 7% wider than the trader interval.
- Day blocks do not widen it. The 5-day interval is [+3.23, +5.41].

**The test cannot resolve differences at 33.5% and 47.2% of orders cut.** The MDE80 there is about 3 points, or 3.2 to 4.8
points under the two-way schemes. A "no difference" there means "less than about 3 points", not a tie.

**The team advantage at 12.9% (+0.78) excludes zero under every scheme.**

- Under the product two-way bootstrap the lower bound is only +0.12.
- Its MDE80 is 0.5–0.6 points under the standard schemes (0.94 under the product two-way). The observed +0.78 is just
  above that, so the team result is well powered only for effects of about this size.
- At 30.0%, the +0.22 excludes zero under every scheme except the product two-way, which gives [-0.04, +0.52].

### Other harms at the same matched points

Values are percentage points. The intervals are listed in this order: trader, day, 5-day blocks, CGM two-way, product
two-way. A positive difference in destroyed collateral means G1 destroys more.

| Comparison | Orders cut | Destroyed, % of R0 | Intervals | Widest MDE80 | Episodes losing ≥ 50% | Intervals | Widest MDE80 |
|---|---|---|---|---|---|---|---|
| G1 - cap | 9.1% | +0.43 | [-0.22, +1.62] [-0.24, +1.57] [-0.29, +0.65] [-0.54, +1.39] [-0.42, +2.82] | 1.40 | -0.90 | all exclude 0; widest [-1.24, -0.60] | 0.36 |
| G1 - cap | 14.9% | +0.37 | [-0.44, +1.68] [-0.52, +1.53] [-0.57, +0.73] [-0.70, +1.44] [-0.88, +2.87] | 1.53 | -1.29 | all exclude 0; widest [-1.75, -0.87] | 0.45 |
| G1 - cap | 22.4% | +0.56 | [-0.46, +1.95] [-0.47, +1.83] [-0.64, +1.01] [-0.64, +1.76] [-1.04, +3.11] | 1.72 | -1.24 | all exclude 0; widest [-1.74, -0.77] | 0.50 |
| G1 - cap | 33.5% | **+2.94** | [+1.33, +5.18] [+1.23, +5.17] [+1.12, +3.75] [+0.93, +4.94] [+0.57, +7.16] | 2.87 | -0.63 | all exclude 0; widest [-1.23, -0.03] | 0.60 |
| G1 - cap | 47.2% | +1.86 | [+0.43, +3.73] [+0.17, +3.99] [-0.10, +2.55] [+0.31, +3.40] [-0.54, +5.85] | 2.77 | -0.34 | only trader excludes 0: [-0.63, -0.06] | 0.67 |
| G1+mon - cap+mon | 12.9% | +0.13 | [-0.02, +0.30] [-0.04, +0.31] [-0.04, +0.32] [-0.05, +0.31] [-0.13, +0.41] | 0.26 | -0.24 | all exclude 0; widest [-0.40, -0.10] | 0.16 |
| G1+mon - cap+mon | 30.0% | +0.57 | [+0.19, +0.96] [+0.29, +0.92] [+0.34, +0.86] [+0.24, +0.90] [+0.02, +1.27] | 0.55 | -0.18 | all exclude 0; widest [-0.34, -0.02] | 0.19 |
| G1+mon - cap+mon | 45.0% | -0.68 | [-1.21, -0.21] [-1.27, -0.11] [-1.30, -0.05] [-1.29, -0.06] [-1.69, +0.14] | 0.91 | -0.58 | all exclude 0; widest [-0.93, -0.28] | 0.50 |

The full intervals for every scheme are in `work/tables.md`, table T3, and in `results.json` under `headline`.

**On episodes losing half their collateral, G1 is better than the cap at every headline point.**

**On destroyed collateral, the evidence runs the other way.**

- At 9–22% of orders cut, G1 is no better than the cap. The MDE80 is 1.4–1.7 points.
- At 33.5%, G1 destroys significantly *more*, under every scheme including the product two-way: +2.94 [+0.57, +7.16].
- With the monitor, G1+mon destroys 0.57 points more at 30.0% (product two-way [+0.02, +1.27]) and 0.68 points less at
  45.0% (product two-way [-1.69, +0.14]).

## (2) Reality check and SPA over the eight G1 thresholds

The thresholds are q = 0.03 … 0.60, at 4.1, 9.1, 14.9, 22.4, 33.5, 47.2, 65.8 and 79.3% of orders cut. G1 is matched to the
interpolated dense cap on orders cut. Each test uses 2,000 draws. `T_rc` is the largest point difference, in percentage
points.

| H0 | Harm | Scheme | T_rc | RC p | max t | SPA_l / SPA_c / SPA_u p |
|---|---|---|---|---|---|---|
| **G1 never beats the cap** | liq. avoided | trader | +4.33 | 0.0005 | 8.11 | <0.0005 / <0.0005 / <0.0005 |
| | | day | +4.33 | <0.0005 | 7.50 | <0.0005 (all three) |
| | | 3-day blocks | +4.33 | <0.0005 | 8.54 | <0.0005 (all three) |
| | | 5-day blocks | +4.33 | 0.0005 | 7.75 | <0.0005 (all three) |
| | | product two-way | +4.33 | **0.0095** | 4.78 | <0.0005 (all three) |
| G1 never beats the cap | episodes losing ≥ 50% | all five schemes | +1.29 | <0.0005 | 5.81–10.05 | <0.0005 |
| G1 never beats the cap | destroyed | all five schemes | -0.05 | 0.94–0.995 | 0 | 1.0 |
| G1 never beats the cap, matched on notional clipped | liq. avoided | all five schemes | +12.21 | <0.0005 | 5.90–9.87 | <0.0005 |
| G1 never beats the cap, only q ≥ 0.22 (33–79% cut) | liq. avoided | trader / day / 5-day / product | +1.18 | 0.21 / 0.22 / 0.22 / 0.38 | 0.69–1.17 | 0.28–0.37 / 0.27–0.34 / 0.24–0.28 / 0.46–0.56 |
| **The cap never beats G1** | liq. avoided | trader / day / 5-day / product | +1.08 (at q = 0.60) | 0.26 / 0.27 / 0.41 / 0.51 | 5.32 / 5.70 / 5.77 / 3.05 | <0.0005 under trader, day and 5-day; product 0.0055 / 0.0075 / 0.0135 |
| The cap never beats G1, q ≤ 0.45 only | liq. avoided | all five schemes | +0.09 | 0.89–0.93 | 0.06–0.09 | ≥ 0.64 |
| The cap never beats G1 | destroyed | trader / day / 5-day / product | +2.94 (at q = 0.22) | 0.037 / 0.039 / 0.032 / 0.19 | 1.68–4.17 | 0.0245 / 0.0245 / 0.0005 / 0.19 |
| **G1+mon never beats cap+mon** | liq. avoided | trader / day / 5-day / product | +1.44 (at q = 0.03) | <0.0005 / <0.0005 / 0.0005 / 0.003 | 3.96–7.22 | <0.0005 under trader, day and 5-day; product 0.004 |
| Cap+mon never beats G1+mon | liq. avoided | trader / day / 5-day / product | +0.48 (at q = 0.60) | 0.035 / 0.060 / 0.147 / 0.27 | 2.21–4.14 | <0.0005 / 0.001–0.0025 / 0.004–0.0175 / 0.0185–0.068 |

Per-threshold t statistics for G1 minus the cap, liquidations avoided, under the trader bootstrap:

| q | 0.03 | 0.06 | 0.10 | 0.15 | 0.22 | 0.30 | 0.45 | 0.60 |
|---|---|---|---|---|---|---|---|---|
| t | +3.32 | +8.11 | +6.71 | +6.91 | +1.11 | -0.09 | +0.04 | -5.32 |

The day bootstrap gives the same pattern.

### Reading the threshold tests

**Selecting the best of eight thresholds does not explain G1's advantage.** RC and all three SPA variants reject
"G1 never beats the cap" at p ≤ 0.0005 under every standard scheme, and the product two-way RC gives p = 0.0095. The
evidence comes from 4–22% of orders cut. Restricted to 33–79%, nothing survives (SPA p ≥ 0.24).

**The reverse null is rejected too.** At the extreme threshold, 79.3% of orders cut, the 5x cap avoids 1.08 points more
than G1 (t = -5.3).

- SPA rejects "the cap never beats G1" at that point.
- RC does not, with p = 0.26–0.51. Its unstudentized maximum is dominated by the noisy middle thresholds, whose SD is
  about 1 point; this is the known weakness that the SPA corrects.
- Without q = 0.60, there is no evidence that the cap beats G1 anywhere (SPA p ≥ 0.64).

**Summary.** G1 dominates at 4–22% of orders cut, is indistinguishable from the cap at 33–66%, and is beaten by the 5x
cap at 79%. On destroyed collateral, G1 never beats the cap, and the cap beats G1 at q = 0.22, where it destroys 2.94
points less (SPA p = 0.0245 trader / day, 0.0005 5-day, 0.19 product).

## (3) Model-table differences: label y24, 86,032 test decisions

The source is `liquidation_hazard/work/preds_test.parquet`. The metrics follow `fit_models.py`:

- AUROC is weighted by w, with ties counted one half.
- Brier score is the w-weighted mean of (p - y)².
- Brier skill of a over b is 1 - Brier(a) / Brier(b).

Clusters are the calendar day of the decision minute (92 days) and its moving blocks. Trader, trader×day and row (naive)
clustering are shown for reference. Each scheme uses 2,000 draws, seeds 201–208.

| Difference | Point | Day | 3-day blocks | 5-day blocks | Trader | Product two-way | CGM two-way | Row (naive) | MDE80: day / 5-day / trader |
|---|---|---|---|---|---|---|---|---|---|
| **Trees A+S+T - logistic A, AUROC** | +0.0037 | [-0.0001, +0.0076] | [+0.0002, +0.0068] | [+0.0000, +0.0067] | [+0.0012, +0.0061] | [-0.0015, +0.0090] | [-0.0003, +0.0077] | [+0.0017, +0.0057] | 0.0056 / 0.0048 / 0.0036 |
| **Trees A+S+T over logistic A, Brier skill** | +0.08% | [-1.31%, +1.67%] | [-1.37%, +1.46%] | [-1.47%, +1.47%] | [-1.00%, +1.18%] | [-1.96%, +2.33%] | [-1.47%, +1.63%] | [-0.76%, +0.91%] | 2.15% / 2.09% / 1.55% |
| **Logistic A - recalibrated first passage, AUROC** | +0.0032 | [-0.0003, +0.0071] | [-0.0005, +0.0069] | [-0.0001, +0.0071] | [+0.0015, +0.0051] | [-0.0010, +0.0080] | [-0.0005, +0.0070] | [+0.0020, +0.0046] | 0.0052 / 0.0052 / 0.0026 |
| **Logistic A over recalibrated first passage, Brier skill** | +1.77% | [+0.29%, +3.12%] | [+0.01%, +3.07%] | [+0.03%, +3.01%] | [+0.93%, +2.60%] | [-0.06%, +3.48%] | [+0.30%, +3.24%] | [+1.23%, +2.28%] | 2.03% / 2.09% / 1.21% |
| Trees A+S+T - recalibrated first passage, AUROC | +0.0069 | [+0.0023, +0.0114] | [+0.0023, +0.0111] | [+0.0024, +0.0111] | [+0.0043, +0.0095] | [+0.0012, +0.0128] | [+0.0024, +0.0114] | [+0.0049, +0.0091] | 0.0063 / 0.0063 / 0.0038 |
| Trees A+S+T over recalibrated first passage, Brier skill | +1.84% | [+0.28%, +3.55%] | [+0.22%, +3.09%] | [+0.34%, +2.84%] | [+0.78%, +2.92%] | [-0.36%, +4.11%] | [+0.20%, +3.48%] | [+0.97%, +2.71%] | 2.29% / 1.76% / 1.52% |
| Logistic A+S+T - logistic A, AUROC | +0.0032 | [+0.0008, +0.0056] | [+0.0007, +0.0056] | [+0.0007, +0.0056] | [+0.0014, +0.0051] | [-0.0002, +0.0066] | [+0.0008, +0.0057] | [+0.0018, +0.0047] | 0.0034 / 0.0035 / 0.0026 |
| Logistic A+S+T over logistic A, Brier skill | +0.83% | [-0.25%, +1.79%] | [-0.04%, +1.52%] | [-0.05%, +1.41%] | [+0.00%, +1.64%] | [-0.69%, +2.23%] | [-0.22%, +1.88%] | [+0.23%, +1.45%] | 1.44% / 1.01% / 1.18% |

The point AUROCs are: trees A+S+T 0.8855, logistic A+S+T 0.8850, logistic A 0.8818, recalibrated first passage 0.8785.
The Brier scores are 0.08098, 0.08037, 0.08104 and 0.08250. The trader-bootstrap intervals reproduce the paper's paired
table, for example logistic A over the calibrated arithmetic, +0.0032 [+0.0015, +0.0050] and +1.8% [+1.0%, +2.6%].

### Reading the model-table results

**Day clustering roughly doubles the intervals.** The trader intervals the paper reports are about half as wide as the day
and day-block intervals for the AUROC differences.

**Trees A+S+T over logistic A.** The AUROC gain of +0.0037 sits on the edge of zero under day and day blocks: day
[-0.0001, +0.0076], 5-day [+0.0000, +0.0067]. The Brier skill of +0.08% is zero within ±1.5%.

**Logistic A over the recalibrated first passage.** The AUROC gain of +0.0032 is not distinguishable from zero under day
clustering. Its Brier skill of +1.8% is positive under every day-based interval, though barely so under 3- and 5-day
blocks (lower bounds +0.01% and +0.03%). Under the product two-way bootstrap it crosses zero, at [-0.06%, +3.48%].

**Only the trees-over-first-passage gain survives every scheme**: AUROC +0.0069 [+0.0012, +0.0128] under the product
two-way.

**Power is limited.** The day-cluster MDE80 is about 0.005 AUROC and about 2% Brier skill, so a test this size cannot
separate model-table gains smaller than that from zero.

## (4) Label uniqueness of the 24-hour labels, and effective sample sizes

**Label span.** Each label runs from the decision (t_src) to the moment its value is fixed:
min(t_src + 24 h, the leg's final event). For a liquidated leg, the final event is t_liq. For the 2.9% of rows whose last
ledger event is an increase, the span is the full 24 h. The variant "window" spans the full 24 h for every label; this is
AFML's vertical barrier and an upper bound on overlap.

| Period | Resolved span: mean | Resolved span: median |
|---|---|---|
| train | 9.1 h | 3.1 h |
| test | 10.1 h | 5.1 h |

**Uniqueness.** Spans are on a 1-minute grid. Uniqueness u_i is the mean over i's span of 1 / (number of concurrent labels
in the same group), following AFML 4.3–4.4. The sweep was checked against brute force; the maximum difference was 1e-14.

| Period | Rows | Span | "Concurrent" means | Mean u | w-weighted mean u | Median u | Share with u = 1 | Max concurrency | Σu | Kish(w; u) |
|---|---|---|---|---|---|---|---|---|---|---|
| train | 113,818 | resolved | same leg | **0.772** | 0.906 | 1.000 | 62.5% | 73 | 87,916 | 53,976 |
| train | 113,818 | resolved | same trader | 0.723 | 0.874 | 1.000 | 53.4% | 74 | 82,334 | 51,636 |
| train | 113,818 | resolved | same underlying (BTC / ETH) | 0.007 | 0.006 | 0.005 | 0% | 916 | 762 | 360 |
| train | 113,818 | window | same leg | 0.766 | 0.903 | 1.000 | 62.5% | 73 | 87,192 | 53,763 |
| train | 113,818 | window | same trader | 0.478 | 0.720 | 0.358 | 26.2% | 135 | 54,409 | 40,475 |
| test | 86,032 | resolved | same leg | **0.733** | 0.859 | 1.000 | 56.2% | 105 | 63,026 | 38,669 |
| test | 86,032 | resolved | same trader | 0.679 | 0.820 | 0.875 | 46.1% | 178 | 58,410 | 36,552 |
| test | 86,032 | resolved | same underlying | 0.005 | 0.006 | 0.004 | 0% | 571 | 454 | 253 |
| test | 86,032 | window | same leg | 0.726 | 0.855 | 1.000 | 56.2% | 105 | 62,436 | 38,482 |
| test | 86,032 | window | same trader | 0.436 | 0.629 | 0.333 | 18.3% | 246 | 37,480 | 26,553 |

Pooling all decisions into one market gives u = 0.003 for both train and test, and Σu = 383 (train) and 224 (test).
Under the window span, Σu equals the number of disjoint label-days: 178 (train) and 92 (test).

**Effective sample sizes.** Kish(w) = (Σw)² / Σw². Kish(w; u) = (Σuw)² / Σuw². ESS of the label rate = p(1-p) / bootstrap
variance of the weighted y24 rate, with 2,000 draws per scheme and seeds 301–307.

| Period | Rows | Legs | Episodes | Traders | Days | Kish(w) | Kish(w; u), same leg | Weighted y24 | ESS of the label rate: rows / legs / episodes / traders / days / 5-day blocks / trader×day |
|---|---|---|---|---|---|---|---|---|---|
| train | 113,818 | 79,034 | 34,280 | 23,344 | 181 | 61,365 | 53,976 | 0.080 | 65,766 / 46,931 / 27,539 / **20,793** / **1,303** / 1,015 / 1,147 |
| test | 86,032 | 55,994 | 19,421 | 9,176 | 92 | 46,710 | 38,669 | 0.124 | 47,216 / 30,179 / 18,115 / **12,952** / **2,337** / 1,080 / 1,696 |

The design-effect ESS of the model-table differences on the test set is N × (row SD / scheme SD)².

| Difference | Trader | Day | 5-day blocks | CGM two-way |
|---|---|---|---|---|
| Trees over logistic A, dAUROC | 55,595 | 22,613 | 30,378 | 21,672 |
| Trees over logistic A, Brier skill | 49,208 | 25,616 | 27,106 | 24,010 |
| Logistic A over first passage, dAUROC | 47,101 | 11,513 | 11,402 | 11,108 |
| Logistic A over first passage, Brier skill | 34,710 | 12,217 | 11,596 | 11,453 |

### Reading the uniqueness results

**Repeated decisions on the same leg carry overlapping labels.** On average a label is 77% unique in training and 73% in
test. With the trader-cap weights, which already down-weight prolific traders, it is 86–91% unique. The AFML count Σu is
88k of 114k training rows and 63k of 86k test rows.

**Overlap across a trader's legs adds little while labels are resolved early.** It matters more under the full 24 h window:
mean uniqueness drops to 0.48 in training and 0.44 in test.

**Every label shares its price path with hundreds of others on the same underlying** (u ≈ 0.005). For the *level* of the
label rate this is what binds: its day-cluster ESS is only about 1,000–2,300, against roughly 47,000–66,000 rows-equivalent.

**For paired model comparisons the common market path largely cancels.** Their day-cluster ESS is about 11,000–26,000, so
for model-table differences the binding unit is between "decision" and "day".

**Overlap between the training and test periods.** 7,921 training rows (3.1% of training weight) have labels resolved after
2024-10-01. The hazard work's embargo variant (`embargo_ok`) addresses this.

## Caveats

1. **Sampling variance only.** Every interval holds fixed the fitted model, the training-quarter thresholds and the
   simulated replay. Uncertainty from refitting the model or re-choosing thresholds is not included.
2. **Linear interpolation of the frontier is a modelling choice the bootstrap does not cover.**
   - With the builder's 9-cap frontier, G1 minus the cap at 14.9% is +3.35 [+1.88, +4.85] (trader), against +4.33 with
     the 14-cap frontier. At 22.4% the two give +2.19 and +4.09.
   - The denser replayed frontier in `../dense_caps/results.json` (summary.g1.margin_vs_replayed_frontier) gives
     +4.02 [2.57, 7.22] at 14.9%.
   - So the frontier-shape uncertainty, about 1 point, is comparable to the sampling MDE.
3. **Only 92 day clusters.** Percentile intervals with this few clusters can under-cover. The product two-way bootstrap is
   known to be conservative, because the trader×day interaction variance enters more than once. The CGM normal interval
   is the standard two-way estimate. For the headline, the conclusions are the same under both, except G1+mon at 30.0%,
   where the product two-way interval is [-0.04, +0.52].
4. **Episodes are assigned to their start day.** Episodes and 24 h labels that cross day boundaries are what the 3- and
   5-day moving blocks are meant to absorb. The block intervals are close to the iid-day intervals, so serial dependence
   between days is not a large effect here.
5. **MDE80 is a normal-approximation design quantity.** It is (z_0.975 + z_0.8) × SD, not the post-hoc power of the
   observed effect.
6. **SPA and RC reuse the matched-comparison bootstrap.** The bootstrap SD serves as ω. The thresholds were set on training
   rows, not chosen on the test quarter, so these tests guard against selecting the best of eight reported levels, not
   against data snooping during model building. Including q = 0.60 makes both "G1 beats the cap somewhere" and "the cap
   beats G1 somewhere" significant under SPA. Both statements are true at different cut levels.
7. **What the uniqueness groups measure.** Market-level uniqueness measures a shared price path, not a shared outcome. The
   same-leg and same-trader values are the relevant AFML uniqueness for sample weighting and bagging. The market value
   explains why day clustering matters for label rates.
8. **What this folder adds.** The arm outputs from the cluster runs of the other follow-ups (dense_caps, g4_gate and so on)
   were not pulled into this inference, except for the dense_caps cross-check cited in caveat 2.
