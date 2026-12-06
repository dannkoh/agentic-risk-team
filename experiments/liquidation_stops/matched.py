"""Descriptive check that a resting stop-loss matters, in matched cells (no model).

Within cells of asset x side x UTC day x leverage decile x dist_sigma decile (deciles over the V2 development rows),
compare the 24 h liquidation rate of decisions WITH a live stop-loss lying before the liquidation level
(o_sl_before_liq = 1) and WITHOUT one (no live stop, or the nearest live stop beyond the liquidation level). Only
stops live at the decision are used (created at or before t_src, not executed or cancelled before it); stops that
executed later are not looked at. Estimators per pool (V2 rows of the whole development period, of the training
quarter, of the test quarter):
  - Mantel-Haenszel risk difference RD_MH = sum_k (a_k n0_k - c_k n1_k) / N_k  /  sum_k n1_k n0_k / N_k
    (a_k, c_k: liquidated with / without the stop in cell k; n1_k, n0_k: decisions with / without; N_k = n1_k + n0_k);
  - the exposed-standardised rates (the effect on the decisions that had a stop): p1 = sum a_k / sum n1_k and
    p0* = sum n1_k c_k / n0_k / sum n1_k over the informative cells (both groups present), and p1 - p0*;
  - the crude (unmatched) difference.
Counts are weighted by the trader-cap weights w (primary) and unweighted (check). 95% intervals: 200 bootstrap draws
resampling whole traders (seed 0). Secondary contrasts: any live stop vs none; y_ep instead of y24; within-trader cells
(trader x asset x side x leverage decile x dist_sigma decile, no day); exposed decisions split by how far the stop is
inside the liquidation distance (o_sl_ratio).

Usage: python -B matched.py -> results/matched.csv, results/matched.md
"""
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
DRAWS = 200
cols = ['account', 'trader', 'asset', 'side', 't_dec', 'lev', 'dist_sigma', 'protocol', 'period', 'w', 'y24', 'y_ep',
        'o_sl_live', 'o_sl_before_liq', 'o_sl_ratio', 'p_arith']
rows = pd.read_parquet(f'{HERE}/work/rows.parquet', columns=cols)
v = rows[rows.protocol == 'v2'].reset_index(drop=True)
v['lev_dec'] = pd.qcut(v.lev.rank(method='first'), 10, labels=False)
v['ds_dec'] = pd.qcut(v.dist_sigma.rank(method='first'), 10, labels=False)
v['day'] = v.t_dec // 86_400_000
base_cell = v.asset + '|' + v.side.astype(str) + '|' + v.lev_dec.astype(str) + '|' + v.ds_dec.astype(str)
CELLS = {'asset x side x day x lev decile x dist/sigma decile': pd.factorize(base_cell + '|' + v.day.astype(str))[0],
         'trader x asset x side x lev decile x dist/sigma decile': pd.factorize(base_cell + '|' + v.account)[0]}


def mh(cell, x, y, ww, keep):
    """Weighted MH risk difference, exposed-standardised rates and crude rates; x, y in {0, 1}; keep = rows in the contrast."""
    c, x, y, ww = cell[keep], x[keep], y[keep], ww[keep]
    K = cell.max() + 1
    n1 = np.bincount(c, ww * x, K)
    n0 = np.bincount(c, ww * (1 - x), K)
    a = np.bincount(c, ww * x * y, K)
    cc = np.bincount(c, ww * (1 - x) * y, K)
    N = n1 + n0
    inf = (n1 > 0) & (n0 > 0)
    num = ((a * n0 - cc * n1)[inf] / N[inf]).sum()
    den = (n1 * n0)[inf] / N[inf]
    rd = num / den.sum() if den.sum() > 0 else np.nan
    p1 = a[inf].sum() / n1[inf].sum()
    p0s = (n1[inf] * cc[inf] / n0[inf]).sum() / n1[inf].sum()
    crude1, crude0 = (ww * x * y).sum() / (ww * x).sum(), (ww * (1 - x) * y).sum() / (ww * (1 - x)).sum()
    return np.array([rd, p1, p0s, p1 - p0s, crude1, crude0, crude1 - crude0, n1[inf].sum() / n1.sum(), inf.sum()])


NAMES = ['rd_mh', 'p_exposed', 'p_control_std', 'rd_std', 'crude_exposed', 'crude_control', 'crude_rd', 'exposed_share_in_informative_cells', 'informative_cells']
uniq, code = np.unique(v.trader.to_numpy(), return_inverse=True)
brng = np.random.default_rng(0)
counts = np.vstack([np.ones(len(uniq)), np.stack([np.bincount(brng.integers(0, len(uniq), len(uniq)), minlength=len(uniq)) for _ in range(DRAWS)])])
sl_before = v.o_sl_before_liq.to_numpy() == 1
sl_any = v.o_sl_live.to_numpy() == 1
ratio = v.o_sl_ratio.to_numpy()
out = []
pools = {'development (Jul-Dec)': np.ones(len(v), bool), 'train (Jul-Sep)': v.period.eq('train').to_numpy(), 'test (Oct-Dec)': v.period.eq('test').to_numpy()}
CONTRASTS = {'stop before liq vs none before liq': (sl_before.astype(float), np.ones(len(v), bool)),
             'any live stop vs none': (sl_any.astype(float), np.ones(len(v), bool)),
             'stop before liq, ratio < 0.25 vs none before liq': ((sl_before & (ratio < 0.25)).astype(float), ~sl_before | (ratio < 0.25)),
             'stop before liq, ratio 0.25-0.5 vs none before liq': ((sl_before & (ratio >= 0.25) & (ratio < 0.5)).astype(float), ~sl_before | ((ratio >= 0.25) & (ratio < 0.5))),
             'stop before liq, ratio 0.5-1 vs none before liq': ((sl_before & (ratio >= 0.5)).astype(float), ~sl_before | (ratio >= 0.5))}
for cname, cell in CELLS.items():
    for pname, pm in pools.items():
        for xname, (x, keep0) in CONTRASTS.items():
            if cname.startswith('trader') and xname.startswith('stop before liq, ratio'):
                continue
            for yname in ('y24', 'y_ep'):
                if yname == 'y_ep' and not (xname.startswith('stop before liq vs') and pname.startswith('development')):
                    continue
                y = v[yname].to_numpy()
                keep = pm & keep0
                for wname in ('weighted', 'unweighted'):
                    if wname == 'unweighted' and cname.startswith('trader'):
                        continue
                    base_w = v.w.to_numpy() if wname == 'weighted' else np.ones(len(v))
                    res = np.array([mh(cell, x, y, base_w * cnt[code], keep) for cnt in counts])
                    r = dict(cells=cname, pool=pname, contrast=xname, outcome=yname, weights=wname,
                             exposed_rows=int((x[keep] > 0).sum()), control_rows=int((x[keep] == 0).sum()))
                    for i, nm in enumerate(NAMES):
                        r[nm] = float(res[0, i])
                        if i < 7:
                            r[f'{nm}_lo'], r[f'{nm}_hi'] = float(np.nanpercentile(res[1:, i], 2.5)), float(np.nanpercentile(res[1:, i], 97.5))
                    out.append(r)
                    print(f"{cname[:6]} | {pname:22s} | {xname:50s} | {yname} | {wname:10s} | RD_MH {r['rd_mh']:+.4f} [{r['rd_mh_lo']:+.4f}, {r['rd_mh_hi']:+.4f}] "
                          f"| p1 {r['p_exposed']:.4f} p0* {r['p_control_std']:.4f} | crude {r['crude_exposed']:.4f} vs {r['crude_control']:.4f} "
                          f"| exposed rows {r['exposed_rows']:,}, in informative cells {r['exposed_share_in_informative_cells']:.1%}", flush=True)
df = pd.DataFrame(out)
df.to_csv(f'{R}/matched.csv', index=False)
f4 = lambda a, lo, hi: f'{a:+.4f} [{lo:+.4f}, {hi:+.4f}]'
L = ['| Cells | Pool | Contrast | Outcome | Weights | Exposed rows | RD_MH [CI] | Exposed rate p1 | Control rate standardised to exposed p0* [CI] | p1 - p0* [CI] | Crude rates exposed / control | Exposed in informative cells |',
     '|---|---|---|---|---|---|---|---|---|---|---|---|']
for _, r in df.iterrows():
    L.append(f'| {r.cells} | {r.pool} | {r.contrast} | {r.outcome} | {r.weights} | {r.exposed_rows:,} | {f4(r.rd_mh, r.rd_mh_lo, r.rd_mh_hi)} | {r.p_exposed:.4f} | '
             f'{r.p_control_std:.4f} [{r.p_control_std_lo:.4f}, {r.p_control_std_hi:.4f}] | {f4(r.rd_std, r.rd_std_lo, r.rd_std_hi)} | {r.crude_exposed:.4f} / {r.crude_control:.4f} | '
             f'{r.exposed_share_in_informative_cells:.1%} |')
open(f'{R}/matched.md', 'w').write('\n'.join(L) + '\n')
