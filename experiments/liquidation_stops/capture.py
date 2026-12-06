"""Static decision value of the model with orders: capture at fixed budgets, per leg, with paired intervals.

Same construction as ../liquidation_hazard/capture_fixed.py (the verified per-leg version) and capture_extra.py (paired
differences against a reference ranking): rank the test decisions by a score, clip the top b of weighted decisions
(or of weighted increase notional), b in {5, 10, 20}%, and report the share caught of weighted y24-positive decisions,
of weighted y_ep-positive decisions, of liquidated legs (a leg is caught when ANY of its decisions is clipped; leg weight
= its first decision's trader-cap weight), of the collateral GMX liquidated on those legs (USD, per leg) and of the
collateral they destroyed, plus the share of notional / decisions clipped. Same test rows, same 200 whole-trader
bootstrap draws (seed 0, traders coded by np.unique), same tie-breaking jitter and random ranking (seed 7); paired
across rankings. Also a swap analysis at the 10% decision budget: which decisions the O block takes out of and puts
into the clipped set.

Usage: python -B capture.py -> results/capture_per_leg.csv, results/capture_per_leg_diffs.csv, results/capture_swap.json
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
rows = pd.read_parquet(f'{HERE}/work/rows.parquet')
pt = pd.read_parquet(f'{HERE}/work/preds_test.parquet')
te = rows[rows.period == 'test'].reset_index(drop=True)
assert (te.decision_id.to_numpy() == pt.decision_id.to_numpy()).all() and (te.leg_id.to_numpy() == pt.leg_id.to_numpy()).all()
w, y24, yep = te.w.to_numpy(), te.y24.to_numpy(), te.y_ep.to_numpy()
notional = te.order_notional.to_numpy()
uniq, code = np.unique(te.trader.to_numpy(), return_inverse=True)
nt = len(uniq)
brng = np.random.default_rng(0)
DRAWS = 200
counts = np.vstack([np.ones(nt), np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)])]).astype(float)
leg = (te.account + '|' + te.episode.astype(str) + '|' + te.leg_id).to_numpy()
lg, lg_inv = np.unique(leg, return_inverse=True)
idx_first = pd.Series(np.arange(len(te))).groupby(lg_inv).min().to_numpy()
leg_w, leg_code = w[idx_first], code[idx_first]
leg_liq = np.where(yep[idx_first] > 0, te.liq_coll.to_numpy()[idx_first], 0.0)
leg_destroyed = np.where(yep[idx_first] > 0, te.leg_destroyed.to_numpy()[idx_first], 0.0)
leg_pos = (yep[idx_first] > 0).astype(float)
crng = np.random.default_rng(7)
jitter = crng.random(len(te)) * 1e-9
liq24 = te.liq_coll.to_numpy() * (yep > 0) * (y24 > 0)
SCORES = {'hgb A+S+T+O': pt['p_y24_A+S+T+O_hgb'].to_numpy(), 'logistic A+S+T+O': pt['p_y24_A+S+T+O_logistic'].to_numpy(),
          'hgb A+O': pt['p_y24_A+O_hgb'].to_numpy(), 'logistic A+O': pt['p_y24_A+O_logistic'].to_numpy(),
          'hgb A+S+T': pt['p_y24_A+S+T_hgb'].to_numpy(), 'logistic A+S+T': pt['p_y24_A+S+T_logistic'].to_numpy(),
          'logistic A': pt['p_y24_A_logistic'].to_numpy(),
          'first passage (distance/sigma, closest first)': -te.dist_sigma.to_numpy(), 'leverage S/C (highest first)': te.lev.to_numpy(),
          'random': crng.random(len(te)), 'oracle (y24)': y24 + 1e-3 * (liq24 / max(liq24.max(), 1e-9))}
BUDGETS = (0.05, 0.10, 0.20)
MEAS = ['y24_rows_caught', 'y_ep_rows_caught', 'liq_legs_caught', 'liq_coll_usd_caught_per_leg', 'destroyed_usd_caught_per_leg',
        'notional_clipped', 'decisions_clipped']


def capture(score, by_notional):
    o = np.argsort(-(score + jitter), kind='stable')
    unit = (notional if by_notional else np.ones(len(o)))[o]
    out = np.zeros((len(counts), len(BUDGETS), len(MEAS)))
    for d, cnt in enumerate(counts):
        wd = w * cnt[code]
        ww = wd[o]
        cum = np.cumsum(ww * unit)
        lw = leg_w * cnt[leg_code]
        tot_legs, tot_liq, tot_des = (lw * leg_pos).sum(), (lw * leg_liq).sum(), (lw * leg_destroyed).sum()
        for bi, b in enumerate(BUDGETS):
            cut = int(np.argmax(cum >= b * cum[-1]))
            sel = o[:cut + 1]
            hit = np.zeros(len(lg), bool)
            hit[lg_inv[sel]] = True
            out[d, bi] = [np.dot(ww[:cut + 1], y24[sel]) / np.dot(wd, y24), np.dot(ww[:cut + 1], yep[sel]) / np.dot(wd, yep),
                          (lw * leg_pos * hit).sum() / tot_legs, (lw * leg_liq * hit).sum() / tot_liq, (lw * leg_destroyed * hit).sum() / tot_des,
                          np.dot(ww[:cut + 1], notional[sel]) / np.dot(wd, notional), ww[:cut + 1].sum() / ww.sum()]
    return out


ci = lambda d: (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5)))
arrays, cap_rows, diff_rows = {}, [], []
for by_notional in (False, True):
    for name, s in SCORES.items():
        arr = capture(s, by_notional)
        arrays[(name, by_notional)] = arr
        for bi, b in enumerate(BUDGETS):
            r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name)
            for mi, m in enumerate(MEAS):
                r[m] = float(arr[0, bi, mi])
                r[f'{m}_lo'], r[f'{m}_hi'] = ci(arr[1:, bi, mi])
            cap_rows.append(r)
        print(f'{"notional" if by_notional else "decisions"} {name} done', flush=True)
    for name in ['hgb A+S+T+O', 'logistic A+S+T+O', 'hgb A+O', 'logistic A+O']:
        for ref in ['hgb A+S+T', 'logistic A+S+T', 'logistic A', 'first passage (distance/sigma, closest first)', 'leverage S/C (highest first)',
                    'random', 'oracle (y24)']:
            d = arrays[(name, by_notional)] - arrays[(ref, by_notional)]
            for bi, b in enumerate(BUDGETS):
                r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name, reference=ref)
                for mi, m in enumerate(MEAS[:5]):
                    r[f'd_{m}'] = float(d[0, bi, mi])
                    r[f'd_{m}_lo'], r[f'd_{m}_hi'] = ci(d[1:, bi, mi])
                diff_rows.append(r)
cap_df, diff_df = pd.DataFrame(cap_rows), pd.DataFrame(diff_rows)
cap_df.to_csv(f'{HERE}/results/capture_per_leg.csv', index=False)
diff_df.to_csv(f'{HERE}/results/capture_per_leg_diffs.csv', index=False)

# ---- swap analysis at the 10% decision budget (point estimate, full test set) ----
def clipped(score, b=0.10):
    o = np.argsort(-(score + jitter), kind='stable')
    cum = np.cumsum(w[o])
    cut = int(np.argmax(cum >= b * cum[-1]))
    m = np.zeros(len(o), bool)
    m[o[:cut + 1]] = True
    return m


swap = {}
sl = te.o_sl_before_liq.fillna(0).to_numpy() > 0
for new, old in (('hgb A+S+T+O', 'hgb A+S+T'), ('logistic A+S+T+O', 'logistic A+S+T'), ('hgb A+O', 'logistic A')):
    a, b_ = clipped(SCORES[new]), clipped(SCORES[old])
    grp = {}
    for gname, m in (('clipped by both', a & b_), (f'only {old} (taken out by {new})', b_ & ~a), (f'only {new} (put in)', a & ~b_)):
        grp[gname] = dict(weighted_decisions=float(w[m].sum()), share_of_clipped=float(w[m].sum() / w[a].sum()),
                          y24_rate=float(np.average(y24[m], weights=w[m])) if m.any() else None,
                          share_with_live_stop_before_liq=float(np.average(sl[m], weights=w[m])) if m.any() else None,
                          mean_p_arith=float(np.average(te.p_arith.to_numpy()[m], weights=w[m])) if m.any() else None)
    swap[f'{new} vs {old}'] = grp
all_clip = clipped(SCORES['hgb A+S+T'])
swap['stop-protected decisions in the A+S+T clipped set'] = dict(
    share=float(np.average(sl[all_clip], weights=w[all_clip])), y24_rate_with_stop=float(np.average(y24[all_clip & sl], weights=w[all_clip & sl])),
    y24_rate_without_stop=float(np.average(y24[all_clip & ~sl], weights=w[all_clip & ~sl])))
swap['test decisions with a live stop before liq'] = dict(weighted_share=float(np.average(sl, weights=w)),
                                                          share_of_y24_positives=float(np.dot(w, sl * y24) / np.dot(w, y24)))
json.dump(swap, open(f'{HERE}/results/capture_swap.json', 'w'), indent=1)
print(json.dumps(swap, indent=1))
pct = lambda v, lo, hi: f'{v:.1%} [{lo:.1%}, {hi:.1%}]'
spct = lambda v, lo, hi: f'{100*v:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}]'
L = ['| Budget on | Budget | Score | y24 decisions caught [CI] | y_ep decisions caught | Liquidated legs caught [CI] | Liquidated collateral USD caught, per leg [CI] | Destroyed USD, per leg | Notional clipped | Decisions clipped |',
     '|---|---|---|---|---|---|---|---|---|---|']
for _, r in cap_df.iterrows():
    L.append(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {pct(r.y24_rows_caught, r.y24_rows_caught_lo, r.y24_rows_caught_hi)} | {r.y_ep_rows_caught:.1%} | '
             f'{pct(r.liq_legs_caught, r.liq_legs_caught_lo, r.liq_legs_caught_hi)} | {pct(r.liq_coll_usd_caught_per_leg, r.liq_coll_usd_caught_per_leg_lo, r.liq_coll_usd_caught_per_leg_hi)} | '
             f'{r.destroyed_usd_caught_per_leg:.1%} | {r.notional_clipped:.1%} | {r.decisions_clipped:.1%} |')
L += ['', '| Budget on | Budget | Score | Reference | d y24 decisions caught, points [CI] | d y_ep decisions [CI] | d liquidated legs [CI] | d liquidated collateral USD per leg [CI] |',
      '|---|---|---|---|---|---|---|---|']
for _, r in diff_df.iterrows():
    L.append(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {r.reference} | {spct(r.d_y24_rows_caught, r.d_y24_rows_caught_lo, r.d_y24_rows_caught_hi)} | '
             f'{spct(r.d_y_ep_rows_caught, r.d_y_ep_rows_caught_lo, r.d_y_ep_rows_caught_hi)} | {spct(r.d_liq_legs_caught, r.d_liq_legs_caught_lo, r.d_liq_legs_caught_hi)} | '
             f'{spct(r.d_liq_coll_usd_caught_per_leg, r.d_liq_coll_usd_caught_per_leg_lo, r.d_liq_coll_usd_caught_per_leg_hi)} |')
open(f'{HERE}/results/capture_tables.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L))
