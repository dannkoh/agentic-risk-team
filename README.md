# Cryptocurrency Agentic Risk Team

A research implementation for replaying GMX BTC/ETH account activity against Binance USD-M perpetual prices and funding, with position/account accounting, a portfolio-risk monitor and reflection tools.

The collection and bounded accounting pilots are complete. The shared market layer supplies **128 features per symbol** across minute, hourly, four-hour, daily, weekly and settled-funding histories. Pre-trade assessment and monitoring use the same completed observations; account balances and positions remain separate inputs. The monitor, execution tool and reflection infrastructure have deterministic integration checks. One bounded live model review also completed an execution; full model experiments and performance evaluation remain outstanding.

## Market features

Start with [running and transferring the shared feature store](docs/shared-market-features.md). The [128-feature catalogue](docs/market-feature-catalogue/catalogue.md), generated from its [executable definitions](scripts/gmx_pilot/market_feature_specs.py), lists every formula, interval, historical requirement and missing-value rule. [Verification evidence](docs/market-feature-verification.md) records the completed data preparation and its limitations.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-gmx-local.txt
export PYTHONPATH=scripts
.venv/bin/python -m gmx_pilot.market_feature_specs --output /path/to/catalogue
.venv/bin/python -m gmx_pilot.market_feature_build \
  --canonical-root /path/to/gmx-arbitrum \
  --end 2026-09-14T00:00:00+00:00 --output /path/to/new-feature-store
```

The calculated native store is portable: copy its manifest and all 13 Parquets together. Rebuilding from source additionally requires the canonical candle/funding files and their source manifest. Source market data, prepared feature files, account histories and run outputs are stored outside Git.

## Accounting and monitoring

- [Accounting pilot](docs/gmx-accounting-pilot.md), [validation](docs/gmx-accounting-validation.md) and [position collateral audit](docs/position-collateral-leverage-audit.md).
- [Simulation and model access](docs/portfolio-monitor-model-access.md), with fixture and Responses transports, resumable accounting and execution verification.
- [Collection layout and commands](docs/gmx-local-dataset.md), [final collection scope](docs/gmx-binance-collection-handover.md) and [GMX price authority](docs/gmx-price-authority.md).

Saved Mac configurations retain their original paths and research settings. On another machine, copy a configuration and supply local paths through the documented CLI arguments. Copying only the feature store supports market observations; replaying accounts also requires the saved account histories, window selection and finer-trade coverage. Dataset manifests and configuration identities prevent silent input replacement.

## Verification

```sh
PYTHONPATH=scripts .venv/bin/python -m unittest discover -s tests -p 'test_gmx_*.py'
```

Checks cover chronological information availability, indicator calculations, accounting, funding, duplicate/invalid execution requests, model transport and restart behavior. Tests use local fixtures; the command does not run a model experiment or start collection. The earlier S3 tests also require `requirements.txt`; their [original commands](docs/s3-pilot.md) remain available.

Historical design and collection reports are retained as evidence. They may describe earlier plans; the implemented shared-feature contract and current run configurations describe the delivered system. No simulation is a claim that Binance replay reproduces original GMX economics or that a model policy is profitable.
