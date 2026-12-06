"""Independent recomputation of the headline numbers from work/rows.parquet and work/preds_test.parquet (own code)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd, glob
from scipy.stats import norm
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
RC = REPO_ROOT + '/experiments/real_collateral/work'
rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
te = rows[rows.period == 'test'].reset_index(drop=True)
assert (te.decision_id.to_numpy() == pt.decision_id.to_numpy()).all() and (te.leg_id.to_numpy() == pt.leg_id.to_numpy()).all()
w = te.w.to_numpy(); y = te.y24.to_numpy()
print('test rows', len(te), 'traders', te.trader.nunique(), 'weighted y24 prevalence test %.4f' % np.average(y, weights=w),
      'train %.4f' % np.average(rows.y24[rows.period=='train'], weights=rows.w[rows.period=='train']))
print('weighted decisions test', round(w.sum(),1), 'train', round(rows.w[rows.period=='train'].sum(),1))

def wauc(score, y, w):
    # weighted Mann-Whitney with ties = 0.5, via rank sums on sorted scores
    o = np.argsort(score, kind='mergesort'); s, yy, ww = score[o], y[o], w[o]
    # group ties
    u, start = np.unique(s, return_index=True)
    end = np.r_[start[1:], len(s)]
    cum_neg = 0.0; auc = 0.0
    for a, b in zip(start, end):
        pos = (ww[a:b] * yy[a:b]).sum(); neg = (ww[a:b] * (1 - yy[a:b])).sum()
        auc += pos * (cum_neg + 0.5 * neg); cum_neg += neg
    return auc / ((w * y).sum() * (w * (1 - y)).sum())

def brier(p, y, w): return np.average((p - y) ** 2, weights=w)
def wll(p, y, w):
    p = np.clip(p, 1e-6, 1-1e-6); return -np.average(y*np.log(p)+(1-y)*np.log(1-p), weights=w)

print('\n--- y24 test, all rows (own code) ---')
for name, col in [('raw arith p', 'p_arith'), ('arith_cal', 'p_y24_arith_cal_logistic'), ('A lr', 'p_y24_A_logistic'), ('A hgb', 'p_y24_A_hgb'),
                  ('A+S hgb', 'p_y24_A+S_hgb'), ('A+S lr', 'p_y24_A+S_logistic'), ('A+S+T hgb', 'p_y24_A+S+T_hgb'), ('A+S+T lr', 'p_y24_A+S+T_logistic')]:
    p = (te if col == 'p_arith' else pt)[col].to_numpy()
    print(f'{name:12s} AUROC {wauc(p, y, w):.4f}  Brier {brier(p,y,w):.4f}  logloss {wll(p,y,w):.4f}  mean pred {np.average(p, weights=w):.4f}')
# independent: AUROC of -dist_sigma must equal AUROC of p_arith (monotone)
print('AUROC(-dist_sigma)', round(wauc(-te.dist_sigma.to_numpy(), y, w), 4), ' AUROC(lev)', round(wauc(te.lev.to_numpy(), y, w), 4))
bA = brier(pt['p_y24_A+S_hgb'].to_numpy(), y, w); bT = brier(pt['p_y24_A+S+T_hgb'].to_numpy(), y, w); bC = brier(pt['p_y24_arith_cal_logistic'].to_numpy(), y, w)
print('Brier skill T over A+S (hgb) %.4f ; full over arith_cal %.4f' % (1 - bT / bA, 1 - bT / bC))
# with/without history
h = te.t_n_prev.to_numpy() > 0
for lab, m in [('with history', h), ('no history', ~h)]:
    bA = brier(pt['p_y24_A+S_hgb'].to_numpy()[m], y[m], w[m]); bT = brier(pt['p_y24_A+S+T_hgb'].to_numpy()[m], y[m], w[m])
    print(f'{lab}: rows {m.sum()} wshare {w[m].sum()/w.sum():.3f} trait skill {1-bT/bA:+.4f}  AUROC A+S {wauc(pt["p_y24_A+S_hgb"].to_numpy()[m], y[m], w[m]):.4f} A+S+T {wauc(pt["p_y24_A+S+T_hgb"].to_numpy()[m], y[m], w[m]):.4f}')

# --- trader identity: test traders also in training vs new traders ---
tr_traders = set(rows.trader[rows.period == 'train'].unique())
seen = te.trader.isin(tr_traders).to_numpy()
print('\n--- trait gain by whether the test trader appears in the training rows ---')
for lab, m in [('seen in train', seen), ('new in Q4', ~seen), ('seen & has history', seen & h), ('new & has history', (~seen) & h)]:
    if m.sum() == 0: continue
    bA = brier(pt['p_y24_A+S_hgb'].to_numpy()[m], y[m], w[m]); bT = brier(pt['p_y24_A+S+T_hgb'].to_numpy()[m], y[m], w[m])
    bAl = brier(pt['p_y24_A+S_logistic'].to_numpy()[m], y[m], w[m]); bTl = brier(pt['p_y24_A+S+T_logistic'].to_numpy()[m], y[m], w[m])
    print(f'{lab:20s} rows {m.sum():6d} traders {te.trader[m].nunique():5d} wshare {w[m].sum()/w.sum():.3f} prev {np.average(y[m], weights=w[m]):.3f} '
          f'trait skill hgb {1-bT/bA:+.4f} lr {1-bTl/bAl:+.4f}  dAUROC hgb {wauc(pt["p_y24_A+S+T_hgb"].to_numpy()[m], y[m], w[m]) - wauc(pt["p_y24_A+S_hgb"].to_numpy()[m], y[m], w[m]):+.4f}')

# --- capture at budgets (own code) ---
print('\n--- capture (share of weighted y24 rows caught) at 5/10/20% of weighted decisions / notional ---')
notional = te.order_notional.to_numpy(); yep = te.y_ep.to_numpy(); liq = te.liq_coll.to_numpy() * (yep > 0)
rng = np.random.default_rng(7)
jit = rng.random(len(te)) * 1e-9; rnd = rng.random(len(te))
scores = {'hgb A+S+T': pt['p_y24_A+S+T_hgb'].to_numpy(), 'hgb A': pt['p_y24_A_hgb'].to_numpy(), 'lev': te.lev.to_numpy(), 'dist/sigma': -te.dist_sigma.to_numpy(),
          'random': rnd, 'oracle': y + 1e-3 * np.where(y > 0, liq, 0) / max(liq.max(), 1e-9)}
for by_not in (False, True):
    for name, s in scores.items():
        o = np.argsort(-(s + jit), kind='stable'); unit = (notional if by_not else np.ones(len(o)))[o]
        cum = np.cumsum(w[o] * unit); tot = cum[-1]
        out = []
        for b in (0.05, 0.10, 0.20):
            cut = int(np.argmax(cum >= b * tot)); sel = o[:cut + 1]
            out.append((np.dot(w[sel], y[sel]) / np.dot(w, y), np.dot(w[sel], liq[sel]) / np.dot(w, liq), np.dot(w[sel], notional[sel]) / np.dot(w, notional), w[sel].sum() / w.sum()))
        print(('notional ' if by_not else 'decisions') + f' {name:10s} ' + '  '.join(f'b={b:.0%}: y24 {a:.3f} liqcoll {c:.3f} notional {n:.3f} dec {d:.3f}' for b, (a, c, n, d) in zip((0.05, 0.10, 0.20), out)))

# how many y_ep rows share a leg with other rows (liq_coll counted per row)
g = te[te.y_ep > 0].groupby(['account', 'episode', 'leg_id']).size()
print('\ny_ep rows', int((te.y_ep > 0).sum()), 'distinct liquidated legs in test', len(g), 'rows on multi-row legs', int(g[g > 1].sum()),
      'share of weighted liq_coll mass on legs with >1 row %.3f' % (te[te.y_ep>0].groupby(['account','episode','leg_id']).apply(lambda d: (d.w*d.liq_coll).sum() if len(d)>1 else 0.0).sum() / (te.w*liq).sum()))
# accounts spanning shards?
sh = pd.concat([pd.read_parquet(p, columns=['account']).assign(shard=p[-13:-8]) for p in sorted(glob.glob(f'{RC}/static-*.parquet'))])
print('accounts in >1 shard:', int((sh.groupby('account').shard.nunique() > 1).sum()))
