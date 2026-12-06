"""Verifier: own trader bootstrap (different seed, 200 draws, resampling whole traders) for the headline paired
differences against b, and an own within-trader random-blocking control for the 7-day cool-off (50 seeds)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np
import pandas as pd

HERE = REPO_ROOT + '/experiments/wallet_chain'
DAY = 86_400_000
raw = pd.read_parquet(f'{HERE}/episode_arms.parquet')


def arm(name):
    d = raw[raw.arm == name].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    d['loss'] = (-d['pnl']).clip(lower=0)
    return d


b, c = arm('stop'), arm('cap_loss')
traders = np.sort(b.trader.unique())
tix = np.searchsorted(traders, b.trader.to_numpy())
T = len(traders)
med = b.groupby('trader').recorded_capital.median().to_numpy()
blow = (b.reached | (b.liquidations > 0)).to_numpy()
start, end = b.start_ms.to_numpy(), b.end_ms.to_numpy()


def per_trader(loss):
    return np.bincount(tix, loss, T)


def cool(h):
    blk = np.zeros(len(b), bool)
    for idx in b.groupby('trader').indices.values():
        trig = None
        for i in idx:
            if trig is not None and start[i] - trig <= h * 3_600_000:
                blk[i] = True
            elif blow[i]:
                trig = end[i]
    return blk


Lb = b.loss.to_numpy()
blk7 = cool(168)
tot = {'b': per_trader(Lb), 'c': per_trader(c.loss.to_numpy()), 'd7': per_trader(np.where(blk7, 0, Lb))}


def wcvar(x, wts, alpha=0.05):
    o = np.argsort(-x)
    xs, ws = x[o], wts[o]
    tail = alpha * ws.sum()
    before = np.cumsum(ws) - ws
    inc = np.clip(tail - before, 0, ws)
    return (inc * xs).sum() / tail


rng = np.random.default_rng(777)
D = {k: [] for k in ('c_u', 'c_usd', 'd7_u', 'd7_usd')}
for _ in range(200):
    wts = np.bincount(rng.integers(0, T, T), minlength=T).astype(float)
    for arm_, key in (('c', 'c'), ('d7', 'd7')):
        D[f'{key}_u'].append(wcvar(tot[arm_] / med, wts) - wcvar(tot['b'] / med, wts))
        D[f'{key}_usd'].append(wcvar(tot[arm_], wts) - wcvar(tot['b'], wts))
for k, v in D.items():
    print(k, 'delta CVaR95 95%% CI [%.4g, %.4g]' % tuple(np.percentile(v, [2.5, 97.5])))

# within-trader random blocking matched to the 7-day cool-off
first = ~b.trader.duplicated().to_numpy()
elig = {t: np.flatnonzero((tix == t) & ~first) for t in range(T)}
k = np.bincount(tix[blk7], minlength=T)
ones = np.ones(T)
cv_u, cv_usd = [], []
for s in range(50):
    r = np.random.default_rng(1000 + s)
    blk = np.zeros(len(b), bool)
    for t in np.flatnonzero(k):
        blk[r.choice(elig[t], k[t], replace=False)] = True
    x = per_trader(np.where(blk, 0, Lb))
    cv_u.append(wcvar(x / med, ones))
    cv_usd.append(wcvar(x, ones))
bu, busd = wcvar(tot['b'] / med, ones), wcvar(tot['b'], ones)
print('d7 rule - b: units %.4f USD %.0f' % (wcvar(tot['d7'] / med, ones) - bu, wcvar(tot['d7'], ones) - busd))
print('within-trader chance - b (own 50 seeds): units %.4f USD %.0f' % (np.mean(cv_u) - bu, np.mean(cv_usd) - busd))
