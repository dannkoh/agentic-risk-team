"""History rates shrunk towards the pooled rate (Table 8, task 1).

The trader history (T inputs) holds three rates computed from the trader's own earlier episodes: the share liquidated
(t_share_liq), the share that lost at least half their collateral (t_share_half) and the share of adds made while
losing (t_share_adds_losing). With few earlier episodes they are noisy, and with none they are missing. Shrinking
replaces each rate by

    (k + m * pooled) / (n + m)

where k / n are the trader's own counts (build_rows.py: t_k_liq / t_n_prev, t_k_half / t_n_prev,
t_k_adds_losing / t_n_adds) and pooled is the rate over every trader's episodes that ended by the episode's start
(t_pool_*), so only information available at the decision is used. m = 0 leaves the midterm's raw rates (missing with
no history); m > 0 gives a trader with no history the pooled rate. m is chosen on the first half of 2024 (fit8.py).
"""
import numpy as np

RATES = [('t_share_liq', 't_k_liq', 't_n_prev', 't_pool_liq'),
         ('t_share_half', 't_k_half', 't_n_prev', 't_pool_half'),
         ('t_share_adds_losing', 't_k_adds_losing', 't_n_adds', 't_pool_adds_losing')]
M_GRID = [0, 2, 5, 20]
NEEDED = sorted({c for r in RATES for c in r[1:]})


def apply(df, m):
    """Return a copy of df (rows or episode traits) with the three rates shrunk with pseudo-count m."""
    out = df.copy()
    if not m:
        return out
    for rate, k, n, pool in RATES:
        kk, nn, pp = (out[c].to_numpy(float) for c in (k, n, pool))
        pp = np.where(np.isfinite(pp), pp, 0.0)
        out[rate] = (np.nan_to_num(kk) + m * pp) / (np.nan_to_num(nn) + m)
    return out
