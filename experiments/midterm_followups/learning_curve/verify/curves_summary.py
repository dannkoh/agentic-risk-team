"""Tables from curves_DA and curves_BC: iteration cap, fixed iterations, log loss, never-seen traders, other pools, relative leaf size."""
import json

import numpy as np

from vcommon import OUTV  # noqa: F401
HERE = OUTV
DA = json.load(open(f'{HERE}/curves_DA.json'))
ZA = np.load(f'{HERE}/curves_DA.npz')
try:
    BC = json.load(open(f'{HERE}/curves_BC.json'))
    ZB = np.load(f'{HERE}/curves_BC.npz')
except FileNotFoundError:
    BC, ZB = [], None
XS = (0.25, 0.5, 0.75, 1.0, 1.25)


def ci(v):
    t, d = v[1:201], v[201:401]
    t, d = t[np.isfinite(t)], d[np.isfinite(d)]
    return (*np.percentile(t, [2.5, 97.5]), *np.percentile(d, [2.5, 97.5]), float((t > 0).mean()), float((d > 0).mean()))


def fmt(v):
    c = ci(v)
    return f"{v[0]:+.4f} trader [{c[0]:+.4f},{c[1]:+.4f}] P>0 {c[4]:.2f} | day [{c[2]:+.4f},{c[3]:+.4f}] P>0 {c[5]:.2f}"


def recs(pool, target, model, x, R=DA):
    return [r for r in R if r['tag'].startswith(f'{pool}|{target}|{model}|{x}|')]


def arr(pool, target, model, x, at, sub, what='auc', R=DA, Z=ZA):
    out = []
    for r in recs(pool, target, model, x, R):
        key = 'it600' if at == 'at600' or r.get('itN', 0) == r.get('it600', 0) else 'itN'
        out.append(Z[f"{r['tag']}|{key}|{sub}|{what}"])
    return np.stack(out)


for target in ('y_half', 'y24'):
    for model in ('hgb', 'logistic'):
        print(f'\n===== {target} {model}: seed-5 pool; mean over five permutations for x<1')
        for x in XS:
            rr = recs('A', target, model, x)
            line = f"x={x}: rows {np.mean([r['fit_rows'] for r in rr]):.0f}"
            if model == 'hgb':
                line += f" it600 {[r['it600'] for r in rr]} itN {[r['itN'] for r in rr]}"
            for at in ('at600', 'atN') if model == 'hgb' else ('at600',):
                line += f" | {at}: all {np.mean([r[at]['all_auc'] for r in rr]):.4f} sd {np.std([r[at]['all_auc'] for r in rr], ddof=1) if len(rr) > 1 else 0:.4f} band {np.mean([r[at]['in_band_auc'] for r in rr]):.4f} sd {np.std([r[at]['in_band_auc'] for r in rr], ddof=1) if len(rr) > 1 else 0:.4f} ns {np.mean([r[at]['never_seen_auc'] for r in rr]):.4f} nsband {np.mean([r[at]['never_seen_band_auc'] for r in rr]):.4f} ll {np.mean([r[at]['all_ll'] for r in rr]):.4f} br {np.mean([r[at]['all_br'] for r in rr]):.4f} ll_band {np.mean([r[at]['in_band_ll'] for r in rr]):.4f}"
            if x < 1.25:
                line += f" | val {np.mean([r['val_auc'] for r in rr]):.4f} valband {np.mean([r['val_band_auc'] for r in rr]):.4f} valll {np.mean([r['val_ll'] for r in rr]):.4f}"
            print(line)
        for at in ('at600', 'atN') if model == 'hgb' else ('at600',):
            for sub, what in (('all', 'auc'), ('in_band', 'auc'), ('never_seen', 'auc'), ('never_seen_band', 'auc'), ('all', 'll'), ('in_band', 'll')):
                for a, b in ((0.5, 0.25), (0.75, 0.5), (1.0, 0.5), (1.0, 0.75), (1.25, 0.25), (1.25, 0.5), (1.25, 0.75), (1.25, 1.0)):
                    d = arr('A', target, model, a, at, sub, what).mean(axis=0) - arr('A', target, model, b, at, sub, what).mean(axis=0)
                    print(f'  {at} {sub} {what} {a}-{b}: {fmt(d)}')
        if model == 'hgb':
            print(f'  fixed iterations, mean test AUROC all (band) by x:')
            cap = recs('A', target, model, 1.0)[0]['cap']
            for k in range(100, cap + 1, 100):
                print(f'   it={k}: ' + ' '.join(f"x={x} {np.mean([r['grid'][str(k)]['auc'] for r in recs('A', target, model, x)]):.4f} ({np.mean([r['grid'][str(k)]['band'] for r in recs('A', target, model, x)]):.4f}) ll {np.mean([r['grid'][str(k)]['ll'] for r in recs('A', target, model, x)]):.4f}" for x in XS))
            r1 = recs('A', target, model, 1.0)[0]
            print('  validation log loss at x=1.0 by iteration:', {k: round(v, 5) for k, v in r1['val_ll_at'].items()}, 'min under 600', round(r1['val_ll_600'], 5), 'global', round(r1['val_ll_N'], 5))
            for x in (0.5, 0.75):
                for r in recs('A', target, model, x):
                    print(f"  x={x} {r['tag']} it600 {r['it600']} itN {r['itN']} val_ll_600 {r['val_ll_600']:.5f} val_ll_N {r['val_ll_N']:.5f}")
            print('  test-best iteration on the grid (a peek, only to read the shape), by x:', {x: [max(r['grid'], key=lambda k: r['grid'][k]['auc']) for r in recs('A', target, model, x)] for x in XS})
            print('  best test AUROC on the grid, mean by x:', {x: round(float(np.mean([max(v['auc'] for v in r['grid'].values()) for r in recs('A', target, model, x)])), 4) for x in XS})

if BC:
    for target, model in (('y_half', 'hgb'), ('y24', 'hgb'), ('y_half', 'logistic'), ('y24', 'logistic')):
        print(f'\n===== other 80/20 pools: {target} {model}')
        P = {}
        for x in (0.25, 0.5, 1.0, 1.25):
            rr = recs('B', target, model, x, BC)
            for at in ('at600', 'atN') if model == 'hgb' else ('at600',):
                print(f"x={x} {at} rows {[r['fit_rows'] for r in rr]} iters {[r.get('it600' if at == 'at600' else 'itN', r.get('C')) for r in rr]} all {[round(r[at]['all_auc'], 4) for r in rr]} mean {np.mean([r[at]['all_auc'] for r in rr]):.4f} sd {np.std([r[at]['all_auc'] for r in rr], ddof=1):.4f} band {[round(r[at]['in_band_auc'], 4) for r in rr]} mean {np.mean([r[at]['in_band_auc'] for r in rr]):.4f} sd {np.std([r[at]['in_band_auc'] for r in rr], ddof=1):.4f} ns {np.mean([r[at]['never_seen_auc'] for r in rr]):.4f}")
                P[(x, at)] = rr
        for at in ('at600', 'atN') if model == 'hgb' else ('at600',):
            for sub in ('all_auc', 'in_band_auc', 'never_seen_auc'):
                for a, b in ((0.5, 0.25), (1.0, 0.5), (1.25, 0.25), (1.25, 0.5), (1.25, 1.0)):
                    d = np.array([ra[at][sub] - rb[at][sub] for ra, rb in zip(P[(a, at)], P[(b, at)])])
                    print(f'  {at} {sub} {a}-{b} per pool {np.round(d, 4)} mean {d.mean():+.4f} sd {d.std(ddof=1):.4f} t {d.mean() / (d.std(ddof=1) / len(d) ** .5):.2f}')
            for sub in ('all', 'in_band'):
                for a, b in ((1.0, 0.5), (1.25, 0.5), (1.25, 1.0)):
                    d = arr('B', target, model, a, at, sub, 'auc', BC, ZB).mean(axis=0) - arr('B', target, model, b, at, sub, 'auc', BC, ZB).mean(axis=0)
                    print(f'  draws {at} {sub} {a}-{b} mean of pools: {fmt(d)}')
    print('\n===== relative leaf size')
    for target in ('y24', 'y_half'):
        rr = [r for r in BC if r['tag'].startswith(f'C|{target}|leaf25')]
        r4 = [r for r in BC if r['tag'].startswith(f'C|{target}|leaf400')][0]
        print(f"{target} x=0.25 leaf 25: iters {[r['it600'] for r in rr]} all {[round(r['at600']['all_auc'], 4) for r in rr]} mean {np.mean([r['at600']['all_auc'] for r in rr]):.4f} band mean {np.mean([r['at600']['in_band_auc'] for r in rr]):.4f}")
        print(f"{target} x=1.0 leaf 400: iters {r4['it600']} (itN {r4['itN']}) all {r4['at600']['all_auc']:.4f} band {r4['at600']['in_band_auc']:.4f} all@N {r4['atN']['all_auc']:.4f} band@N {r4['atN']['in_band_auc']:.4f}")
