# Shared market features

`configs/portfolio-monitor-market-128.json` connects assessment inputs, portfolio monitoring and historical investigation to `/Users/daniel/Datasets/gmx-arbitrum/market_data/features/shared_market_128`. The same completed market observation is joined to each account. Account equity, holdings, margin and proposed-instruction effects remain separate. The pre-trade path prepares assessment inputs and hypothetical accounting; this change does not introduce a language-model approval gate.

The ordered contract is **128 slots per symbol**: 120 asset measurements plus eight shared BTC/ETH relationships. Two materialized symbol vectors have 256 slots; the compact consumer payload contains 248 distinct numeric values because it delivers the eight shared values once. Timestamps, missingness, account fields and proposed trades are not counted. `feature_layout` supplies the ordered columns and mapping. The catalogue is defined once in `scripts/gmx_pilot/market_feature_specs.py`; all 25 previous shared measurements are retained within the revised 128. The old imported export and the previous 25-feature store remain preserved.

The catalogue covers price/candle shape, trend, momentum, variation/ranges, Binance activity/flow, return distributions, settled funding and BTC/ETH relationships. Source candles are one-minute Binance USD-M perpetual **trade-price** candles. Calculations use completed minutes, hours, four-hour bars, UTC days and Monday-UTC weeks. Daily50/200 averages describe days, weekly52 averages describe weeks. The agent review schedule is independent of those intervals. Definitions, formulas, purposes, units and complete preparation requirements are exported in the accompanying catalogue; settings are descriptive research choices, not claims of profitability.

The store uses available perpetual history from 2019, independently of account evaluation starts. No earlier account activity or capital is invented. Complete aggregate bars require every constituent minute. Required prior closes, nested calculations and prior-window comparisons are included in the declared preparation. EMA uses alpha2/(n+1), Wilder smoothing alpha1/n, both seeded with an arithmetic mean of n consecutive valid inputs. They then consume all earlier observations from that fixed seed. A missing required input resets recursive state. First initialized values are usable but are not described as converged; metadata reports seed-weight decay and nested initialization. There is no hidden burn-in, neutral fill or future-data initialization.

Each cadence supplies its completed end, availability time, age and field-specific missingness. Slower fields join at the latest eligible completed boundary; missing current coverage is not silently replaced by older values. A zero volume or zero realized variation may be valid, while division by zero, a flat RSI or constant-series correlation remains explicitly undefined. Funding uses actual settlement milliseconds and complete request coverage; its windows are recomputed at the decision cutoff. Historical settlement sums are constant-notional rate summaries, not account cash flows or predictions of the next rate. Archive publication latency is unknown, so completion plus the configured delay remains an explicit simulation assumption.

Raw downloads, verified archive checksums, REST request bounds and the additive canonical manifest are retained. The source still lacks one BTC minute near the beginning of the 2019 history. Earlier source coverage is not spot history. Existing official daily/monthly archive disagreements remain documented and unchanged: features use the same established canonical prices as replay. No order book, open interest or broader-market volume is inferred from these candles. Both consumers retain `feature_catalog`, `market_features`, `market_history`, `funding_history` and `indicators` for further investigation, with caller-selected fields and historical scales.

## Run on another machine

Use Python 3.12 and `requirements-gmx-local.txt`. From the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-gmx-local.txt
export PYTHONPATH=scripts
PY=.venv/bin/python
DATA_ROOT=/path/to/gmx-arbitrum
STORE=/path/to/shared_market_128
$PY -m gmx_pilot.market_feature_specs --output /path/to/catalogue
$PY -m gmx_pilot.market_feature_build \
  --canonical-root "$DATA_ROOT" \
  --end 2026-09-14T00:00:00+00:00 --output /path/to/new-store
```

The native prepared store contains `manifest.json` and 13 Parquets under `BTCUSDT/`, `ETHUSDT/` and `ETH_BTC/`. Copy that whole directory together. The reader authenticates files relative to the copied store, so the original Mac paths recorded in provenance do not have to exist. No account data or credentials are needed to read these market features. Rebuilding additionally requires the canonical candle/funding Parquets listed by `_control/manifests/binance-files.json`, with the same relative paths and contents. Original downloads remain preserved at the source; they are not required for reading already calculated features.

Read an observation directly:

```python
from gmx_pilot.shared_market_features import SharedMarketFeatures
store = SharedMarketFeatures('/path/to/shared_market_128')
observation = store.snapshot(1631491200000)  # 2021-09-13 00:00 UTC
print(observation['feature_layout'])
store.close()
```

Cadence Parquets are compact storage, not two already-flattened minute matrices. At an observation time, completed slower bars join backward at their declared boundary. Funding windows are evaluated at that exact cutoff using the preserved settlements. The minute export command below materializes those same semantics for offline training; it does not change indicator periods to minutes.

## Export minute-aligned Parquets

```sh
$PY -m gmx_pilot.market_feature_export snapshot \
  --store "$STORE" --at 2021-09-13T00:00:00Z
$PY -m gmx_pilot.market_feature_export export \
  --store "$STORE" --start source --end 2026-09-14T00:01:00Z \
  --out /path/to/new-minute-export
```

`--start source` begins each symbol at its own first completed source minute. Alternatively, supply a timezone-qualified start. Export ranges are `[start, end)`; the end above includes the last native completed observation at 00:00 UTC. The export streams bounded chunks and does not require the canonical source files.

Each `BTCUSDT-features.parquet` / `ETHUSDT-features.parquet` has `timestamp_ms` plus exactly 128 ordered numeric columns, listed in `feature_columns.json`. The matching `*-missing.parquet` has the same timestamps and a reason for each unavailable numeric value. A null reason means the feature is available. Each row is an **observation time**, not a candle-open timestamp. The eight shared relationship values appear in both matrices; the compact native store retains them once. These feature names and formulas differ from the older imported ML815 catalogue even though both have 128 columns, so downstream column mappings must use the included manifest.

The export includes its catalogue, checksummed source manifest, bounds and file hashes. Do not replace nulls with zeros or infer that the earliest instrument rows have full long-window history. Funding sums change when settlements arrive **or leave** their rolling windows; the export reuses the same calculation helper as the monitor. Tests compare minute exports to the live observation reader, including gaps, delayed availability, weekly boundaries and exact funding-settlement times.

## Reproduce consumer checks

Copy `configs/portfolio-monitor-market-128.json` and change `shared_market_features` to the copied store. Saved Mac configurations remain unchanged to preserve completed-run identities. The canonical data, expanded account histories, selection and finer-trade coverage are additional inputs for account replay; the market-store upload alone does not include them.

```sh
$PY -m gmx_pilot.shared_market_verification \
  --config /path/to/copied-config.json --expected-features 128 \
  --data-root "$DATA_ROOT" \
  --expanded /path/to/expanded-account-histories \
  --selection /path/to/selection.json \
  --coverage /path/to/coverage-manifest.json \
  --out /path/to/new-consumer-evidence
$PY -m gmx_pilot.monitor_run --driver fixture \
  --config /path/to/copied-config.json --data-root "$DATA_ROOT" \
  --expanded /path/to/expanded-account-histories \
  --selection /path/to/selection.json \
  --coverage /path/to/coverage-manifest.json --out /path/to/new-run
$PY -m gmx_pilot.market_preparation_verification \
  --canonical-root "$DATA_ROOT" --store "$STORE" \
  --output /path/to/new-preparation-evidence
```

Outputs must be new or empty. The deterministic fixture exercises integration without model calls; it does not establish agent decision quality. [Verification results](market-feature-verification.md) record the delivered coverage and known gaps. Original account starts, capital, execution and margin settings remain unchanged.
