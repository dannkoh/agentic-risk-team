"""Adds a compact 'headline' block to results.json (written by analyze_cgate.py) and prints the markdown tables used in
results.md. Reads only results.json; no replay, no bootstrap of its own (every interval is analyze_cgate.py's wider of the
trader / calendar-day 95% intervals).  python -B headline_cgate.py"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(f'{HERE}/results.json'))
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
FAMS = ['gh', 'gc', 'ge']
pt = lambda x: round(100 * x, 2)


def cell(c, m):
    d = c[m]
    if d['outside_range']:
        return None
    return dict(diff=pt(d['diff']), ci=[pt(d['ci_wider'][0]), pt(d['ci_wider'][1])], ci_from=d['wider'],
                arm=pt(d['arm']), frontier=pt(d['interpolated']))


H = {}
for f in FAMS + ['g1']:
    for q in LEVELS:
        a = f'{f}_q{q}'
        A = R['arms'][a]
        row = dict(orders_cut=pt(A['orders_cut']['point']), notional_clipped=pt(A['notional_clipped']['point']),
                   liq_avoided=pt(A['liq_avoided']['point']), destroyed_pct_of_R0=pt(A['destroyed_pct']['point']),
                   destroyed_musd=round(A['destroyed_musd']['point'], 3), posted_musd=round(A['posted_musd']['point'], 1),
                   exposure_removed=pt(A['exposure_removed']['point']))
        for vs in (['cap_dense', 'g1'] if f != 'g1' else ['cap_dense']):
            for xm in ('orders_cut', 'notional_clipped'):
                c = R['matched'][f'{a}|{vs}|{xm}']
                row[f'vs_{vs}|{xm}'] = dict(destroyed=cell(c, 'destroyed_pct'), liq_avoided=cell(c, 'liq_avoided'))
        H[a] = row
R['headline'] = dict(
    note='points of R0 (percentage points); ci = wider of trader / calendar-day 95% bootstrap interval (200 draws each, analyze.py seeds 0 / 1); '
         'diff = arm minus the family frontier linearly interpolated at the arm\'s cost; None = arm outside the frontier\'s range',
    arms=H, any_beats_dense_cap_on_destroyed=R['any_beats_dense_cap_on_destroyed'],
    gc_fit=dict(R['thresholds_gc']['fit'], weights=R['thresholds_gc']['weights']),
    gc_check={k: R['fit_gc_check'][k] for k in ('refit_with_w', 'stored', 'maxabs_test_pred_vs_stored_model', 'maxabs_test_pred_vs_preds_test', 'reproduces')})
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1, default=float)


def fmt(x):
    if x is None:
        return 'outside range'
    s = '**' if (x['ci'][1] < 0 or x['ci'][0] > 0) else ''
    return f"{s}{x['diff']:+.2f} [{x['ci'][0]:+.2f}, {x['ci'][1]:+.2f}]{s}"


for vs in ('cap_dense', 'g1'):
    for xm in ('orders_cut', 'notional_clipped'):
        print(f'\n#### vs {vs}, matched on {xm}\n')
        print('| Arm | Orders cut | Notional clipped | Destroyed % of R0 | Liq. avoided | Destroyed: arm - frontier | Liq. avoided: arm - frontier |')
        print('|---|---|---|---|---|---|---|')
        for f in FAMS + (['g1'] if vs == 'cap_dense' else []):
            for q in LEVELS:
                h = H[f'{f}_q{q}']
                c = h[f'vs_{vs}|{xm}']
                print(f"| {f}_q{q} | {h['orders_cut']:.1f}% | {h['notional_clipped']:.1f}% | {h['destroyed_pct_of_R0']:.1f}% | {h['liq_avoided']:.1f}% | "
                      f"{fmt(c['destroyed'])} | {fmt(c['liq_avoided'])} |")
print('\n#### posted collateral and exposure\n')
print('| Arm | Posted $M | Destroyed $M | Destroyed / posted | Exposure removed |')
print('|---|---|---|---|---|')
for a in ['R0'] + [f'{f}_q{q}' for f in FAMS + ['g1'] for q in ('0.03', '0.1', '0.22', '0.45')] + ['cap_N60', 'cap_N30', 'cap_N10']:
    A = R['arms'][a]
    print(f"| {a} | {A['posted_musd']['point']:.1f} [{A['posted_musd']['ci_trader'][0]:.1f}, {A['posted_musd']['ci_trader'][1]:.1f}] | "
          f"{A['destroyed_musd']['point']:.2f} | {A['destroyed_musd']['point'] / A['posted_musd']['point']:.2%} | {A['exposure_removed']['point']:.1%} |")
