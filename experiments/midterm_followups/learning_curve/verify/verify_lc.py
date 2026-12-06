"""Independent check of learning_curve/lc.py and its stored outputs.

Imports neither lc.py nor split_scores/core.py. Splits, trader samples, selection and scoring are rewritten here from the
docstrings of lc.py and fit_models.py. hazard_model.py supplies only the feature transform and the logistic design, which
define the model. AUROC is sklearn.metrics.roc_auc_score(sample_weight=w) throughout.

Refits: logistic y24 A+S+T at 25% of fit traders permutation 0 and trees y24 A+S+T at 50% permutation 2, each on the
test-quarter fit and on its July-August fit. Also checks: nesting, leaks into every fit set, validation traders in every
fit set, the barrier at every size, and every row and trader count in learning_curve.csv and in the per-fit records.
Reads no row from 2025 onwards: the parquet footers are checked before any row is loaded.
Writes verify/verify_results.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import csv
import glob
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

E = REPO_ROOT + '/experiments'
HZ = f'{E}/liquidation_hazard'
LC = f'{E}/midterm_followups/learning_curve'
sys.path.insert(0, HZ)
from hazard_model import ARITH_RAW, CATEGORICAL, SETS, STATE_RAW, TRAIT_RAW, fit_prep, lr_design, transform  # noqa: E402

T0 = time.time()
DAY = 86_400_000
ms = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp() * 1000)
JUL, SEP, OCT, JAN = ms('2024-07-01'), ms('2024-09-01'), ms('2024-10-01'), ms('2025-01-01')
SHARES = (0.05, 0.10, 0.25, 0.50, 0.75)
WINDOWS = (('last', 14), ('last', 28), ('last', 56), ('last', 92), ('first', 28), ('first', 56))
ROWS = f'{HZ}/work/rows.parquet'
STOPS = f'{E}/liquidation_stops/work/rows.parquet'
FROZEN = f'{E}/midterm_followups/frozen_label/work/frozen_labels.parquet'
RES = {}


def say(*a):
    print(f'[{time.time() - T0:6.0f}s]', *a, flush=True)


def save():
    json.dump(RES, open(f'{LC}/verify/verify_results.json', 'w'), indent=1, default=str)


# ---------- footers only: nothing from the sealed period may be loaded ----------
foot = {}
for p in (ROWS, STOPS, FROZEN):
    f = pq.ParquetFile(p)
    names = f.schema_arrow.names
    foot[p] = {}
    for c in ('t_src', 't_dec', 'start_ms', 'end_ms', 't_liq', 't_final'):
        if c in names:
            st = f.metadata.row_group(0).column(names.index(c)).statistics
            foot[p][c] = (st.min, st.max) if st is not None and st.has_min_max else None
    assert f.metadata.num_row_groups == 1
    assert foot[p]['t_src'][1] < JAN, f'{p} holds a row from the sealed period'
RES['footer_statistics'] = foot
say('footers', json.dumps(foot, default=str))

# ---------- rows ----------
KEYS = ['period', 'trader', 'w', 'start_ms', 't_src', 't_dec', 'y24', 'y_half', 'embargo_ok', 'decision_id', 'leg_id', 'account', 'episode']
rows = pd.read_parquet(ROWS, columns=sorted(set(ARITH_RAW + STATE_RAW + TRAIT_RAW + KEYS)))
fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24'])
yf = rows[['decision_id', 'leg_id']].merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1').y_frozen24.to_numpy(float)
assert np.isfinite(yf).all()
trader, w, start, t_src, t_dec = (rows[c].to_numpy() for c in ('trader', 'w', 'start_ms', 't_src', 't_dec'))
period, pb = rows.period.to_numpy(), rows.p_arith.to_numpy(float)
Y = dict(y24=rows.y24.to_numpy(float), y_half=rows.y_half.to_numpy(float), y_frozen24=yf)
train, test = period == 'train', period == 'test'
in_band = (pb >= 0.01) & (pb <= 0.30)

same = {}
st_cols = ['trader', 'w', 'start_ms', 't_src', 'p_arith', 'y24', 'y_half', 'decision_id', 'leg_id', 'period']
st_rows = pd.read_parquet(STOPS, columns=st_cols)
for c in st_cols:
    same[c] = bool(np.array_equal(st_rows[c].to_numpy(), rows[c].to_numpy()))
RES['stops_rows_same_as_hazard_rows'] = same
del st_rows, fr

RES['population'] = dict(
    rows=len(rows), train_rows=int(train.sum()), test_rows=int(test.sum()), other_rows=int((~train & ~test).sum()),
    train_traders=int(len(np.unique(trader[train]))), test_traders=int(len(np.unique(trader[test]))),
    train_start_range=[int(start[train].min()), int(start[train].max())], test_start_range=[int(start[test].min()), int(start[test].max())],
    train_is_start_in_q3=bool(((start >= JUL) & (start < OCT))[train].all()), test_is_start_in_q4=bool(((start >= OCT) & (start < JAN))[test].all()),
    max_t_src=int(t_src.max()), max_t_dec=int(t_dec.max()),
    start_ms_per_episode_max=int(rows.groupby(['account', 'episode']).start_ms.nunique().max()),
    accounts_per_trader_max=int(rows.groupby('trader').account.nunique().max()), traders_per_account_max=int(rows.groupby('account').trader.nunique().max()),
    weight_sum_per_trader_period_max=float(rows.groupby(['trader', 'period']).w.sum().max()))
say('population', RES['population'])
say('stops rows identical', same)

# ---------- the split and the samples, from the docstring ----------
tr_traders = np.unique(trader[train])
val_traders = np.random.default_rng(5).choice(tr_traders, int(0.2 * len(tr_traders)), replace=False)
fit_traders = np.setdiff1d(tr_traders, val_traders)
n = len(fit_traders)
is_val_trader = np.isin(trader, val_traders)
a, b = train & ~is_val_trader, train & is_val_trader
ea, eb = a & (start < SEP), b & (start < SEP)
sept = train & (start >= SEP)
perms = {r: np.random.default_rng(1000 + r).permutation(fit_traders) for r in range(5)}
keep = {(r, s): perms[r][:int(np.ceil(s * n))] for r in perms for s in SHARES}
RES['split'] = dict(train_traders=len(tr_traders), validation_traders=len(val_traders), fit_traders=n,
                    fit_rows=int(a.sum()), validation_rows=int(b.sum()), september_rows=int(sept.sum()), september_traders=int(len(np.unique(trader[sept]))),
                    july_august_fit_rows=int(ea.sum()), july_august_validation_rows=int(eb.sum()))
say('split', RES['split'])

# nesting within a permutation, on the trader ids themselves
nest = {}
for r in perms:
    ok = True
    for s0, s1 in zip(SHARES, SHARES[1:]):
        ok &= bool(np.isin(keep[(r, s0)], keep[(r, s1)]).all()) and len(keep[(r, s0)]) < len(keep[(r, s1)])
    ok &= bool(np.isin(keep[(r, SHARES[-1])], fit_traders).all())
    nest[r] = ok
sizes = {s: int(np.ceil(s * n)) for s in SHARES}
RES['nesting_on_trader_ids'] = dict(per_permutation=nest, sizes=sizes, permutations_differ=len({tuple(perms[r][:50]) for r in perms}) == 5,
                                    no_duplicates=all(len(np.unique(keep[k])) == len(keep[k]) for k in keep))
say('nesting', RES['nesting_on_trader_ids'])

# ---------- every fit set lc.py builds ----------
sets = {}
for (r, s), k in keep.items():
    m = np.isin(trader, k)
    sets[('traders', str(s), r)] = a & m
    sets[('traders_sept', str(s), r)] = ea & m
sets[('traders', '1.0', 0)] = a
sets[('traders', '1.25', 0)] = train
sets[('traders_sept', '1.0', 0)] = ea
sets[('traders_sept', '1.25', 0)] = ea | eb
for side, d in WINDOWS:
    lo, hi = (OCT - d * DAY, OCT) if side == 'last' else (JUL, JUL + d * DAY)
    sets[('days', f'{side}{d}', 0)] = a & (start >= lo) & (start < hi)

leak = {}
for (curve, x, r), m in sets.items():
    ww = w[m]
    fit_tr = np.unique(trader[m])
    leak[f'{curve}|{x}|{r}'] = dict(
        rows=int(m.sum()), traders=int(len(fit_tr)),
        test_rows=int((m & test).sum()), start_in_q4=int((start[m] >= OCT).sum()), start_in_sept=int((start[m] >= SEP).sum()),
        decision_in_sept_or_later=int((t_src[m] >= SEP).sum()), decision_in_q4=int((t_src[m] >= OCT).sum()),
        label_reaches_sept=int((t_src[m] + DAY > SEP).sum()), label_reaches_q4=int((t_src[m] + DAY > OCT).sum()),
        w_share_decision_in_sept=float(ww[t_src[m] >= SEP].sum() / ww.sum()), w_share_decision_in_q4=float(ww[t_src[m] >= OCT].sum() / ww.sum()),
        sept_scored_rows_in_fit=int((m & sept).sum()),
        validation_rows=int((m & is_val_trader).sum()), validation_traders=int(np.isin(fit_tr, val_traders).sum()),
        max_start=int(start[m].max()), max_t_src=int(t_src[m].max()),
        test_row_share_by_fit_traders=float(np.isin(trader[test], fit_tr).mean()),
        test_weight_share_by_fit_traders=float(np.average(np.isin(trader[test], fit_tr), weights=w[test])),
        sept_row_share_by_fit_traders=float(np.isin(trader[sept], fit_tr).mean()))
RES['fit_sets'] = leak
for curve in ('traders', 'traders_sept', 'days'):
    for key, v in leak.items():
        if key.startswith(curve + '|') and (key.endswith('|0')):
            say(key, {k: v[k] for k in ('rows', 'traders', 'test_rows', 'start_in_q4', 'start_in_sept', 'decision_in_sept_or_later', 'decision_in_q4', 'validation_rows', 'validation_traders')},
                f"w_sept {v['w_share_decision_in_sept']:.4f} w_q4 {v['w_share_decision_in_q4']:.4f} test-row share of fit traders {v['test_row_share_by_fit_traders']:.3f}")
scored = dict(test_overlap_with_train=int((test & train).sum()), sept_in_ea=int((sept & ea).sum()), sept_in_eb=int((sept & eb).sum()),
              sept_rows_validation_traders=int((sept & is_val_trader).sum()), sept_rows_fit_traders=int((sept & ~is_val_trader).sum()),
              sept_decisions_before_sept=int((t_src[sept] < SEP).sum()), test_decisions_before_oct=int((t_src[test] < OCT).sum()))
RES['scored_sets'] = scored
say('scored sets', scored)
save()

# ---------- stored records and the table against the counts from this script ----------
files = sorted(f for f in glob.glob(f'{LC}/out/*.json') if 'smoke' not in f)
J = {os.path.basename(f)[:-5]: json.load(open(f)) for f in files}
Z = {t: np.load(f'{LC}/out/{t}.npz') for t in J}
bad, n_rec = [], 0
for tag, d in J.items():
    assert d['n_fit_traders'] == n, tag
    for r in d['records']:
        n_rec += 1
        v = leak[f"{r['curve']}|{r['x']}|{r['repeat']}"]
        if (r['fit_rows'], r['fit_traders']) != (v['rows'], v['traders']):
            bad.append((tag, r['curve'], r['x'], r['repeat'], r['fit_rows'], v['rows'], r['fit_traders'], v['traders']))
RES['records_counts'] = dict(configs=len(J), records=n_rec, mismatches=bad)
say('records vs recomputed counts', len(J), 'configs', n_rec, 'records', len(bad), 'mismatches')

# stored row counts strictly grow within a permutation, in every config
grow = True
for tag, d in J.items():
    for curve in ('traders', 'traders_sept'):
        for r in range(5):
            rr = sorted((x for x in d['records'] if x['curve'] == curve and x['repeat'] == r and x['x'] in SHARES), key=lambda x: x['x'])
            assert len(rr) == 5
            f_, t_ = [x['fit_rows'] for x in rr], [x['fit_traders'] for x in rr]
            grow &= all(p < q for p, q in zip(f_, f_[1:])) and all(p < q for p, q in zip(t_, t_[1:]))
RES['stored_counts_grow_within_permutation'] = bool(grow)

# the table, row by row
T = list(csv.DictReader(open(f'{LC}/learning_curve.csv')))
tbad, nbad = [], []
shape = {}
for t in T:
    tag = f"{t['target']}__{t['features']}__{t['model']}"
    x, curve = t['x'], t['curve']
    shape[(tag, curve)] = shape.get((tag, curve), 0) + 1
    keys = [f'{curve}|{x}|{r}' for r in range(5)] if x in map(str, SHARES) else [f'{curve}|{x}|0']
    want_t = int(np.mean([leak[k]['traders'] for k in keys]))
    want_r = int(np.mean([leak[k]['rows'] for k in keys]))
    if (int(t['fit_traders']), int(t['fit_rows']), int(t['repeats'])) != (want_t, want_r, len(keys)):
        tbad.append((tag, curve, x, t['subset'], t['fit_traders'], want_t, t['fit_rows'], want_r, t['repeats'], len(keys)))
    rr = [r for r in J[tag]['records'] if r['curve'] == curve and str(r['x']) == x]
    split = t['scored_on']
    aucs = [r[f"{split}_{t['subset']}_auroc"] for r in rr]
    checks = dict(auroc=np.mean(aucs), train_auroc=np.mean([r['train_auroc'] for r in rr]), hyper_mean=np.mean([r['hyper'] for r in rr]),
                  repeat_sd=np.std(aucs, ddof=1) if len(rr) > 1 else 0.0, lead=np.mean(aucs) - float(t['barrier_auroc']))
    for k, v in checks.items():
        if abs(float(t[k]) - v) > 1e-12:
            nbad.append((tag, curve, x, t['subset'], k, float(t[k]), float(v)))
spread = {}
for t in T:
    tag = f"{t['target']}__{t['features']}__{t['model']}"
    keys = [f"{t['curve']}|{t['x']}|{r}" for r in range(5)] if t['x'] in map(str, SHARES) else [f"{t['curve']}|{t['x']}|0"]
    spread[f"{t['curve']}|{t['x']}"] = dict(rows=[leak[k]['rows'] for k in keys], traders=[leak[k]['traders'] for k in keys])
expected_rows = 10 * 2 * 7 * 2 + 4 * 6 * 2
RES['table'] = dict(rows=len(T), expected_rows=expected_rows, count_mismatches=tbad, value_mismatches=nbad, per_config_curve={f'{k[0]}|{k[1]}': v for k, v in shape.items()},
                    per_permutation_counts=spread)
say('table rows', len(T), 'expected', expected_rows, 'count mismatches', len(tbad), 'value mismatches', len(nbad))
for k, v in spread.items():
    say('counts', k, v)

# stored selection
sel = {}
for tag, d in J.items():
    rr = d['records']
    h = {(r['curve'], r['x'], r['repeat']): r['hyper'] for r in rr}
    sel[tag] = dict(x125_same_as_x100=[h[('traders', 1.25, 0)] == h[('traders', 1.0, 0)], h[('traders_sept', 1.25, 0)] == h[('traders_sept', 1.0, 0)]],
                    at_cap_600=sum(r['hyper'] == 600 for r in rr) if d['config']['model'] == 'hgb' else None,
                    at_floor_10=sum(r['hyper'] == 10 for r in rr) if d['config']['model'] == 'hgb' else None,
                    C_counts={str(c): sum(r['hyper'] == c for r in rr) for c in (0.01, 0.1, 1.0, 10.0)} if d['config']['model'] == 'logistic' else None)
RES['stored_selection'] = sel
say('selection', sel)

# validation scores either side of x=1.25
vv = {}
for tag, d in J.items():
    g = lambda x: next(r for r in d['records'] if r['curve'] == 'traders' and r['x'] == x)
    vv[tag] = dict(val_x100=g(1.0)['validation_all_auroc'], val_x125=g(1.25)['validation_all_auroc'], train_x100=g(1.0)['train_auroc'], train_x125=g(1.25)['train_auroc'],
                   test_x100=g(1.0)['test_fit80_all_auroc'], test_x125=g(1.25)['test_fit80_all_auroc'], barrier_val=d['barrier_validation'])
RES['validation_either_side_of_x125'] = vv
for k, v in vv.items():
    say('validation', k, {a_: round(b_, 4) for a_, b_ in v.items()})
save()

# ---------- barrier, computed directly ----------
masks = dict(test_fit80=test, ts_september=sept)
direct = {}
for t, y in Y.items():
    for split, m0 in masks.items():
        for sub, m1 in (('all', np.ones(len(y), bool)), ('in_band', in_band)):
            m = m0 & m1
            direct[f'{t}|{split}|{sub}'] = dict(auroc=float(roc_auc_score(y[m], pb[m], sample_weight=w[m])), rows=int(m.sum()), traders=int(len(np.unique(trader[m]))))
    direct[f'{t}|validation|all'] = dict(auroc=float(roc_auc_score(y[b], pb[b], sample_weight=w[b])), rows=int(b.sum()), traders=int(len(np.unique(trader[b]))))
vals, worst, csv_vals = {}, 0.0, {}
for row in T:
    k = f"{row['target']}|{row['scored_on']}|{row['subset']}"
    csv_vals.setdefault(k, set()).add(float(row['barrier_auroc']))
    vals.setdefault(f"{row['target']}|{row['features']}|{row['model']}|{row['curve']}|{row['subset']}", set()).add(float(row['barrier_auroc']))
    worst = max(worst, abs(float(row['barrier_auroc']) - direct[k]['auroc']))
npz_worst = 0.0
for tag, d in J.items():
    t = d['config']['target']
    for split in masks:
        for sub in ('all', 'in_band'):
            npz_worst = max(npz_worst, abs(float(Z[tag][f'barrier|{split}|{sub}'][0]) - direct[f'{t}|{split}|{sub}']['auroc']))
    npz_worst = max(npz_worst, abs(d['barrier_validation'] - direct[f'{t}|validation|all']['auroc']))
RES['barrier'] = dict(direct=direct, distinct_values_per_target_split_subset={k: sorted(v) for k, v in csv_vals.items()},
                      max_distinct_within_config_curve_subset=max(len(v) for v in vals.values()), max_abs_diff_table_vs_direct=worst, max_abs_diff_npz_vs_direct=npz_worst)
say('barrier direct', json.dumps(direct))
say('barrier', {k: RES['barrier'][k] for k in ('max_distinct_within_config_curve_subset', 'max_abs_diff_table_vs_direct', 'max_abs_diff_npz_vs_direct')},
    'distinct across configs', {k: len(v) for k, v in csv_vals.items()})
save()

# ---------- the paper's own predictions against x=1.25 ----------
P = pd.read_parquet(f'{HZ}/work/preds_test.parquet', columns=['w', 'y24', 'p_arith', 'p_y24_A+S+T_logistic', 'p_y24_A+S+T_hgb'])
pap = {}
for model, tag in (('logistic', 'y24__A+S+T__logistic'), ('hgb', 'y24__A+S+T__hgb')):
    rec = next(r for r in J[tag]['records'] if r['curve'] == 'traders' and r['x'] == 1.25)
    band = (P.p_arith >= 0.01) & (P.p_arith <= 0.30)
    al = float(roc_auc_score(P.y24, P[f'p_y24_A+S+T_{model}'], sample_weight=P.w))
    ib = float(roc_auc_score(P.y24[band], P[f'p_y24_A+S+T_{model}'][band], sample_weight=P.w[band]))
    pap[model] = dict(paper_all=al, stored_all=rec['test_fit80_all_auroc'], paper_in_band=ib, stored_in_band=rec['test_fit80_in_band_auroc'],
                      diff_all=abs(al - rec['test_fit80_all_auroc']), diff_in_band=abs(ib - rec['test_fit80_in_band_auroc']))
RES['paper_predictions_vs_x125'] = pap
say('paper', pap)
save()


# ---------- the refits ----------
F = transform(rows)
cols = SETS['A+S+T']
y = Y['y24']


def wll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())


def logistic(fit, val):
    fit, val = np.flatnonzero(fit), np.flatnonzero(val)
    prep = fit_prep(F.iloc[fit], cols)
    Xf, Xv = lr_design(F.iloc[fit], cols, prep), lr_design(F.iloc[val], cols, prep)
    path, best = {}, None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xf, y[fit], sample_weight=w[fit])
        ll = wll(y[val], m.predict_proba(Xv)[:, 1], w[val])
        path[C] = ll
        if best is None or ll < best[0]:
            best = (ll, C)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(Xf, y[fit], sample_weight=w[fit])
    return best[1], (lambda ix: m.predict_proba(lr_design(F.iloc[ix], cols, prep))[:, 1]), dict(path=path)


X = F[cols].to_numpy(float)
HGB = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False, random_state=0,
           categorical_features=np.array([c in CATEGORICAL for c in cols]))


def trees(fit, val):
    fit, val = np.flatnonzero(fit), np.flatnonzero(val)
    m = HistGradientBoostingClassifier(max_iter=600, **HGB).fit(X[fit], y[fit], sample_weight=w[fit])
    losses = [wll(y[val], p[:, 1], w[val]) for p in m.staged_predict_proba(X[val])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m2 = HistGradientBoostingClassifier(max_iter=it, **HGB).fit(X[fit], y[fit], sample_weight=w[fit])
    return it, (lambda ix: m2.predict_proba(X[ix])[:, 1]), dict(min_loss=float(min(losses)), n_stages=len(losses))


def auc(p, ix):
    return float(roc_auc_score(y[ix], p, sample_weight=w[ix]))


def acc(p, ix):
    return float(np.average((p >= 0.5).astype(float) == y[ix], weights=w[ix]))


def point(name, fn, tag, share, rep):
    out = {}
    m = np.isin(trader, keep[(rep, share)])
    # test-quarter fit
    t1 = time.time()
    fq = a & m
    hy, pred, extra = fn(fq, b)
    ix_f, ix_v, ix_t = (np.flatnonzero(z) for z in (fq, b, test))
    pt = pred(ix_t)
    bt = in_band[ix_t]
    mine = dict(fit_rows=len(ix_f), fit_traders=int(len(np.unique(trader[ix_f]))), hyper=hy, train_auroc=auc(pred(ix_f), ix_f),
                validation_all_auroc=auc(pred(ix_v), ix_v), test_fit80_all_auroc=auc(pt, ix_t), test_fit80_in_band_auroc=auc(pt[bt], ix_t[bt]),
                test_fit80_all_accuracy=acc(pt, ix_t), test_fit80_in_band_accuracy=acc(pt[bt], ix_t[bt]))
    rec = next(r for r in J[tag]['records'] if r['curve'] == 'traders' and r['x'] == share and r['repeat'] == rep)
    out['test_quarter'] = dict(mine=mine, stored={k: rec[k] for k in mine}, abs_diff={k: abs(float(mine[k]) - float(rec[k])) for k in mine}, extra=extra,
                               npz_all=float(Z[tag][f'traders|{share}|{rep}|test_fit80|all'][0]), npz_in_band=float(Z[tag][f'traders|{share}|{rep}|test_fit80|in_band'][0]),
                               test_rows=int(len(ix_t)), test_rows_in_band=int(bt.sum()), seconds=time.time() - t1)
    say(name, 'test quarter', json.dumps(out['test_quarter']))
    # July-August fit, scored on September
    t1 = time.time()
    fe = ea & m
    hy, pred, extra = fn(fe, eb)
    ix_f, ix_s = np.flatnonzero(fe), np.flatnonzero(sept)
    ps = pred(ix_s)
    bs = in_band[ix_s]
    mine = dict(fit_rows=len(ix_f), fit_traders=int(len(np.unique(trader[ix_f]))), hyper=hy, train_auroc=auc(pred(ix_f), ix_f),
                ts_september_all_auroc=auc(ps, ix_s), ts_september_in_band_auroc=auc(ps[bs], ix_s[bs]),
                ts_september_all_accuracy=acc(ps, ix_s), ts_september_in_band_accuracy=acc(ps[bs], ix_s[bs]))
    rec = next(r for r in J[tag]['records'] if r['curve'] == 'traders_sept' and r['x'] == share and r['repeat'] == rep)
    out['september'] = dict(mine=mine, stored={k: rec[k] for k in mine}, abs_diff={k: abs(float(mine[k]) - float(rec[k])) for k in mine}, extra=extra,
                            sept_rows=int(len(ix_s)), sept_rows_in_band=int(bs.sum()), seconds=time.time() - t1)
    say(name, 'september', json.dumps(out['september']))
    return out


RES['refits'] = {}
RES['refits']['logistic_y24_AST_25pct_perm0'] = point('logistic 25% perm0', logistic, 'y24__A+S+T__logistic', 0.25, 0)
save()
RES['refits']['trees_y24_AST_50pct_perm2'] = point('trees 50% perm2', trees, 'y24__A+S+T__hgb', 0.5, 2)
save()
say('ALL_DONE')
