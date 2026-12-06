# Trial register

Files in this folder:
- `trials.csv`: one row per scored configuration, built by `build_register.py`.
- `results.json`: the summary, built by `summarize.py`.
- `work/policy_arm_headlines.csv`: liquidations avoided and orders cut for all 160 test-quarter arms.
- `work/effective_trials_all.json`: effective number of trials over all 159 test-quarter policy arms.
- `work/effective_trials.json`: the same over the builder's 103 arms (from `effective_trials.py`, written before the interruption).

Nothing was replayed. Every row is read from outputs that already exist, and no data from 2025 or later is read: the policy episodes are checked to start before 2025-01-01.

## 1. Method

**What a row is.** A row is one distinct configuration scored on development-period data (2024-07-01 .. 2025-01-01). A configuration is a policy with its parameters, a model with its inputs, target and fitting variant, a label or engine variant, or a screened feature. When a later study replays the same configuration, the register marks that row as a duplicate or rescore (`duplicate_of`, `rescored_in`) and does not count it as a new trial.

For each row the register records:
- study, family and parameters;
- period and number of units scored;
- first-scored time and its source;
- one headline metric with its interval;
- whether the paper reports it;
- a `kind`: configuration, control, screen, derived, sensitivity or bound.

**Sources.**

| Group | Rows | Source |
|---|---|---|
| Test-quarter policy arms (19,421 episodes) | 160 distinct incl. R0 | liquidation_policy arms_{main,team,match}, verify arms_{extra,capmonx}; midterm_followups g4_gate, dense_caps, account_stop, collateral_gate |
| Development rule arms (53,701 episodes) | 38 | liquidation_engine/verify/results_fixed.json (33 arms) + 5 open-price variants |
| Model fits (train Jul–Sep 2024, scored Oct–Dec) | 203 distinct + 539 path rows | liquidation_hazard fits, fits_embargo and formula rows; liquidation_stops fits + verify/rule.log; liquidation_market scores; feature_families crowding, regime and path; liquidation_isolation placebo refits; trader_persistence p3 fits (+embargo); model_capacity; collateral_gate GC fit |
| Drawdown pipeline and side studies (53,701 episodes) | 185 | deepseek/briefing.md tables (estimators, ladder, 5.1–5.3); lock_and_cadence; monitor_placebos; reduction_convention; real_leverage_cap; wallet_chain; real_collateral |

**Headline metric for the test-quarter arms.** Liquidations avoided, with orders cut given in `notes`. Both are recomputed from the arm files with the estimator in `liquidation_policy/analyze.py`:
- weights w = min(1, 10 / the trader's test-quarter episodes);
- trader and calendar-day bootstraps, 200 draws each, rng 0 and 1;
- the wider of the two 95% intervals is reported.

On the 104 builder arms this matches frontier.csv and frontier_extra.csv to 1.1e-15 (liquidations avoided) and 1.9e-15 (orders cut). The followup replays reproduce the builder exactly: R0chk and the 15 builder arms replayed again in g4_gate (14 caps and g1_q0.1) differ from the stored rows by a maximum absolute 0 in liquidation events. The collateral_gate arms had no analysis output, so their headlines are computed here from the cluster arm files.

**Headline metric for fits.** Test AUROC on all 86,032 test decisions, with its 95% trader interval from the study's scores file. Where no scores file exists, the validation log loss is given instead.

**Headline metric for drawdown arms.** The share of episodes that reach the line, with its 95% trader interval where the source has one.

**First-scored time.** This is the earliest modification time of the source files that carry the configuration. `output/` is not under git, so a rerun that overwrote a file moves its date later, and every date is an upper bound.
- All file dates fall between 2026-10-22T19:38 and 2026-10-23T13:38.
- The drawdown estimators and ladder are dated by git commits cdc7f54 (2026-10-22T00:36+0400) and b783f3e (2026-10-22T17:04+0400).

**Whether the paper reports a row (`in_paper`).** I mapped this by hand against the text that neurips_2026.tex actually inputs from midterm-v2 sections and appendix (`work/paper_active_lines.tsv`). The values are:

| Value | Meaning |
|---|---|
| yes | its own number is quoted in a table or the text |
| figure | plotted in fig:frontier only |
| interpolated | enters an interpolated frontier or matched comparison but is not quoted |
| count_only | covered only by the "107 policy arms / 51 rule arms / 21 model fits" sentence |
| no | not in the paper |

## 2. Counts

- **Rows:** 1,184 rows, of which 1,125 are distinct configurations and 59 are rescores or duplicates.
  - The 59 are mostly the 21 builder fits refitted in liquidation_stops, the formula and A / A+S+T fits repeated in liquidation_market, crowding and regime, and the drawdown as-traded and stop arms reproduced in every side study.
- **Feature screens:** 520 of the 1,125 distinct rows are single-split validation screens of path-feature interactions (feature_families/path). That leaves 605 distinct rows without them.
- **By kind:** 561 configurations, 520 screens, 30 controls (as traded, chance, oracle, placebos), 8 derived (hindsight rows), 5 sensitivity and 1 bound.

**By study (distinct rows):**

| Study | Distinct | of which in paper (yes / figure / interpolated / count only) |
|---|---|---|
| feature_families/path | 539 (520 screens + 19 confirm fits) | 0 |
| liquidation_policy | 78 | 14 / 28 / 35 / 1 |
| trader_persistence | 72 (36 fits + 36 embargo) | 0 |
| liquidation_market | 52 | 0 |
| monitor_placebos | 48 | 11 (random and constant trims, as a group, Appendix C) |
| liquidation_hazard | 45 (21 fits + 3 formula + 21 embargo) | 8 / 0 / 0 / 17 |
| drawdown_pipeline | 41 | 10 / 0 / 0 / 6 |
| liquidation_engine | 38 | 13 / 0 / 0 / 20 |
| reduction_convention | 35 | 0 |
| lock_and_cadence | 28 | 1 |
| liquidation_policy/verify | 26 | 3 / 4 / 11 / 8 |
| midterm_followups/collateral_gate | 25 (24 arms + GC fit) | 0 |
| midterm_followups/g4_gate | 16 | 0 |
| real_collateral | 15 | 1 |
| midterm_followups/dense_caps | 12 | 0 |
| liquidation_stops | 12 | 3 |
| wallet_chain | 12 | 0 |
| real_leverage_cap | 6 | 0 |
| feature_families/regime | 6 | 0 |
| feature_families/crowding | 5 | 0 |
| liquidation_isolation | 4 | 0 |
| midterm_followups/model_capacity | 4 | 0 |
| midterm_followups/account_stop | 4 | 0 |
| liquidation_stops/verify | 2 | 1 |

`results.json` (`counts.by_study_family`) gives the counts by family. For the test-quarter policy arms they are:
- R0: 1.
- Caps: 9 + 5 extra + 6 dense.
- Cap + monitor: 9 + 5 + 6.
- Trim alone: 1. Leg stop: 1.
- Gates: G1, G2 and G3 have 8 each, alone and with the monitor. The G1 and G2 embargo gates have 8 each. G4 has 8 and G4 + monitor 8. The collateral gates GC, GH and GE have 8 each.
- Account stop: 2, and 2 more with the monitor.
- Chance controls: 3. Oracle controls: 6.

**Whole paper:** 65 distinct rows are quoted, 32 appear only in the figure, 46 enter interpolations, 52 are covered only by the count sentence and 930 are not in the paper. None of the 56 midterm_followups arms or the followup fits is in the paper yet.

**The paper's own counts** (sections/7_progress.tex):
- "107 policy arms on the test quarter": 104 distinct arms (103 policies + R0). The 107 counts frontier rows, with R0 listed once for each of the cap, G1, G2 and G3 families. Adding the followups gives 160 distinct arms (159 policies).
- "21 model fits": reproduced. liquidation_hazard/results/fits.csv has 21 fits, 3 targets x 7. The 3 unfitted formula rows and the 21 embargo refits are outside that count. Across all studies the register holds 203 distinct fitted or formula model configurations plus the 539 path rows.
- "51 rule arms on the development half-year": **not traced**. liquidation_engine holds 33 configurations (31 policies, R0, R0r) plus 5 open-price variants, 38 in all, and R6_chance has 10 seeds. Every development-period drawdown side study together adds 185 distinct rows.

## 3. Effective number of independent trials among the test-quarter policy arms

**Outcome.** The per-episode liquidations avoided (R0 minus arm), with chance and oracle seeds averaged per episode. The correlation is the trader-capped weighted Pearson correlation between arms. cap_N100 is dropped because it has zero variance (it never changes a liquidation).

**Interval.** For the estimators and cluster counts, this is the wider of the trader and day bootstraps (200 draws each, the analyze.py draws).

| Set (M arms) | Galwey | Li–Ji | Nyholt | simpleM 99.5% | clusters, rho ≥ 0.9 | rho ≥ 0.8 |
|---|---|---|---|---|---|---|
| All 159 policy arms (M = 158) | 14.1 [11.8, 16.2] | 18 [17, 23] | 55.8 [47.6, 63.8] | 52 [45, 58] | 33 [27, 39] | 20 [14, 24] |
| Without chance/oracle (M = 149) | 13.4 [11.3, 15.5] | 19 [16, 21] | 53.3 [45.6, 61.0] | 49 [42, 54] | 30 [25, 36] | 19 [13, 22] |
| Gates only, 72 (G1–G4, embargo, GC/GH/GE) | 13.5 [11.4, 15.7] | 15 [13, 17] | 33.9 [28.9, 38.7] | 41 [37, 45] | 27 [21, 32] | 15 [11, 20] |
| Builder's 103 arms (M = 102), `work/effective_trials.json` | 8.6 [7.3, 10.0] | 11 [10, 14] | 29.4 [24.1, 34.7] | 30 [26, 34] | 17 [14, 22] | 10 [6, 12] |

Two robustness outcomes on the builder's 103 arms point the same way:
- Liquidation levels, 104 arms including R0: Galwey 15.2 [13.5, 17.5], Nyholt 60.3 [55.3, 65.0].
- Collateral destroyed avoided: Galwey 16.6 [13.6, 18.1], Nyholt 76.0 [64.6, 80.7]. The arms are less correlated on dollars.

The mean off-diagonal correlation on liquidations avoided is 0.83 for the builder's arms. Averaged over the estimators, the 159 arms behave like about 14 to 56 independent tests, and the 56 followup arms added about 5 to 26 of them.

**Multiple-testing hurdle.** The expected best of N independent null differences, using the headline standard error of 0.64 points, is:

| N | Expected best (points) |
|---|---|
| 14 | 1.09 |
| 18 | 1.16 |
| 56 | 1.47 |
| 100 | 1.60 (the paper's figure, reproduced) |
| 159 | 1.71 |
| 1,125 | 2.10 (every distinct row in the register; most of them are not comparable tests) |

The G1 lead of 4.3 points [3.1, 5.6] at 15% of orders cut clears every one of these. The 1.2 points at 33% clears none of them.

## 4. Caveats

- **First-scored dates are upper bounds.** They are file modification times, or commit dates for the drawdown pipeline. Handover documents dated 2026-09-18 to 09-21 in `docs/` show drawdown work before these dates that left no scored outputs in `output/panel`, so it is not registered.
- **`in_paper` is a hand mapping, not an automatic text match.** The cases are:
  - G1 at 9.1%, 14.9%, 22.4%, 33.5% and 47.2% of orders cut is quoted.
  - G1 + monitor at 12.9%, 30.0% and 45.0% is quoted. The first-passage gate + trim rows in tab:policy are interpolated, so the G3 + monitor arms are marked "interpolated".
  - Random cuts at 15%, 33% and 47% and the 24-hour oracle at 15% are quoted.
  - The 60x cap, with and without the trim, is quoted.
  - The embargo refit and its ~15% arm (g1e_q0.1) are quoted.
  - In Appendix C, the drawdown ladder, the estimators, lock vs restart, the random and constant trims and the real_collateral stop arms are quoted.
- **Rows not registered, because they are analyses or inference choices rather than configurations:**
  - the bootstrap schemes in midterm_followups/inference;
  - the capture-at-budget rankings;
  - trader_persistence parts 1–2;
  - census;
  - frozen_label, which only built labels and scored no configuration;
  - the ad hoc checks in each `verify/` folder, except the stop-flag rule fits that the paper quotes.
- **Inner hyperparameter grids are not separate rows.** Logistic C is chosen from {0.01, 0.1, 1, 10} and HGB iterations on held-out training traders; the `notes` column records this. Counting each grid point would add 3 rows per logistic fit.
- **Two oracle pairs give identical outcomes.** oracle_g1_q0.22 and oracle_g1_q0.3 are identical, and so are oracleep_g1_q0.22 and oracleep_g1_q0.3, because the oracle saturates at the ~15% of orders on legs that R0 liquidates. They are registered as distinct by specification and noted.
- **The estimators disagree by a factor of 4 (Galwey 14 against Nyholt 56).** Correlation-based estimates assume roughly Gaussian test statistics. The decisions in the paper rest on matched differences along frontiers, not on arm levels. Use the range, and treat the cluster count at rho ≥ 0.9 (33 [27, 39]) as a middle figure.
- **The effective number covers only the test-quarter policy arms.** The development-period rule arms, the fits and the drawdown arms have different outcomes and are not pooled into one effective count.
- **Two local runs were interrupted part way.** model_capacity left fits.csv and fits_cap3000.csv, which are registered; the leaf-500 fit with a 3,000-iteration cap equals the 600-iteration fit (544 iterations) and is not counted twice. inference adds no configurations.
