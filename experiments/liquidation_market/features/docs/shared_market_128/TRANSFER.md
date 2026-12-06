# Prepared BTC/ETH market features

Code: https://github.com/dannkoh/agentic-risk-team/tree/40a75d6aa9d58bcbb72097e84b965c1450d6018e

- Native store: manifest.json, BTCUSDT/, ETHUSDT/, ETH_BTC/.
- Training matrices: minute_aligned/BTCUSDT-features.parquet and ETHUSDT-features.parquet.
- Exactly128 numeric columns plus timestamp_ms; feature_columns.json defines order.
- Matching *-missing.parquet files explain unavailable values. Do not zero-fill them.
- Values use completed Binance USD-M perpetual observations, with longer indicators retained at their real intervals.
- Earliest source rows have warm-up gaps. All128 fields are available at the three tested evaluation starts.
- Existing ML815 feature names/formulas differ; use the included catalogue to update column mappings.

Run `sha256sum -c checksums.sha256` from this directory on CIAI.
The corresponding repository instructions are docs/shared-market-features.md.
Reading or exporting these files does not require the original Mac paths in provenance.
Rebuilding indicators requires the canonical source candles, funding and manifest, retained separately on the Mac.
This package contains market features, not account histories, raw archives, model credentials or complete replay inputs.
