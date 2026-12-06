"""Summarise the verifier's notional_reject probe against fraction (trader-capped; 200-draw trader bootstrap, seed 0).
Usage: python -B reject_summary.py ROWS reject_rows.parquet"""
import sys, numpy as np, pandas as pd
ARMS = ['as_traded', 'stop', 'first_book', 'no_loss_adds', 'gross_1x', 'stop+gross_1x', 'lock_2%',
        'stop+cppi_gate+monitor γ=5%', 'stop+cppi_gate+monitor γ=1%']
f = pd.read_parquet(sys.argv[1]); f = f[f.convention == 'fraction']
r = pd.read_parquet(sys.argv[2])
d = pd.concat([f[r.columns.drop('rejected')], r.drop(columns='rejected')])
base = d[(d.convention == 'fraction') & (d.policy == 'as_traded')].sort_values(['account', 'episode'])
idx = pd.MultiIndex.from_frame(base[['account', 'episode']])
acc, code = np.unique(base.account.to_numpy(), return_inverse=True)
w = np.minimum(1.0, 10 / np.bincount(code))[code]
rng = np.random.default_rng(0); T = len(acc)
W = np.vstack([w] + [np.bincount(rng.integers(0, T, T), minlength=T)[code] * w for _ in range(200)])
def q(x, W, p):
    o = np.argsort(x, kind='stable'); c = np.cumsum(W[:, o], 1); c /= c[:, -1:]
    return x[o][np.minimum((c < p).sum(1), len(x) - 1)]
G = {k: g.set_index(['account', 'episode']).loc[idx] for k, g in d.groupby(['convention', 'policy'])}
def met(c, p):
    g, b = G[(c, p)], G[(c, 'as_traded')]; s = W.sum(1); dd = g.max_drawdown.to_numpy()
    return dict(reached=W @ g.reached.astype(float).to_numpy() / s, depth=W @ np.maximum(dd - .1, 0) / s,
                p90=q(dd, W, .9), p99=q(dd, W, .99), usd=W @ g.loss_usd.to_numpy() / 1e6,
                cut=(W @ g.cut_orders.to_numpy()) / (W @ g.increases.to_numpy()),
                expo=1 - (W @ g.exposure.to_numpy()) / (W @ b.exposure.to_numpy()), ret=W @ g.ret.to_numpy() / s)
M = {(c, p): met(c, p) for c in ('fraction', 'notional_reject') for p in ARMS}
sc = dict(reached=100, depth=100, p90=100, p99=100, usd=1, cut=100, expo=100, ret=100)
fmt = lambda v, k, dg=2: f"{sc[k]*v[0]:+.{dg}f} [{sc[k]*np.percentile(v[1:], 2.5):+.{dg}f}, {sc[k]*np.percentile(v[1:], 97.5):+.{dg}f}]"
print('| Arm | reached (reject) | Δ reached | Δ depth | Δ p90 | Δ p99 | Δ USD lost ($M) | Δ orders cut | Δ exposure removed | Δ mean return |')
print('|---|---|---|---|---|---|---|---|---|---|')
for p in ARMS:
    a, b = M[('notional_reject', p)], M[('fraction', p)]
    print(f"| {p} | {100*a['reached'][0]:.2f}% | " + ' | '.join(fmt(a[k] - b[k], k, 3 if k in ('depth', 'ret') else 2) for k in sc) + ' |')
print()
comps = [('first_book - as_traded', 'first_book', 'as_traded'), ('gross_1x - lock_2%', 'gross_1x', 'lock_2%'),
         ('stop+gross_1x - stop', 'stop+gross_1x', 'stop'), ('cppi5 - stop+gross_1x', 'stop+cppi_gate+monitor γ=5%', 'stop+gross_1x'),
         ('cppi1 - stop+gross_1x', 'stop+cppi_gate+monitor γ=1%', 'stop+gross_1x'), ('stop+gross_1x - lock_2%', 'stop+gross_1x', 'lock_2%')]
print('| Comparison | metric | fraction | notional_reject |'); print('|---|---|---|---|')
for lab, A, B in comps:
    for k in ('reached', 'cut', 'p99'):
        print(f"| {lab} | {k} | " + ' | '.join(fmt(M[(c, A)][k] - M[(c, B)][k], k) for c in ('fraction', 'notional_reject')) + ' |')
sh = {c: 1 - M[(c, 'first_book')]['reached'] / M[(c, 'as_traded')]['reached'] for c in ('fraction', 'notional_reject')}
print('first_book share of reaches removed', {c: round(100 * v[0], 1) for c, v in sh.items()})
for k in ('reached', 'depth', 'p90', 'p99', 'usd', 'cut'):
    ranks = {c: [p for p in sorted(ARMS, key=lambda p: M[(c, p)][k][0])] for c in ('fraction', 'notional_reject')}
    print(k, 'ranking identical' if ranks['fraction'] == ranks['notional_reject'] else f"DIFFERS: {ranks}")
