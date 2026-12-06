"""Verifier: weighted summaries of the independent recomputation and its comparison with the builder's numbers."""
import glob
import numpy as np
import pandas as pd
from scipy.stats import rankdata, spearmanr

V = 'verify/work'
ind = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{V}/indep-*.parquet'))], ignore_index=True)
il = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{V}/indeplegs-*.parquet'))], ignore_index=True)
ind['w'] = np.minimum(1.0, 10 / ind.groupby('account').account.transform('size'))
w = ind.w.to_numpy()
print('episodes', len(ind), 'traders', ind.account.nunique())


def wq(v, w, q):
    o = np.argsort(v); c = np.cumsum(w[o]) / w.sum(); return float(v[o][min(np.searchsorted(c, q), len(v) - 1)])


def wspear(x, y, w):
    rx, ry = rankdata(x), rankdata(y)
    mx, my = np.average(rx, weights=w), np.average(ry, weights=w)
    return np.average((rx - mx) * (ry - my), weights=w) / np.sqrt(np.average((rx - mx) ** 2, weights=w) * np.average((ry - my) ** 2, weights=w))


dd = ind.max_dd.to_numpy()
print('SANITY as traded: reached %.4f depth %.4f p99 %.4f' % (np.average(ind.reached, weights=w), np.average(np.maximum(dd - .1, 0), weights=w), wq(dd, w, .99)))
sd = ind.stop_dd.to_numpy()
print('SANITY stop: reached %.4f depth %.4f p99 %.4f orders cut %.4f' % (np.average(ind.stop_reached, weights=w), np.average(np.maximum(sd - .1, 0), weights=w), wq(sd, w, .99), w @ ind.cut / (w @ ind.inc)))
D, IN, LOSS = ind.destroyed_at.to_numpy(), ind.posted.to_numpy(), ind.loss_decl.to_numpy()
print('posted (M) %.1f  destroyed as traded (M) %.1f  declared loss (M) %.1f  ratio %.3f' % (w @ IN / 1e6, w @ D / 1e6, w @ LOSS / 1e6, (w @ D) / (w @ LOSS)))
share = np.where(IN > 0, D / np.where(IN > 0, IN, 1), 0.0)
share = np.minimum(share, 1.0)
print('Spearman share vs declared dd: weighted-rank %.3f, unweighted scipy %.3f' % (wspear(share, dd, w), spearmanr(share, dd).correlation))
liq = ind.n_liq.to_numpy() > 0
print('  within liquidated episodes %.3f' % wspear(share[liq], dd[liq], w[liq]))
print('Spearman USD destroyed vs declared loss %.3f' % wspear(D, LOSS, w))
reached = ind.reached.to_numpy()
g = liq & ~reached
print('liquidated never reached: episodes %.4f, mean share destroyed %.3f, median %.3f, share of destroyed USD %.3f, median declared dd %.4f' % (
    np.average(g, weights=w), np.average(share[g], weights=w[g]), wq(share[g], w[g], .5), (w * g) @ D / (w @ D), wq(dd[g], w[g], .5)))
print('destroyed USD in never-reached episodes %.3f' % ((w * ~reached) @ D / (w @ D)))
Ds = ind.destroyed_stop.to_numpy()
nl = ind.n_liq.to_numpy().astype(float)
print('DECLARED STOP: destroyed remaining %.3f (%.1f M); liquidations avoided strict %.3f, engine-minute %.3f; orders cut %.3f' % (
    (w @ Ds) / (w @ D), w @ Ds / 1e6, (w @ ind.liq_avoided_strict) / (w @ nl), (w @ ind.liq_avoided_engine) / (w @ nl), w @ ind.cut / (w @ ind.inc)))

# comparison with the builder
st = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob('work/static-*.parquet'))], ignore_index=True)
legs = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob('work/legs-*.parquet'))], ignore_index=True)
m = ind.merge(st[['account', 'episode', 'rec_destroyed', 'rec_in_usd']], on=['account', 'episode'])
print('builder (same weights): destroyed %.2f M, posted %.2f M' % (m.w @ m.rec_destroyed / 1e6, m.w @ m.rec_in_usd / 1e6))
lw = legs.merge(ind[['account', 'episode', 'w']], on=['account', 'episode']).merge(il, on=['account', 'episode', 'leg_id'], how='left')
lw = lw[~lw.carry_in]
rec = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'item', 'leg_id', 'kind', 'pre_size', 'pre_coll', 'under']) for p in sorted(glob.glob('work/records-*.parquet'))], ignore_index=True)
first = rec.sort_values(['account', 'episode', 'item']).groupby(['account', 'episode', 'leg_id'], sort=False).head(1)
hid = first[(first.kind == 'increase') & ((first.pre_size > 1e-6) | (first.pre_coll > 1e-6))][['account', 'episode', 'leg_id']].assign(hidden=True)
under = rec.groupby(['account', 'episode', 'leg_id']).under.first().rename('under').reset_index()
lw = lw.merge(hid, on=['account', 'episode', 'leg_id'], how='left')
lw['hidden'] = lw.hidden.notna()
for name, mask in [('all legs', np.ones(len(lw), bool)), ('hidden carry-in legs', lw.hidden.to_numpy()), ('other legs', ~lw.hidden.to_numpy()),
                   ('other, stable collateral', (~lw.hidden & (lw.under == 'USD')).to_numpy()), ('other, non-stable', (~lw.hidden & (lw.under != 'USD')).to_numpy())]:
    x = lw[mask]
    print('%-26s legs %6d  builder %.2f M  mine %.2f M  (weighted)  legs within 1%%/$1: %.3f' % (
        name, len(x), x.w @ x.destroyed / 1e6, x.w @ x.destroyed_mine / 1e6,
        np.mean(np.abs(x.destroyed - x.destroyed_mine) <= np.maximum(0.01 * np.maximum(x.destroyed, x.destroyed_mine), 1.0))))
x = lw[lw.hidden]
print('hidden carry-in legs: episodes', x[['account', 'episode']].drop_duplicates().shape[0], ' liquidated', int(x.liquidated.sum()))
