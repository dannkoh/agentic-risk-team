"""Fair arithmetic-only fitted baseline (logistic on the 14 A columns) against the full model; sanity totals; per-leg USD CI."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob, numpy as np, pandas as pd
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
RC = REPO_ROOT + '/experiments/real_collateral/work'
rows = pd.read_parquet(f'{HZ}/work/rows.parquet'); pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
te = rows[rows.period == 'test'].reset_index(drop=True); w, y = te.w.to_numpy(), te.y24.to_numpy()
uniq, code = np.unique(te.trader.to_numpy(), return_inverse=True); nt = len(uniq)
rng = np.random.default_rng(123); draws = np.stack([np.bincount(rng.integers(0, nt, nt), minlength=nt) for _ in range(200)]).astype(float)
one = np.ones(nt)
def wauc(s, yy, ww):
    o = np.argsort(s, kind='mergesort'); s, yy, ww = s[o], yy[o], ww[o]
    u, st = np.unique(s, return_index=True); en = np.r_[st[1:], len(s)]
    pos = np.add.reduceat(ww * yy, st); neg = np.add.reduceat(ww * (1 - yy), st)
    below = np.cumsum(neg) - neg
    return (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
def metrics(p, cnt): ww = w * cnt[code]; return wauc(p, y, ww), np.average((p - y) ** 2, weights=ww)
P = {k: pt[c].to_numpy() for k, c in [('A lr', 'p_y24_A_logistic'), ('A hgb', 'p_y24_A_hgb'), ('A+S+T hgb', 'p_y24_A+S+T_hgb'), ('A+S+T lr', 'p_y24_A+S+T_logistic'), ('arith_cal', 'p_y24_arith_cal_logistic')]}
print('--- paired, own bootstrap: full model vs the arithmetic-only logistic (14 A columns) ---')
for a, b in [('A+S+T hgb', 'A lr'), ('A+S+T lr', 'A lr'), ('A lr', 'arith_cal'), ('A+S+T hgb', 'arith_cal'), ('A+S+T hgb', 'A hgb')]:
    pa, pb = metrics(P[a], one), metrics(P[b], one)
    bs = np.array([(lambda ma, mb: (ma[0] - mb[0], 1 - ma[1] / mb[1]))(metrics(P[a], d), metrics(P[b], d)) for d in draws])
    print(f'{a:10s} vs {b:10s}: dAUROC {pa[0]-pb[0]:+.4f} [{np.percentile(bs[:,0],2.5):+.4f}, {np.percentile(bs[:,0],97.5):+.4f}]  Brier skill {1-pa[1]/pb[1]:+.4f} [{np.percentile(bs[:,1],2.5):+.4f}, {np.percentile(bs[:,1],97.5):+.4f}]')
# capture incl. logistic A
jit = np.random.default_rng(7).random(len(te)) * 1e-9; notional = te.order_notional.to_numpy(); yep = te.y_ep.to_numpy(); liq = te.liq_coll.to_numpy() * (yep > 0)
S = {'A+S+T hgb': P['A+S+T hgb'], 'A lr': P['A lr'], 'A hgb': P['A hgb'], 'lev': te.lev.to_numpy(), 'dist': -te.dist_sigma.to_numpy()}
order = {k: np.argsort(-(v + jit), kind='stable') for k, v in S.items()}
def cap(o, cnt, b, by_not=False):
    ww = (w * cnt[code]); unit = (notional if by_not else 1.0); cum = np.cumsum((ww * unit)[o]); cut = int(np.argmax(cum >= b * cum[-1])); sel = o[:cut + 1]
    return np.dot(ww[sel], y[sel]) / np.dot(ww, y), np.dot(ww[sel], notional[sel]) / np.dot(ww, notional)
print('\n--- capture of weighted y24 rows (point), budgets on decisions then on notional ---')
for by_not in (False, True):
    for k in S:
        print(('notional ' if by_not else 'decisions') + f' {k:10s} ' + '  '.join(f'{b:.0%}: y24 {cap(order[k], one, b, by_not)[0]:.3f} (notional clipped {cap(order[k], one, b, by_not)[1]:.3f})' for b in (0.05, 0.10, 0.20)))
print('\n--- paired capture gaps, full model minus logistic A ---')
for by_not in (False, True):
    for b in (0.05, 0.10, 0.20):
        pts = cap(order['A+S+T hgb'], one, b, by_not)[0] - cap(order['A lr'], one, b, by_not)[0]
        bs = np.array([cap(order['A+S+T hgb'], d, b, by_not)[0] - cap(order['A lr'], d, b, by_not)[0] for d in draws])
        print(f"{'notional ' if by_not else 'decisions'} {b:.0%}: {pts:+.4f} [{np.percentile(bs,2.5):+.4f}, {np.percentile(bs,97.5):+.4f}]")
# per-leg USD capture with CI at 10% of decisions
leg = (te.account + '|' + te.episode.astype(str) + '|' + te.leg_id).to_numpy()
lg_id, lg_inv = np.unique(leg, return_inverse=True)
first = np.zeros(len(lg_id), int); np.minimum.at(first, lg_inv, np.arange(len(te))) if False else None
# leg weight = its first row's weight (rows are in t_dec order within leg? use min w-bearing row index)
idx_first = pd.Series(np.arange(len(te))).groupby(lg_inv).min().to_numpy()
leg_w, leg_liq, leg_code = w[idx_first], liq[idx_first], code[idx_first]
leg_pos = yep[idx_first] > 0
def leg_usd(o, cnt, b=0.10):
    ww = w * cnt[code]; cum = np.cumsum(ww[o]); cut = int(np.argmax(cum >= b * cum[-1])); hit = np.zeros(len(lg_id), bool); hit[lg_inv[o[:cut + 1]]] = True
    lw = leg_w * cnt[leg_code]; return (lw * leg_liq * hit * leg_pos).sum() / (lw * leg_liq * leg_pos).sum()
print('\n--- per-leg USD caught at 10% of decisions, with CI; paired gaps ---')
for k in S:
    bs = np.array([leg_usd(order[k], d) for d in draws]); print(f'{k:10s} {leg_usd(order[k], one):.3f} [{np.percentile(bs,2.5):.3f}, {np.percentile(bs,97.5):.3f}]')
for a, b in [('A+S+T hgb', 'lev'), ('A+S+T hgb', 'dist'), ('A+S+T hgb', 'A lr')]:
    bs = np.array([leg_usd(order[a], d) - leg_usd(order[b], d) for d in draws]); print(f'{a} - {b}: {leg_usd(order[a], one) - leg_usd(order[b], one):+.3f} [{np.percentile(bs,2.5):+.3f}, {np.percentile(bs,97.5):+.3f}]')
# sanity totals, own code
static = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/static-*.parquet'))]); legs = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/legs-*.parquet'))])
static['w'] = np.minimum(1, 10 / static.groupby('account').episode.transform('size')); legs = legs.merge(static[['account', 'episode', 'w']], on=['account', 'episode']); legs = legs[~legs.carry_in]
print('\nsanity (own): posted $%.2fM destroyed $%.3fM episodes liquidated %.4f tracked liquidated legs %d' % ((legs.in_usd * legs.w).sum() / 1e6, (legs.destroyed * legs.w).sum() / 1e6, np.average(static.liquidations > 0, weights=static.w), legs.liquidated.sum()))
# excluding the 49 same-minute rows
rec = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'leg_id', 'kind', 't_dec']) for p in sorted(glob.glob(f'{RC}/records-*.parquet'))])
lq = rec[rec.kind == 'source_liquidation'].rename(columns={'t_dec': 't_dec_liq'})[['account', 'episode', 'leg_id', 't_dec_liq']]
m = te.merge(lq, on=['account', 'episode', 'leg_id'], how='left'); bad = (m.t_dec_liq == m.t_dec).to_numpy()
keep = ~bad; print('test rows with own-leg liquidation in the decision minute:', int(bad.sum()), ' AUROC A+S+T hgb without them %.4f (with %.4f)' % (wauc(P['A+S+T hgb'][keep], y[keep], w[keep]), wauc(P['A+S+T hgb'], y, w)))
