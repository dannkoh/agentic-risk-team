# Pre-trade target and data specification

Working specification · 21 October 2026 · supersedes the single-position, equal-notional label in the midterm draft (Section 3). Revised the same day after three independent audits (Section 14).

## 1. Purpose and division of labour

The goal is an automated risk team that lets an externally supplied strategy keep trading inside the agreed mandate: equity may not fall more than 10% below its running peak. The pre-trade gate is the first member of that team. Everything known at the decision time is arithmetic and is enforced by software before any model runs; a model is used only for the part that depends on future prices.

| Question | Known at decision time? | Handled by |
|---|---|---|
| Is the account already past the boundary? | Yes | Hard check |
| Does the proposal break declared size, exposure or margin limits? | Yes | Hard check |
| How much room is left, how large is the book, what does the fill cost? | Yes | Arithmetic, passed to the model as inputs |
| Will the book, with the proposal added, reach the running-peak boundary within the horizon? | **No**, it depends on future prices | **Model** |

**The gate sizes rather than rejects.** It approves the proposal up to the largest size whose estimated breach probability is at most `γ`, and the smaller of that size and the request is executed. In volatile markets the strategy keeps trading, at a size the room can absorb. With the Gaussian formula (B2) and a single BTC position, the largest admissible leverage `G/E` is:

| Room `b` | BTC volatility (annual) | 60 min, `γ` = 1% | 60 min, `γ` = 5% | 120 min, `γ` = 1% | 120 min, `γ` = 5% |
|---|---|---|---|---|---|
| 10% (at peak) | 40% | 8.9× | 11.3× | 6.2× | 7.8× |
| 10% | 80% | 4.4× | 5.6× | 3.1× | 3.9× |
| 5% | 40% | 4.7× | 6.2× | 3.3× | 4.3× |
| 5% | 80% | 2.3× | 3.1× | 1.6× | 2.2× |
| 2% | 40% | 1.9× | 2.5× | 1.3× | 1.7× |
| 2% | 80% | 0.9× | 1.2× | 0.7× | 0.9× |

Doubling volatility or halving the room roughly halves the admissible size. A learned model replaces the formula's probability; the largest size is then found by a one-dimensional search, because the probability rises with leverage. `γ` must be small, because a held book is reassessed many times and its risk compounds; it is chosen for the final report from an episode-level risk appetite (for example, the share of 30-day windows allowed to breach). For the system replay, a hedge exemption applies: a proposal that lowers the book's breach probability is approved even above `γ`.

**The predictor is pluggable.** Any model that outputs a calibrated breach probability can sit in the gate, and the best on validation is used. The team-written multi-horizon MLP (Section 7) is our own model, as the course requires; packages such as XGBoost are baselines and candidates, not rivals to beat. The contribution is the formulation: the mandate-faithful target, the sizing gate, the horizon-coherent model and the evaluation protocol.

The inputs describe the market, the book and the room, not anything specific to a new proposal, so the same model can score the current book at any monitor review.

## 2. Notation

At decision bar `t` (one-minute close; decisions every five minutes):

- `E_t` equity, `P_t` running peak equity, boundary `0.9 P_t`, room `B_t = E_t − 0.9 P_t`, room fraction `b = B_t / E_t` (current drawdown `1 − 0.9/(1 − b)`).
- Book after adding the proposal: signed notionals `n_a`, `a ∈ {BTC, ETH}`; gross `G_t = Σ|n_a|`; weights `w_a = n_a / G_t`; leverage `L = G_t / E_t`.
- `δ = B_t / G_t = b / L`: the adverse book move, as a fraction of the book, that uses up today's room. For linear USDT-margined perpetuals, dollar P&L is notional × price return, so this rescaling is exact and one market path labels every account size.
- Entry fee `κ`: taker commission (0.05%) on the proposal's notional, as a fraction of the book.
- Horizons `h ∈ {15, 60, 120, 240}` minutes; entry at the next bar's open `p_a,0 = O_a,t+1`.

## 3. Label: running-peak breach of a frozen book

Hold the book unchanged and mark it at each minute close, as the replay engine marks equity. With book return `x_j = Σ_a w_a (C_a,t+j / p_a,0 − 1) − κ` and `x_0 = −κ`, equity is `E_t (1 + L x_j)` and the peak is `max(P_t, highest equity since entry)`. The boundary is reached exactly when

```
x_j ≤ max(−δ, 0.9 M_j − 0.1 / L),     M_j = max(x_0, x_1, …, x_j)
y_h = 1  if this happens for some j ≤ h
```

The first term is today's boundary. The second is the boundary after a new peak: gains raise the peak, so giving gains back can breach the mandate while the trade is still in profit. The mandate record (Sept 18) requires this: "Do not freeze today's boundary and label the result as future running-peak drawdown."

- **Depends on** the path, `w`, `b`, `L` and `κ`, not on `δ` alone: at the same `δ`, a highly levered account near its peak is at greater risk.
- **Downside only.** Favourable moves never count against the book, except through the raised peak.
- **Nested:** `y_15 ≤ y_60 ≤ y_120 ≤ y_240` always.
- **Independent of any policy:** it describes the unmanaged book, so the monitor's later actions cannot change it. A 240-minute label means "risk if unmanaged for four hours", not the breach rate of a monitored book.
- **Not included:** funding (small at these horizons: 0.01% per 8 hours), slippage beyond the next-open fill, and maintenance margin. The drawdown boundary is always reached before maintenance margin for leverage below about 180×; margin stays a hard check.

The rows also store three variants, to show what each simplification changes (`label_comparison.json`, written by the row builder for the non-sealed blocks):

| Column | Definition |
|---|---|
| `y_h*` | Agreed label: running peak, minute closes, entry fee |
| `y_nofee_h*` | Without the entry fee |
| `y_wick_h*` | Running peak with bar extremes, favourable extreme first: an upper bound |
| `y_fixed_h*` | Superseded: today's boundary held fixed, bar extremes, no fee |

## 4. Model inputs

| Group | Columns |
|---|---|
| Market | The 128 kline features for BTC and for ETH at `t`, plus 20- and 80-bar BTC–ETH return correlation (258 columns) |
| Book | `w_BTC`, `w_ETH` |
| Arithmetic | `log δ`, `b`, `log L`, `κ` |
| Volatility-scaled room | `log(δ / σ_book)` with `σ_book` the one-minute book volatility from a 60-minute EWMA of close-to-close returns, and the same from high–low (Parkinson) ranges |

All are known at the decision time and are horizon-free, so one input vector serves every horizon.

## 5. Rows

Rows do not depend on any policy. Every block is built the same way from market history:

1. Decision times: every fifth one-minute close, Jan 2021 to Aug 2026. A row is kept only if its full 240-minute path lies inside its block, so every horizon uses identical rows.
2. Market inputs: the recorded features at that time.
3. Book: two books per time from a fixed menu (four single-asset books; twelve BTC/ETH mixes with `|w_BTC| ∈ {0.25, 0.5, 0.75}`), half single-asset.
4. Account: `b ~ U(0.5%, 10%)`, `L` log-uniform on `[1, 20]`, proposal share of the book `~ U(5%, 100%)`, so `κ = 0.0005 ×` share.
5. Labels from what BTC and ETH actually did next.

This is a benchmark of **sampled books on real market paths**. It tests whether a method can tell, from the market state, which book and account combinations will breach; pooled scores therefore depend on the sampling ranges. Real proposals enter with the GMX replay (Section 8). Matching the book and account distributions to GMX states, including leverage above 20× and room below 0.5%, is final-report work; because the sampling densities are known, test rows can also be reweighted without retraining.

## 6. Baselines

| ID | Method | Fitted on | Role |
|---|---|---|---|
| B1 | Arithmetic only: logistic regression on `log δ`, `b`, `log L`, `κ` | Train | No market information |
| B2 | Gaussian formula: the exact breach probability if one-minute book returns were independent Gaussian with the EWMA volatility, from close-to-close (`B2_close`) or high–low range (`B2_range`) volatility; half-life chosen from {15, 30, 60, 240, 1440} minutes | Validation (half-life) | Arithmetic plus a volatility forecast |
| B2+ | The better B2 recalibrated with the arithmetic and book-type variables | Validation | Strongest formula baseline; the reference |
| B3 | Logistic regression and XGBoost on all inputs; XGBoost also on two smaller input sets (book, arithmetic and volatility-scaled room; plus the volatility features) | Train | Learned baselines and the feature-group ablation |

B2 is computed from a table of two path statistics of a unit Gaussian random walk (200,000 simulated paths, shared by all horizons so its probabilities never fall as the horizon grows). On simulated Gaussian paths it matches the label to within 0.9 percentage points at every horizon tested. Each baseline is a separate model per horizon.

## 7. Our model: one MLP, monotone across horizons

A multilayer perceptron with a shared body and one output per horizon. The first output is the logit for 15 minutes; each longer horizon adds a non-negative softplus increment, so `p_15 ≤ p_60 ≤ p_120 ≤ p_240` for every input, matching the label.

| Setting | Value |
|---|---|
| Loss | Mean binary cross-entropy over the horizons, natural class balance |
| Search | Width {128, 256} × depth {2, 3}, ReLU, dropout 0.1; chosen by validation loss |
| Training | AdamW, learning rate 1e-3, weight decay 1e-4, batch 2,048, at most 40 epochs, early stopping after 4 epochs without validation improvement |
| Inputs | Standardised with training-block statistics, clipped to ±10 |
| Calibration | One temperature shared by all horizons, fitted on validation; a shared temperature keeps the horizon order |
| Stability | The chosen configuration is retrained with two further seeds |
| Ablations | Free heads (no monotone constraint) and separate networks per horizon, same configuration and seed |

## 8. Evaluation

**Prediction (midterm), development-test block (Jul–Dec 2024):**

- Headline, at 60 minutes: Brier skill against B2+ (`1 − Brier / Brier_B2+`) and the log-loss difference, with 95% paired bootstrap intervals over days (2,000 draws) and over weeks (1,000 draws). Every method is scored on the same resampled blocks.
- Beyond-arithmetic and beyond-formula AUROC: AUROC inside 50 equal-count bins of B1's and of B2+'s probability, averaged with weights equal to each bin's positive–negative pairs. B2+ scores about 0.5 on the second by construction, so it measures ranking skill the formula lacks.
- Decision band: rows whose B2+ probability lies between 0.1% and 10%, where a gate's threshold sits; Brier skill and calibration there.
- By book type: single asset, same-sign mix and hedged mix.
- Paired differences: XGBoost vs MLP, monotone vs free heads, monotone vs separate networks, and the feature-group steps (formula inputs → plus volatility → all).
- Consistency: share of rows where a longer horizon gets a lower probability (any drop, drops above 0.005, largest drop), and share whose probability rises when the room grows by 10%.
- Pooled AUROC, PR-AUC and ECE are reported but are not the headline: they depend on the sampled room and leverage ranges.

These are **development results**: the development-test block has informed metric choices. The protocol is frozen before the sealed block (2025-01 to 2026-08) is scored once for the final report; no label statistics are computed for it.

**System (final report):** the GMX BTC/ETH instruction streams replayed against the capital and margin scenarios, paired by window and scenario. Policies: no gate, static caps, uniform scaling at matched exposure, formula sizing and learned sizing, each with and without the monitor. Measures: running-peak breaches, worst drawdown, overshoot past the boundary, exposure kept, net P&L, and the P&L of trimmed exposure by volatility decile. A strategy with a known edge (for example trend-following) is added, because about 45% of the no-gate pilot runs already lose at least 10%, so GMX alone cannot show that a profitable strategy keeps its profit.

## 9. Claims

| Can claim (if the results hold) | Cannot claim |
|---|---|
| Learned models improve on the calibrated formula by X% Brier, with paired intervals | That the gain is market information beyond volatility, unless the feature-group ablation shows it |
| The multi-horizon model is coherent by construction at no measurable cost | That the monotone head improves accuracy |
| Which input groups carry the gain (formula inputs, volatility, the rest) | That our MLP is the best predictor |
| The formulation, sizing gate and evaluation protocol | Live trading performance |

## 10. Fixed settings (v1)

| Setting | Value |
|---|---|
| Assets | BTCUSDT, ETHUSDT USD-M perpetual, 1-minute bars |
| Horizons | 15, 60, 120 and 240 minutes. 60 is the headline; 120 matches the monitor's two-hour scheduled reviews, the longest gap the gate must cover |
| Mandate | 10% drawdown from running peak; sensitivity 15% and 20% later |
| Splits | Train 2021-01 to 2023-12; validation 2024-01 to 2024-06 (selection and calibration); development test 2024-07 to 2024-12; sealed test 2025-01 to 2026-08. No path crosses a block boundary |
| Code | `scripts/pretrade/{rows,baselines,mlp,evaluate}.py`, `scripts/pretrade/run_ciai.sbatch`; tests in `tests/test_pretrade_rows.py` and `tests/test_pretrade_pipeline.py` |
| Environment | Python 3.12 virtual environment at `/nfs-stor/daniel.koh/risk-baselines/.venv`, pinned in `requirements-pretrade.txt`. The cluster's base Anaconda has PyTorch 2.4.1 but no XGBoost, and only Python 3.8, pandas 1.3 and scikit-learn 1.0 |
| Storage | Lustre `/l/users` is being rebuilt; data needed after 26 Oct 2026 lives on `/nfs-stor`. Market data: `/nfs-stor/daniel.koh/ML815/MarketData` (a copy of `/l/users/arham.riaz/ML815/Dataset/MarketData`; all 8,317 files match in path and size). Pipeline, environment and runs: `/nfs-stor/daniel.koh/risk-baselines` |

## 11. Running on DANA

The [HPC policies](https://hpc.mbzuai.ac.ae/wiki/) apply to every run:

- Login nodes are for editing, file management and job submission. Every Python process, including tests, runs on a compute node through `sbatch` or `srun`.
- CPU jobs use `--partition=cscc-cpu-p --qos=cscc-cpu-qos` and request only what they use: rows 8 cores and 40 GB; baselines and MLP 16 cores and 24 GB each; evaluation 4 cores and 16 GB. The submission commands are in the header of `run_ciai.sbatch`.
- Outputs stay in a few large Parquet files. Superseded intermediate rows are not carried over to `/nfs-stor`; results files are kept.
- Large copies run as Slurm jobs, not on the login node, and are verified by comparing every file's path and size.

## 12. Data in hand (checked 21 October)

On ciai at `/l/users/arham.riaz/ML815/Dataset/MarketData`, copied to `/nfs-stor/daniel.koh/ML815/MarketData`:

| Item | Contents |
|---|---|
| `raw/um/{BTC,ETH}USDT/1m` | 2,069 daily Binance zip files per symbol, with checksums and download manifests |
| `pre_processed/um/*/1m/*-klines.parquet` | 1-minute klines, 2021-01-01 to 2026-08-31, 2,979,360 rows per symbol; validation passed with no missing, duplicate or out-of-order candles |
| `features/market_128_by_symbol` | The 128 features per symbol; complete for all 128 from 2021-01-01 02:41 UTC |

The previous build produced 1,191,160 rows (two books at each of 595,580 decision times): train 630,482, validation 104,736, development test 105,844 and sealed test 350,098. No aggregate trades are in this directory; a one-second robustness label needs that archive's location. The feature code is committed on `origin/codex/gmx-mac-studio-handoff` (commit `40a75d6`).

## 13. Changes since the proposal

| | Proposal (Sept) | This specification |
|---|---|---|
| Label | Fixed adverse-move fraction `δ`; one position; one horizon | Running-peak breach of a frozen book of one or two assets, from minute closes with the entry fee; 15-, 60-, 120- and 240-minute labels from one path. Equals the proposal's label for one asset at a fixed boundary |
| Scope | Separately accounted, equal-notional positions; portfolio out of scope | Shared capital under the 10% running-peak mandate; book, room and leverage inputs |
| Gate action | Approve or reject at a probability threshold | Approve up to the largest size whose breach probability is at most `γ` |
| Bars and features | 5-minute klines; 24 candidate variables | 1-minute klines; 128 implemented features per asset |
| Proposals | Sampled entry times | Sampled books on real paths for prediction results; GMX instruction replays for system results |
| Model | MLP for one configuration | One MLP for all horizons, monotone in the horizon by construction; the gate accepts any calibrated predictor |
| Baselines | Static and logistic, plus XGBoost | Adds the Gaussian formula from close-to-close and range volatility, and its calibrated version as the reference |
| Unchanged | Path-dependent target independent of the policy, chronological splits, pre-trade → monitor → reflection architecture, calibration plan | |

## 14. Development results (22 October)

Run `runs/peak` on DANA: rows job 331644, baselines 331645, MLP 331646, evaluation 331647. Full tables are in `output/pretrade-peak/results.md`; the label comparison is in `output/pretrade-peak/label_comparison.json`.

**Labels.** Breach rates on the development test are 7.8%, 17.7%, 25.3% and 34.8% at 15, 60, 120 and 240 minutes. Against the agreed label, the superseded fixed-boundary label misses 5–9% of breaches overall, and 24% (60 min) to 27% (120 min) when the account is within 1% of its peak. Ignoring the entry fee misses 15% of 15-minute breaches.

**Prediction.** Brier skill against the calibrated formula (B2+), with 95% paired day-block intervals; "beyond formula" is AUROC within bins of B2+'s probability, where B2+ itself scores about 0.52:

| Horizon | XGBoost | MLP (monotone) | XGBoost beyond formula | MLP beyond formula |
|---|---|---|---|---|
| 15 min | +1.6% [1.1, 2.1] | +0.9% [0.4, 1.5] | 0.59 | 0.58 |
| 60 min | +2.7% [2.1, 3.3] | +1.9% [1.4, 2.6] | 0.60 | 0.59 |
| 120 min | +3.6% [3.0, 4.1] | +2.3% [1.8, 2.9] | 0.62 | 0.60 |
| 240 min | +3.8% [3.2, 4.5] | +2.4% [1.7, 3.0] | 0.63 | 0.61 |

- Feature groups at 60 minutes: the formula's own inputs alone +0.3% (interval includes zero); adding volatility features +1.5%; adding the remaining market features +2.7%. Each step's paired interval excludes zero, so market information beyond volatility contributes.
- XGBoost beats the MLP at every horizon (paired intervals exclude zero). The monotone head costs nothing measurable against free heads, which also never broke the horizon order here; separate per-horizon networks broke it on 5.2% of rows.
- XGBoost's probability rises when the room grows by 10% on 3–9% of rows; logistic regression's never does. Monotone constraints are final-report work.

## 15. Audit record (21 October)

Three independent reviews of the first version:

| Audit | Main findings | Change |
|---|---|---|
| Label vs mandate | The first label froze today's boundary, contrary to the mandate record; near the peak about a third of true breaches were labelled safe, and the label depended on leverage, not only `δ`. Bar extremes over-flagged hedged books and did not match the replay's minute marks. Fees ignored. `δ = B/G` itself is exact; margin always binds later | Section 3 label; leverage, room and fee inputs; variants stored for comparison |
| Practitioner | Rejecting trades discards profit in volatile markets; sizing keeps more exposure at the same breach risk. `γ` must be anchored in an episode-level risk appetite. Hedges need an exemption. The formula baseline was weaker than the learned models' volatility inputs | Sizing gate (Section 1); range-based formula; decision-band evaluation |
| ML methodology | No leakage found. Claims "beyond volatility" and "monotone head helps" unsupported as worded; XGBoost slightly ahead of the MLP; pooled metrics depend on sampling; within-bin metric needed pair weighting and finer bins; more bootstrap draws and week blocks; sealed-block label rates should not be printed | Section 8 evaluation; Section 9 claims; sealed statistics removed |
