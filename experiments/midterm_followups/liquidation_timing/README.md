# When liquidations happen, and whether surviving the first day makes a position safe

Scoring quarter (episodes that start and end in October to December 2024), as traded, with the simulator's liquidations
(`liquidation_policy/work/probe-*.parquet`) and the trader's recorded closes (`real_collateral/work/records-*.parquet`),
both copied from experiments/. Each trader counts as at most ten episodes.
Only first lifetimes of each leg are used (life 0, all but a handful).

    python -I liq_timing.py <dir holding probe/>       -> liq_timing.txt
    python -I survive.py <dir holding probe/ and records/>  -> survive.txt, survive.csv

Exposure ends at the simulated liquidation or the trader's first recorded full close. "Hazard per 24h held" is
liquidations in the next 24 hours per position-day held in that window.
