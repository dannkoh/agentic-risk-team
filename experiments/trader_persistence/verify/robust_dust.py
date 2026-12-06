"""Verifier robustness: drop 'dust' episodes (peak position <= $10; their reach and GMX-liquidation rates are ~0)
from the units of analysis. History features are unchanged (dust episodes stay in the trader's past).

P1:  pairs where neither episode is dust; geometric-mean collateral next/prev by previous-return bucket and the
     step-adjusted WLS (triplets with no dust episode), as in p1_escalation.py / p1b_reaction.py.
P2:  single-decision sample without dust episodes and without episodes whose previous episode is dust; MH RD with
     the builder's own mh() and cells().
P2b: permutation null on the same sample (dust episodes removed from each trader's sequence, so 'previous' is the
     previous non-dust episode in both the observed and the shuffled orders).
Usage: python -B verify/robust_dust.py DATA_DIR OUT_DIR
"""
import sys

sys.path.insert(0, '.')
import numpy as np
import pandas as pd

from common import boot_counts, cap_weights, ci, trader_codes

D, OUT = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], D, OUT]
import p2_matched as P2  # noqa: E402  (module-level code only reads the panel)
from p1_escalation import BUCKETS, LABELS, REF  # noqa: E402

d = pd.read_parquet(f'{D}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)
dust = (d.peak_book_usd <= 10).to_numpy()
lines = []

# ---------- P1 ----------
g = d.groupby('trader')
for c in ('first_collateral', 'median_leverage', 'peak_book_usd'):
    d[f's1_{c}'] = g[c].shift(1)
    d[f's2_{c}'] = g[c].shift(2)
p = d[d.consecutive & (d.peak_book_usd > 10) & (d.prev_peak_book_usd > 10)].copy()
p['lr'] = np.log(p.first_collateral / p.prev_first_collateral)
p['b'] = pd.cut(p.prev_ret, BUCKETS, labels=LABELS, right=False).astype(str)
p['w'] = cap_weights(p.trader)
code, nt = trader_codes(p.trader)
K = boot_counts(nt, seed=3)
lines.append(f'P1 non-dust pairs: {len(p):,} ({p.trader.nunique():,} traders)')
ref = p.b == REF
for lab in LABELS:
    m = (p.b == lab).to_numpy()
    gm = np.exp(np.average(p.lr[m], weights=p.w[m]))
    dr = np.array([np.average(p.lr[m], weights=(K[i, code] * p.w)[m]) for i in range(len(K))])
    rr = np.array([np.average(p.lr[ref], weights=(K[i, code] * p.w)[ref]) for i in range(len(K))])
    vs = gm / np.exp(np.average(p.lr[ref], weights=p.w[ref]))
    lo, hi = np.exp(ci(dr))
    lo2, hi2 = np.exp(ci(dr - rr))
    lines.append(f'  {lab:>10}: pairs {m.sum():5d}  collateral next/prev {gm:.2f} [{lo:.2f}, {hi:.2f}]  vs ref {vs:.2f} [{lo2:.2f}, {hi2:.2f}]')

tri = d[d.consecutive & d.s2_first_collateral.notna() & (d.peak_book_usd > 10) & (d.s1_peak_book_usd > 10)
        & (d.s2_peak_book_usd > 10)].copy()
tri['b'] = pd.cut(tri.prev_ret, BUCKETS, labels=LABELS, right=False).astype(str)
for metric, c in (('collateral', 'first_collateral'), ('leverage', 'median_leverage')):
    y = np.log(tri[c] / tri[f's1_{c}']).to_numpy(float)
    step = np.log(tri[f's1_{c}'] / tri[f's2_{c}']).to_numpy(float)
    ok = np.isfinite(y) & np.isfinite(step)
    t, y, step = tri[ok], y[ok], step[ok]
    w = cap_weights(t.trader)
    code3, nt3 = trader_codes(t.trader)
    K3 = boot_counts(nt3, seed=7)
    edges = np.unique(np.quantile(step, np.linspace(0, 1, 11)))
    sb = np.clip(np.searchsorted(edges, step, side='right') - 1, 0, len(edges) - 2)
    S = np.eye(len(edges) - 1)[sb][:, 1:]
    groups = [x for x in LABELS if x != REF]
    G = np.column_stack([(t.b == x).to_numpy(float) for x in groups])
    X = np.hstack([np.ones((len(t), 1)), G, S])

    def wls(ww):
        sw = np.sqrt(ww)
        return np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)[0][1:1 + len(groups)]
    b = wls(w)
    bd = np.array([wls(w * K3[i, code3]) for i in range(len(K3))])
    lines.append(f'P1b non-dust triplets ({metric}, step-adjusted, vs {REF}): {len(t):,}')
    for j, x in enumerate(groups):
        lo, hi = np.exp(ci(bd[:, j]))
        lines.append(f'  {x:>10}: n {int((t.b == x).sum()):5d}  {np.exp(b[j]):.2f} [{lo:.2f}, {hi:.2f}]')

# ---------- P2 ----------
s = P2.base[P2.base.has_prev & (P2.base.peak_book_usd > 10) & (P2.base.prev_peak_book_usd > 10)].reset_index(drop=True)
code, nt = trader_codes(s.trader)
counts = boot_counts(nt, seed=11)
cell = P2.cells(s)
lines.append(f'P2 non-dust single-decision sample with a non-dust previous episode: {len(s):,} episodes, {s.trader.nunique():,} traders')
rows = []
for ex in ('bad', 'reach_prev', 'liq_prev'):
    for oc in ('reached', 'liq'):
        r = P2.analyse(s, ex, oc, cell, 'non-dust', counts, code)
        rows.append(r)
        lines.append(f'  {ex:>10} -> {oc:<8}: exposed/controls in cells {r["exposed_in_cells"]}/{r["controls_in_cells"]}  '
                     f'MH {100 * r["mh_rate_exposed"]:.1f}% vs {100 * r["mh_rate_control"]:.1f}%  RD {100 * r["mh_rd"]:+.1f} '
                     f'[{100 * r["mh_rd_ci"][0]:+.1f}, {100 * r["mh_rd_ci"][1]:+.1f}]  RR {r["mh_rr"]:.2f} '
                     f'[{r["mh_rr_ci"][0]:.2f}, {r["mh_rr_ci"][1]:.2f}]')

# ---------- P2b on non-dust sequences ----------
e = d[~dust].reset_index(drop=True)
flags = dict(bad=(e.reached | e.liq).to_numpy(), reach_prev=e.reached.to_numpy(), liq_prev=e.liq.to_numpy())
elig = ((e.decisions == 1) & (e.first_dec_pairs == 1) & ~e.adds_existing).to_numpy()
ss = e[elig].reset_index(drop=True)
s_idx = np.flatnonzero(elig)
cell = P2.cells(ss)
Y = dict(reached=ss.reached.to_numpy(float), liq=ss.liq.to_numpy(float))
trader = e.trader.to_numpy()


def stats(order):
    pos = np.empty(len(order), int)
    pos[order] = np.arange(len(order))
    tr = trader[order]
    has = np.r_[False, tr[1:] == tr[:-1]][pos][s_idx]
    sub = np.flatnonzero(has)
    w = cap_weights(ss.trader.to_numpy()[sub])
    cl = pd.factorize(cell[sub])[0]
    res = {}
    for ex, f in flags.items():
        fo = f[order]
        prev = (np.r_[False, fo[:-1]] & np.r_[False, tr[1:] == tr[:-1]])[pos][s_idx][sub].astype(float)
        for oc in Y:
            res[(ex, oc)] = P2.mh(Y[oc][sub], prev, cl, w)[0][0]
    return res


obs = stats(np.arange(len(e)))
rng = np.random.default_rng(29)
null = [stats(np.lexsort((rng.random(len(e)), trader))) for _ in range(200)]
lines.append('P2b on non-dust sequences (previous = previous non-dust episode): observed MH RD, null mean, order-dependent, p')
for k, v in obs.items():
    z = np.array([n[k] for n in null])
    pv = (1 + np.sum(np.abs(z - z.mean()) >= abs(v - z.mean()))) / (1 + len(z))
    lines.append(f'  {k[0]:>10} -> {k[1]:<8}: {100 * v:+.1f}  null {100 * z.mean():+.1f} [{100 * np.percentile(z, 2.5):+.1f}, '
                 f'{100 * np.percentile(z, 97.5):+.1f}]  order-dependent {100 * (v - z.mean()):+.1f}  p {pv:.3f}  '
                 f'trait share {z.mean() / v:.0%}')
open(f'{OUT}/robust_dust.txt', 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))
