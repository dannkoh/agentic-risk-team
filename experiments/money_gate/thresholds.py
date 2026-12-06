"""Fix every money gate's eight thresholds from July to September 2024 decisions only, before any replay.

For each score, the weighted quantile (weights w, each trader at most ten episodes) of the score at full size on the
training-quarter decision rows (liquidation_hazard/work/rows_train.parquet) at 1 - q, so that a share q of those
decisions would be cut at full size, for the midterm's eight cut levels. Also checks that the fast scorer reproduces
HazardModel.predict on the scoring-quarter rows (no label is read there).

python -B thresholds.py -> work/thresholds.json
"""
import json
import os

import numpy as np
import pandas as pd

import money_lib as ml

pl = ml.pl
from hazard_model import ARITH_RAW, STATE_RAW, TRAIT_RAW, transform   # noqa: E402

CUT_LEVELS = [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]


def wquantile(x, w, q):
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def main():
    os.makedirs(ml.WORK, exist_ok=True)
    hm = pl.pctx().hm
    sc = ml.scorers()
    raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
    out = dict(cut_levels=CUT_LEVELS, source='liquidation_hazard/work/rows_train.parquet (episodes starting 2024-07-01..2024-09-30), weighted by w',
               thresholds={}, checks={})
    for part in ('train', 'test'):
        rows = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_{part}.parquet')
        d = {c: rows[c].to_numpy(float) for c in raw_cols}
        X = pl.fast_transform(d)
        for g in ml.GATES:
            s = sc.fn(g)(X, d)
            if part == 'train':
                assert rows.start_ms.max() < pl.SPLIT
                out['thresholds'][g] = {str(q): wquantile(s, rows.w.to_numpy(), 1 - q) for q in CUT_LEVELS}
            elif g in ml.SHARE_GATES:
                F = transform(rows[raw_cols])[pl.SETS['A+S+T']].to_numpy(float)
                ref = np.clip(sc.share.predict(F), 0.0, 1.0)
                ref = ref * d['leg_share_acct'] if g == 'shareacct' else ref
                out['checks'][g] = float(np.nanmax(np.abs(s - ref)))
            else:
                p = hm.predict(rows[raw_cols], target=ml.TARGET[g], features='A+S+T', model='hgb')
                ref = p * np.maximum(d['coll'], 0.0) if ml.TIMES_COLL[g] else p
                out['checks'][g] = float(np.nanmax(np.abs(s - ref)))
    json.dump(out, open(f'{ml.WORK}/thresholds.json', 'w'), indent=1)
    print('checks (fast scorer minus HazardModel.predict, max abs):', out['checks'])
    for g, v in out['thresholds'].items():
        print(g, {q: round(t, 5) for q, t in v.items()})


if __name__ == '__main__':
    main()
