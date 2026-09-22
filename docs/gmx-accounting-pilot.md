# Bounded GMX instruction accounting pilot

This pilot applies executed GMX BTC/ETH exposure changes to a shared simulated USDT account using the retained Binance USD-M perpetual **trade prices**. It tests deterministic accounting before any ML gate or monitor is introduced. Original GMX collateral, prices, PnL and fees remain source context; they do not become simulated deposits or charges.

Use the [saved configuration](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/configs/gmx-accounting-pilot.json). The [actual run report](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot/REPORT.md) supplies measured counts, outcomes, exclusions and resources once the run completes. This document specifies behaviour; it is not a substitute for that run's verification results.

## Run locally

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/scripts/gmx_accounting_pilot.py \
  --config /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/configs/gmx-accounting-pilot.json \
  --output /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot-new \
  --workers 4
```

Use a new output directory; the existing `outputs/gmx-accounting-pilot` and `outputs/gmx-accounting-pilot-repeat` are completed evidence. The runner reads existing manifest-listed inputs, with no acquisition or changes to the source dataset. The input generation is `3f7e1e57403d77aa308de1a8`, manifest SHA256 `960a2856c054ff7840fb706e3649fd3d87b591dc4f2c9c9fb2b6141b41b04c19`. Keep the saved run config and input/code pins with its Parquets. A later rerun must not silently substitute another source generation.

The configured sample uses eight addresses and ten diagnostic windows; each has at most 30 days and 2,000 primary actions, with a 20,000-action total bound before scenarios. The source adapters include all selected BTC/ETH legs and both versions in each window. They preserve exact source amounts, collateral phase/units, native or explicitly derived chronology, and source lifecycle identities. Companion state/fee/order observations enrich primary actions without duplicating fills.

## Fixed research conventions

The latest implementation brief supersedes the earlier provisional reconstruction plan on these settings:

| Setting | Pilot convention |
|---|---|
| Starting capital | 10,000 / 50,000 / 250,000 USDT, each granted once per diagnostic window |
| Margin regime A | 10% initial / 0.5% maintenance |
| Margin regime B | 5% initial / 0.5% maintenance |
| Margin regime C | 1% initial / 0.5% maintenance; high-leverage stress regime |
| Commission | 0.0005 of every actual fill's dollar value: $0.50 for $1,000 |
| Slippage / market impact | Zero additional slippage/impact; full fill at the selected opening trade price assumes sufficient liquidity |
| Extra liquidation surcharge | Zero; ordinary commission still applies to forced exits |
| Instruction clock | Strictly next minute boundary after source execution; preserve source and decision/fill times separately |
| Market information | Boundary opening quote plus latest completed candle; no extra one-bar embargo and no current minute's later H/L/C/full volume |
| Funding | Recorded signed settled rates and exact millisecond times, valued at the latest completed trade-candle close |
| Starting holdings | Prefer supported flat starts; otherwise explicit simulated-flat reset with source carry-in retained |

These are simplified research rules, not verified historical Binance requirements or an attempt to recover actual GMX returns. Actual leverage is gross marked exposure divided by positive simulated equity; a margin ceiling does not force every admitted position to use it. Source size/collateral ratios do not establish a leverage-slider selection. Window resets and capital variants remain related examples, not separate real traders or one continuous five-year trajectory.

Increases preserve source USD notional, treated numerically as USDT, and obtain their coin quantity at the simulated fill. Admission uses the full post-commission equity and gross initial requirement. A rejection causes no fill, fee or cash change. For reductions, apply the verified source USD reduction fraction to that source leg's **surviving simulated quantity**, including after earlier rejected increases. A full close clears that leg exactly; flat reductions are no-ops. Later increases remain fresh requests.

The source book advances independently of intervention. Underlying legs remain separate by source identity/version/market/direction; a combined reporting view groups account/asset/direction while retaining constituent links. BTC/ETH and long/short gross exposure are shown separately, so hedges do not hide margin requirements or costs. Source liquidations close the corresponding surviving leg, not every account position.

Cash equals capital plus realised PnL and signed funding minus commission. Equity adds unrealised PnL. Position notional and margin reservation are not cash expenditures. Weighted entry changes on increases, remains on partial reductions, and resets when flat; realised gains/losses and costs remain in the ledger. Price-return percentages use remaining entry notional, not dwindling collateral. Source PnL and fees are not counted again.

At a minute boundary, funding through that time precedes fills; both prices update together, maintenance is checked, then source instructions execute in established order. A settlement a few milliseconds later sees the filled holdings and triggers another maintenance check at the available price snapshot. Exactly simultaneous BTC/ETH funding events post against preceding holdings as one batch before that check, avoiding arbitrary debit-first liquidation. Future settled rates are never earlier prediction inputs.

If positive gross exposure has equity at or below maintenance, all legs close at available reference prices with ordinary commission. Negative cash is retained; a flat nonpositive-equity account cannot refill itself. Every minute with held exposure is checked, even without new instructions. Only flat inactive intervals can be skipped. These are discrete observations, not a reconstructed intraminute liquidation path.

## Results to inspect

| Saved output | Purpose |
|---|---|
| `source_records.parquet` | 179 primary source observations, including four zero-size context observations; companion evidence is retained in `raw_evidence_json`, not counted as extra trades |
| `source_instructions.parquet` | 175 normalized exposure instructions, fractions, source state/provenance and fill eligibility |
| `execution_journal.parquet` | Ordered simulated instructions, funding, interventions/forced exits and resulting balances |
| `position_summary.parquet` | Constituent leg quantity, entry, realised/unrealised PnL, commission/funding and net contribution |
| `combined_positions.parquet` | Same-account/asset/direction aggregation, with constituent identities retained |
| `scenario_summary.parquet` | Every window under every capital/regime, with admissions, rejections, costs, drawdown, forced exits and exhaustion |
| `account_snapshots.parquet` | Active-minute timestamps, account balances, exposure and margin; no account × every-minute population cross join |
| `segments.json` | Starting convention, requested/effective end and censor reasons |
| `verification.json`, `run-manifest.json` | Actual checks, timings/resources, config/input/code provenance |
| `REPORT.md` and report CSVs | Nine-scenario comparison, all window results and readable worked examples |

The worked ledgers select `v1_running` and `v2_1000_10`, capital 50,000 and regime C. They explain individual position PnL even where the whole account stays solvent. The second includes the audited source $1,000 exposure/10-USDC input without assuming every position is 100× or crediting that collateral to the simulator.

Account snapshots do not contain explicit BTC/ETH price columns or every leg's state. Position paths can be reconstructed from the ordered journal and pinned candles; fills retain their prices and valuation timestamps, and final position rows retain their prices.

Unresolved consequential ordering/state stops the affected shared-account segment before uncertainty; outcomes depending on later continuation are censored. Derived order is labelled separately from native order. The 1,932 unallocated, untimed source swap-fee context records are not missing required position timestamps and are not automatically replay blockers. Remaining open positions at a window/censor boundary are marked, not artificially closed.

## Verification and interpretation

Run the independent engine fixtures without historical data:

```sh
cd /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python -m unittest discover -s tests -p 'test_gmx*pilot*.py' -v
```

The engine tests hand-check cash conservation, weighted entry, retained realised PnL, all nine post-cost admission boundaries, source fractions after rejection/early close, opposite and same-direction constituents, funding signs/timing/batch behaviour, no-op closes, forced exit/exhaustion and ignored future/source monetary fields. This broader discovery pattern also runs source-adapter and clock integration tests for identity, order, provenance and market-time selection. Engine tests alone do not certify those joins.

After a clean repeat to another new directory, compare the deterministic outputs and run the verification suite:

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/scripts/gmx_accounting_pilot_verify.py \
  --run /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot \
  --repeat /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot-repeat
```

The completed verification saved `verification.json`, `reproducibility.json` and the test log in the main run directory. It passed 59 unit/integration tests and 15 artifact comparisons, including seven byte-identical Parquets; scenario economics match after excluding runtime only. The 24 prior evidence pins remained unchanged. These checks do not establish independent completeness of the provider's historical funding settlement population: the selected official archives have no observed gap flags, but `funding_continuity_proven=false` remains an explicit source limitation.

Independent recalculations also passed for the [worked V1 account](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot/verification-reviews/v1-running-50000-C.md) and [source ordering, actual balances, fills and funding](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-pilot/verification-reviews/v2-independent-actual.md). These checks used the actual saved inputs/outputs; their precise scope and numerical residuals remain in the linked proofs.

The pilot uses 60-digit Decimal arithmetic and the configured USDT reconciliation tolerance. Reports round only for display; raw/source integers and exact output decimal strings remain available. Resource and larger-run illustrations must use measured replay work (active **scenario** minutes, including replication) and separately state source-authentication/normalization costs. They are not full-population runtime promises.

## Actual diagnostic findings

The completed run used 179 primary observations, producing 175 exposure instructions and 90 window/scenario runs. It resolved 11 source-order complication groups through uniquely supported size transitions; 25 instructions have derived order, not native within-block order. No historical window stopped for unresolved ordering in this selected sample; that does not establish population-wide eligibility.

A/B/C admitted the same 104 increases per capital with zero rejections, simulated maintenance exits or exhaustion. Their initial requirements/headroom differ, but did not alter these actual fills or PnL. The rejection, forced-exit and exhaustion branches therefore have deterministic fixture coverage, not measured historical prevalence. The 10,000-USDT regime-A run reached 14.7824× held leverage after admission; a 10× admission ceiling is not a cap on later leverage after price/equity changes.

The worked V1 BTC-long leg lost 71.0531 USDT after fees/funding while its 50,000-USDT account's minimum observed equity remained 49,889.8726. The audited $1,000 V2 short sold approximately 0.2610959240 ETH at 3,830.01 and closed at 3,808.36, gaining 5.6527 USDT before 0.9972 total commission. Another, larger leg in that same window made 3.0942 gross trading profit but paid 9.9137 commission, producing a net loss. Individual loss and account insolvency are different questions; this pilot does not implement a loss-avoidance monitor.

The first completed run resumed previously extracted source records; its 0.306-second source timer is not an extraction benchmark. The clean offline repeat took 65.575 seconds overall: 14.649 for fresh source extraction, 0.828 for market loading and 29.380 for replay with four workers. The fresh repeat's parent-process peak was 12.710 GiB; its maximum child-process peak was about 0.734 GiB. These are separate high-water marks, not simultaneously measured total RAM. Filesystem cache state was not controlled.

At roughly 1.45 million account snapshots, the runner currently accumulates rows before writing Parquet. **Larger replay needs incremental/chunked output before extending windows or population.** The measured engine-work rate is useful for planning, but is not a promise that this process can retain unbounded results. The actual report distinguishes parallel wall time from summed overlapping task timers and provides only conditional scaling illustrations.

The tested accounting supports defining features and outcome labels on these bounded histories, respecting source/candle/funding availability and censoring incomplete end outcomes. Related account windows must stay grouped in data splits. Larger replay still needs chunked output and wider source-resolution coverage. Forecast horizons, counterfactual labels and gate/monitor policy replay remain subsequent work; this selected sample does not establish strategy performance, model accuracy or intervention benefit.
