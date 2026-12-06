"""Verifier: is the CPPI's edge on 'reached the 10% line' a line-dodging effect? Compare arms on the share of episodes
whose max drawdown from the running peak reaches lower thresholds (5, 7, 8, 9, 9.5%), on mean max drawdown and mean
USD-free loss, at matched interference, with trader-bootstrap intervals (200 draws, seed 1, paired, re-interpolated)."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/parts/base/meta-*.parquet'))], ignore_index=True)
key = pd.MultiIndex.from_frame(meta[['account', 'episode']])
pos = pd.Series(np.arange(len(meta)), index=key)
traders, code = np.unique(meta.account, return_inverse=True)
w = np.minimum(1.0, 10 / np.bincount(code))[code]
rng = np.random.default_rng(1)
W = np.vstack([w] + [np.bincount(rng.integers(0, len(traders), len(traders)), minlength=len(traders))[code] * w
                     for _ in range(200)])
S = W.sum(1)
inc, cap = meta.inc_notional.to_numpy(), meta.capital.to_numpy()
WANT = {'stop', 'cppi_g1_T120', 'cppi_g5_T120', 'cppi_g20_T120', 'cppi_g5_T5', 'cppi_g5_T1124', 'cushion_M50_T5', 'size_m1_T5'}
WANT |= {f'const_q{q}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)} | {f'size_m{m:g}' for m in (3, 2, 1.5, 1, 0.5)}
WANT |= {f'cushion_M{M}' for M in (100, 70, 50, 35, 20)}
TH = (0.05, 0.07, 0.08, 0.09, 0.095, 0.0999)
acc = {}
for phase in ('base', 'main', 'random', 'event', 'matched', 'fast_placebo'):
    for p in sorted(glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')):
        d = pd.read_parquet(p, columns=['account', 'episode', 'arm', 'max_drawdown', 'reached', 'ret', 'acted', 'monitor_cut'])
        for arm, g in d.groupby('arm'):
            grp = arm if not arm.startswith('random') else arm.rsplit('_s', 1)[0]
            if not (grp in WANT or grp.startswith('random_g5x')):
                continue
            acc.setdefault((grp, arm), []).append(g)
M = {}
for (grp, arm), parts in acc.items():
    g = pd.concat(parts)
    idx = pos.loc[pd.MultiIndex.from_frame(g[['account', 'episode']])].to_numpy()
    assert len(idx) == len(meta) and len(np.unique(idx)) == len(meta), arm
    g = g.iloc[np.argsort(idx)]
    dd = g.max_drawdown.to_numpy()
    m = {f'dd>={t:g}': W @ (dd >= t).astype(float) / S for t in TH}
    m['reached'] = W @ g.reached.to_numpy(float) / S
    m['mean_dd'] = W @ dd / S
    m['loss'] = W @ np.maximum(-g.ret.to_numpy(), 0) / S
    m['acted'] = W @ g.acted.to_numpy(float) / S
    m['sold_share'] = W @ (g.monitor_cut.to_numpy() / inc) / S
    m['sold_cap'] = W @ (g.monitor_cut.to_numpy() / cap) / S
    M.setdefault(grp, []).append(m)
M = {k: {q: np.mean([v[q] for v in vs], axis=0) for q in vs[0]} for k, vs in M.items()}
OUTS = [f'dd>={t:g}' for t in TH] + ['reached', 'mean_dd', 'loss']
print('Point estimates (trader-capped)')
tab = pd.DataFrame({k: {q: v[q][0] for q in OUTS + ['acted', 'sold_share', 'sold_cap']} for k, v in M.items()}).T
print((tab * pd.Series({c: 100 if c not in ('acted', 'sold_cap') else 1 for c in tab.columns})).round(3).sort_index().to_string())
FAM = {'const': ['stop'] + [f'const_q{q}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)],
       'size': ['stop'] + [f'size_m{m:g}' for m in (3, 2, 1.5, 1, 0.5)],
       'random': ['stop'] + [f'random_g5x{x}' for x in (1, 2, 4, 8)],
       'cushion': ['stop'] + [f'cushion_M{M}' for M in (100, 70, 50, 35, 20)]}
def matched(target, fam, axis, out):
    xs = np.stack([M[f][axis] for f in fam]); ys = np.stack([M[f][out] for f in fam]); x = M[target][axis]
    res = np.empty(len(x))
    for d in range(len(x)):
        o = np.argsort(xs[:, d]);
        res[d] = np.nan if x[d] > xs[o, d][-1] else np.interp(x[d], xs[o, d], ys[o, d])
    diff = M[target][out] - res
    return diff[0], np.nanpercentile(diff[1:], 2.5), np.nanpercentile(diff[1:], 97.5)
rows = []
for target in ('cppi_g5_T120', 'cppi_g1_T120', 'cppi_g20_T120'):
    for fname, fam in FAM.items():
        for axis in ('acted', 'sold_share', 'sold_cap'):
            if fname == 'const' and axis == 'acted':
                continue
            r = dict(target=target, family=fname, axis=axis)
            for out in OUTS:
                p, lo, hi = matched(target, fam, axis, out)
                r[out] = f'{100 * p:+.2f} [{100 * lo:+.2f},{100 * hi:+.2f}]'
            rows.append(r)
res = pd.DataFrame(rows)
pd.set_option('display.width', 400); pd.set_option('display.max_colwidth', 40)
print(res.to_string(index=False))
res.to_csv(f'{HERE}/verify/thresholds_matched.csv', index=False)
tab.to_csv(f'{HERE}/verify/thresholds_points.csv')
# paired, event vs matched fixed cadence and vs 5-minute cushion
for a, b in (('cppi_g5_T5', 'cppi_g5_T1124'), ('cppi_g5_T5', 'cushion_M50_T5'), ('cppi_g5_T120', 'random_g5x1'),
             ('cppi_g5_T120', 'cushion_M50')):
    print(a, '-', b, {o: f'{100*(M[a][o]-M[b][o])[0]:+.2f} [{100*np.percentile((M[a][o]-M[b][o])[1:],2.5):+.2f},{100*np.percentile((M[a][o]-M[b][o])[1:],97.5):+.2f}]' for o in OUTS})
