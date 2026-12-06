"""Verifier: mechanics of the controls (placebo cells, synthetic-null labels, reversed-split overlap).

P  Placebo: re-create the builder's train-time and test-time shuffles (t4_placebo.shuffle_within, copied verbatim) and
   check (i) the A columns are untouched, (ii) every row's new S+T block comes from a row of the same cell (formula decile
   x UTC day), (iii) per cell the multiset of S+T blocks is unchanged, (iv) the S+T block moves as a whole.
N  Null: the label probability q of t5_null is the calibrated first-passage score (equal to the hazard experiment's stored
   p_y24_arith_cal_logistic on every test row), a strictly increasing function of p_arith inside the band (so the
   formula's ranking is the Bayes ranking there), and the simulated labels match q on average.
O  Reversed split: training rows (Oct-Dec) and evaluation rows (Jul-Sep, embargo_ok) do not overlap in time, per account
   and in total; counts of evaluation rows whose leg activity reaches past 1 October.
Writes verify/results/v_controls.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from iso_common import S_COLS, T_COLS, A_COLS, Fitter, first_passage_rank, transform, weighted_bins  # noqa: E402

SRCW = REPO_ROOT + '/experiments/liquidation_hazard/work'
rows = pd.read_parquet(f'{SRCW}/rows.parquet')
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
ST = S_COLS + T_COLS
day_all = rows.t_dec.to_numpy() // 86_400_000
res = {}


def cells(idx):          # verbatim from t4_placebo.py
    d = weighted_bins(first_passage_rank(rows.iloc[idx]), rows.w.to_numpy()[idx], 10)
    return d * 1000 + (day_all[idx] - day_all.min())


def shuffle_within(Fx, idx, cols, seed):          # verbatim from t4_placebo.py
    c = cells(idx)
    rnd = np.random.default_rng(seed).random(len(idx))
    a = idx[np.lexsort((np.arange(len(idx)), c))]
    b = idx[np.lexsort((rnd, c))]
    G = Fx.copy()
    vals = Fx[cols].to_numpy()
    G.loc[G.index[a], cols] = vals[b]
    return G, a, b, c


for lab, idx, seed in (('train', tr_idx, 1000), ('test', te_idx, 2000)):
    G, a, b, c = shuffle_within(F, idx, ST, seed)
    cell_of = pd.Series(c, index=idx)
    same_cell = bool((cell_of.loc[a].to_numpy() == cell_of.loc[b].to_numpy()).all())
    A_same = bool(np.array_equal(np.nan_to_num(G[A_COLS].to_numpy(float), nan=-9e9), np.nan_to_num(F[A_COLS].to_numpy(float), nan=-9e9)))
    other_rows_same = bool(np.array_equal(np.nan_to_num(G.drop(index=G.index[idx]).to_numpy(float), nan=-9e9),
                                          np.nan_to_num(F.drop(index=F.index[idx]).to_numpy(float), nan=-9e9)))
    # block moves as a whole: new block of row a[i] equals the old block of row b[i] in every column
    newv = np.nan_to_num(G[ST].to_numpy(float)[a], nan=-9e9)
    oldv = np.nan_to_num(F[ST].to_numpy(float)[b], nan=-9e9)
    whole = bool(np.array_equal(newv, oldv))
    # multiset per cell unchanged
    key_old = pd.DataFrame(np.nan_to_num(F[ST].to_numpy(float)[idx], nan=-9e9)).round(12)
    key_new = pd.DataFrame(np.nan_to_num(G[ST].to_numpy(float)[idx], nan=-9e9)).round(12)
    key_old['cell'] = c
    key_new['cell'] = c
    ms = bool(key_old.sort_values(list(key_old.columns)).reset_index(drop=True).equals(
        key_new.sort_values(list(key_new.columns)).reset_index(drop=True)))
    changed = float((newv != np.nan_to_num(F[ST].to_numpy(float)[a], nan=-9e9)).any(axis=1).mean())
    res[f'placebo {lab}'] = dict(rows=len(idx), cells=int(len(np.unique(c))), source_in_same_cell=same_cell, A_columns_untouched=A_same,
                                 rows_outside_idx_untouched=other_rows_same, block_moves_whole=whole,
                                 per_cell_multiset_unchanged=ms, share_rows_with_changed_block=changed,
                                 singleton_cells=int((pd.Series(c).value_counts() == 1).sum()))
    print(lab, res[f'placebo {lab}'], flush=True)

# N: synthetic null label probability
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
q_all, fitted, _ = fitter.lr(F, ['logit_p_arith'], rows.y24.to_numpy(float), np.arange(len(rows)))
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
q_te = q_all[te_idx]
pa = rows.p_arith.to_numpy()
band_all = (pa >= 0.01) & (pa <= 0.30)
o = np.argsort(pa[band_all])
qs = q_all[band_all][o]
coef = float(fitted['model'].coef_[0][0])
y0 = (np.random.default_rng(500).random(len(rows)) < q_all).astype(float)
res['null'] = dict(q_equals_stored_calibrated_on_test=float(np.max(np.abs(q_te - pt['p_y24_arith_cal_logistic'].to_numpy()))),
                   q_differs_from_raw_p_arith_mean_abs=float(np.mean(np.abs(q_te - pt['p_y24_arith_raw_formula'].to_numpy()))),
                   slope_on_standardised_logit_p=coef,
                   q_nondecreasing_in_p_arith_in_band=bool(np.all(np.diff(qs) >= -1e-15)),
                   q_ties_in_band=int((np.diff(qs) == 0).sum()), p_ties_in_band=int((np.diff(pa[band_all][o]) == 0).sum()),
                   seed0_mean_label_minus_mean_q=float(y0.mean() - q_all.mean()),
                   seed0_band_test_mean_label=float(y0[te_idx][band_all[te_idx]].mean()),
                   seed0_band_test_mean_q=float(q_all[te_idx][band_all[te_idx]].mean()))
print(res['null'], flush=True)

# O: reversed split overlap
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
ev = rows[(rows.period == 'train') & rows.embargo_ok]
q4 = rows[rows.period == 'test']
a = ev.groupby(['account', 'episode']).agg(s=('start_ms', 'first'), e=('end_ms', 'first')).reset_index()
b = q4.groupby(['account', 'episode']).agg(s=('start_ms', 'first'), e=('end_ms', 'first')).reset_index()
m = a.merge(b, on='account', suffixes=('_ev', '_tr'))
res['reversed'] = dict(eval_rows=len(ev), embargo_ok_equals_end_le_split=bool(((rows.end_ms <= SPLIT) == rows.embargo_ok)[rows.period == 'train'].all()),
                       train_min_t_dec=str(pd.to_datetime(q4.t_dec.min(), unit='ms')), train_min_leg_open=str(pd.to_datetime(q4.t_leg_open.min(), unit='ms')),
                       eval_max_end=str(pd.to_datetime(ev.end_ms.max(), unit='ms')),
                       eval_max_t_liq=str(pd.to_datetime(ev.t_liq.max(), unit='ms')),
                       episode_pairs_same_account_overlapping=int(((m.s_ev < m.e_tr) & (m.s_tr < m.e_ev)).sum()),
                       eval_rows_t_dec_after_split=int((ev.t_dec >= SPLIT).sum()),
                       eval_rows_leg_final_after_split=int((ev.t_final >= SPLIT).sum()),
                       eval_rows_leg_final_after_split_y24=float(ev.y24[ev.t_final >= SPLIT].sum()),
                       eval_rows_leg_final_after_episode_end=int((ev.t_final > ev.end_ms).sum()),
                       eval_rows_liq_after_episode_end=int((ev.t_liq > ev.end_ms).sum()))
print(res['reversed'], flush=True)
json.dump(res, open(f'{HERE}/results/v_controls.json', 'w'), indent=1, default=float)
