"""Verification fix for the static decision-value tables (fit_models.py, section 'static decision value').

What was wrong: the 'liquidated-leg collateral captured' column valued every decision ROW of a liquidated leg at the leg's
full collateral, so a leg with k decisions was counted k times (69% of the weighted collateral mass in the test rows sits
on legs with more than one decision row). The spec asks for the share of liquidated legs and of liquidated-leg collateral
captured, which is a per-leg quantity. This script recomputes the capture tables per leg: a liquidated leg is caught when
ANY of its decisions is clipped; its weight is its first decision's trader-cap weight; its USD is the collateral GMX
liquidated (legs.liq_pre_coll) and, separately, the collateral the leg destroyed. It also adds the arithmetic-only
LOGISTIC model (the better arithmetic-only fitted baseline; the original tables used only HGB on A) as a ranking.
Same test rows, same 200 whole-trader bootstrap draws (seed 0, traders coded by np.unique), paired across rankings.

Usage: python -B capture_fixed.py  -> results/capture_per_leg.csv, results/capture_per_leg_diffs.csv (prints both)."""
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
# legs
leg = (te.account + '|' + te.episode.astype(str) + '|' + te.leg_id).to_numpy()
lg, lg_inv = np.unique(leg, return_inverse=True)
idx_first = pd.Series(np.arange(len(te))).groupby(lg_inv).min().to_numpy()
leg_w, leg_code = w[idx_first], code[idx_first]
leg_liq = np.where(yep[idx_first] > 0, te.liq_coll.to_numpy()[idx_first], 0.0)          # collateral at the recorded liquidation
leg_destroyed = np.where(yep[idx_first] > 0, te.leg_destroyed.to_numpy()[idx_first], 0.0)
leg_pos = (yep[idx_first] > 0).astype(float)
crng = np.random.default_rng(7)
jitter = crng.random(len(te)) * 1e-9
liq24 = te.liq_coll.to_numpy() * (yep > 0) * (y24 > 0)
SCORES = {'hgb A+S+T': pt['p_y24_A+S+T_hgb'].to_numpy(), 'logistic A+S+T': pt['p_y24_A+S+T_logistic'].to_numpy(),
          'hgb A': pt['p_y24_A_hgb'].to_numpy(), 'logistic A': pt['p_y24_A_logistic'].to_numpy(),
          'distance/sigma (closest first)': -te.dist_sigma.to_numpy(), 'leverage S/C (highest first)': te.lev.to_numpy(),
          'random': crng.random(len(te)), 'oracle (y24)': y24 + 1e-3 * (liq24 / max(liq24.max(), 1e-9))}
BUDGETS = (0.05, 0.10, 0.20)
MEAS = ['y24_rows_caught', 'liq_legs_caught', 'liq_coll_usd_caught_per_leg', 'destroyed_usd_caught_per_leg', 'notional_clipped', 'decisions_clipped']


def capture(score, by_notional):
    o = np.argsort(-(score + jitter), kind='stable')
    unit = (notional if by_notional else np.ones(len(o)))[o]
    out = np.zeros((len(counts), len(BUDGETS), len(MEAS)))
    for d, cnt in enumerate(counts):
        ww = (w * cnt[code])[o]
        cum = np.cumsum(ww * unit)
        lw = leg_w * cnt[leg_code]
        tot_legs, tot_liq, tot_des = (lw * leg_pos).sum(), (lw * leg_liq).sum(), (lw * leg_destroyed).sum()
        for bi, b in enumerate(BUDGETS):
            cut = int(np.argmax(cum >= b * cum[-1]))
            sel = o[:cut + 1]
            hit = np.zeros(len(lg), bool)
            hit[lg_inv[sel]] = True
            out[d, bi] = [np.dot(ww[:cut + 1], y24[sel]) / np.dot(w * cnt[code], y24), (lw * leg_pos * hit).sum() / tot_legs,
                          (lw * leg_liq * hit).sum() / tot_liq, (lw * leg_destroyed * hit).sum() / tot_des,
                          np.dot(ww[:cut + 1], notional[sel]) / np.dot(w * cnt[code], notional), ww[:cut + 1].sum() / ww.sum()]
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
    for name in ['hgb A+S+T', 'logistic A+S+T', 'hgb A', 'logistic A', 'distance/sigma (closest first)']:
        for ref in ['leverage S/C (highest first)', 'distance/sigma (closest first)', 'logistic A', 'random']:
            if ref == name:
                continue
            d = arrays[(name, by_notional)] - arrays[(ref, by_notional)]
            for bi, b in enumerate(BUDGETS):
                r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name, reference=ref)
                for mi, m in enumerate(MEAS[:4]):
                    r[f'd_{m}'] = float(d[0, bi, mi])
                    r[f'd_{m}_lo'], r[f'd_{m}_hi'] = ci(d[1:, bi, mi])
                diff_rows.append(r)
cap_df, diff_df = pd.DataFrame(cap_rows), pd.DataFrame(diff_rows)
os.makedirs(f'{HERE}/results', exist_ok=True)
cap_df.to_csv(f'{HERE}/results/capture_per_leg.csv', index=False)
diff_df.to_csv(f'{HERE}/results/capture_per_leg_diffs.csv', index=False)
pct = lambda v, lo, hi: f'{v:.1%} [{lo:.1%}, {hi:.1%}]'
spct = lambda v, lo, hi: f'{v:+.1f} [{lo:+.1f}, {hi:+.1f}]'
print('| Budget on | Budget | Score | y24 rows caught [CI] | Liquidated legs caught (any decision) [CI] | Liquidated collateral USD caught, per leg [CI] | Destroyed USD caught, per leg | Notional clipped | Decisions clipped |')
print('|---|---|---|---|---|---|---|---|---|')
for _, r in cap_df.iterrows():
    print(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {pct(r.y24_rows_caught, r.y24_rows_caught_lo, r.y24_rows_caught_hi)} | {pct(r.liq_legs_caught, r.liq_legs_caught_lo, r.liq_legs_caught_hi)} | '
          f'{pct(r.liq_coll_usd_caught_per_leg, r.liq_coll_usd_caught_per_leg_lo, r.liq_coll_usd_caught_per_leg_hi)} | {r.destroyed_usd_caught_per_leg:.1%} | {r.notional_clipped:.1%} | {r.decisions_clipped:.1%} |')
print()
print('| Budget on | Budget | Score | Reference | d y24 rows caught, points [CI] | d liquidated legs caught [CI] | d liquidated collateral USD per leg [CI] |')
print('|---|---|---|---|---|---|---|')
for _, r in diff_df.iterrows():
    print(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {r.reference} | {spct(100*r.d_y24_rows_caught, 100*r.d_y24_rows_caught_lo, 100*r.d_y24_rows_caught_hi)} | '
          f'{spct(100*r.d_liq_legs_caught, 100*r.d_liq_legs_caught_lo, 100*r.d_liq_legs_caught_hi)} | {spct(100*r.d_liq_coll_usd_caught_per_leg, 100*r.d_liq_coll_usd_caught_per_leg_lo, 100*r.d_liq_coll_usd_caught_per_leg_hi)} |')
