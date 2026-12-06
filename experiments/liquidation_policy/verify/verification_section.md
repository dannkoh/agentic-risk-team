
## 8. Verification (adversarial verifier, 2026-10-23)

**Verdict: corrected.** The pipeline is sound and reproduces exactly. Two of the headline comparisons do not survive
checks the builder did not run:

- **G1 against the cap at 33.5% of orders cut.** The builder interpolated a 9-point cap frontier. The cap frontier is
  jagged, so with 5 more caps the +2.4 [+1.0, +3.7] becomes +1.2 [-0.7, +3.4], which is not significant.
- **G1 against the formula at 47.2%.** The hazard model was fitted on some test-quarter data. Refitted without it, the
  +1.2 [+0.0, +2.7] becomes -0.0 [-1.5, +1.1].

At 14.9% of orders cut, G1's margin over the cap gets larger under both checks: +4.3 [+3.1, +5.6] against the denser
cap grid, and +4.7 [+3.5, +5.9] with the embargoed model. Every other conclusion stands. All verifier code and outputs
are in `verify/`. Nothing the builder wrote was changed, except that this section was appended (also to
`results_src.md`, so a rebuild keeps it) and a `verification` key was added to `paper.json`.

### 8.1 What was re-run and recomputed

| Check | Result |
|---|---|
| Re-ran `run_policy.shard` on 10 shards (00001, 00011, ..., 00091; 1,696 test-quarter episodes), all three stages, same seeds, 2 workers (`verify/rerun10.py`, `verify/compare_rerun.py`) | `arms_main` (35 arms), `arms_match` (9 arms x seeds), `arms_team` (34 arms), `probe-*` and `kept-*` **bit-identical** to the stored files (max abs difference 0 in every numeric column) |
| Independent recomputation from the per-episode rows with my own code and bootstrap seeds (`verify/indep_headline.py`) | R0: $42.77M destroyed of $537.2M posted, 0.5334 venue liquidations per episode, 27.24% of episodes with one, 16.75% losing >= 50%: identical. Every headline paired difference (G1 - cap, G1 - G2, G1 - G3; orders cut and notional clipped; liquidations, destroyed, losing half) has an identical point estimate. Intervals agree within 0.3 points (different seeds) |
| Distance monitor alone, recomputed | 81.0% of liquidations avoided, 89.1% of R0 destroyed, 7.2% losing half, 0 orders cut, 49.4% of episodes trimmed, net -$3.13M: identical |
| Thresholds (`verify/run_extra.py thresholds`) | Recomputed from `rows_train.parquet`: max abs difference 0 from `work/thresholds.json`. That file is time-stamped 01:20:55, before the smoke run (01:23) and the main stage (01:26). No test-quarter number entered them |
| Same episodes and engine for every arm | Every arm has 19,421 rows. `policy_lib` asserts `FIX_REFUSED and FIX_RELFRAC`, every run log reports `engine fixes AB`, and only `sim_engine_fixed` is imported. Logs show 107/107 shards in every stage. No `try/except` in any script |
| Trait look-ahead (`verify/check_lookahead.py`) | All 19,421 test episodes find their trait row (same start). Against a strict recomputation from `real_collateral` static ("earlier episodes that ended by this episode's start"), no counted episode ends after the episode starts, apart from the 1-minute tolerance of `build_rows`. The 16 `t_n_prev` mismatches are pairs of episodes starting in the same minute, where the stored trait is the *more* conservative count |
| Sigma | `pc.sigma[k - 1]`: an EWMA of minute closes through the previous minute, in both `policy_lib` and `build_rows`. `sigma_day` equals the stored rows on 100% of probe orders |
| Does the gate score the state the engine then holds? (`verify/check_state.py`: `LiqReplay._apply_increase` patched in-process, G1 and G2 at q = 0.22, shards 00011 and 00051) | 4,179 admitted orders, 1,726 of them partial tenths: post-order size and collateral equal the engine's leg within 1e-9 relative, and entry price within 1e-6, on **100%**. The liquidation simulation runs on the state that was scored |

### 8.2 Finding 1: the hazard model's training rows reach into the test quarter (look-ahead; small in effect)

`models.pkl` was fitted on every decision of episodes that *start* before 2024-10-01. Many of those episodes run into
Q4:

- **7,463 training decisions are dated in Q4** (2.7% of training weight; the latest is 2024-12-28). Another 8,652 rows
  have a 24 h label window that reaches into Q4.
- **802 of the 12,069 positive `y24` labels are Q4 liquidations.**

So G1 and G2 were fitted partly on the test quarter's market, but G3 and the cap were not. The fix was to re-run G1 and
G2 on all 107 shards with `models_embargo.pkl`, which drops training episodes ending after 2024-09-30 (96,730 rows). Thresholds
were re-fixed from those rows with the same rule and q grid (`verify/run_extra.py`, arms `g1e_q*` and `g2e_q*`).

| Matched on orders cut (points of R0's liquidations; wider of trader / day 95% CI) | Level 1 | Level 2 | Level 3 |
|---|---|---|---|
| Orders cut by G1 / embargoed G1e | 14.9% / 14.9% | 33.5% / 32.8% | 47.2% / 46.9% |
| G1e - G1 (G1 frontier interpolated) | +0.4 [-0.1, +1.0] | +0.1 [-0.6, +0.8] | **-1.2 [-1.9, -0.6]** |
| G1e - cap (builder's 9 caps) | +3.8 [+2.5, +5.0] | +2.4 [+1.0, +3.9] | -0.1 [-2.3, +1.8] |
| G1e - G3 | +3.1 [+2.3, +4.2] | +2.1 [+0.9, +3.2] | **-0.0 [-1.5, +1.1]** (G1: +1.2 [+0.0, +2.7]) |
| G1e - G2e (both embargoed) | +6.3 [+5.2, +7.5] | +7.5 [+6.5, +8.8] | +4.2 [+3.1, +5.1] |
| G1e - G3, collateral destroyed (% of R0) | +1.0 [+0.0, +2.1] | +3.5 [+1.9, +5.3] | +3.9 [+2.7, +5.2] |

The overlap does not inflate G1 at 15-33% of orders cut. At 47%, however, it accounts for all of G1's edge over the
formula.

### 8.3 Finding 2: the cap frontier is jagged, and the 9-point interpolation overstates G1 at 33.5% (material)

Between neighbouring caps from N = 75 to N = 10, liquidations avoided per point of orders cut range from 0.8 to 2.7, because traders'
leverage clusters at round values. Linear interpolation between the builder's caps N = {100, 75, 50, 30, 20, 15, 10, 7,
5} therefore misstates the cap by up to about one point. I added N = 60, 40, 25, 17 and 12 on all 107 shards (same code
path; `verify/run_extra.py`). Their points are in `verify/frontier_extra.csv`.

| Cap | 75 | 60 | 50 | 40 | 30 | 25 | 20 | 17 | 15 | 12 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Orders cut | 11.6% | 16.0% | 18.3% | 27.8% | 32.6% | 35.8% | 44.4% | 48.8% | 51.2% | 58.5% | 62.5% |
| Liq. avoided | 10.0% | 18.0% | 24.2% | 35.1% | 47.1% | 55.9% | 63.4% | 73.6% | 76.5% | 83.2% | 86.5% |
| Destroyed, % of R0 | 100.0% | 99.5% | 98.8% | 96.9% | 93.3% | 90.8% | 87.5% | 84.0% | 82.0% | 76.3% | 71.6% |

**G1 - cap with the 14-point cap frontier** (points; wider of trader / day 95% CI; builder's 9-point value in
parentheses):

| G1 threshold (orders cut) | Liq. avoided | Destroyed, % of R0 | Episodes losing >= 50% |
|---|---|---|---|
| q = 0.03 (4.1%) | +0.9 [+0.3, +1.4] (+0.9) | +0.1 (+0.0) | -0.3 (-0.3) |
| q = 0.06 (9.1%) | +3.4 [+2.6, +4.3] (+3.4) | +0.4 (+0.4) | -0.9 (-0.9) |
| **q = 0.10 (14.9%)** | **+4.3 [+3.1, +5.6]** (+3.3 [+2.1, +4.7]) | +0.4 [-0.6, +1.5] (+0.6) | -1.3 [-1.5, -1.0] (-1.1) |
| q = 0.15 (22.4%) | +4.1 [+2.8, +5.3] (+2.2) | +0.6 [-0.4, +1.7] (+1.3) | -1.2 (-0.9) |
| **q = 0.22 (33.5%)** | **+1.2 [-0.7, +3.4]** (+2.4 [+1.0, +3.7]) | +2.9 [+1.2, +5.1] (+2.7) | -0.6 [-1.0, -0.2] (-0.8) |
| **q = 0.30 (47.2%)** | **-0.1 [-2.3, +1.9]** (+1.0 [-0.6, +2.7]) | +1.9 [+0.0, +3.9] (+1.9) | -0.3 [-0.8, +0.0] (-0.4) |
| q = 0.45 (65.8%) | +0.0 [-1.1, +1.3] (+0.0) | +2.1 (+2.1) | -0.3 (-0.3) |
| q = 0.60 (79.3%) | -1.1 [-1.5, -0.7] (-1.1) | +2.4 (+2.4) | +0.1 (+0.1) |

- **Matched on notional clipped**, the dense grid barely moves anything: +8.4 [+6.6, +9.9], +12.2 [+9.8, +15.0] and
  +4.6 [+2.3, +7.0] points of liquidations, with destroyed +0.1, -0.3 and +0.2 (all n.s.).
- **With the embargoed model**, G1e minus the dense cap is +4.7 [+3.5, +5.9], +2.1 [-0.1, +4.2] and -1.1 [-3.6, +0.9]
  at its three levels.

The G2 and G3 families are threshold sweeps of continuous scores and their frontiers are smooth, so the G1 - G2 and
G1 - G3 comparisons do not have this problem.

**The team frontier is robust.** Dense cap + monitor arms (the same five extra N plus the monitor, all 107 shards;
`verify/run_capmon_dense.py`, `verify/team_dense.py`) give these differences for G1 + monitor minus cap + monitor:

- **Matched on orders cut:** +0.8 [+0.3, +1.2], +0.2 [+0.1, +0.4] and +0.9 [+0.6, +1.3] points of liquidations, with
  destroyed +0.1, +0.6 and -0.7. The builder had +0.9, +0.2, +1.0 and +0.2, +0.5, -0.6.
- **Matched on notional clipped:** +2.1, +0.5 and +1.3 points.

G1 + monitor minus G3 + monitor is unchanged: -0.6 [-0.8, -0.2], -0.1 and +0.0 points of liquidations, and +0.5, +1.3
and +2.8 points of destroyed.

### 8.4 Other checks

- **Returning versus cold traders.** I ran a formal test of the builder's claim (`verify/subset_interaction.py`; paired
  trader bootstrap, builder's cap grid). The difference "G1 margin with history - G1 margin cold" in liquidations is:
  - against the cap: +5.4 [+2.8, +8.0], +2.7 [+0.2, +5.4] and +2.9 [-0.5, +6.5];
  - against G3: +3.4 [+1.6, +5.4], +4.6 [+2.4, +6.9] and +0.7 [-1.8, +2.5].

  The claim holds at the two lower levels, not at the third. "Level with the cap for cold traders" means
  indistinguishable, with intervals of about ±2-3 points.
- **Weights.** I also counted each trader's episodes over the whole development period (`real_collateral` static)
  instead of the test quarter only (`WDEV=1 verify/indep_headline.py`). G1 - cap is then +3.1, +2.3, +0.7 on the
  builder's grid and +4.1, +0.7, -0.5 on the dense grid. G1 - G3 is +2.6, +1.6, +1.0 [-0.4, +2.1]. The conclusions
  are unchanged.
- **Minor points (not corrected):**
  - **Execution price.** The score uses the record's execution price (accepted within 5% of the minute open) as the
    post-order entry, and a strictly pre-trade gate would know only a quote. All three gates do this, as did the
    training rows.
  - **Divide-by-zero warnings.** These come from `policy_lib.py:280` (`leg_share_acct` when collateral <= 0). They
    become NaN, which the model treats as missing, the same as in training.
  - **`paper.json` is not compact** (188 KB; it holds every arm).
  - **Choice of the three paper levels.** `match.json` was written one minute after the main stage finished, and its
    docstring example names q = 0.45 where q = 0.30 was used. All eight thresholds are reported, so this cannot hide a
    result.

### 8.5 Corrected reading for the paper

**Liquidations.** On venue liquidation events at matched orders cut, the learned gate beats the leverage cap by
**+3.4 to +4.3 points of R0's liquidations between 9% and 22% of orders cut** (+4.3 [+3.1, +5.6] at 14.9%; +4.7 with
the embargoed model). It does **not** beat the cap at 33.5% (+1.2 [-0.7, +3.4]) or above. Matched on notional clipped,
the margin is +8.4, +12.2 and +4.6 points at the three paper levels.

**Against the logistic and the formula.**
- It beats the arithmetic-only logistic by +6 to +8 points; G2 is a weak gate.
- It beats the formula G3 by +2.8 and +1.9 points at 14.9% and 33.5% (embargoed: +3.1, +2.1). The +1.2 at 47% vanishes
  with the embargoed model.

**Collateral destroyed.** The gate is not better than the cap and is worse than the formula: +2.9 [+1.2, +5.1] and
+3.6 [+2.1, +5.5] points of R0's destroyed collateral at 33.5%.

**With the distance monitor** the gate adds +0.2 to +0.9 points over cap + monitor and nothing over formula + monitor.

**Where the margin comes from.** It is significantly larger for returning traders at 15-33% of orders cut.

### 8.6 Verifier files

- **Scripts in `verify/`:**
  - `rerun10.py` and `compare_rerun.py`: the 10-shard re-run.
  - `check_lookahead.py`: traits and training window.
  - `check_state.py`: scored state against the engine's state.
  - `indep_headline.py`: independent headline, dense caps, embargo, `WDEV` weights.
  - `run_extra.py`: embargo thresholds, the `g1e` / `g2e` gates and the dense caps, all shards.
  - `run_capmon_dense.py` and `team_dense.py`: the team against dense cap + monitor.
  - `subset_interaction.py`: history against cold.
  - `frontier_extra.py`: writes `frontier_extra.csv`.
- **Outputs in `verify/work/`:**
  - `arms_extra-*.parquet` and `arms_capmonx-*.parquet` (107 shards each, 19,421 episodes);
  - `thresholds_embargo.json`, `lookahead.json`, `check_state.json`, `indep_headline_*.json`, `team_dense.json`,
    `subset_interaction.json`;
  - the 10-shard re-run outputs and logs.
- **Compute:** about 45 minutes of replay wall time at 2 workers. Only test-quarter episodes were replayed; no 2025+
  data was read.
