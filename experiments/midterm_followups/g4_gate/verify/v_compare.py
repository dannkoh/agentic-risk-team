"""Compare every number in the builder's results.json against the verifier's v_results.json (max abs differences)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import numpy as np
B = json.load(open(REPO_ROOT + '/experiments/midterm_followups/g4_gate/results.json'))
V = json.load(open(REPO_ROOT + '/experiments/midterm_followups/g4_gate/verify/v_results.json'))
M = ['liq_avoided', 'destroyed_pct', 'half_lost', 'notional_clipped', 'refused_share', 'net_vs_R0_musd']
worst, n, bad = 0.0, 0, []
def cmpd(b, v, tag):
    global worst, n
    if b is None:
        if v is not None and np.isfinite(v['point']):
            bad.append((tag, 'builder None, verifier', v['point']))
        return
    for kb, kv in (('point', 'point'),):
        d = abs(b[kb] - v[kv]); worst = max(worst, d); n += 1
        if d > 1e-9: bad.append((tag, kb, b[kb], v[kv]))
    for kb, kv in (('ci_trader', 'trader'), ('ci_day', 'day'), ('ci_wider', 'ci')):
        for i in range(2):
            if not (np.isfinite(b[kb][i]) and np.isfinite(v[kv][i])):
                continue
            d = abs(b[kb][i] - v[kv][i]); worst = max(worst, d); n += 1
            if d > 1e-9: bad.append((tag, kb, i, b[kb][i], v[kv][i]))
    if b.get('wider') != v.get('wider'): bad.append((tag, 'wider', b.get('wider'), v.get('wider')))
for a, r in V['arms'].items():
    for m in ['orders_cut'] + M + ['liq_per_episode', 'destroyed_musd']:
        cmpd(B['arms'][a].get(m), r[m], f'arm {a} {m}')
for k, r in V['own'].items():
    a, fam = k.split('|')
    c = B['matched'][f'{a}|{fam}|orders_cut']
    for m in M:
        if np.isnan(r[m]['frontier']):
            if c[m]['diff'] is not None: bad.append((k, m, 'verifier outside, builder has value'))
            continue
        cmpd(c[m]['diff'], r[m]['diff'], f'{k} {m}')
        d = abs(c[m]['left'] - r[m]['left']) + abs(c[m]['frontier'] - r[m]['frontier']); worst = max(worst, d)
for q in ('0.1', '0.22', '0.3'):
    vb, bb = V['at_g1'][f'g1_q{q}'], B['at_g1_levels'][f'g1_q{q}']
    for m in M:
        cmpd(bb['g4_minus_cap_dense'][m]['diff'], vb['g4_minus_cap'][m]['diff'], f'at g1_q{q} g4-cap {m}')
        cmpd(bb['g1_minus_cap_dense'][m]['diff'], vb['g1_minus_cap'][m]['diff'], f'at g1_q{q} g1-cap {m}')
        cmpd(bb['g4_minus_g1'][m]['diff'], vb['g4_minus_g1'][m]['diff'], f'at g1_q{q} g4-g1 {m}')
        cmpd(bb['g4_minus_g3'][m]['diff'], vb['g4_minus_g3'][m]['diff'], f'at g1_q{q} g4-g3 {m}')
        cmpd(bb['g4_interpolated'][m], vb['g4_interp'][m], f'at g1_q{q} g4 interp {m}')
    vb, bb = V['at_g1'][f'g1mon_q{q}'], B['at_g1_levels'][f'g1mon_q{q}']
    for m in M:
        cmpd(bb['g4mon_minus_capmon_dense'][m]['diff'], vb['g4mon_minus_capmon'][m]['diff'], f'at g1mon_q{q} g4mon-capmon {m}')
        cmpd(bb['g4mon_minus_g1mon'][m]['diff'], vb['g4mon_minus_g1mon'][m]['diff'], f'at g1mon_q{q} g4mon-g1mon {m}')
        cmpd(bb['g4mon_interpolated'][m], vb['g4mon_interp'][m], f'at g1mon_q{q} g4mon interp {m}')
print('compared', n, 'numbers; worst abs diff', worst)
print('mismatches', len(bad))
for b in bad[:40]: print(b)
print('g4-g1 at 14.9 liq:', V['at_g1']['g1_q0.1']['g4_minus_g1']['liq_avoided']['diff'])
