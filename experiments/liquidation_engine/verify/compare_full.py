"""Side-by-side markdown tables: the builder's results.json against the verifier's results_fixed.json (full sample),
and the 12-shard builder / fixed_A / fixed_AB comparison from compare_*eps.csv. python -B verify/compare_full.py"""
import glob
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = json.load(open(f'{HERE}/results.json'))
fixed_path = f'{HERE}/verify/results_fixed.json'
F = json.load(open(fixed_path)) if os.path.exists(fixed_path) else None
pct = lambda v: f'{v:.1%}'
ci = lambda v: f'{v[0]:.1%} [{v[1][0]:.1%}, {v[1][1]:.1%}]'
out = []

if F is not None:
    fa, ba = F['arms'], B['arms']
    v, vb = F['validation'], B['validation']
    out.append('Engine validation (full sample), builder / fixed engine: R0 destroyed $%.3fM / $%.3fM; R0 / ledger %.1f%% / %.1f%%; liquidation events per episode %.4f / %.4f; '
               'same minute as legs.simulate %d of %d / %d of %d.' % (vb['r0_destroyed_musd'][0], v['r0_destroyed_musd'][0], 100 * vb['r0_destroyed_over_ledger'][0], 100 * v['r0_destroyed_over_ledger'][0],
                                                                      vb['r0_liq_events_per_episode'][0], v['r0_liq_events_per_episode'][0], vb['agreement']['same_minute'], vb['agreement']['both_fire'],
                                                                      v['agreement']['same_minute'], v['agreement']['both_fire']))
    out.append('')
    out.append('| Arm | Destroyed, % of R0: builder -> fixed [CI] | Liq. avoided: builder -> fixed [CI] | Episodes losing >= 50%: builder -> fixed | Orders cut: builder -> fixed | Notional clipped | Exposure removed | Net PnL vs R0 $M: builder -> fixed [CI] |')
    out.append('|---|---|---|---|---|---|---|---|')
    LABEL = {a: ba[a]['label'] if 'label' in ba[a] else a for a in ba}
    order = ['R0_as_traded', 'R0r_recorded', 'R1_leg_f50', 'R1_leg_f25', 'R1_acct_phi25', 'R1_acct_phi50', 'R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20', 'R2_leg_N50', 'R2_acct_N10',
             'R3_g75', 'R3_g50', 'R3_loss25', 'R4_m2_15', 'R4_m2_120', 'R4_m5_15', 'R4_m5_120', 'R5_first_book', 'R6_chance', 'R7a_N10_g50_f50', 'R7b_N20_m5_15',
             'R8_declared_stop', 'R8_declared_stop_cppi1', 'R2_leg_N10_scaled', 'R7a_N10_g50_f50_scaled', 'R7b_N20_m5_15_scaled']
    P = F['paired_vs_R0']
    PB = B['paired_vs_R0']
    for a in order:
        if a not in fa or a not in ba:
            continue
        b, f = ba[a], fa[a]
        net_b = PB[a]['net'] if a in PB else [0.0, [0.0, 0.0]]
        net_f = P[a]['net'] if a in P else [0.0, [0.0, 0.0]]
        out.append(f"| {a} | {pct(b['destroyed_pct'][0])} -> {ci(f['destroyed_pct'])} | {pct(b['liq_avoided'][0])} -> {ci(f['liq_avoided'])} | {pct(b['half_lost'][0])} -> {pct(f['half_lost'][0])} | "
                   f"{pct(b['orders_cut'][0])} -> {pct(f['orders_cut'][0])} | {pct(b['notional_clipped'][0])} -> {pct(f['notional_clipped'][0])} | {pct(b['exposure_removed'][0])} -> {pct(f['exposure_removed'][0])} | "
                   f"{net_b[0]:+.1f} -> {net_f[0]:+.1f} [{net_f[1][0]:+.1f}, {net_f[1][1]:+.1f}] |")
    out.append('')
    rc_b, rc_f = B['r2_vs_chance'], F['r2_vs_chance']
    out.append(f"R2 10x against chance (10 seeds), builder -> fixed: destroyed {rc_b['destroyed'][0]:+.1%} -> {rc_f['destroyed'][0]:+.1%} [{rc_f['destroyed'][1][0]:+.1%}, {rc_f['destroyed'][1][1]:+.1%}] of R0; "
               f"liquidation events {rc_b['liq'][0]:+.1%} -> {rc_f['liq'][0]:+.1%} [{rc_f['liq'][1][0]:+.1%}, {rc_f['liq'][1][1]:+.1%}] of R0; chance's exposure removed {ba['R6_chance']['exposure_removed'][0]:.1%} -> {fa['R6_chance']['exposure_removed'][0]:.1%} "
               f"against the cap's {ba['R2_leg_N10']['exposure_removed'][0]:.1%} -> {fa['R2_leg_N10']['exposure_removed'][0]:.1%}.")
    if 'open_sensitivity' in F:
        out.append('')
        out.append('Open-price sensitivity (20 shards), fixed engine, destroyed % of its as traded (extreme / open) and liquidations avoided (extreme / open): ' +
                   '; '.join(f"{k}: {v_['hl']['destroyed_pct'][0]:.1%} / {v_['open']['destroyed_pct'][0]:.1%}, {v_['hl']['liq_avoided'][0]:.1%} / {v_['open']['liq_avoided'][0]:.1%}"
                             for k, v_ in F['open_sensitivity']['arms'].items()) + '.')

# 12-shard table
csvs = sorted(glob.glob(f'{HERE}/verify/compare_*eps.csv'))
if csvs:
    T = pd.read_csv(csvs[-1])
    n = csvs[-1].split('compare_')[1].split('eps')[0]
    out.append('')
    out.append(f'12 shards ({n} episodes; full-sample weights), builder / fixed_A / fixed_AB:')
    out.append('')
    out.append('| Arm | Destroyed, % of R0 | Liq. avoided | Orders cut | Exposure removed | Net PnL vs R0 $M | Refused orders that hit a held leg (fixed_AB) | Their revealed top-ups $M |')
    out.append('|---|---|---|---|---|---|---|---|')
    for arm, g in T.groupby('arm', sort=False):
        g = g.set_index('run')
        runs = [r for r in ('builder', 'fixed_A', 'fixed_AB') if r in g.index]
        f3 = lambda col, fmt: ' / '.join(fmt.format(g.loc[r, col]) for r in runs)
        ab = g.loc['fixed_AB'] if 'fixed_AB' in g.index else None
        out.append(f"| {arm} | {f3('destroyed_pct', '{:.1%}')} | {f3('liq_avoided', '{:.1%}')} | {f3('orders_cut', '{:.1%}')} | {f3('exposure_removed', '{:.1%}')} | {f3('net_vs_R0_musd', '{:+.2f}')} | "
                   f"{'' if ab is None or pd.isna(ab.get('refused_on_held', float('nan'))) else int(ab['refused_on_held'])} | {'' if ab is None or pd.isna(ab.get('refused_topup_musd', float('nan'))) else f'{ab.refused_topup_musd:.3f}'} |")
text = '\n'.join(out) + '\n'
open(f'{HERE}/verify/compare_tables.md', 'w').write(text)
print(text)
