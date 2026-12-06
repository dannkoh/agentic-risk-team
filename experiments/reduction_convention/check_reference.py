"""Episode-by-episode check that this experiment's 'fraction' rows reproduce the group's ready-made dev_policies table.

dev_policies is anonymised (integer trader ids). Accounts are linked to trader ids through (episode number, declared
capital) pairs that are unique in both tables; an account is linked only if all its linked pairs agree on one trader.
Then every row of every linked account is compared, for the nine arms both tables share.

Usage: python -B check_reference.py rows.parquet OUT_DIR
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import json, sys
import numpy as np, pandas as pd

REF = DATA_ROOT + '/deepseek/tables/dev_policies.parquet'


def main(path, out):
    d = pd.read_parquet(path)
    d = d[d.convention == 'fraction']
    ref = pd.read_parquet(REF)
    a0, r0 = d[d.policy == 'as_traded'], ref[ref.policy == 'as_traded']
    ku = r0.groupby(['episode', 'capital']).size(); ku = ku[ku == 1].index
    km = a0.groupby(['episode', 'capital']).size(); km = km[km == 1].index
    keys = ku.intersection(km)
    link = a0.set_index(['episode', 'capital']).loc[keys, ['account']].join(r0.set_index(['episode', 'capital']).loc[keys, ['trader']])
    per = link.groupby('account').trader.nunique()
    good = per[per == 1].index
    amap = link[link.account.isin(good)].groupby('account').trader.first()
    m = d[d.account.isin(amap.index)].assign(trader=lambda x: x.account.map(amap))
    m = m.merge(ref[['trader', 'episode', 'policy', 'reached', 'max_drawdown', 'exposure', 'cut_orders', 'increases', 'ret']],
                on=['trader', 'episode', 'policy'], how='inner', suffixes=('', '_ref'))
    out_rows = {}
    for p, g in m.groupby('policy'):
        r = dict(rows=int(len(g)),
                 reached_mismatch=int((g.reached.astype(bool) != g.reached_ref.astype(bool)).sum()),
                 max_abs_dd_diff=float(np.abs(g.max_drawdown - g.max_drawdown_ref).max()),
                 max_rel_exposure_diff=float(np.nanmax(np.abs(g.exposure / g.exposure_ref.replace(0, np.nan) - 1).fillna(0))),
                 cut_orders_mismatch=int((g.cut_orders != g.cut_orders_ref).sum()),
                 increases_mismatch=int((g.increases != g.increases_ref).sum()))
        if g.ret_ref.notna().any():
            r['max_abs_ret_diff'] = float(np.nanmax(np.abs(g.ret - g.ret_ref)))
        out_rows[p] = r
    res = dict(accounts_total=int(d.account.nunique()), accounts_linked=int(len(amap)),
               episodes_linked=int(m[m.policy == 'as_traded'].shape[0]), episodes_total=int(len(a0)), per_arm=out_rows)
    json.dump(res, open(f'{out}/reference_check.json', 'w'), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
