# Cryptocurrency Agentic Risk Team

A CS8001 coursework project on risk management for cryptocurrency perpetual-futures accounts. Proposed exposure changes come from an external trading process. The risk team assesses both position and account risk.

## Status

Design stage. A published account export has undergone a consistency audit. Official archive collection, model development and evaluation are pending.

## Components

| Component | Role |
|---|---|
| Pre-exposure gate | Combine calculated limits with learned risk forecasts before accepting additional exposure. |
| Live monitor | Reassess open positions and choose permitted risk actions. |
| Reflection memory | Store reviewed outcomes for retrieval during later monitoring decisions. |

The [design note](docs/design.md) records the working architecture, audit findings and unresolved choices.

## Next step

Inspect a small overlapping sample of account events and market history from the official archives. Use the findings to define the dataset and prediction targets.

## Development

Setup: TODO. Implementation: TODO. Results: TODO.

Keep raw data, credentials and generated outputs outside version control.
