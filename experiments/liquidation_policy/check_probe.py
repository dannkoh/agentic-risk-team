"""Sanity check: on the as-traded path (R0 probe), the in-replay features and scores at f = 1 against the hazard
experiment's stored test rows (rows_test.parquet, preds_test.parquet), matched on (account, episode, leg_id, t_dec).

Only rows with a single increase on the leg in the minute are compared (the stored rows collapse several increases on
one leg in one minute to the state after the last). python -B check_probe.py -> work/check_probe.json
"""
import glob
import json

import numpy as np
import pandas as pd

from policy_lib import HAZ_DIR, WORK

COLS = ['S', 'coll', 'C', 'lev', 'dist', 'dist_sigma', 'p_arith', 'sigma_day', 'rem_S', 'buffer', 'hold_rate_day', 'fee_rate',
        'open_legs', 'acct_coll', 'unreal_ret', 'is_add', 'adds_so_far', 'hours_in_episode', 'hours_leg_open']


def main():
    pr = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{WORK}/probe-*.parquet'))], ignore_index=True)
    pr = pr[pr.gated]
    rt = pd.read_parquet(f'{HAZ_DIR}/work/rows_test.parquet')
    pt = pd.read_parquet(f'{HAZ_DIR}/work/preds_test.parquet', columns=['account', 'episode', 'leg_id', 't_dec', 'p_y24_A+S+T_hgb', 'p_y24_A_logistic'])
    rt = rt.merge(pt, on=['account', 'episode', 'leg_id', 't_dec'], how='left', validate='1:1')
    single = pr.groupby(['account', 'episode', 'leg_id', 't']).item.transform('size') == 1
    m = pr[single].merge(rt[rt.orders_on_leg == 1], left_on=['account', 'episode', 'leg_id', 't'],
                         right_on=['account', 'episode', 'leg_id', 't_dec'], how='inner', suffixes=('', '_row'))
    out = dict(probe_gated_orders=int(len(pr)), single_increase_orders=int(single.sum()), matched=int(len(m)),
               test_rows_single=int((rt.orders_on_leg == 1).sum()))
    agree = {}
    for c in COLS:
        a, b = m[c].to_numpy(float), m[f'{c}_row'].to_numpy(float)
        rel = np.abs(a - b) / np.maximum(np.abs(b), 1e-9)
        ok = np.isfinite(a) & np.isfinite(b)
        agree[c] = dict(within_1e6_rel=float(np.mean(rel[ok] <= 1e-6)), within_1pct_rel=float(np.mean(rel[ok] <= 0.01)),
                        median_rel=float(np.median(rel[ok])) if ok.any() else None)
    out['features'] = agree
    for mine, theirs in (('g1', 'p_y24_A+S+T_hgb'), ('g2', 'p_y24_A_logistic')):
        a, b = m[mine].to_numpy(float), m[theirs].to_numpy(float)
        out[mine] = dict(max_abs=float(np.abs(a - b).max()), within_0_01=float(np.mean(np.abs(a - b) <= 0.01)),
                         within_1e6=float(np.mean(np.abs(a - b) <= 1e-6)), pearson=float(np.corrcoef(a, b)[0, 1]),
                         spearman=float(pd.Series(a).rank().corr(pd.Series(b).rank())))
    a, b = np.exp(m['g3'].to_numpy(float)), m['p_arith_row'].to_numpy(float)
    keep = b > 1e-6
    out['g3_vs_p_arith_above_floor'] = dict(within_1e6=float(np.mean(np.abs(a[keep] - b[keep]) <= 1e-6)),
                                            spearman=float(pd.Series(a[keep]).rank().corr(pd.Series(b[keep]).rank())))
    # orders on a first leg lifetime (R0 has not liquidated the leg before the order): the state is the record's own
    first = m[m.life == 0]
    out['first_lifetime'] = dict(orders=int(len(first)), share_of_matched=float(len(first) / len(m)),
                                 S_exact=float(np.mean(np.abs(first.S - first.S_row) <= 1e-6 * first.S_row.abs())),
                                 p_arith_exact=float(np.mean(np.abs(np.exp(first.g3) - first.p_arith_row)[first.p_arith_row > 1e-6] <= 1e-6)),
                                 g1_within_1e6=float(np.mean(np.abs(first.g1 - first['p_y24_A+S+T_hgb']) <= 1e-6)),
                                 g1_within_0_01=float(np.mean(np.abs(first.g1 - first['p_y24_A+S+T_hgb']) <= 0.01)),
                                 g2_within_1e6=float(np.mean(np.abs(first.g2 - first['p_y24_A_logistic']) <= 1e-6)),
                                 acct_coll_exact=float(np.mean(np.abs(first.acct_coll - first.acct_coll_row) <= 1e-6 * np.maximum(first.acct_coll_row.abs(), 1e-9))))
    out['later_lifetime_orders'] = int((m.life > 0).sum())
    json.dump(out, open(f'{WORK}/check_probe.json', 'w'), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
