"""Collect the learning curves: learning_curve.csv, learning_curve.md and the reproduction checks against the core table.
Means over the five trader permutations; repeat_sd is the spread between permutations. Intervals resample test or
September rows only (trader draws 1..200, day draws 201..400, paired across sizes), so they leave out permutation noise."""
import csv
import glob
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{HERE}/out'
CORE = f'{HERE}/../split_scores/out'
STUDY = {'A+S+T+O': 'stops'}


def ci(v):
    t, d = v[1:201], v[201:401]
    t, d = t[np.isfinite(t)], d[np.isfinite(d)]
    return [float(x) for x in (*np.percentile(t, [2.5, 97.5]), *np.percentile(d, [2.5, 97.5]))]


rows, checks = [], []
for f in sorted(glob.glob(f'{OUT}/*.json')):
    if 'smoke' in f:
        continue
    d = json.load(open(f))
    c = d['config']
    Z = np.load(f.replace('.json', '.npz'))
    recs = d['records']
    SPL = {'traders': 'test_fit80', 'traders_sept': 'ts_september', 'days': 'test_fit80'}
    for curve, split in SPL.items():
        xs = []
        for r in recs:
            if r['curve'] == curve and r['x'] not in xs:
                xs.append(r['x'])
        if not xs:
            continue
        ref = {}
        for sub in ('all', 'in_band'):
            ref[sub] = np.mean([Z[f'{curve}|1.0|0|{split}|{sub}']], axis=0) if curve != 'days' else Z[f'days|last92|0|{split}|{sub}']
        for x in xs:
            rr = [r for r in recs if r['curve'] == curve and r['x'] == x]
            for sub in ('all', 'in_band'):
                A = np.stack([Z[f"{curve}|{x}|{r['repeat']}|{split}|{sub}"] for r in rr])
                m, B = A.mean(axis=0), Z[f'barrier|{split}|{sub}']
                out = dict(target=c['target'], features=c['features'], model=c['model'], curve=curve, x=x, subset=sub, scored_on=split,
                           repeats=len(rr), fit_traders=int(np.mean([r['fit_traders'] for r in rr])), fit_rows=int(np.mean([r['fit_rows'] for r in rr])),
                           hyper_mean=float(np.mean([r['hyper'] for r in rr])), train_auroc=float(np.mean([r['train_auroc'] for r in rr])),
                           validation_auroc=float(np.mean([r.get('validation_all_auroc', np.nan) for r in rr])),
                           auroc=float(m[0]), repeat_sd=float(A[:, 0].std(ddof=1)) if len(rr) > 1 else 0.0, barrier_auroc=float(B[0]),
                           lead=float(m[0] - B[0]), accuracy=float(np.mean([r[f'{split}_{sub}_accuracy'] for r in rr])))
                out['auroc_t_lo'], out['auroc_t_hi'], out['auroc_d_lo'], out['auroc_d_hi'] = ci(m)
                out['lead_t_lo'], out['lead_t_hi'], out['lead_d_lo'], out['lead_d_hi'] = ci(m - B)
                dv = m - ref[sub]
                out['vs_full'] = float(dv[0])
                out['vs_full_t_lo'], out['vs_full_t_hi'], out['vs_full_d_lo'], out['vs_full_d_hi'] = ci(dv)
                rows.append(out)
    # reproduction against the core table
    study = STUDY.get(c['features'], 'hazard')
    pf = f"{CORE}/{study}__{c['tag']}.json"
    if os.path.exists(pf):
        T = {(s['scored_on'], s['split'], s['subset']): s for s in json.load(open(pf))['scores']}
        t = c['target']
        for name, val, key in (('100% fit traders = core test_fit80', Z['traders|1.0|0|test_fit80|all'][0], (t, 'test_fit80', 'all')),
                               ('all training traders = paper test', Z['traders|1.25|0|test_fit80|all'][0], (t, 'test', 'all')),
                               ('September refit = core ts_september', Z['traders_sept|1.25|0|ts_september|all'][0], (t, 'ts_september', 'all'))):
            checks.append((c['tag'], name, float(val), T[key]['auroc'], abs(float(val) - T[key]['auroc'])))
        r100 = next(r for r in recs if r['curve'] == 'traders' and r['x'] == 1.0)
        checks.append((c['tag'], '100% validation AUROC = core validation', r100['validation_all_auroc'], T[(t, 'validation', 'all')]['auroc'], abs(r100['validation_all_auroc'] - T[(t, 'validation', 'all')]['auroc'])))
        if c['windows']:
            w92 = next(r for r in recs if r['curve'] == 'days' and r['x'] == 'last92')
            checks.append((c['tag'], 'last 92 days = 100% fit traders', w92['test_fit80_all_auroc'], r100['test_fit80_all_auroc'], abs(w92['test_fit80_all_auroc'] - r100['test_fit80_all_auroc'])))

keys = list(rows[0])
with open(f'{HERE}/learning_curve.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)
with open(f'{HERE}/reproduction.csv', 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['config', 'check', 'learning_curve', 'core', 'abs_diff'])
    w.writerows(checks)

L = ['# Learning curve tables', '', f'Reproduction: {len(checks)} checks, largest absolute difference {max(x[4] for x in checks):.2e}.', '']
for (t, fe, mo) in sorted({(r['target'], r['features'], r['model']) for r in rows}):
    for curve, title in (('traders', 'test quarter, by share of fit traders (1.25 = all training traders, the paper model)'),
                         ('traders_sept', 'September, fitted on July-August, by share of fit traders'), ('days', 'test quarter, by window of training days')):
        rr = [r for r in rows if (r['target'], r['features'], r['model'], r['curve']) == (t, fe, mo, curve)]
        if not rr:
            continue
        L += [f'## {t} {fe} {mo}: {title}', '', '| x | fit traders | fit rows | train | validation | AUROC all (SD) | lead over barrier [trader] [day] | vs full [trader] | AUROC in band | lead in band |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for x in dict.fromkeys(r['x'] for r in rr):
            a = next(r for r in rr if r['x'] == x and r['subset'] == 'all')
            b = next(r for r in rr if r['x'] == x and r['subset'] == 'in_band')
            L.append(f"| {x} | {a['fit_traders']} | {a['fit_rows']} | {a['train_auroc']:.3f} | {a['validation_auroc']:.3f} | {a['auroc']:.3f} ({a['repeat_sd']:.3f}) | {a['lead']:+.3f} [{a['lead_t_lo']:+.3f}, {a['lead_t_hi']:+.3f}] [{a['lead_d_lo']:+.3f}, {a['lead_d_hi']:+.3f}] | {a['vs_full']:+.3f} [{a['vs_full_t_lo']:+.3f}, {a['vs_full_t_hi']:+.3f}] | {b['auroc']:.3f} | {b['lead']:+.3f} |")
        L.append('')
open(f'{HERE}/learning_curve.md', 'w').write('\n'.join(L))
print('rows', len(rows), 'checks', len(checks), 'max diff', max(x[4] for x in checks))
for x in sorted(checks, key=lambda z: -z[4])[:12]:
    print(x)
