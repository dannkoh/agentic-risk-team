"""Verifier: independent scoring (sklearn roc_auc_score with sample weights; own log loss / Brier; own bootstrap code).

A. Re-score every builder prediction column (market128/work/preds_*.parquet) on all test rows and on the band
   0.01 <= p_arith <= 0.30, with 200 trader draws (default_rng(0), integers(0, nt, nt) per draw, traders sorted) and
   200 episode-start-day draws (default_rng(1)); recompute every paired difference in market128/paired.csv and report
   the largest absolute discrepancy (point and interval ends).
B. Compare the verifier's refitted predictions (verify/work/vpreds_*.parquet) with the builder's.
C. Placebo robustness: true minus placebo for the builder's seed 11 and four new seeds; fixed-iteration diagnostic.
Writes verify/v_score.json, verify/v_paired_recomputed.csv, verify/v_placebo_seeds.csv.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import multiprocessing as mp
import os

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FROZEN = REPO_ROOT + '/experiments/midterm_followups/frozen_label/work/frozen_labels.parquet'
V = os.path.dirname(os.path.abspath(__file__))
M128 = os.path.dirname(V)
D = 200
res = {}

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'leg_id', 'period', 'trader', 'start_ms', 'w', 'p_arith', 'y24'])
fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24'])
rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
te = rows[rows.period == 'test'].reset_index(drop=True)
n, w = len(te), te.w.to_numpy()
tu, tc = np.unique(te.trader.to_numpy(), return_inverse=True)
du, dc = np.unique(pd.to_datetime(te.start_ms, unit='ms').dt.floor('D').to_numpy(), return_inverse=True)
g0, g1 = np.random.default_rng(0), np.random.default_rng(1)
tm = np.array([np.bincount(g0.integers(0, len(tu), len(tu)), minlength=len(tu)) for _ in range(D)])
dm = np.array([np.bincount(g1.integers(0, len(du), len(du)), minlength=len(du)) for _ in range(D)])
WT = np.vstack([w[None, :], tm[:, tc] * w, dm[:, dc] * w])          # (1 + 2D) x n
res['test_rows'], res['test_traders'], res['test_days'] = n, len(tu), len(du)
band = (te.p_arith.to_numpy() >= 0.01) & (te.p_arith.to_numpy() <= 0.30)
SUB = {'all': np.ones(n, bool), 'in_band': band}
res['in_band_rows'] = int(band.sum())

P = {}
for t in ['y24', 'y_frozen24']:
    for m in ['hgb', 'logistic']:
        f = pd.read_parquet(f'{M128}/work/preds_{t}_{m}.parquet')
        assert (f.decision_id.to_numpy() == te.decision_id.to_numpy()).all() and (f.leg_id.to_numpy() == te.leg_id.to_numpy()).all()
        for c in f.columns[2:]:
            P[('B', t, 'logistic' if c == 'arith_cal' else m, c)] = f[c].to_numpy()
    p = f'{V}/work/vpreds_{t}.parquet'
    if os.path.exists(p):
        f = pd.read_parquet(p)
        assert (f.decision_id.to_numpy() == te.decision_id.to_numpy()).all()
        for c in f.columns[2:]:
            mdl, name = c.split(' ', 1)
            P[('V', t, mdl, name)] = f[c].to_numpy()
    for tag, code in [('embargo', 'E'), ('window', 'W')]:
        p = f'{V}/work/vpreds_{tag}_{t}.parquet'
        if os.path.exists(p):
            f = pd.read_parquet(p)
            assert (f.decision_id.to_numpy() == te.decision_id.to_numpy()).all()
            for c in f.columns[2:]:
                mdl, name = c.split(' ', 1)
                P[(code, t, mdl, name)] = f[c].to_numpy()


def score(ks):
    """Rows of WT are read from the parent's memory (fork), one weight vector at a time."""
    k, s = ks
    mask = SUB[s]
    p = np.clip(P[k][mask], 1e-6, 1 - 1e-6)
    y = te[k[1]].to_numpy(float)[mask]
    ll = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br = (p - y) ** 2
    out = []
    for j in range(WT.shape[0]):
        wr = WT[j, mask]
        out.append((roc_auc_score(y, p, sample_weight=wr), (wr * ll).sum() / wr.sum(), (wr * br).sum() / wr.sum()))
    return np.array(out)


keys = [(k, s) for k in P for s in SUB]
with mp.get_context('fork').Pool(int(os.environ.get('SLURM_CPUS_PER_TASK', 4))) as pool:
    arrs = pool.map(score, keys, chunksize=1)
S = dict(zip(keys, arrs))


def summ(v):
    return dict(point=float(v[0]), t=[float(np.nanpercentile(v[1:1 + D], 2.5)), float(np.nanpercentile(v[1:1 + D], 97.5))],
                d=[float(np.nanpercentile(v[1 + D:], 2.5)), float(np.nanpercentile(v[1 + D:], 97.5))])


def paired(ka, kb, t, sub):
    A_, B_, C_ = S[(ka, sub)], S[(kb, sub)], S[(('B', t, 'logistic', 'arith_cal'), sub)]
    return dict(d_auroc=summ(A_[:, 0] - B_[:, 0]), d_logloss=summ(A_[:, 1] - B_[:, 1]), d_brier_skill=summ((B_[:, 2] - A_[:, 2]) / C_[:, 2]))


# ---- A. recompute paired.csv ----
pc = pd.read_csv(f'{M128}/paired.csv')
rec, worst = [], {}
for _, r in pc.iterrows():
    a, b = r.comparison.split(' - ')
    q = paired(('B', r.target, r.model, a), ('B', r.target, r.model, b), r.target, r.subset)
    row = dict(target=r.target, model=r.model, subset=r.subset, comparison=r.comparison)
    for met, v in q.items():
        row[met], row[f'{met}_t_lo'], row[f'{met}_t_hi'], row[f'{met}_d_lo'], row[f'{met}_d_hi'] = v['point'], *v['t'], *v['d']
        diffs = [abs(v['point'] - r[met]), abs(v['t'][0] - r[f'{met}_trader_lo']), abs(v['t'][1] - r[f'{met}_trader_hi']),
                 abs(v['d'][0] - r[f'{met}_day_lo']), abs(v['d'][1] - r[f'{met}_day_hi'])]
        row[f'{met}_maxabsdiff_vs_builder'] = max(diffs)
        worst[met] = max(worst.get(met, 0), max(diffs))
    rec.append(row)
pd.DataFrame(rec).to_csv(f'{V}/v_paired_recomputed.csv', index=False)
res['paired_rows_checked'] = len(rec)
res['paired_max_abs_discrepancy'] = worst
# scores.csv point estimates
sc = pd.read_csv(f'{M128}/scores.csv')
sd = {}
for _, r in sc.iterrows():
    a = S[(('B', r.target, r.model, r.features), r.subset)]
    sd['auroc'] = max(sd.get('auroc', 0), abs(a[0, 0] - r.auroc))
    sd['logloss'] = max(sd.get('logloss', 0), abs(a[0, 1] - r.logloss))
    sd['brier'] = max(sd.get('brier', 0), abs(a[0, 2] - r.brier))
res['scores_point_max_abs_discrepancy'] = sd
print('A', res['paired_max_abs_discrepancy'], sd, flush=True)

# ---- B. reproduction of builder predictions by the verifier's refit ----
repro = {}
for (src, t, m, name), p in P.items():
    if src != 'V':
        continue
    bname = name.replace(' s11', '') if name.endswith('placebo s11') else name
    if ('B', t, m, bname) in P and 'fixed' not in name:
        repro[f'{t}|{m}|{name}'] = float(np.max(np.abs(p - P[('B', t, m, bname)])))
res['refit_vs_builder_max_abs_pred_diff'] = repro
print('B', repro, flush=True)

# ---- C. placebo seeds and fixed-iteration diagnostic ----
vf = {}
for t in ['y24', 'y_frozen24']:
    p = f'{V}/work/vfits_{t}.csv'
    if os.path.exists(p):
        for _, r in pd.read_csv(p).iterrows():
            vf[(t, r['name'])] = r.iterations_or_C
bf = pd.read_csv(f'{M128}/fits.csv')
seed_rows = []
for t in ['y24', 'y_frozen24']:
    for base, plc in [('A+M', 'A+M placebo'), ('A+S+T+M', 'A+S+T+M placebo')]:
        cands = [('11 (builder)', ('B', t, 'hgb', plc), float(bf[(bf.target == t) & (bf.model == 'hgb') & (bf.features == plc)].iterations.iloc[0]))]
        cands += [(str(s), ('V', t, 'hgb', f'{plc} s{s}'), vf.get((t, f'hgb {plc} s{s}'))) for s in (101, 102, 103, 104)]
        for seed, kp, it in cands:
            if kp not in P:
                continue
            for sub in SUB:
                q = paired(('B', t, 'hgb', base), kp, t, sub)
                q2 = paired(kp, ('B', t, 'hgb', 'A'), t, sub)
                seed_rows.append(dict(target=t, comparison=f'{base} - {plc}', seed=seed, placebo_iterations=it, subset=sub,
                                      **{f'{k}_{x}': (v['point'] if x == 'pt' else v[x]) for k, v in q.items() for x in ('pt', 't', 'd')},
                                      placebo_minus_A_d_auroc=q2['d_auroc']['point'],
                                      placebo_minus_A_d_brier_skill=q2['d_brier_skill']['point']))
    fx = [('A+M fixed iters of A', 'A+M placebo s11 fixed iters of A'), ('A+M fixed iters of A', 'A'), ('A+M placebo s11 fixed iters of A', 'A')]
    for a, b in fx:
        ka, kb = ('V', t, 'hgb', a), ('V', t, 'hgb', b)
        if ka in P and kb in P:
            for sub in SUB:
                q = paired(ka, kb, t, sub)
                seed_rows.append(dict(target=t, comparison=f'{a} - {b}', seed='11', placebo_iterations=vf.get((t, f'hgb {a}')), subset=sub,
                                      **{f'{k}_{x}': (v['point'] if x == 'pt' else v[x]) for k, v in q.items() for x in ('pt', 't', 'd')}))
sr = pd.DataFrame(seed_rows)
sr.to_csv(f'{V}/v_placebo_seeds.csv', index=False)
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
print(sr[['target', 'comparison', 'seed', 'placebo_iterations', 'subset', 'd_auroc_pt', 'd_auroc_t', 'd_auroc_d', 'd_logloss_pt',
          'd_brier_skill_pt', 'd_brier_skill_t', 'd_brier_skill_d']].to_string(), flush=True)
res['placebo_seed_rows'] = seed_rows

# ---- D. embargo variant (training episodes ending after 2024-09-30 dropped) ----
emb = []
for code, t in [(c_, t_) for c_ in ('E', 'W') for t_ in ('y24', 'y_frozen24')]:
    for a, b in [('A+M', 'A'), ('A+M', 'A+M placebo s11'), ('A+M', 'A+M placebo s101'), ('A+M', 'A+M placebo s102'),
                 ('A+S+T+M', 'A+S+T'), ('A+S+T+M', 'A+S+T+M placebo s11'), ('A+S+T', 'A'), ('A+M placebo s11', 'A')]:
        ka, kb = (code, t, 'hgb', a), (code, t, 'hgb', b)
        if ka in P and kb in P:
            for sub in SUB:
                q = paired(ka, kb, t, sub)
                emb.append(dict(variant=code, target=t, comparison=f'{a} - {b}', subset=sub,
                                **{f'{k}_{x}': (v['point'] if x == 'pt' else v[x]) for k, v in q.items() for x in ('pt', 't', 'd')}))
    for nm in ['A', 'A+M', 'A+S+T', 'A+S+T+M', 'A+M placebo s11']:
        k = (code, t, 'hgb', nm)
        if k in P:
            for sub in SUB:
                a_ = S[(k, sub)]
                emb.append(dict(variant=code, target=t, comparison=f'score {nm}', subset=sub, auroc=float(a_[0, 0]), logloss=float(a_[0, 1]),
                                brier_skill=float(1 - a_[0, 2] / S[(('B', t, 'logistic', 'arith_cal'), sub)][0, 2])))
er = pd.DataFrame(emb)
er.to_csv(f'{V}/v_embargo.csv', index=False)
if len(er):
    print(er.to_string(), flush=True)
res['embargo_rows'] = emb
json.dump(res, open(f'{V}/v_score.json', 'w'), indent=1, default=str)
print('done')
