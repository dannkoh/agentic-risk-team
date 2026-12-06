"""Test 4: placebos for the state (S) and trait (T) columns.

(i) Train-time placebo: on the training rows, permute the whole S+T block (all 25 columns of a row move together)
across rows of the same cell = decile of the first-passage score (equal-weight deciles of -dist/sigma on the training
rows) x UTC day of the decision; refit A+S+T HGB with the hazard settings (same validation traders, iteration choice on
the shuffled validation rows) and score the untouched test rows. The shuffle keeps each column's distribution and its
association with the formula decile and the day, and breaks its link to the row's own outcome beyond those. If the
in-band gain over A is real S/T information, it should vanish (placebo ~ A). Three shuffle seeds; also the A+S+T logistic
for seed 0.
(ii) Test-time placebo: the fitted A+S+T HGB (stored) scored on test rows whose S+T block (and, separately, S only and
T only) is permuted within the test cells (formula decile x day). Five seeds.
Writes results/t4_placebo.csv.
"""
import time

import numpy as np
import pandas as pd

from iso_common import (A_COLS, R, S_COLS, SCORES, SETS, SRCW, T_COLS, Evaluator, Fitter, ci, first_passage_rank,
                        load_rows, transform, weighted_bins)
import pickle

t0 = time.time()
rows = load_rows()
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
te = rows.iloc[te_idx].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
Y = rows.y24.to_numpy(float)
ev = Evaluator(te)
ST = S_COLS + T_COLS
day_all = rows.t_dec.to_numpy() // 86_400_000


def cells(idx):
    d = weighted_bins(first_passage_rank(rows.iloc[idx]), rows.w.to_numpy()[idx], 10)
    return d * 1000 + (day_all[idx] - day_all.min())


def shuffle_within(Fx, idx, cols, seed):
    """Permute the block `cols` across rows of the same cell (rows `idx` only)."""
    c = cells(idx)
    rnd = np.random.default_rng(seed).random(len(idx))
    a = idx[np.lexsort((np.arange(len(idx)), c))]
    b = idx[np.lexsort((rnd, c))]
    G = Fx.copy()
    vals = Fx[cols].to_numpy()
    G.loc[G.index[a], cols] = vals[b]
    return G


res = {}
res['A HGB (stored)'] = ev(pt[SCORES['A HGB']].to_numpy(), mirror=True)
res['A+S HGB (stored)'] = ev(pt[SCORES['A+S HGB']].to_numpy(), mirror=True)
res['A+S+T HGB (stored)'] = ev(pt[SCORES['A+S+T HGB']].to_numpy(), mirror=True)
res['A logistic (stored)'] = ev(pt[SCORES['A logistic']].to_numpy())
res['A+S+T logistic (stored)'] = ev(pt[SCORES['A+S+T logistic']].to_numpy())
res['first-passage'] = ev(ev.fp, pt[SCORES['first-passage (calibrated)']].to_numpy())
info = {}
for seed in (0, 1, 2):
    Fs = shuffle_within(F, tr_idx, ST, 1000 + seed)
    moved = float((Fs[ST].iloc[tr_idx].to_numpy() != F[ST].iloc[tr_idx].to_numpy()).any(axis=1).mean())
    p, _, inf = fitter.hgb(Fs, SETS['A+S+T'], Y, te_idx)
    res[f'placebo train-shuffled A+S+T HGB, seed {seed}'] = ev(p, mirror=True)
    info[f'hgb seed {seed}'] = dict(inf, rows_with_a_changed_value=moved)
    if seed == 0:
        p, _, inf = fitter.lr(Fs, SETS['A+S+T'], Y, te_idx)
        res['placebo train-shuffled A+S+T logistic, seed 0'] = ev(p)
        info['logistic seed 0'] = inf
    print('train placebo seed', seed, f'{time.time() - t0:.0f}s', flush=True)

# test-time shuffles of the fitted model's inputs
bundle = pickle.load(open(f'{SRCW}/models.pkl', 'rb'))
m = bundle['models'][('y24', 'A+S+T', 'hgb')]
cols = SETS['A+S+T']
assert np.allclose(m.predict_proba(F[cols].to_numpy(float)[te_idx])[:, 1], pt[SCORES['A+S+T HGB']].to_numpy())
for block, bcols in (('S+T', ST), ('S', S_COLS), ('T', T_COLS)):
    for seed in range(5):
        Fs = shuffle_within(F, te_idx, bcols, 2000 + seed)
        p = m.predict_proba(Fs[cols].to_numpy(float)[te_idx])[:, 1]
        res[f'test-time shuffle of {block}, A+S+T HGB, seed {seed}'] = ev(p)
    print('test placebo', block, f'{time.time() - t0:.0f}s', flush=True)

out = []
refA = res['A HGB (stored)']
refM = res['A+S+T HGB (stored)']
refF = res['first-passage']
for k, r in res.items():
    o = dict(score=k)
    for q in ('auroc_all', 'auroc_band', 'within_band10', 'within20'):
        a = r[q]
        o[q], o[f'{q}_lo'], o[f'{q}_hi'] = float(a[0]), *ci(a[1:])
        for lab, ref in (('A', refA), ('full', refM), ('formula', refF)):
            d = a - ref[q]
            o[f'{q}_minus_{lab}'], o[f'{q}_minus_{lab}_lo'], o[f'{q}_minus_{lab}_hi'] = float(d[0]), *ci(d[1:])
    sk = 1 - r['brier_band'] / refF['brier_band']
    o['brier_skill_band_vs_formula'], o['brier_skill_band_vs_formula_lo'], o['brier_skill_band_vs_formula_hi'] = float(sk[0]), *ci(sk[1:])
    if 'mirror_self' in r:
        d = r['mirror_self'] - r['mirror_formula']
        o['mirror_model_minus_formula'], o['mirror_lo'], o['mirror_hi'] = float(d[0]), *ci(d[1:])
    out.append(o)
df = pd.DataFrame(out)
df.to_csv(f'{R}/t4_placebo.csv', index=False)
pd.Series(info).to_json(f'{R}/t4_placebo_fits.json', indent=1)
pd.set_option('display.width', 250)
print(df[['score', 'auroc_all', 'auroc_band', 'auroc_band_lo', 'auroc_band_hi', 'auroc_band_minus_A', 'auroc_band_minus_A_lo',
          'auroc_band_minus_A_hi', 'within_band10', 'within_band10_minus_A', 'within_band10_minus_A_lo', 'within_band10_minus_A_hi',
          'brier_skill_band_vs_formula']].round(4).to_string())
print(info)
print(f'total {time.time() - t0:.0f}s')
