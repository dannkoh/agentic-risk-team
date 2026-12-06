"""Random-trim placebo specification, matched to the CPPI gamma=5% monitor at 120-minute reviews (phase 'base').

rate: the monitor's acted reviews over its reviews of a held book, each episode weighted by the trader cap
      (weighted so that the placebo's acted reviews per episode match in the trader-capped summaries);
      the unweighted pooled rate is recorded for reference.
sizes: the distribution of the kept tenth (0.0 .. 0.9) over the monitor's acted reviews, trader-cap weighted.
Scaled placebos (x2, x4, x8) keep the size distribution and multiply the rate, to trace a random-trim frontier.
"""
import glob, json, os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
d = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/shard-*.parquet')], ignore_index=True)
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
n = meta.groupby('account').size()
spec = {}
for g in (1, 5, 20):
    x = d[d.arm == f'cppi_g{g}_T120']
    w = np.minimum(1.0, 10 / x['account'].map(n).to_numpy())
    k = x[[f'k{j}' for j in range(10)]].to_numpy(float)
    rate_w = float((w * x['acted']).sum() / (w * x['reviews']).sum())
    rate_u = float(x['acted'].sum() / x['reviews'].sum())
    probs_w = (w[:, None] * k).sum(axis=0); probs_w /= probs_w.sum()
    probs_u = k.sum(axis=0) / k.sum()
    spec[f'cppi_g{g}'] = dict(rate_weighted=rate_w, rate_pooled=rate_u, probabilities_weighted=probs_w.tolist(),
                              probabilities_pooled=probs_u.tolist(),
                              acted_per_episode_weighted=float(np.average(x['acted'], weights=w)))
base = spec['cppi_g5']
values = [round(0.1 * j, 1) for j in range(10)]
match = {f'g5x{s:g}': dict(rate=min(1.0, s * base['rate_weighted']), values=values,
                           probabilities=base['probabilities_weighted'], minutes=120) for s in (1, 2, 4, 8)}
match['_observed'] = spec
json.dump(match, open(f'{HERE}/match.json', 'w'), indent=1)
print(json.dumps(spec, indent=1))
