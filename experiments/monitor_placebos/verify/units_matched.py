"""Verifier: matched-interference deltas (monitor minus family, pp, trader bootstrap 200 draws seed 1) on extra
interference units: pooled share of increase notional, pooled capital units, capital units winsorised at 5x; and on
outcomes reached and max drawdown >= 9%."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/parts/base/meta-*.parquet'))], ignore_index=True)
pos = pd.Series(np.arange(len(meta)), index=pd.MultiIndex.from_frame(meta[['account', 'episode']]))
traders, code = np.unique(meta.account, return_inverse=True)
w = np.minimum(1.0, 10 / np.bincount(code))[code]
rng = np.random.default_rng(1)
W = np.vstack([w] + [np.bincount(rng.integers(0, len(traders), len(traders)), minlength=len(traders))[code] * w for _ in range(200)])
S = W.sum(1); inc, cap = meta.inc_notional.to_numpy(), meta.capital.to_numpy()
FAM = {'const': ['stop'] + [f'const_q{q}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)],
       'size': ['stop'] + [f'size_m{m:g}' for m in (3, 2, 1.5, 1, 0.5)],
       'random': ['stop'] + [f'random_g5x{x}' for x in (1, 2, 4, 8)],
       'cushion': ['stop'] + [f'cushion_M{M}' for M in (100, 70, 50, 35, 20)]}
TARGETS = ['cppi_g1_T120', 'cppi_g5_T120', 'cppi_g20_T120']
WANT = set(sum(FAM.values(), [])) | set(TARGETS)
acc = {}
for phase in ('base', 'main', 'random'):
    for p in sorted(glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')):
        d = pd.read_parquet(p, columns=['account', 'episode', 'arm', 'max_drawdown', 'reached', 'acted', 'monitor_cut'])
        for a, g in d.groupby('arm'):
            grp = a.rsplit('_s', 1)[0] if a.startswith('random') else a
            if grp in WANT:
                acc.setdefault((grp, a), []).append(g)
M = {}
for (grp, a), parts in acc.items():
    g = pd.concat(parts); idx = pos.loc[pd.MultiIndex.from_frame(g[['account', 'episode']])].to_numpy(); g = g.iloc[np.argsort(idx)]
    cut = g.monitor_cut.to_numpy()
    m = dict(reached=W @ g.reached.to_numpy(float) / S, dd9=W @ (g.max_drawdown.to_numpy() >= 0.09) / S,
             acted=W @ g.acted.to_numpy(float) / S, share_mean=W @ (cut / inc) / S, share_pool=(W @ cut) / (W @ inc),
             cap_mean=W @ (cut / cap) / S, cap_pool=(W @ cut) / (W @ cap), cap_w5=W @ np.minimum(cut / cap, 5) / S)
    M.setdefault(grp, []).append(m)
M = {k: {q: np.mean([v[q] for v in vs], axis=0) for q in vs[0]} for k, vs in M.items()}
def matched(t, fam, ax, out):
    xs = np.stack([M[f][ax] for f in fam]); ys = np.stack([M[f][out] for f in fam]); x = M[t][ax]; r = np.empty(len(x))
    for d in range(len(x)):
        o = np.argsort(xs[:, d]); r[d] = np.nan if x[d] > xs[o, d][-1] else np.interp(x[d], xs[o, d], ys[o, d])
    diff = M[t][out] - r
    if np.isnan(diff[0]): return 'beyond'
    return f'{100 * diff[0]:+.2f} [{100 * np.nanpercentile(diff[1:], 2.5):+.2f},{100 * np.nanpercentile(diff[1:], 97.5):+.2f}]'
AX = ['acted', 'share_mean', 'share_pool', 'cap_mean', 'cap_pool', 'cap_w5']
print('monitor values:', {t: {a: round(float(M[t][a][0]), 4) for a in AX} for t in TARGETS})
rows = []
for t in TARGETS:
    for fn, fam in FAM.items():
        for out in ('reached', 'dd9'):
            rows.append(dict(target=t, family=fn, outcome=out, **{a: ('n/a' if (fn == 'const' and a == 'acted') else matched(t, fam, a, out)) for a in AX}))
res = pd.DataFrame(rows); pd.set_option('display.width', 300)
print(res.to_string(index=False)); res.to_csv(f'{HERE}/verify/units_matched.csv', index=False)
