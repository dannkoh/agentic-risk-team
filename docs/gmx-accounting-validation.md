# Expanded accounting validation

This separate offline run broadens the completed GMX/Binance pilot and replaces accumulated output lists with bounded worker-local Parquet buffers. It does not train a model, define labels or prediction horizons, edit the paper, or acquire additional data. The original pilot directories and report remain unchanged.

The same research conventions apply: GMX executed BTC/ETH size changes; Binance perpetual trade prices; shared USDT backing; strictly next-minute opening fills; 0.05% commission; zero added slippage or liquidation surcharge; exact-time observed funding; source fractions applied to the corresponding surviving simulated position. Source collateral, fees and PnL remain separate context. Flat resets, carry-in, maintenance, exhaustion and incomplete outcomes remain explicit.

The [completed validation report](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation/REPORT.md) covers 74 windows across 72 addresses and 1,110 window/scenario runs. The 64 additional accounts supply 24,058 replayable exposure instructions; two windows stop before unresolved consequential ordering. There are 11,036 source increases with different admission decisions across scenarios. The [example pack](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation/example-pack/README.md) uses a newly added account for a same-capital regime contrast and later open-position observation, plus a separate large position loss with explicitly measured solvent backing. These are accounting findings, not evidence of a profitable strategy.

The additional-account selection is saved before simulated outcomes are inspected. Its bounds are 64 new distinct accounts, one contiguous window per account, at most 30 days and 5,000 primary actions per window, and 100,000 additional primary actions overall. The aim is at least 10,000 additional exposure instructions if eligible data supports it. Censored or unresolved selected accounts are reported rather than silently replaced. The original ten windows remain regression cases and can also appear in the expanded diagnostic matrix.

The expanded matrix uses capitals 500 / 2,500 / 10,000 / 50,000 / 250,000 USDT with regimes A/B/C: 10% / 5% / 1% initial margin and the unchanged 0.5% maintenance margin. These are hypothetical backing scenarios, not original wallet wealth or historical exchange rules. The report separates the original nine scenarios from the six lower-capital scenarios, and original windows from additional windows.

## Run and inspect

The runner requires a saved configuration and a new or empty output directory. The bounded comparison selected 24 workers and 131,072 buffered rows per worker, with at most 48 jobs in flight. On its 27-job comparison, replay took approximately 3.48 seconds with 24 workers versus 11.83 seconds with four. This is a workload-specific choice, not a claim that more workers always help. The frozen expanded run uses the saved configuration below; reruns must use a new directory:

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/scripts/gmx_accounting_validation.py \
  --config /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team/configs/gmx-accounting-validation.json \
  --output /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation-repeat-new \
  --workers 24 --buffer-rows 131072 --max-inflight 48 --memory-gib 128
```

The memory ceiling includes monitored parent and worker processes and is a configurable upper bound, not a target allocation. The RSS sum is conservative because shared pages can be counted in multiple processes. Immutable market/source caches remain useful; only small job specifications and completed part metadata cross the bounded work queue. A high-water mark for an individual process is not a simultaneous job total. Consult sampled simultaneous RSS, process count, system-memory observations and the sampling interval before interpreting resource usage.

The completed expanded run took 108.31 seconds overall and 76.28 seconds for replay, writing 22,232,333 account snapshots and approximately 7.38 GB of output. The sampled simultaneous process-RSS sum peaked at 57.74 GiB under normal recorded memory pressure; the 128-GiB ceiling was not reached. This measured run supports the bounded configuration, not a promise that arbitrary future activity scales linearly.

Economic tables are partitioned under `TABLE/part-JOB-BATCH.parquet`. Read only the parts listed in the completed `run-manifest.json`; orphan or unfinished parts are not committed output. `source_records.parquet`, `source_instructions.parquet`, source/market inventories, configuration and segment JSON remain separate. A complete run manifest is published only after all jobs finish and checks pass.

Generate the report after the regression and expanded runs are ready:

```sh
cd /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team
PYTHONPATH=scripts /Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  -m gmx_pilot.validation_report \
  --output /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation
```

`build(out)` reads `out/expanded` when present, otherwise a completed run at `out`. It never runs acquisition or the economic engine. Financial reporting sums use Decimal. It streams journal/position tables, then retains only the few selected example journals; it does not construct a full position-by-minute panel or rescan the large account-snapshot table.

| Report output | Meaning |
|---|---|
| `REPORT.md` | Concise measured results, limitations and links to evidence |
| `scenario-summary.csv` | Per-capital/regime aggregate; original-nine versus additional-six flag; explicit window/account denominators |
| `scenario-summary-by-window-cohort.csv` | Financial results split between original and additional account windows |
| `per-window-scenarios.csv` | Individual reset-window outcomes, censor flags and account headroom |
| `segment-eligibility.csv` | Every selected account/window, original/additional cohort, counts, starting convention and actual censor reasons |
| `instruction-reasons.csv` | Reached instructions by source kind, status and reason; flat no-ops remain separate from rejections |
| `admission-differences.csv` | The same source increase accepted in some scenarios and rejected in others |
| `position-account-summary.csv` | Traded constituents versus never-filled legs, gross/net PnL, commission, funding, open boundaries and losses in otherwise solvent accounts |
| `example-pack/` | Readable known/calculated/later panels plus exact values and provenance |

The example pack reconstructs selected holdings from ordered journal quantity/entry transitions. Compact `pre_decision_json` preserves the account balances, available valuation prices and their timestamp before an instruction. Accepted and rejected candidates use the same post-cost arithmetic; a hypothetical rejected fee is not an actual cash charge. Source raw evidence is retained as provenance, not automatically approved as a feature column. A later open-position observation and a position loss with positive account backing are included when saved observations support them. Missing example types are stated. The readable position tables are bounded; complete selected holdings remain in `examples.json`.

The first expanded run's frozen configuration retained an unused legacy `limits` object from the small pilot. Its [configuration clarification](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation/configuration-clarification.json) records the actual original/additional cohort bounds enforced by the loader and preparer. The active snapshot was preserved, and the repository's runnable configuration now declares the effective bounds; no selected window, action or economic assumption changed.

No sum of reset windows is an annual return or continuous portfolio trajectory. Gross trading PnL means realised plus remaining unrealised PnL; net contribution adds signed funding and subtracts commission once. A positive equity balance or maintenance headroom does not establish that continuing a losing position is desirable. Observed examples do not define an ML loss threshold, horizon or controller.

## Verification questions

The [completed original-window regression comparison](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation/regression/comparison.json) passed all eight source/economic tables: original identities, ordered records and economics match exactly, excluding runtime and normalizing insignificant trailing zeros in economic decimal strings without rounding. Added diagnostic columns are listed separately. The 90-job run took 8.76 seconds overall, with 5.38 seconds replay and a sampled conservative process-RSS peak of 8.77 GiB under normal memory pressure. Partition/file bytes are intentionally not the comparison criterion. Any future source-order correction still needs its own changed-result explanation.

The [focused verification report](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/outputs/gmx-accounting-validation/focused-verification/REPORT.md) resolves the original questions. All 11 groups contained one changing BTC position and no additional account/protocol action at those blocks; each had one source-state-compatible sequence. This is derived account-wide order for these groups, not invented native order. A separate multiple-position case remains correctly censored when interleavings are ambiguous. The original 179 → 175 → 169 difference is four zero-size context observations and six zero-fee flat carry-in reductions/no-ops per scenario. All 113 source files were independently rehashed despite only 56 serialized verification flags, along with 37 market inputs and the account manifest. The large V1 report gives every admission and the exact leverage/drawdown records: the approximately $30,702.97 drawdown fell from an earlier $43,286.05 equity peak, not from the $10,000 initial capital, and remained above sampled maintenance.

Focused reporting checks can be run without historical data:

```sh
cd /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python -m unittest discover \
  -s tests -p 'test_gmx_pilot_validation_report.py' -v
```

These cover exact financial sums/reset denominators, rejected hypothetical fees versus charged fees, future-time rejection, constituent continuity and retained realised costs, manifest-only part selection, and a complete partitioned example build with divergent admissions. They supplement engine, source-order, clock, output-equivalence and actual-input checks.

A measured larger-run illustration uses active **scenario** minutes and elapsed replay wall time, including the specified concurrency; it is conditional on activity density, held legs, output size, cache state and source-resolution cost. It is not a population ETA. Historical funding files can be completely read and verified while independent completeness of the provider's settlement population remains unproven.

The next research discussion still needs to choose what constitutes one observation, feature availability, prediction horizon, labels, grouped/chronological splits and counterfactual controller policy. This assignment supplies accounting and concrete examples for that discussion; it does not settle those choices or establish model/strategy performance.

## Portfolio monitor and reflection

The local runner is `scripts/gmx_pilot/monitor_run.py`. It shares authenticated market history and the execution tape across independent evolving ledgers. `observations.py` supplies account, position, market, stress and pre-trade inputs; `evidence.py` owns eligible SQLite retrieval; `reflection.py` replays explicitly chosen alternatives; `model_runtime.py` is the single OpenAI Responses integration. The existing engine and execution adapter remain the accounting authority.

Run the deterministic integration from the repository directory:

```sh
PYTHONPATH=scripts /Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  -m gmx_pilot.monitor_run --driver fixture \
  --config configs/portfolio-monitor-fixture.json \
  --out ../../outputs/monitor-system/development
```

Repeating the identical command resumes the same checkpoints, or returns the completed result. `--stop-after-steps 1500` provides a controlled interruption for testing. Only one writer can open an output at a time. Inputs, code and configuration are pinned; a changed experiment requires another output directory. On an internal failure, exit and reload the durable checkpoint rather than retrying a partially advanced Python object.

The fixture sends scripted Responses-shaped tool calls through the production runtime. Its reductions, closures, holds and note revisions are software checks, not historical decisions, language-model behaviour or learned principles. It declares 120 ms per response, 5 ms per local tool and 1,000 ms additional execution delay. The ordinary development configuration retains **zero** additional execution delay. No automatic five-year finer-price backfill runs.

For an authorised real run, fill a copy of `configs/portfolio-monitor-model.example.json`, configure `OPENAI_API_KEY` in the process environment, use `--driver model --model-config /absolute/path/model.json`, and use `configs/portfolio-monitor-development.json` with a fresh output directory. No credential belongs in configuration or evidence. Explicit model identity, dollar/request limits, documented context limit, output cap and current input/output prices are required. The full context/output reservation must fit the budget before each call; known usage replaces the reservation afterward. Unknown usage retains its reservation. A failed/incomplete response makes no decision; uncertain paid requests are never retried automatically. Cached completed calls can recover an interruption without purchasing a second response. Pricing or provider usage beyond the declared bounds stops further calls. Real provider compatibility, tokens and costs require an authorised run; offline transports do not verify those.

During investigation, measured API and local tool time advances funding, source arrivals and maintenance. A request is accepted at the execution-tool invocation after the preceding model/investigation time; its tool-response processing time advances the ledger afterward. Additional execution delay applies once. Full fills use the first recorded aggregate trade strictly after effective submission, revalidating changed holdings. This is not an order-book/liquidity model. Native minute/source/funding observations continue to drive reviews; execution ticks do not become a new feature or trigger clock. Overlapping warnings/reviews are retained and coalesced while a session is active. Peak equity never resets at review or closure.

Daily reflection is anchored at 00:00 UTC by default and may make no update. `measurement_horizons_ms=[3600000]` is a declared development endpoint diagnostic, not a scientific target or final evaluation horizon. Periods crossing native coverage remain incomplete. Alternative replay follows external source instructions, funding, maintenance and already-pending requests from the saved case, excluding the actual policy's later discretionary decisions. Its results carry separate alternative run identities and simulated provenance.

Each output contains:

| File | Use |
|---|---|
| `run-manifest.json`, `summary.json` | Exact inputs/settings and measured completion/resources |
| `evidence.sqlite` | Reviews, positions, requests, status receipts, outcomes, revisioned notes, tool traces and private recovery state |
| `histories/{accounts,pre_trade,journal,fills}/*.parquet` | Numerical histories; projected run/time columns and exact decimal JSON records |
| `eligible-note-revisions.json` | Available learned-note revision mappings; fixture notes remain labelled fixtures |

Times are UTC epoch milliseconds; money is USDT; quantities are base-asset units, signed for direction; rates and drawdowns are fractions. Original GMX links remain provenance, separate from simulated Binance accounting. Review availability differs from later request, fill, outcome and note availability. The model's `fields`, `query`, `case` and `search_notes` tools describe/query a physically separate eligible database; model SQL cannot reach private checkpoints, future tape records or base tables. SQL supports calculations; execution/margin money uses the Decimal accounting engine.

`notes_mode` accepts `learning`, `none` or `frozen`. Frozen mode requires `note_freeze` (note ID to revision), and a fresh run can use `--seed-evidence /prior/output/evidence.sqlite` to import an immutable prior evidence snapshot. Use `run_label` for a distinct run identity, explicitly enumerate permitted earlier `shared_run_ids`, and explicitly allow `shared_alternative_run_ids` when supporting alternative evidence is needed. The loader requires selected revisions to exist in those shared runs. Scope and time filters still apply: a snapshot cannot import future knowledge. Related runs retain their original identities; another simulation of the same account is not silently treated as independent shared experience. Current portfolio and raw eligible evidence continue evolving in all conditions. Frozen/no-note readers exclude interpretation traces so copied or failed note proposals cannot bypass the condition. Both conditions can use the same permitted raw records; formal accounts/dates, comparison configuration and selected note revisions remain research decisions.

To connect the external 128-feature export, set `feature_bundle`, `feature_manifest` and the explicit `feature_availability_delay_ms` in the run configuration. The reader requires the completed ML815 bundle and authenticates its schema/files; it does not rebuild features. Otherwise observations use documented completed-minute return, volatility, trend and volume summaries with visible missing-history flags. Neither path silently fills missing candles or assumes a known exchange publication delay.

Verify a completed fixture (and optionally compare a separately interrupted/resumed copy):

```sh
PYTHONPATH=scripts /Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python \
  -m gmx_pilot.monitor_validation \
  --run ../../outputs/monitor-system/development \
  --coverage ../../outputs/monitor-system/market/coverage-manifest.json \
  --out ../../outputs/monitor-system/development-verification.json
```

Add `--compare-other /absolute/path/resumed-output` for exact evidence/history/final-ledger comparison. The source acquisition command is `python -m gmx_pilot.development_market`; `--verify --audit-archives` checks every stored aggregate trade against its original archive without new acquisition. The completion report and evidence live under `outputs/monitor-system`.
