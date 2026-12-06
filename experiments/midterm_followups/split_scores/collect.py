"""Gather out/*.json and out/*.npz into scores_long.csv (every label, split, subset and metric), side_by_side.csv and side_by_side.md
(one row per study, target, features, model, label and subset, with the barrier on the same rows). Standard library and numpy only.
Run it, then reproduce.py, then it again, so test_published says which test scores have a published value to compare with.
Intervals are the 2.5 and 97.5 percentiles of the stored AUROC draws, 200 whole-trader draws and 200 calendar-day draws. Validation minus
test and the excess decay pair test draw b with validation draw b, as model_capacity/score.py does for its gaps; the two draws
resample different rows, so the pairing only combines them. Usage: python -B collect.py"""
import csv
import glob
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('SPLIT_OUT', f'{HERE}/out')
SPLITS = ('train', 'validation', 'ts_september', 'test')
SUBSETS = ('all', 'in_band')
DRAWS = 200
INFO = ('iterations', 'C', 'ts_iterations', 'ts_C', 'val_logloss', 'train_logloss_full', 'fit80_logloss', 'cap_binds')
BARRIER_LABELS = ('y24', 'y_ep', 'y_half', 'y_frozen24')
GATES = {('hazard', 'y24', 'A+S+T', 'hgb'): 'tree gate', ('hazard', 'y24', 'A+S+T', 'logistic'): 'logistic gate',
         ('hazard', 'y24', 'A', 'logistic'): 'position-only gate', ('hazard', 'y_half', 'A+S+T', 'hgb'): 'half-loss gate',
         ('collateral', 'y24', 'A+S+T', 'hgb_collateral_weighted'): 'collateral-weighted'}


def published_tests():
    """(study, target, features, model, label, subset) with a published test AUROC, from reproduce.py's output when it exists."""
    seen = set()
    if os.path.exists(f'{HERE}/reproduction.csv'):
        with open(f'{HERE}/reproduction.csv') as f:
            for r in csv.DictReader(f):
                w = r['where'].split('|')
                if len(w) == 3 and w[1] == 'test' and r['metric'] in ('auroc', 'barrier_auroc'):
                    seen.add((r['study'], r['target'], r['features'], r['model'], w[0], w[2]) if r['metric'] == 'auroc' else ('barrier', w[0], w[2]))
    return seen


def note(m):
    n = []
    f, mod = m['features'], m['model']
    if mod.startswith('logistic'):
        n.append('OpenBLAS 4' if m['study'] == 'market128' else 'run on the Mac')
    if m['study'] in ('market128', 'liq_market') and mod == 'logistic' and 'M' in f:
        n.append('logistic with market columns, stopping point moves')
    if any(x in f for x in ('placebo', 'shuffled', 'shift', 'day-open')):
        n.append('placebo')
    if m['study'] == 'isolation':
        n.append('train, validation and September on shuffled rows')
    if m['study'] == 'persistence':
        n.append('episode rows, barrier at the first decision')
    if m['study'] in ('path', 'path_base'):
        n.append('validation only')
    return '; '.join(n)


def ci(v):
    v = v[np.isfinite(v)]
    return [float(x) for x in np.percentile(v, [2.5, 97.5])] if len(v) else [float('nan')] * 2


def intervals(v):
    """(trader lo, trader hi, day lo, day hi) of one array of 1 + 2 DRAWS values."""
    return ci(v[1:1 + DRAWS]) + ci(v[1 + DRAWS:])


def load():
    long_rows, configs = [], []
    for jf in sorted(glob.glob(f'{OUT}/*.json')):
        tag = os.path.basename(jf)[:-5]
        if tag.endswith('__smoke'):
            continue
        with open(jf) as f:
            d = json.load(f)
        z = np.load(jf[:-5] + '.npz')
        info = d['info']
        if not any(r['split'] == 'test' for r in d['scores']):
            assert 'pred|test' not in z.files and 'pred|test_fit80' not in z.files, f'test predictions kept for {tag}'
        for r in d['scores']:
            long_rows.append(dict(tag=tag, **r, **{k: info.get(k, '') for k in INFO}))
        configs.append((tag, d, {k: z[k] for k in z.files if not k.startswith('pred|')}))
    return long_rows, configs


def side_rows(tag, d, arrays, published):
    out = []
    meta, info = d['meta'], d['info']
    by = {(r['scored_on'], r['split'], r['subset']): r for r in d['scores']}
    for label in sorted({r['scored_on'] for r in d['scores']}):
        for sub in SUBSETS:
            r = dict(gate=GATES.get((meta['study'], meta['target'], meta['features'], meta['model']), ''), study=meta['study'],
                     target=meta['target'], features=meta['features'], model=meta['model'], scored_on=label, subset=sub,
                     embargo=meta.get('embargo', ''), tag=tag, test_scored=(label, 'test', sub) in by,
                     test_published=(meta['study'], meta['target'], meta['features'], meta['model'], label, sub) in published, note=note(meta))
            for k in ('iterations', 'C', 'ts_iterations', 'ts_C', 'val_logloss', 'cap_binds'):
                r[k] = info.get(k, '')
            A = {}
            for s in SPLITS:
                x = by.get((label, s, sub))
                if x is None:
                    continue
                r[f'rows_{s}'], r[f'prevalence_{s}'] = x['rows'], x['prevalence']
                r[f'auroc_{s}'], r[f'barrier_auroc_{s}'] = x['auroc'], x['barrier_auroc']
                r[f'lead_{s}'] = x['auroc'] - x['barrier_auroc']
                r[f'accuracy_{s}'], r[f'barrier_accuracy_{s}'] = x['accuracy'], x['barrier_accuracy']
                r[f'majority_accuracy_{s}'] = x['majority_accuracy']
                m, b = arrays[f'{label}|{s}|{sub}|model'], arrays[f'{label}|{s}|{sub}|barrier']
                A[s] = (m, b)
                # the stored lead draws reproduce the intervals score_config wrote
                t0, t1, d0, d1 = intervals(m - b)
                assert abs(t0 - x['d_auroc_vs_barrier_trader_lo']) < 1e-12 and abs(d1 - x['d_auroc_vs_barrier_day_hi']) < 1e-12, tag
                r[f'lead_{s}_trader_lo'], r[f'lead_{s}_trader_hi'], r[f'lead_{s}_day_lo'], r[f'lead_{s}_day_hi'] = t0, t1, d0, d1
            if 'train' in A and 'validation' in A:
                r['train_minus_validation'] = r['auroc_train'] - r['auroc_validation']
                r['barrier_train_minus_validation'] = r['barrier_auroc_train'] - r['barrier_auroc_validation']
            if 'validation' in A and 'test' in A:
                mv, bv = A['validation']
                mt, bt = A['test']
                r['validation_minus_test'] = float(mv[0] - mt[0])
                r['barrier_validation_minus_test'] = float(bv[0] - bt[0])
                r['excess_decay'] = r['validation_minus_test'] - r['barrier_validation_minus_test']
                for name, v in (('validation_minus_test', mv - mt), ('barrier_validation_minus_test', bv - bt),
                                ('excess_decay', (mv - mt) - (bv - bt))):
                    r[f'{name}_trader_lo'], r[f'{name}_trader_hi'], r[f'{name}_day_lo'], r[f'{name}_day_hi'] = intervals(v)
            out.append(r)
    return out


def barrier_rows(tag, d, arrays, label, published):
    """The barrier itself as a row, read from the barrier columns of the one-input recalibration on the same rows."""
    out = []
    by = {(r['split'], r['subset']): r for r in d['scores'] if r['scored_on'] == label}
    for sub in SUBSETS:
        r = dict(gate='barrier gate', study='barrier', target=label, features='p_arith', model='formula', scored_on=label, subset=sub,
                 embargo=False, tag=tag, test_scored=('test', sub) in by, test_published=('barrier', label, sub) in published, note='')
        A = {}
        for s in SPLITS:
            x = by.get((s, sub))
            if x is None:
                continue
            r[f'rows_{s}'], r[f'prevalence_{s}'] = x['rows'], x['prevalence']
            r[f'auroc_{s}'], r[f'barrier_auroc_{s}'] = x['barrier_auroc'], x['barrier_auroc']
            r[f'lead_{s}'] = 0.0
            r[f'accuracy_{s}'], r[f'barrier_accuracy_{s}'] = x['barrier_accuracy'], x['barrier_accuracy']
            r[f'majority_accuracy_{s}'] = x['majority_accuracy']
            A[s] = arrays[f'{label}|{s}|{sub}|barrier']
        r['train_minus_validation'] = r['barrier_train_minus_validation'] = r['auroc_train'] - r['auroc_validation']
        r['validation_minus_test'] = r['barrier_validation_minus_test'] = r['auroc_validation'] - r['auroc_test']
        r['excess_decay'] = 0.0
        for name in ('validation_minus_test', 'barrier_validation_minus_test'):
            r[f'{name}_trader_lo'], r[f'{name}_trader_hi'], r[f'{name}_day_lo'], r[f'{name}_day_hi'] = intervals(A['validation'] - A['test'])
        out.append(r)
    return out


def write_csv(path, rows, first=()):
    cols = list(first)
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, cols, restval='')
        w.writeheader()
        w.writerows(rows)
    return cols


def num(v, n=3, sign=False):
    if v == '' or v is None or (isinstance(v, float) and not np.isfinite(v)):
        return ''
    return f'{v:+.{n}f}' if sign else f'{v:.{n}f}'


def band(r, name, n=3):
    """Trader and day intervals, compact."""
    if f'{name}_trader_lo' not in r:
        return ''
    return f"t {num(r[f'{name}_trader_lo'], n, True)},{num(r[f'{name}_trader_hi'], n, True)}; d {num(r[f'{name}_day_lo'], n, True)},{num(r[f'{name}_day_hi'], n, True)}"


HEAD = ('gate', 'label', 'features', 'model', 'note', 'test published', 'it or C', 'AUROC train', 'val', 'Sep', 'test', 'barrier val', 'Sep', 'test', 'lead val', 'lead Sep', 'lead test', 'lead test intervals',
        'acc test', 'barrier', 'majority', 'train-val', 'val-test', 'barrier val-test', 'excess decay', 'excess decay intervals')


def md_row(r):
    it = r.get('iterations', '') if r.get('iterations', '') != '' else r.get('C', '')
    pub = '' if not r['test_scored'] else ('yes' if r['test_published'] else 'no')
    return [r['gate'], f"{r['target']} on {r['scored_on']}" if r['target'] != r['scored_on'] else r['scored_on'], r['features'], r['model'], r['note'], pub, str(it),
            num(r.get('auroc_train')), num(r.get('auroc_validation')), num(r.get('auroc_ts_september')), num(r.get('auroc_test')),
            num(r.get('barrier_auroc_validation')), num(r.get('barrier_auroc_ts_september')), num(r.get('barrier_auroc_test')),
            num(r.get('lead_validation'), 3, True), num(r.get('lead_ts_september'), 3, True), num(r.get('lead_test'), 3, True), band(r, 'lead_test'),
            num(r.get('accuracy_test')), num(r.get('barrier_accuracy_test')), num(r.get('majority_accuracy_test')),
            num(r.get('train_minus_validation'), 3, True), num(r.get('validation_minus_test'), 3, True), num(r.get('barrier_validation_minus_test'), 3, True),
            num(r.get('excess_decay'), 3, True), band(r, 'excess_decay')]


def write_md(path, side):
    order = []
    for r in side:
        if r['study'] not in order:
            order.append(r['study'])
    with open(path, 'w') as f:
        f.write('# Side by side\n\nGenerated by collect.py from out/. AUROC on each split beside the barrier on the same rows. "Sep" is ts_september. '
                'Lead is the model minus the barrier. Intervals are 95% from the stored draws, trader (t) then day (d). See results.md for how to read each column. '
                'A blank test column means the configuration was never scored on the test quarter.\n')
        for study in ['barrier'] + [s for s in order if s != 'barrier']:
            for sub in SUBSETS:
                rows = [r for r in side if r['study'] == study and r['subset'] == sub]
                if not rows:
                    continue
                f.write(f'\n## {study}, subset {sub}\n\n| ' + ' | '.join(HEAD) + ' |\n|' + '---|' * len(HEAD) + '\n')
                for r in rows:
                    f.write('| ' + ' | '.join(md_row(r)) + ' |\n')


def main():
    long_rows, configs = load()
    write_csv(f'{HERE}/scores_long.csv', long_rows, first=('tag', 'study', 'target', 'features', 'model', 'embargo', 'scored_on', 'split', 'subset'))
    side = []
    by_tag = {tag: (d, a) for tag, d, a in configs}
    published = published_tests()
    for label in BARRIER_LABELS:
        tag = f'hazard__{label}__arith_cal__logistic'
        side += barrier_rows(tag, *by_tag[tag], label, published)
    for tag, d, arrays in configs:
        side += side_rows(tag, d, arrays, published)
    write_csv(f'{HERE}/side_by_side.csv', side, first=('gate', 'study', 'target', 'features', 'model', 'scored_on', 'subset'))
    write_md(f'{HERE}/side_by_side.md', side)
    print(f'{len(configs)} configurations, {len(long_rows)} score rows, {len(side)} side-by-side rows')


if __name__ == '__main__':
    main()
