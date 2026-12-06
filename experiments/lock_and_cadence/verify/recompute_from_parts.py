"""Verifier: recompute headline numbers from parts/ with independent code (not summarize.py).

Usage: python -B verify/recompute_from_parts.py parts
"""
import glob
import sys

import numpy as np
import pandas as pd

parts = sys.argv[1]
cols = ['account', 'episode', 'arm', 'capital', 'reached', 'max_dd', 'stops', 'final_equity', 'exposure',
        'increases', 'cut_orders', 'removed_within', 'monitor_cut', 'increase_notional', 'ends_above0']
d = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(f'{parts}/arms-*.parquet'))])
d = d[~d.arm.str.startswith('base_')]
print('rows', len(d), 'arms', d.arm.nunique())
key = ['account', 'episode']
assert not d.duplicated(key + ['arm']).any()
t = d[d.arm == 'as_traded'].set_index(key)
print('episodes', len(t), 'accounts', t.index.get_level_values(0).nunique())
n = t.groupby(level=0).size()
w = (10 / n).clip(upper=1).reindex(t.index.get_level_values(0)).to_numpy()
t = t.assign(w=w)


def wq(x, w, q):
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return x[o][min(np.searchsorted(c, q), len(x) - 1)]


def stats(arm):
    a = d[d.arm == arm].set_index(key).reindex(t.index)
    assert a['max_dd'].notna().all()
    W = t.w.to_numpy()
    dd = a.max_dd.to_numpy()
    out = dict(reached=np.average(a.reached.astype(float), weights=W),
               depth=np.average(np.maximum(dd - 0.1, 0), weights=W),
               p99=wq(dd, W, 0.99),
               loss=(W * np.maximum(a.capital - a.final_equity, 0)).sum() / 1e6,
               orders_cut=(W * a.cut_orders).sum() / (W * a.increases).sum(),
               exp_removed=1 - (W * a.exposure).sum() / (W * t.exposure).sum(),
               within=(W * a.removed_within).sum() / (W * t.exposure).sum(),
               trim_share=(W * a.monitor_cut).sum() / (W * t.increase_notional).sum(),
               stops=np.average(a.stops, weights=W))
    out['within_share'] = out['within'] / out['exp_removed'] if out['exp_removed'] else np.nan
    return out


rows = {a: stats(a) for a in ['as_traded', 'lock', 'restart', 'cooloff_60', 'cooloff_1440', 'cppi_gm_d5',
                              'cppi_gm_d120', 'cppi_gm_d240', 'cppi_mon_d5', 'cppi_mon_d120', 'cppi_gm_d5_h5',
                              'cppi_gm_d240_h240']}
pd.set_option('display.width', 200)
print(pd.DataFrame(rows).T.to_string(float_format=lambda v: f'{v:.5g}'))
T, L, R = rows['as_traded'], rows['lock'], rows['restart']
for m in ('depth', 'p99', 'loss'):
    print(f'restart keeps share of stop reduction in {m}: {(T[m] - R[m]) / (T[m] - L[m]):.3f}')
reached0 = t.reached.to_numpy(bool)
print('ends above line as traded among reaching:', np.average(t.ends_above0.to_numpy(float)[reached0], weights=t.w.to_numpy()[reached0]))

# paired bootstrap of USD lost, gm_d5 - gm_d120 (independent seed)
acc, code = np.unique(t.index.get_level_values(0), return_inverse=True)
rng = np.random.default_rng(12345)
W = t.w.to_numpy()
def loss_vec(arm):
    a = d[d.arm == arm].set_index(key).reindex(t.index)
    return np.maximum(a.capital - a.final_equity, 0).to_numpy(), (a.final_equity - a.capital).to_numpy()
l5, p5 = loss_vec('cppi_gm_d5'); l120, p120 = loss_vec('cppi_gm_d120'); lL, pL = loss_vec('lock'); lR, pR = loss_vec('restart')
diffs = []
for _ in range(200):
    c = np.bincount(rng.integers(0, len(acc), len(acc)), minlength=len(acc))[code] * W
    diffs.append([c @ (l5 - l120) / 1e6, c @ (p5 - p120) / 1e6, c @ (lR - lL) / 1e6])
diffs = np.array(diffs)
print('point d5-d120 loss', W @ (l5 - l120) / 1e6, 'pnl', W @ (p5 - p120) / 1e6, 'restart-lock loss', W @ (lR - lL) / 1e6)
print('CI (seed 12345):', np.percentile(diffs, [2.5, 97.5], axis=0).round(2))
