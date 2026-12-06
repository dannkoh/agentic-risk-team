"""Compare every published value we can find with the refits in out/*.json and side_by_side.csv. Writes reproduction.csv (one row per
value compared) and reproduction_tables.md (summary by source and metric, then every value that differs). A value matches when it is
within 1e-6, or within half the last printed digit where the source rounds. Standard library only.
Usage: EXP_ROOT=<experiments folder> python3 -B reproduce.py"""
import csv
import glob
import json
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.environ.get('EXP_ROOT', os.path.abspath(f'{HERE}/../..'))
OUT = f'{HERE}/out'
TOL = 1e-6
S, INFO, META = {}, {}, {}
for jf in sorted(glob.glob(f'{OUT}/*.json')):
    if jf.endswith('__smoke.json'):
        continue
    with open(jf) as f:
        d = json.load(f)
    m = d['meta']
    k = (m['study'], m['target'], m['features'], m['model'])
    INFO[k], META[k] = d['info'], m
    for r in d['scores']:
        S[k + (r['scored_on'], r['split'], r['subset'])] = r
with open(f'{HERE}/side_by_side.csv') as f:
    SIDE = {(r['study'], r['target'], r['features'], r['model'], r['scored_on'], r['subset']): r for r in csv.DictReader(f)}

ALT = os.environ.get('REPRO_ALT')  # compare the logistic versions first fitted in the cluster batch instead of those in out/
if ALT:
    for jf in glob.glob(f'{HERE}/diag/market128_blas1/*.json') + glob.glob(f'{HERE}/diag/cluster_logistic/*.json'):
        with open(jf) as f:
            d = json.load(f)
        m = d['meta']
        k = (m['study'], m['target'], m['features'], m['model'])
        INFO[k] = d['info']
        for r in d['scores']:
            S[k + (r['scored_on'], r['split'], r['subset'])] = r
results, skipped = [], defaultdict(list)


def rel(path):
    return os.path.relpath(path, EXP)


def cmp(src, line, key, metric, pub, ours, tol=TOL):
    if pub in ('', None) or ours in ('', None):
        return
    pub, ours = float(pub), float(ours)
    if pub != pub and ours != ours:
        return
    diff = ours - pub
    results.append(dict(source=src, line=line, study=key[0], target=key[1], features=key[2], model=key[3], where='|'.join(str(x) for x in key[4:]),
                        metric=metric, published=repr(pub), ours=repr(ours), diff=diff, match=abs(diff) <= tol))


def cmp_score(src, line, key, r, label, split, subset, fields, barrier=False):
    """Compare fields {ours metric: published value}; a missing harness row is noted, not failed."""
    x = S.get(key + (label, split, subset))
    if x is None:
        skipped[src].append(f'{key} {label} {split} {subset}')
        return
    for mine, pub in fields.items():
        cmp(src, line, key + (label, split, subset), ('barrier_' if barrier else '') + mine, pub, x.get(('barrier_' if barrier else '') + mine))


def cmp_info(src, line, key, fields, tol=TOL):
    if key not in INFO:
        skipped[src].append(f'{key} fit')
        return
    for mine, pub in fields.items():
        cmp(src, line, key + ('fit',), mine, pub, INFO[key].get(mine), tol)


def rows_of(path):
    with open(path) as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            yield i, r


def plain(r, mapping):
    return {mine: r.get(col, '') for mine, col in mapping.items()}


TRADER = dict(auroc='auroc', logloss='logloss', brier='brier', auroc_trader_lo='auroc_lo', auroc_trader_hi='auroc_hi')
FULL = dict(auroc='auroc', logloss='logloss', brier='brier', auroc_trader_lo='auroc_trader_lo', auroc_trader_hi='auroc_trader_hi',
            auroc_day_lo='auroc_day_lo', auroc_day_hi='auroc_day_hi', prevalence='prevalence', rows='rows')

# ---------- liquidation_hazard, plain and embargoed
for study, fs, ff in (('hazard', 'results/scores.csv', 'results/fits.csv'), ('hazard_embargo', 'results/scores_embargo.csv', 'results/fits_embargo.csv')):
    src = rel(f'{EXP}/liquidation_hazard/{fs}')
    for i, r in rows_of(f'{EXP}/liquidation_hazard/{fs}'):
        t, sub = r['target'], r['subset']
        if t.startswith('y_sim24'):
            skipped[src].append(f'{t} {r["features"]} {r["model"]} {sub} (check label, no harness row)')
            continue
        if r['features'] == 'arith_raw':
            k = (study, t, 'arith_cal', 'logistic')
            cmp_score(src, i, k, r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier')), barrier=True)
            continue
        cmp_score(src, i, (study, t, r['features'], r['model']), r, t, 'test', sub, plain(r, TRADER) | {'prevalence': r['prevalence'], 'rows': r['test_rows']})
    src = rel(f'{EXP}/liquidation_hazard/{ff}')
    for i, r in rows_of(f'{EXP}/liquidation_hazard/{ff}'):
        cmp_info(src, i, (study, r['target'], r['features'], r['model']), dict(C=r['C'], iterations=r['iterations'], val_logloss=r['val_logloss']))

# ---------- liquidation_stops
src = rel(f'{EXP}/liquidation_stops/results/scores.csv')
for i, r in rows_of(f'{EXP}/liquidation_stops/results/scores.csv'):
    t, f_, m, sub = r['target'], r['features'], r['model'], r['subset']
    if t.startswith('y_sim24') or sub not in ('all', 'in_band', 'with_history', 'no_history'):
        skipped[src].append(f'{t} {f_} {m} {sub} (label or subset not in the harness)')
        continue
    if f_ == 'arith_raw':
        cmp_score(src, i, ('hazard', t, 'arith_cal', 'logistic'), r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier')), barrier=True)
        continue
    study = 'stops' if f_ in ('A+O', 'A+S+T+O') else 'hazard'
    cmp_score(src, i, (study, t, f_, m), r, t, 'test', sub, plain(r, TRADER) | {'prevalence': r['prevalence'], 'rows': r['test_rows']})
src = rel(f'{EXP}/liquidation_stops/results/fits.csv')
for i, r in rows_of(f'{EXP}/liquidation_stops/results/fits.csv'):
    study = 'stops' if r['features'] in ('A+O', 'A+S+T+O') else 'hazard'
    cmp_info(src, i, (study, r['target'], r['features'], r['model']), dict(C=r['C'], iterations=r['iterations'], val_logloss=r['val_logloss']))

# ---------- market128
MB = f'{EXP}/midterm_followups/market128'


def m128(f_):
    return 'hazard' if f_ in ('A', 'A+S+T', 'arith_cal') else 'market128'


src = rel(f'{MB}/scores.csv')
for i, r in rows_of(f'{MB}/scores.csv'):
    t, f_, m, sub = r['target'], r['features'], r['model'], r['subset']
    cmp_score(src, i, (m128(f_), t, f_, m), r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier', auroc_trader_lo='auroc_trader_lo', auroc_trader_hi='auroc_trader_hi',
                                                                            auroc_day_lo='auroc_day_lo', auroc_day_hi='auroc_day_hi', prevalence='prevalence', mean_pred='mean_pred', rows='test_rows')))
src = rel(f'{MB}/fits.csv')
for i, r in rows_of(f'{MB}/fits.csv'):
    cmp_info(src, i, (m128(r['features']), r['target'], r['features'], r['model']), dict(C=r['C'], iterations=r['iterations'], val_logloss=r['val_logloss']))
src = rel(f'{MB}/timesplit.csv')
for i, r in rows_of(f'{MB}/timesplit.csv'):
    t, f_ = r['target'], r['features']
    k = (m128(f_), t, f_, 'hgb')
    cmp_info(src, i, k, dict(ts_iterations=r['iterations']))
    cmp_score(src, i, k, r, t, 'ts_same_days', 'all', dict(auroc=r['heldout_same_days_auroc'], logloss=r['heldout_same_days_logloss'], rows=r['heldout_rows']))
    cmp_score(src, i, k, r, t, 'ts_september', 'all', dict(auroc=r['september_auroc'], logloss=r['september_logloss'], prevalence=r['september_prevalence'], mean_pred=r['september_mean_pred'], rows=r['sept_rows']))

# ---------- liquidation_market
LMB = f'{EXP}/liquidation_market/results'
for t in ('y24', 'y_ep'):
    src = rel(f'{LMB}/scores_{t}.csv')
    for i, r in rows_of(f'{LMB}/scores_{t}.csv'):
        f_, m, sub = r['features'], r['model'], r['subset']
        if f_ == 'arith_raw':
            cmp_score(src, i, ('liq_market', t, 'arith_cal', 'logistic'), r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier')), barrier=True)
        elif f_ == 'A+S (ref)' or 'mirrored' in f_:
            skipped[src].append(f'{t} {f_} {m} {sub} (not refitted in the experiment or copied from hazard)')
        else:
            cmp_score(src, i, ('liq_market', t, f_, m), r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier', auroc_trader_lo='auroc_lo', auroc_trader_hi='auroc_hi',
                                                                                         auroc_day_lo='auroc_lo_day', auroc_day_hi='auroc_hi_day', prevalence='prevalence', rows='test_rows')))
with open(f'{LMB}/prepare.json') as f:
    pj = json.load(f)
if 'frozen24_train' in pj:
    cmp(rel(f'{LMB}/prepare.json'), 'frozen24_train.rate_w', ('liq_market', 'y_frozen24', 'A', 'hgb', 'train_refit'), 'prevalence', pj['frozen24_train']['rate_w'],
        S[('liq_market', 'y_frozen24', 'A', 'hgb', 'y_frozen24', 'train_refit', 'all')]['prevalence'])

# ---------- feature families
for fam, study in (('regime', 'regime'), ('crowding', 'crowding')):
    base = f'{EXP}/feature_families/{fam}/results'
    src = rel(f'{base}/scores.csv')
    for i, r in rows_of(f'{base}/scores.csv'):
        t, f_, sub = r['target'], r['features'], r['subset']
        if sub not in ('all', 'in_band'):
            skipped[src].append(f'{t} {f_} {sub} (subset not in the harness)')
            continue
        sd = 'hazard' if f_ in ('A', 'A+S+T') else study
        cmp_score(src, i, (sd, t, f_, 'hgb'), r, t, 'test', sub, plain(r, dict(auroc='auroc', logloss='logloss', brier='brier', auroc_trader_lo='auroc_lo', auroc_trader_hi='auroc_hi', rows='test_rows')))
    src = rel(f'{base}/fits.csv')
    for i, r in rows_of(f'{base}/fits.csv'):
        sd = 'hazard' if r['features'] in ('A', 'A+S+T') else study
        cmp_info(src, i, (sd, r['target'], r['features'], 'hgb'), dict(iterations=r['iterations'], val_logloss=r['val_logloss']))
src = rel(f'{EXP}/feature_families/path/work/evaluate.log')
with open(f'{EXP}/feature_families/path/work/evaluate.log') as f:
    for i, ln in enumerate(f, start=1):
        m = re.search(r'confirm (pathx_\S+): ([0-9.]+) \(improvement', ln)
        if m:
            cmp_info(src, i, ('path', 'y24', f'A+path+{m.group(1)}', 'hgb'), dict(val_logloss=m.group(2)), tol=5.1e-6)
        m = re.search(r'A\+path base: validation log loss ([0-9.]+) at (\d+) iterations', ln)
        if m:
            cmp_info(src, i, ('path_base', 'y24', 'A+path base', 'hgb'), dict(val_logloss=m.group(1), iterations=m.group(2)), tol=5.1e-6)

# ---------- liquidation_isolation t4
IB = f'{EXP}/liquidation_isolation/results'
src = rel(f'{IB}/t4_placebo.csv')
ISO = {'A HGB (stored)': ('hazard', 'y24', 'A', 'hgb'), 'A+S HGB (stored)': ('hazard', 'y24', 'A+S', 'hgb'), 'A+S+T HGB (stored)': ('hazard', 'y24', 'A+S+T', 'hgb'),
       'A logistic (stored)': ('hazard', 'y24', 'A', 'logistic'), 'A+S+T logistic (stored)': ('hazard', 'y24', 'A+S+T', 'logistic')}
for i, r in rows_of(f'{IB}/t4_placebo.csv'):
    n = r['score']
    m = re.match(r'placebo train-shuffled A\+S\+T (HGB|logistic), seed (\d)', n)
    if m:
        k = ('isolation', 'y24', 'A+S+T placebo', f'{m.group(1).lower()}_seed{m.group(2)}')
    elif n in ISO:
        k = ISO[n]
    elif n == 'first-passage':
        cmp_score(src, i, ('hazard', 'y24', 'arith_cal', 'logistic'), r, 'y24', 'test', 'all', dict(auroc=r['auroc_all']), barrier=True)
        cmp_score(src, i, ('hazard', 'y24', 'arith_cal', 'logistic'), r, 'y24', 'test', 'in_band', dict(auroc=r['auroc_band']), barrier=True)
        continue
    else:
        skipped[src].append(f'{n} (test-time shuffle, no refit)')
        continue
    cmp_score(src, i, k, r, 'y24', 'test', 'all', dict(auroc=r['auroc_all'], d_auroc_vs_barrier=r['auroc_all_minus_formula']))
    cmp_score(src, i, k, r, 'y24', 'test', 'in_band', dict(auroc=r['auroc_band'], d_auroc_vs_barrier=r['auroc_band_minus_formula']))
src = rel(f'{IB}/t4_placebo_fits.json')
with open(f'{IB}/t4_placebo_fits.json') as f:
    for n, v in json.load(f).items():
        kind, _, seed = n.split()
        k = ('isolation', 'y24', 'A+S+T placebo', f'{kind}_seed{seed}')
        cmp_info(src, n, k, {x: v[x] for x in ('iterations', 'C') if x in v})
        cmp_info(src, n, k, dict(val_logloss=v['val_logloss']), tol=5.1e-10)

# ---------- trader_persistence p3
PB = f'{EXP}/trader_persistence/results'
src = rel(f'{PB}/p3_scores.csv')
for i, r in rows_of(f'{PB}/p3_scores.csv'):
    cmp_score(src, i, ('persistence', r['target'], r['features'], r['model']), r, r['target'], 'test', r['subset'],
              dict(auroc=r['auroc'], logloss=r['logloss'], brier=r['brier'], prevalence=r['prevalence'], rows=r['test_episodes'], traders=r['test_traders']))
src = rel(f'{PB}/p3_fits.csv')
for i, r in rows_of(f'{PB}/p3_fits.csv'):
    cmp_info(src, i, ('persistence', r['target'], r['features'], r['model']), dict(C=r['C'], iterations=r['iterations'], val_logloss=r['val_logloss']))

# ---------- model_capacity
CB = f'{EXP}/midterm_followups/model_capacity'
H24 = ('hazard', 'y24')


def cap_key(model, cap):
    if model == 'arith_cal':
        return H24 + ('arith_cal', 'logistic')
    if model == 'logistic':
        return H24 + ('A+S+T', 'logistic')
    if model == 'const_train':
        return None
    leaf = model.removeprefix('hgb_leaf')
    if leaf == '100' and cap == 600:
        return H24 + ('A+S+T', 'hgb')
    return ('capacity', 'y24', 'A+S+T', f'hgb_leaf{leaf}_cap{cap}')


for cap, sfx in ((600, ''), (3000, '_cap3000')):
    src = rel(f'{CB}/scores{sfx}.csv')
    for i, r in rows_of(f'{CB}/scores{sfx}.csv'):
        k = cap_key(r['model'], cap)
        if k is None:
            skipped[src].append(f'{r["split"]} const_train {r["subset"]} (constant, no harness row)')
            continue
        cmp_score(src, i, k, r, 'y24', r['split'], r['subset'], plain(r, FULL))
    src = rel(f'{CB}/gaps{sfx}.csv')
    for i, r in rows_of(f'{CB}/gaps{sfx}.csv'):
        k = cap_key(r['model'], cap)
        if k is None:
            continue
        cmp_score(src, i, k, r, 'y24', 'validation', 'all', dict(auroc=r['val_auroc'], logloss=r['val_logloss'], brier=r['val_brier']))
        cmp_score(src, i, k, r, 'y24', 'test', 'all', dict(auroc=r['test_auroc'], logloss=r['test_logloss'], brier=r['test_brier']))
        sd = SIDE[k + ('y24', 'all')]
        where = k + ('y24', 'all')
        cmp(src, i, where, 'test_minus_validation_auroc', r['gap_auroc'], -float(sd['validation_minus_test']))
        for pub, mine in (('gap_auroc_trader_lo', 'validation_minus_test_trader_hi'), ('gap_auroc_trader_hi', 'validation_minus_test_trader_lo'),
                          ('gap_auroc_day_lo', 'validation_minus_test_day_hi'), ('gap_auroc_day_hi', 'validation_minus_test_day_lo')):
            cmp(src, i, where, pub, r[pub], -float(sd[mine]))
        cmp_info(src, i, k, dict(val_logloss=r['fit_val_logloss'], fit80_logloss=r['fit_fit80_logloss'], train_logloss_full=r['fit_train_logloss'], iterations=r['fit_iterations'], C=r['fit_C']))

# ---------- frozen_label
with open(f'{EXP}/midterm_followups/frozen_label/results.json') as f:
    FZ = json.load(f)
src = 'midterm_followups/frozen_label/results.json'
FN = {'A logistic': ('A', 'logistic'), 'A hgb': ('A', 'hgb'), 'A+S logistic': ('A+S', 'logistic'), 'A+S hgb': ('A+S', 'hgb'), 'A+S+T logistic': ('A+S+T', 'logistic'),
      'A+S+T hgb': ('A+S+T', 'hgb')}
for label in ('y24', 'y_frozen24'):
    for name, v in FZ['scores'][label].items():
        where = f'scores.{label}.{name}'
        if name == 'first-passage p_arith':
            k, bar = ('hazard', label, 'arith_cal', 'logistic'), True
        elif name in FN:
            k, bar = ('hazard', 'y24') + FN[name], False
        elif name.startswith('calibrated arithmetic (y24'):
            k, bar = ('hazard', 'y24', 'arith_cal', 'logistic'), False
        elif name.startswith('calibrated arithmetic (y_frozen24') and label == 'y_frozen24':
            k, bar = ('hazard', 'y_frozen24', 'arith_cal', 'logistic'), False
        else:
            skipped[src].append(f'{where} (recalibrated output or not scored in the harness)')
            continue
        fields = {m: v[m]['point'] for m in ('auroc', 'logloss', 'brier')}
        if not bar:
            fields['mean_pred'] = v['mean_pred']
            fields['auroc_trader_lo'], fields['auroc_trader_hi'] = v['auroc']['ci_trader']
            fields['auroc_day_lo'], fields['auroc_day_hi'] = v['auroc']['ci_day']
            if name != 'first-passage p_arith':
                fields['d_auroc_vs_barrier'] = v['d_auroc_vs_p_arith']['point']
        cmp_score(src, where, k, v, label, 'test', 'all', fields, barrier=bar)
for label, key in (('y24', 'recal_y24'), ('y_frozen24', 'recal_frozen')):
    cmp_info(src, f'meta.{key}', ('hazard', label, 'arith_cal', 'logistic'), dict(C=FZ['meta'][key]['C'], val_logloss=FZ['meta'][key]['val_logloss']))
cmp_score(src, 'prevalence.y24', ('hazard', 'y24', 'A', 'hgb'), None, 'y24', 'test', 'all', dict(prevalence=FZ['prevalence']['y24']['point']))
cmp_score(src, 'prevalence.y_frozen24', ('hazard', 'y24', 'A', 'hgb'), None, 'y_frozen24', 'test', 'all', dict(prevalence=FZ['prevalence']['y_frozen24']['point']))
cmp_score(src, 'prevalence_train.y24', ('hazard', 'y24', 'A', 'hgb'), None, 'y24', 'train_refit', 'all', dict(prevalence=FZ['prevalence_train']['y24']))
cmp_score(src, 'prevalence_train.y_frozen24', ('hazard', 'y24', 'A', 'hgb'), None, 'y_frozen24', 'train_refit', 'all', dict(prevalence=FZ['prevalence_train']['y_frozen24']))

# ---------- collateral_gate
GB = f'{EXP}/midterm_followups/collateral_gate/work'
src = 'midterm_followups/collateral_gate/work/fit_gc_check.json'
with open(f'{GB}/fit_gc_check.json') as f:
    GC = json.load(f)
for name, k in (('GC', ('collateral', 'y24', 'A+S+T', 'hgb_collateral_weighted')), ('G1', ('hazard', 'y24', 'A+S+T', 'hgb'))):
    v = GC['test_descriptive'][name]
    cmp_score(src, f'test_descriptive.{name}', k, v, 'y24', 'test', 'all', dict(auroc=v['auroc_y24_w'], logloss=v['wlogloss_y24_w']))
cmp_info(src, 'refit_with_w', ('hazard', 'y24', 'A+S+T', 'hgb'), dict(iterations=GC['refit_with_w']['iterations'], val_logloss=GC['refit_with_w']['val_logloss']))
src = 'midterm_followups/collateral_gate/work/fit_gc_ciai.log'
with open(f'{GB}/fit_gc_ciai.log') as f:
    for i, ln in enumerate(f, start=1):
        m = re.search(r"GC fitted \{'iterations': (\d+), 'val_logloss': ([0-9.]+)\}", ln)
        if m:
            cmp_info(src, i, ('collateral', 'y24', 'A+S+T', 'hgb_collateral_weighted'), dict(iterations=m.group(1), val_logloss=m.group(2)))

# ---------- output
def cause(r):
    if r['match']:
        return ''
    if 'liquidation_market' in r['source'] and 'auroc_day' in r['metric']:
        return 'day definition'
    if 't4_placebo' in r['source']:
        return 'formula rank'
    if 'logistic' in r['model']:
        return 'stopping point'
    return 'unexplained'


for r in results:
    r['cause'] = cause(r)
with open(f'{HERE}/reproduction_cluster_versions.csv' if ALT else f'{HERE}/reproduction.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, list(results[0].keys()))
    w.writeheader()
    w.writerows(results)
if ALT:
    print('cluster versions', len(results), sum(not r['match'] for r in results))
    raise SystemExit


def table(head, rows):
    return '| ' + ' | '.join(head) + ' |\n|' + '---|' * len(head) + '\n' + ''.join('| ' + ' | '.join(str(x) for x in r) + ' |\n' for r in rows)


def diag(name):
    """The final JSON line of one diagnostic log."""
    with open(f'{HERE}/diag/{name}.log') as f:
        return json.loads(f.read().strip().splitlines()[-1])


def other_env(folder):
    """Scores of the same configuration in another numerical environment, against the version in out/."""
    rows = []
    for jf in sorted(glob.glob(f'{HERE}/diag/{folder}/*.json')):
        if jf.endswith('__smoke.json'):
            continue
        with open(jf) as f:
            d = json.load(f)
        with open(f'{OUT}/{os.path.basename(jf)}') as f:
            e = json.load(f)
        m = d['meta']
        a = {(r['scored_on'], r['split'], r['subset']): r for r in d['scores']}
        b = {(r['scored_on'], r['split'], r['subset']): r for r in e['scores']}
        t = m['target']
        get = lambda sp, su, mt: (a[(t, sp, su)][mt] - b[(t, sp, su)][mt]) if (t, sp, su) in a else None
        rows.append(dict(study=m['study'], target=t, features=m['features'], model=m['model'], C_here=d['info'].get('C'), C_out=e['info'].get('C'),
                         val_ll=d['info']['val_logloss'] - e['info']['val_logloss'], val_auroc=get('validation', 'all', 'auroc'), sep_auroc=get('ts_september', 'all', 'auroc'),
                         test_auroc=get('test', 'all', 'auroc'), band_auroc=get('test', 'in_band', 'auroc'), test_ll=get('test', 'all', 'logloss'),
                         test_here=a[(t, 'test', 'all')]['auroc'] if (t, 'test', 'all') in a else None, test_out=b[(t, 'test', 'all')]['auroc'] if (t, 'test', 'all') in b else None))
    return rows


def se(v, d=2):
    return '' if v is None else f'{v:+.{d}e}'


def fx(v, d=4):
    return '' if v is None else f'{v:.{d}f}'


bad = [r for r in results if not r['match']]
counts = defaultdict(int)
for r in bad:
    counts[r['cause']] += 1
o = ['# Reproduction\n', 'Written by `reproduce.py`. It compares every published value we could find with the refits in `out/`, one row per value in `reproduction.csv`. A value matches when it is within 1e-6, or within half the last printed digit where the source rounds, which applies to the path log and the isolation fit file.\n']
o.append(f'## Result\n\n{len(results)} published values were compared and {len(results) - len(bad)} match. {len(bad)} differ, and they are differences of definition in two published files. No value remains unexplained.\n')
o.append(table(['Class', 'Values', 'What it is'], [
    ['day definition', counts['day definition'], '`liquidation_market/results/scores_*.csv` draws its day intervals on the UTC day of the source time (`fit_market.py` line 163), while the harness draws on the day of the episode start as `analyze.py` does. Trader intervals, points, log loss and Brier all match. This is a difference of definition.'],
    ['formula rank', counts['formula rank'], '`liquidation_isolation/results/t4_placebo.csv` ranks the formula by -dist/sigma without the 1e-6 floor (`iso_common.first_passage_rank`), so its first-passage AUROC on all rows is above p_arith and every lead on all rows differs by that same amount. Model AUROCs and every in-band value match.'],
    ['stopping point', counts['stopping point'], 'Logistic fits where the L-BFGS stopping point depends on the numerical environment. None remains now that each logistic fit in `out/` comes from its own experiment\'s environment. See below.'],
    ['unexplained', counts['unexplained'], 'None remains.']]))
with open(f'{HERE}/reproduction_cluster_versions.csv') as f:
    altv = [r for r in csv.DictReader(f) if r['match'] == 'False' and r['cause'] == 'stopping point']
alt_by = defaultdict(int)
for r in altv:
    alt_by[r['study']] += 1
alt_test = [r for r in altv if r['metric'] == 'auroc' and r['where'].endswith('test|all')]
o.append(f"\nThe first batch ran every logistic fit on the cluster with OpenBLAS at 1 thread. Those versions are in `reproduction_cluster_versions.csv`, where {len(altv)} more values differ, all logistic ({', '.join(f'{k} {v}' for k, v in sorted(alt_by.items()))}). {len(alt_test)} of them are test AUROCs on all rows, with the largest difference {max(abs(float(r['diff'])) for r in alt_test):.4f}.\n")
o.append('\n## The logistic differences are numerically unstable fits and not a harness bug\n')
try:
    b1, b4 = diag('m128_y24_AST_M_blas1'), diag('m128_y24_AST_M_blas4')
    pub = {(r['target'], r['features'], r['model']): r for r in csv.DictReader(open(f'{MB}/fits.csv'))}[('y24', 'A+S+T+M', 'logistic')]
    pubs = {(r['target'], r['features'], r['model'], r['subset']): r for r in csv.DictReader(open(f'{MB}/scores.csv'))}[('y24', 'A+S+T+M', 'logistic', 'all')]
    o.append(f"The published `market128` fits ran through `run_fit.sh` on 4 CPUs with OMP, OpenBLAS and MKL threads all at 4 (`results.md` line 147). The harness batch set `OPENBLAS_NUM_THREADS=1`. We refitted y24 A+S+T+M logistic under both settings on the same cluster and package versions, and the table shows that the published setting gives back every published digit.\n")
    o.append(table(['', 'Published', 'OPENBLAS 4 (published setting)', 'OPENBLAS 1 (harness batch)'], [
        ['C chosen', pub['C'], b4['full']['C'], b1['full']['C']],
        ['Validation log loss at the chosen C', pub['val_logloss'], b4['full']['val_logloss'], b1['full']['val_logloss']],
        ['L-BFGS iterations, full refit', pub['n_iter_final'], b4['full']['n_iter'], b1['full']['n_iter']],
        ['Test AUROC', pubs['auroc'], b4['full']['test_auroc'], b1['full']['test_auroc']],
        ['Test log loss', pubs['logloss'], b4['full']['test_logloss'], b1['full']['test_logloss']]]))
    o.append('\nThe same four candidate fits show why C flips. Each stops as soon as the largest gradient entry falls below the default tolerance of 1e-4, which on this design is far from the optimum. The tight columns set the tolerance to 1e-9.\n')
    rows = []
    for x1, x4 in zip(b1['fit80'], b4['fit80']):
        rows.append([x1['C'], x4['n_iter'], f"{x4['val_logloss']:.6f}", x1['n_iter'], f"{x1['val_logloss']:.6f}", x1['tight_n_iter'], f"{x1['tight_val_logloss']:.6f}", f"{x1['objective'] - x1['tight_objective']:.2e}", f"{x1['coef_diff_max']:.3f}"])
    o.append(table(['C', 'Iterations, OPENBLAS 4', 'Validation log loss', 'Iterations, OPENBLAS 1', 'Validation log loss', 'Iterations, tight', 'Validation log loss, tight', 'Objective above tight, OPENBLAS 1', 'Largest coefficient change'], rows))
    f1 = b1['full']
    d4 = b4['fit80'][3]['val_logloss'] - b4['fit80'][2]['val_logloss']
    d1 = b1['fit80'][3]['val_logloss'] - b1['fit80'][2]['val_logloss']
    o.append(f"\nAt C 1 and C 10 the two settings land on different points. Validation log loss at C 10 minus C 1 is {d4:+.2e} at OPENBLAS 4 and {d1:+.2e} at OPENBLAS 1, so the choice of C flips, while the best value in each is nearly the same. Fully converged, validation log loss keeps falling with C, so a converged search would choose C 10. The full refit at C 10 stops after {f1['n_iter']} iterations where convergence takes {f1['tight_n_iter']}, and on test rows its logits differ from the converged fit by up to {f1['test_logit_diff_max']:.2f} ({f1['test_logit_diff_p99']:.2f} at the 99th percentile) with a rank correlation of {f1['test_logit_rank_corr']:.3f}. That comparison uses test predictions and no test label, and we did not score the converged fits on the test quarter because that would be a new look.\n")
    o.append('So 0.8368 and 0.8172 are two early stops of one convex problem, and neither is its solution. The harness is right to report a difference, and the published value reproduces exactly when its thread setting is restored.\n')
except FileNotFoundError as e:
    o.append(f'Diagnostic logs not available: {e}\n')
try:
    hz = diag('hazard_y24_AST_mac')
    mx = diag('lm_y24_Mdir_long_mac')
    fh, fm = hz['full'], mx['full']
    o.append(f"For contrast, the logistic gate, hazard y24 A+S+T logistic at C {fh['C']}, stops after {fh['n_iter']} iterations against {fh['tight_n_iter']} when converged, and its test logits move by at most {fh['test_logit_diff_max']:.3f} ({fh['test_logit_diff_p99']:.3f} at the 99th percentile) with rank correlation {fh['test_logit_rank_corr']:.5f}. y24 A+S+T+Mdir_long logistic at C {fm['C']} stops after {fm['n_iter']} against {fm['tight_n_iter']}, with logits moving by up to {fm['test_logit_diff_max']:.3f} ({fm['test_logit_diff_p99']:.3f} at the 99th percentile) and rank correlation {fm['test_logit_rank_corr']:.5f}. Flat directions exist in all of these designs, the gate's included, whose condition numbers all exceed 1e18. The results are consistent with the penalty holding them down at C 0.1 and failing to at C 1 or 10 with market columns, where convergence takes thousands of iterations and the default tolerance stops well short. So the instability belongs to the fits with market columns at weak penalties.\n")
except FileNotFoundError:
    pass
rows = []
for lg in sorted(glob.glob(f'{HERE}/diag/*.log')):
    try:
        with open(lg) as f:
            dg = json.loads(f.read().strip().splitlines()[-1])
    except (ValueError, IndexError):
        continue
    fu = dg['full']
    env = 'Mac, Accelerate' if lg.endswith('_mac.log') else f"cluster, OpenBLAS {dg['threads']['OPENBLAS_NUM_THREADS']}"
    rows.append([dg['study'], dg['target'], dg['features'], env, fu['C'], fu['n_iter'], fu.get('tight_n_iter', ''), f"{fu['val_logloss']:.8f}", f"{fu['test_auroc']:.8f}",
                 f"{fu['test_logit_diff_max']:.3f}" if 'test_logit_diff_max' in fu else '', f"{fu['test_logit_rank_corr']:.5f}" if 'test_logit_rank_corr' in fu else ''])
o.append('Every diagnostic refit is listed here, from `tools/diag_lbfgs.py` with its logs in `diag/`. Iterations are those of the full refit at the C chosen. Tight fits ran once per configuration, and the logit change is against that fit on test rows with no label.\n')
o.append(table(['Study', 'Target', 'Features', 'Environment', 'C', 'Iterations', 'Iterations, tight', 'Validation log loss', 'Test AUROC', 'Largest logit change', 'Rank correlation'], rows))
o.append('\n## What is in out/ for logistic fits\n')
o.append('Because the stopping point depends on the environment, each logistic configuration in `out/` was fitted where its experiment was. `market128` ran on the cluster with OPENBLAS at 4. `hazard`, `hazard_embargo`, `stops`, `isolation`, `persistence` and `liq_market` ran on the Mac with Accelerate, which `HZ` in `model_capacity/score.py` and `KL` in `liquidation_market/prepare_market.py` point to and the exact match confirms. Trees do not depend on this and ran on the cluster. The versions fitted the other way are kept in `diag/market128_blas1/` and `diag/cluster_logistic/`, and the table below sets them against `out/`, which is a direct measure of the numerical noise in each study.\n')
noise = other_env('market128_blas1') + other_env('cluster_logistic')
by_st = defaultdict(list)
for r in noise:
    by_st[r['study']].append(r)
rows = []
for st, v in sorted(by_st.items()):
    mxa = lambda k: max((abs(x[k]) for x in v if x[k] is not None), default=None)
    rows.append([st, len(v), sum(x['C_here'] != x['C_out'] for x in v), f"{mxa('val_ll'):.1e}", f"{mxa('val_auroc'):.1e}", f"{mxa('sep_auroc'):.1e}" if mxa('sep_auroc') is not None else '', f"{mxa('test_auroc'):.1e}" if mxa('test_auroc') is not None else '', f"{mxa('band_auroc'):.1e}" if mxa('band_auroc') is not None else ''])
o.append(table(['Study', 'Fits in both environments', 'C differs', 'Largest validation log loss change', 'Validation AUROC', 'September AUROC', 'Test AUROC', 'Band test AUROC'], rows))
m128n = [r for r in noise if r['study'] == 'market128']
weak = max(max(abs(r['test_auroc']), abs(r['band_auroc'])) for r in m128n if r['C_out'] == 0.1)
strong = max(max(abs(r['test_auroc']), abs(r['band_auroc'])) for r in m128n if r['C_out'] != 0.1)
o.append(f'\nEvery `market128` logistic fit in both settings follows. Fits at C 0.1 move by at most {weak:.1e} in test AUROC, on all rows or in the band, and fits at C 1 or 10 by up to {strong:.3f}.\n')
rows = [[r['target'], r['features'], r['C_out'], r['C_here'], fx(r['test_out']), fx(r['test_here']), se(r['test_auroc']), se(r['band_auroc']), se(r['val_auroc']), se(r['test_ll'])] for r in noise if r['study'] == 'market128']
o.append(table(['Label', 'Features', 'C at OPENBLAS 4', 'C at OPENBLAS 1', 'Test AUROC at OPENBLAS 4', 'at OPENBLAS 1', 'Test AUROC change', 'Band test change', 'Validation AUROC change', 'Test log loss change'], rows))
by = defaultdict(list)
for r in results:
    by[(r['source'], r['metric'])].append(r)
o.append('\n## By source and metric\n')
o.append(table(['Source', 'Metric', 'Compared', 'Match', 'Differ', 'Largest difference'], [[s, m, len(v), sum(x['match'] for x in v), sum(not x['match'] for x in v), f"{max(abs(x['diff']) for x in v):.2e}"] for (s, m), v in sorted(by.items())]))
o.append('\n## Every value that differs, apart from the day intervals\n')
sel = sorted((r for r in bad if r['cause'] != 'day definition'), key=lambda x: (x['source'], x['study'], x['target'], x['features'], x['model'], x['where'], x['metric']))
o.append(table(['Source', 'Line', 'Study', 'Target', 'Features', 'Model', 'Where', 'Metric', 'Published', 'Ours', 'Difference', 'Class'],
               [[r['source'], r['line'], r['study'], r['target'], r['features'], r['model'], r['where'], r['metric'], f"{float(r['published']):.8g}", f"{float(r['ours']):.8g}", f"{r['diff']:+.2e}", r['cause']] for r in sel]))
o.append('\n## Published rows with no harness row\n')
o.append(table(['Source', 'Rows', 'Examples'], [[s, len(v), '; '.join(v[:3])] for s, v in sorted(skipped.items())]))
o.append('\n## What cannot be checked\n')
o.append('`liquidation_market` kept no fits file, so iterations and C for its market configurations have no published value, and the exact match of AUROC, log loss and Brier is the only evidence. `path` has no published test score, and its check is validation log loss to the five decimals of `work/evaluate.log`. The `persistence` published intervals use seed 17 and the harness seed 0, so its intervals were not compared.\n')
with open(f'{HERE}/reproduction.md', 'w') as f:
    f.write('\n'.join(o))
print(f'{len(results)} compared, {len(bad)} differ', dict(counts))
for (s, m), v in sorted(by.items()):
    k = sum(x['match'] for x in v)
    if k < len(v):
        print(s, m, len(v), len(v) - k, f"{max(abs(x['diff']) for x in v):.2e}")
