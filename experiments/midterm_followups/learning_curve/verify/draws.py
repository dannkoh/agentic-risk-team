"""Skeptic's read of the learning-curve draws: paired intervals and permutation spread for claims L1 to L6. Reads ../out only."""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{HERE}/../out'


class Cfg:
    def __init__(self, tag):
        self.tag = tag
        self.Z = np.load(f'{OUT}/{tag}.npz')
        self.d = json.load(open(f'{OUT}/{tag}.json'))
        self.recs = self.d['records']

    def reps(self, curve, x):
        return [r for r in self.recs if r['curve'] == curve and r['x'] == x]

    def A(self, curve, x, split, sub):
        return np.stack([self.Z[f"{curve}|{x}|{r['repeat']}|{split}|{sub}"] for r in self.reps(curve, x)])

    def m(self, curve, x, split, sub):
        return self.A(curve, x, split, sub).mean(axis=0)

    def B(self, split, sub):
        return self.Z[f'barrier|{split}|{sub}']


def ci(v):
    t, d = v[1:201], v[201:401]
    t, d = t[np.isfinite(t)], d[np.isfinite(d)]
    return (*np.percentile(t, [2.5, 97.5]), *np.percentile(d, [2.5, 97.5]), float((t > 0).mean()), float((d > 0).mean()))


def fmt(v):
    c = ci(v)
    return f"{v[0]:+.4f} trader [{c[0]:+.4f},{c[1]:+.4f}] P>0 {c[4]:.2f} | day [{c[2]:+.4f},{c[3]:+.4f}] P>0 {c[5]:.2f}"


SPLIT = {'traders': 'test_fit80', 'traders_sept': 'ts_september', 'days': 'test_fit80'}
XS = (0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.25)


def curve_table(c, curve, sub):
    sp = SPLIT[curve]
    print(f'\n[{c.tag}] curve={curve} sub={sub} split={sp}: mean(sd) min..max per-perm, hyper per-perm, rows per-perm')
    for x in XS:
        A = c.A(curve, x, sp, sub)
        rr = c.reps(curve, x)
        print(f"  x={x:<5} mean {A[:, 0].mean():.4f} sd {A[:, 0].std(ddof=1) if len(rr) > 1 else 0:.4f} range {A[:, 0].min():.4f}..{A[:, 0].max():.4f} "
              f"pts {[round(float(a), 4) for a in A[:, 0]]} hyper {[r['hyper'] for r in rr]} rows {[r['fit_rows'] for r in rr]}")


def pair(c, curve, xa, xb, sub, label=''):
    sp = SPLIT[curve]
    d = c.m(curve, xa, sp, sub) - c.m(curve, xb, sp, sub)
    Aa = c.A(curve, xa, sp, sub)[:, 0]
    Ab = c.A(curve, xb, sp, sub)[:, 0]
    sda = Aa.std(ddof=1) / np.sqrt(len(Aa)) if len(Aa) > 1 else 0.0
    sdb = Ab.std(ddof=1) / np.sqrt(len(Ab)) if len(Ab) > 1 else 0.0
    pse = float(np.hypot(sda, sdb))
    print(f"  {label}{xa} - {xb} [{sub}]: {fmt(d)} | SE perm means {pse:.4f}")
    return dict(tag=c.tag, curve=curve, a=xa, b=xb, sub=sub, d=float(d[0]), ci=[float(x) for x in ci(d)], se_perm=pse)


ALLTAGS = [f[:-5] for f in sorted(os.listdir(OUT)) if f.endswith('.json') and 'smoke' not in f]
C = {t: Cfg(t) for t in ALLTAGS}
res = []
lg, tr = C['y24__A+S+T__logistic'], C['y24__A+S+T__hgb']
hh, hl = C['y_half__A+S+T__hgb'], C['y_half__A+S+T__logistic']

print('=== L1 logistic y24 A+S+T')
for s in ('all', 'in_band'):
    curve_table(lg, 'traders', s)
print('  validation by size', [(x, round(float(np.mean([r['validation_all_auroc'] for r in lg.reps('traders', x)])), 4)) for x in XS])
curve_table(lg, 'traders_sept', 'all')
for s in ('all', 'in_band'):
    for a, b in ((0.25, 0.1), (0.25, 0.05), (0.5, 0.25), (0.75, 0.25), (1.0, 0.25), (1.25, 0.25), (1.25, 0.5), (1.25, 0.75), (1.25, 1.0), (1.0, 0.75)):
        res.append(pair(lg, 'traders', a, b, s))
for s in ('all', 'in_band'):
    for a, b in ((1.25, 0.25), (1.0, 0.25), (1.25, 1.0)):
        res.append(pair(lg, 'traders_sept', a, b, s, 'sept '))

print('\n=== L2/L3 trees y24 A+S+T')
for s in ('all', 'in_band'):
    curve_table(tr, 'traders', s)
print('  validation by size', [(x, round(float(np.mean([r['validation_all_auroc'] for r in tr.reps('traders', x)])), 4)) for x in XS])
for s in ('all', 'in_band'):
    curve_table(tr, 'traders_sept', s)
for s in ('all', 'in_band'):
    for a, b in ((0.25, 0.1), (0.5, 0.25), (0.75, 0.25), (0.75, 0.5), (1.0, 0.25), (1.25, 0.25), (1.25, 0.5), (1.25, 0.75), (1.25, 1.0), (1.0, 0.75)):
        res.append(pair(tr, 'traders', a, b, s))
for s in ('all', 'in_band'):
    for a, b in ((0.5, 0.25), (0.75, 0.25), (1.0, 0.25), (1.25, 0.25), (1.25, 1.0), (1.0, 0.75)):
        res.append(pair(tr, 'traders_sept', a, b, s, 'sept '))
print('  lead over barrier by size (all, in_band), test:')
for x in XS:
    for s in ('all', 'in_band'):
        d = tr.m('traders', x, 'test_fit80', s) - tr.B('test_fit80', s)
        print(f'   x={x} {s}: {fmt(d)}')
print('  in-band trees minus in-band logistic, by size:')
for x in XS:
    d = tr.m('traders', x, 'test_fit80', 'in_band') - lg.m('traders', x, 'test_fit80', 'in_band')
    print(f'   x={x}: {fmt(d)}')

print('\n=== L4 trees and logistic on y_half')
for s in ('all', 'in_band'):
    curve_table(hh, 'traders', s)
print('  validation by size', [(x, round(float(np.mean([r['validation_all_auroc'] for r in hh.reps('traders', x)])), 4)) for x in XS])
curve_table(hh, 'traders_sept', 'all')
curve_table(hl, 'traders', 'all')
curve_table(hl, 'traders_sept', 'all')
for a, b in ((0.5, 0.25), (0.75, 0.5), (1.0, 0.5), (1.0, 0.75), (1.25, 0.5), (1.25, 0.75), (1.25, 1.0)):
    res.append(pair(hh, 'traders', a, b, 'all', 'hgb '))
for a, b in ((1.0, 0.5), (1.25, 0.5), (1.25, 1.0)):
    res.append(pair(hl, 'traders', a, b, 'all', 'log '))
for a, b in ((1.0, 0.5), (1.0, 0.75), (1.25, 0.5), (1.25, 1.0)):
    res.append(pair(hh, 'traders_sept', a, b, 'all', 'hgb sept '))
for a, b in ((1.0, 0.5), (1.25, 0.5), (1.25, 1.0)):
    res.append(pair(hl, 'traders_sept', a, b, 'all', 'log sept '))

print('\n=== Is half-loss the one place? every config, all rows and in band, test and September')
for t, c in C.items():
    for curve in ('traders', 'traders_sept'):
        for s in ('all', 'in_band'):
            print(f'[{t}] {curve} {s}')
            for a, b in ((1.0, 0.5), (1.25, 0.5), (1.25, 1.0)):
                res.append(pair(c, curve, a, b, s))

print('\n=== L5 logistic windows')
WIN = ('last14', 'last28', 'last56', 'last92', 'first28', 'first56')
for name, c in (('y24 A+S+T logistic', lg), ('y24 A+S+T+O logistic', C['y24__A+S+T+O__logistic'])):
    print(name)
    for w in WIN:
        r = c.reps('days', w)[0]
        print(f"  {w}: test {r['test_fit80_all_auroc']:.4f} band {r['test_fit80_in_band_auroc']:.4f} val {r['validation_all_auroc']:.4f} train {r['train_auroc']:.4f} rows {r['fit_rows']} traders {r['fit_traders']} C {r['hyper']}")
    for a, b in (('last14', 'first28'), ('last14', 'last92'), ('last28', 'first28'), ('last56', 'first56'), ('last14', 'first56'), ('first56', 'first28'), ('last28', 'last14'), ('last56', 'last14')):
        for s in ('all', 'in_band'):
            res.append(pair(c, 'days', a, b, s))
print('  last14 minus equal-sized all-days samples (mean of five perms):')
for x in (0.05, 0.1, 0.25):
    for s in ('all', 'in_band'):
        d = lg.m('days', 'last14', 'test_fit80', s) - lg.m('traders', x, 'test_fit80', s)
        d2 = lg.m('days', 'first28', 'test_fit80', s) - lg.m('traders', x, 'test_fit80', s)
        print(f'   last14 - x={x} [{s}]: {fmt(d)} SE perm {lg.A("traders", x, "test_fit80", s)[:, 0].std(ddof=1) / 5 ** 0.5:.4f}')
        print(f'   first28 - x={x} [{s}]: {fmt(d2)}')

print('\n=== L6 trees windows against 50% of traders')
for w in WIN:
    r = tr.reps('days', w)[0]
    print(f"  {w}: test {r['test_fit80_all_auroc']:.4f} band {r['test_fit80_in_band_auroc']:.4f} val {r['validation_all_auroc']:.4f} rows {r['fit_rows']} traders {r['fit_traders']} iter {r['hyper']}")
A50 = tr.A('traders', 0.5, 'test_fit80', 'all')
B50 = tr.A('traders', 0.5, 'test_fit80', 'in_band')
print('  50% perms', np.round(A50[:, 0], 4), 'sd', round(float(A50[:, 0].std(ddof=1)), 4), 'iter', [r['hyper'] for r in tr.reps('traders', 0.5)], 'rows', [r['fit_rows'] for r in tr.reps('traders', 0.5)])
print('  50% perms in band', np.round(B50[:, 0], 4), 'sd', round(float(B50[:, 0].std(ddof=1)), 4))
for w in ('last56', 'first56'):
    for s in ('all', 'in_band'):
        W = tr.m('days', w, 'test_fit80', s)
        Am = tr.A('traders', 0.5, 'test_fit80', s)
        d = Am.mean(axis=0) - W
        print(f'  50% mean - {w} [{s}]: {fmt(d)}; per perm {[round(float(x), 4) for x in Am[:, 0] - W[0]]}, se of mean {Am[:, 0].std(ddof=1) / 5 ** 0.5:.4f}')
        for r in range(5):
            print(f'     perm {r} - {w}: {fmt(Am[r] - W)}')
d = tr.m('days', 'first56', 'test_fit80', 'all') - tr.m('days', 'last56', 'test_fit80', 'all')
print('  first56 - last56:', fmt(d))
print('  same for logistic:')
for w in ('last56', 'first56'):
    d = lg.A('traders', 0.5, 'test_fit80', 'all').mean(axis=0) - lg.m('days', w, 'test_fit80', 'all')
    print(f'  logistic 50% mean - {w}: {fmt(d)}')

os.makedirs(f'{HERE}/out', exist_ok=True)
json.dump(res, open(f'{HERE}/out/draws_pairs.json', 'w'))
