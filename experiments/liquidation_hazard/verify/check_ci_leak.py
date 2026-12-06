"""Own paired whole-trader bootstrap (200 draws) for: trait skill by seen/new trader; capture gaps at 10%; a per-leg USD
capture; and a same-minute leak probe (liquidation record of the same leg inside the decision minute)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob, numpy as np, pandas as pd
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
RC = REPO_ROOT + '/experiments/real_collateral/work'
rows = pd.read_parquet(f'{HZ}/work/rows.parquet'); pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
te = rows[rows.period == 'test'].reset_index(drop=True)
w, y = te.w.to_numpy(), te.y24.to_numpy()
tr_traders = set(rows.trader[rows.period == 'train'].unique())
seen = te.trader.isin(tr_traders).to_numpy(); hist = te.t_n_prev.to_numpy() > 0
uniq, code = np.unique(te.trader.to_numpy(), return_inverse=True); nt = len(uniq)
rng = np.random.default_rng(123)
draws = np.stack([np.bincount(rng.integers(0, nt, nt), minlength=nt) for _ in range(200)]).astype(float)
pAS, pT = pt['p_y24_A+S_hgb'].to_numpy(), pt['p_y24_A+S+T_hgb'].to_numpy()
def skill(mask, cnt):
    ww = w * cnt[code] * mask
    return 1 - np.average((pT - y) ** 2, weights=ww) / np.average((pAS - y) ** 2, weights=ww)
one = np.ones(nt)
print('--- trait Brier skill (HGB A+S+T over A+S), own bootstrap [2.5, 97.5] ---')
res = {}
for lab, m in [('all', np.ones(len(te), bool)), ('seen in train', seen), ('new in Q4', ~seen), ('new & has history', (~seen) & hist), ('no history', ~hist)]:
    pts = skill(m, one); bs = np.array([skill(m, d) for d in draws]); res[lab] = bs
    print(f'{lab:20s} {pts:+.4f} [{np.percentile(bs,2.5):+.4f}, {np.percentile(bs,97.5):+.4f}]')
d = res['seen in train'] - res['new & has history']
print(f'seen minus new-with-history: {skill(seen, one) - skill((~seen) & hist, one):+.4f} [{np.percentile(d,2.5):+.4f}, {np.percentile(d,97.5):+.4f}]')

# --- capture at 10% of weighted decisions, paired, own code ---
jit = np.random.default_rng(7).random(len(te)) * 1e-9
notional = te.order_notional.to_numpy(); yep = te.y_ep.to_numpy(); liq = te.liq_coll.to_numpy() * (yep > 0)
S = {'model': pT, 'lev': te.lev.to_numpy(), 'dist': -te.dist_sigma.to_numpy()}
order = {k: np.argsort(-(v + jit), kind='stable') for k, v in S.items()}
def cap(o, cnt, b=0.10):
    ww = (w * cnt[code])[o]; cum = np.cumsum(ww); cut = int(np.argmax(cum >= b * cum[-1])); sel = o[:cut + 1]
    return np.dot(ww[:cut + 1], y[sel]) / np.dot(w * cnt[code], y)
for a, b_ in [('model', 'lev'), ('model', 'dist'), ('dist', 'lev')]:
    pts = cap(order[a], one) - cap(order[b_], one)
    bs = np.array([cap(order[a], d) - cap(order[b_], d) for d in draws])
    print(f'capture@10% {a} - {b_}: {pts:+.4f} [{np.percentile(bs,2.5):+.4f}, {np.percentile(bs,97.5):+.4f}]')

# --- per-leg USD capture: a liquidated leg is caught when any of its decisions is clipped; USD = leg's liq_coll x leg weight ---
leg = (te.account + '|' + te.episode.astype(str) + '|' + te.leg_id).to_numpy()
L = pd.DataFrame(dict(leg=leg, w=w, liq=liq, yep=yep)).groupby('leg').agg(w=('w', 'first'), liq=('liq', 'first'), yep=('yep', 'max'))
L = L[L.yep > 0]; tot_usd = (L.w * L.liq).sum()
print('\n--- per-leg USD of liquidated-leg collateral caught at 10% of decisions (leg caught if any decision clipped) ---')
for k, o in order.items():
    cum = np.cumsum(w[o]); cut = int(np.argmax(cum >= 0.10 * cum[-1])); clipped = set(leg[o[:cut + 1]])
    m = L.index.isin(clipped)
    print(f'{k:6s} per-leg USD caught {(L.w[m]*L.liq[m]).sum()/tot_usd:.3f}   (builder per-row measure counts a leg once per decision row)')
rnd = np.random.default_rng(1).random(len(te)); o = np.argsort(-rnd); cum = np.cumsum(w[o]); cut = int(np.argmax(cum >= 0.10 * cum[-1]))
m = L.index.isin(set(leg[o[:cut + 1]])); print(f'random per-leg USD caught {(L.w[m]*L.liq[m]).sum()/tot_usd:.3f}')

# --- same-minute leak probe ---
rec = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'leg_id', 'kind', 't_src', 't_dec']) for p in sorted(glob.glob(f'{RC}/records-*.parquet'))])
liqrec = rec[rec.kind == 'source_liquidation'][['account', 'episode', 'leg_id', 't_dec']].rename(columns={'t_dec': 't_dec_liq'})
m = rows.merge(liqrec, on=['account', 'episode', 'leg_id'], how='inner')
same = m[m.t_dec_liq == m.t_dec]
print('\nrows whose own leg has a liquidation record in the same decision minute:', len(same), 'of', len(rows), '; their y24 all 1:', bool((same.y24 == 1).all()))
print('  open_legs / acct_coll of those rows vs the leg collateral (would show a drop):', same[['open_legs', 'acct_coll', 'coll']].describe().loc[['mean', '50%']].round(2).to_dict())
# any record of ANOTHER leg in the same minute after the increase (state 'after the decision minute' includes it)
other = rec.merge(rows[['account', 'episode', 't_dec', 'leg_id']].rename(columns={'leg_id': 'row_leg'}), on=['account', 'episode', 't_dec'])
other = other[(other.leg_id != other.row_leg) & (other.kind != 'increase')]
print('rows with a non-increase record of another leg in the same minute:', other[['account', 'episode', 't_dec']].drop_duplicates().shape[0])
# decisions within 60 s before a liquidation of the same leg (label and feature timing)
print('y24 rows with t_liq - t_src <= 60 s:', int(((rows.t_liq - rows.t_src) <= 60_000).sum()), ' <= 5 min:', int(((rows.t_liq - rows.t_src) <= 300_000).sum()))
