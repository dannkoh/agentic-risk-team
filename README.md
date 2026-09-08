# Cryptocurrency Agentic Risk Team

A CS8001 coursework project investigating a risk-management subsystem for cryptocurrency perpetual-futures accounts. The proposed system receives exposure changes from an independent trading process, assesses their risk and monitors accepted positions. Alpha generation and profit-taking decisions remain outside its remit.

**Status:** design checkpoint, 8 September 2026. One published account archive has undergone an offline consistency audit. The official archive pilot, training dataset and risk-system evaluation are pending. No performance improvement is claimed.

## Working design

| Component | Responsibility |
|---|---|
| Pre-exposure risk gate | Combine calculated constraints with learned forecasts of position and account risk before an exposure increase. |
| Live risk monitor | Reassess accepted exposure as information arrives and choose permitted risk actions. |
| Reflection memory | Turn completed, traceable risk episodes into compact experience that the monitor can retrieve. |

The model should support several risk quantities and forecast horizons. Their definitions will depend on the observations the data can support. Forecast horizons do not impose a maximum holding period on a trader.

The current monitor proposal uses automatic handling for routine states, an agent for deteriorating states and mandatory handling of hard breaches. Thresholds, reduction sizes and the precise action policy remain open.

## Design and evidence

[Design checkpoint](docs/design.md) records the agreed scope, working proposals, previous audit findings and unresolved decisions. It is the working reference for development. Update it when decisions change rather than maintaining parallel specifications.

## Next work

- [ ] Audit a small overlapping sample of official account-event and market archives, including coverage and download size.
- [ ] Establish reconstructable account state and define decision times, risk targets and valid forecast horizons.
- [ ] Implement reconstruction checks and simple baselines before adding the monitor and reflection experiments.

Implementation and setup instructions: **TODO**. Dataset specification: **TODO after the archive pilot**. Experimental results: **TODO**.

This checkpoint contains documentation only. Add code and tests when there is a working component to maintain. Keep raw archives, credentials and generated outputs outside version control. The Overleaf proposal will be revised after the data-dependent decisions are settled.
