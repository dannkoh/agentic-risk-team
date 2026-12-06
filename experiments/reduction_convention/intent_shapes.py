"""What do recorded partial decreases look like: percentage-shaped (the trader thinks in fractions of the position)
or round-dollar-shaped (the trader thinks in USD)? A hint, not proof, of which convention matches intent.

For every development partial decrease (kind 'decrease', full_close False):
  pct_button   recorded fraction within 1e-6 (absolute) of 0.25, 0.5 or 0.75 (GMX's close-position percentage buttons)
  pct_round    recorded fraction within 1e-6 of a whole percent (k/100)
  usd_round    delta_size_raw is a whole number of dollars ($1 granularity) and at least $10
  usd_round10  a whole multiple of $10 and at least $10
  both / neither  pct_round and usd_round together / neither of them
Counted overall and by order type (V2: 4 market, 5 limit/take-profit, 6 stop-loss; V1 has none), unweighted and
with the trader cap (min(1, 10/n) on the episode, n = trader's development episodes).

Usage: python -B intent_shapes.py EPISODES_DIR OUT_DIR
"""
import glob, json, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd

USD = 10 ** 30


def _shard(path):
    out = []
    for e in pickle.load(open(path, 'rb')):
        for r in e['items']:
            if r['kind'] != 'decrease' or r.get('full_close') or not r['fill_eligible']:
                continue
            num, den, delta = int(r['fraction_numerator_raw']), int(r['fraction_denominator_raw']), int(r['delta_size_raw'])
            f = num / den
            out.append(dict(account=e['account'], episode=e['episode'], order_type=str(r.get('source_order_type')),
                            protocol=r['protocol'], fraction=f, usd=delta / USD,
                            pct_button=min(abs(f - x) for x in (0.25, 0.5, 0.75)) < 1e-6,
                            pct_round=abs(f * 100 - round(f * 100)) < 1e-4,
                            usd_round=(delta % USD == 0) and delta >= 10 * USD,
                            usd_round10=(delta % (10 * USD) == 0) and delta >= 10 * USD))
    return out


if __name__ == '__main__':
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))
    with ProcessPoolExecutor(2) as pool:
        d = pd.DataFrame([r for part in pool.map(_shard, paths) for r in part])
    flags = pd.read_parquet(sys.argv[2] + '/episode_flags.parquet')
    n = flags.groupby('account').size()
    d['w'] = np.minimum(1.0, 10 / d.account.map(n))
    d['both'] = d.pct_round & d.usd_round
    d['neither'] = ~d.pct_round & ~d.usd_round
    cols = ['pct_button', 'pct_round', 'usd_round', 'usd_round10', 'both', 'neither']
    res = {}
    for name, g in [('all', d)] + [(f'order_type={k}', g) for k, g in d.groupby('order_type')]:
        res[name] = dict(orders=int(len(g)), **{c: float(g[c].mean()) for c in cols},
                         **{f'{c}_w': float(np.average(g[c], weights=g.w)) for c in cols},
                         fraction_median=float(g.fraction.median()))
    json.dump(res, open(sys.argv[2] + '/intent_shapes.json', 'w'), indent=1)
    print(pd.DataFrame(res).T.round(3).to_string())
