"""Step 2: sanity baselines and the link between the pickles and the anonymised tables.

(a) From this experiment's own replay (extract.py): as traded and stop-with-lock reach rate, mean depth
    past the line, weighted p99 of max drawdown, and orders cut; trader-cap weights min(1, 10/n episodes).
(b) The same numbers from the group's dev_policies table.
(c) Account -> trader id (rank of the account among all development accounts, as build_tables.py does),
    then a row-by-row check that episode_state matches dev_episodes (capital, first order, collateral,
    leverage, decisions, GMX liquidations, start date) and that our replay matches its outcomes.
Writes data/sanity.json and prints a table.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import json
import sys

import numpy as np
import pandas as pd

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
T = DATA_ROOT + '/deepseek/tables'


def wq(x, w, p):
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][np.searchsorted(c, p)])


def summary(frame, base_increases):
    n = frame.groupby('account').account.transform('size') if 'account' in frame else frame.groupby('trader').trader.transform('size')
    w = np.minimum(1.0, 10 / n.to_numpy())
    dd = frame.max_drawdown.to_numpy()
    return dict(reached=float(np.average(frame.reached, weights=w)),
                depth=float(np.average(np.maximum(dd - 0.1, 0), weights=w)),
                p99=wq(dd, w, 0.99), orders_cut=float(frame.cut_orders.sum() / base_increases))


st = pd.read_parquet(f'{D}/episode_state.parquet')
sa = pd.read_parquet(f'{D}/sanity_replay.parquet')
out = {}
ours = {p: g for p, g in sa.groupby('policy')}
I0 = ours['as_traded'].increases.sum()
out['ours'] = {p: summary(ours[p], I0) for p in ('as_traded', 'stop')}
pol = pd.read_parquet(f'{T}/dev_policies.parquet')
theirs = {p: pol[pol.policy == p] for p in ('as_traded', 'stop')}
J0 = theirs['as_traded'].increases.sum()
out['dev_policies'] = {p: summary(theirs[p], J0) for p in ('as_traded', 'stop')}

# (c) link
ids = {a: i for i, a in enumerate(sorted(st.account.unique()))}
st['trader'] = st.account.map(ids)
ep = pd.read_parquet(f'{T}/dev_episodes.parquet')
m = st.merge(ep, on=['trader', 'episode'], how='outer', indicator=True, suffixes=('', '_t'))
link = dict(rows_ours=len(st), rows_table=len(ep), matched=int((m._merge == 'both').sum()))
m = m[m._merge == 'both']
m['start_date_ours'] = pd.to_datetime(m.start_ms, unit='ms').dt.date.astype(str)
rel = lambda a, b: float(np.nanmax(np.abs(a - b) / np.maximum(np.abs(b), 1e-12)))
link.update(capital_max_rel_diff=rel(m.capital, m.capital_t), first_order_max_rel_diff=rel(m.first_notional, m.first_order),
            first_collateral_max_rel_diff=rel(m.first_collateral, m.first_collateral_t),
            median_leverage_max_rel_diff=rel(m.median_leverage, m.median_order_leverage),
            decisions_mismatch=int((m.decisions != m.decisions_t).sum()),
            gmx_liq_mismatch=int((m.gmx_liq != m.gmx_liquidations).sum()),
            start_date_mismatch=int((m.start_date_ours != m.start_date).sum()))
r = sa[sa.policy == 'as_traded'].assign(trader=lambda f: f.account.map(ids)).merge(ep, on=['trader', 'episode'], suffixes=('', '_t'))
link.update(replay_reached_mismatch=int((r.reached != r.reached_t).sum()),
            replay_max_drawdown_max_abs_diff=float(np.abs(r.max_drawdown - r.max_drawdown_t).max()),
            replay_ret_max_abs_diff=float(np.abs(r.ret - r.ret_t).max()),
            replay_loss_usd_max_rel_diff=rel(r.loss_usd + 1, r.loss_usd_t + 1))
out['link'] = link
target = dict(as_traded=dict(reached=0.1493, depth=0.0272, p99=0.822), stop=dict(reached=0.1493, depth=0.0010, p99=0.120, orders_cut=0.235))
out['target'] = target
json.dump(out, open(f'{D}/sanity.json', 'w'), indent=2)
rows = []
for src in ('ours', 'dev_policies'):
    for p in ('as_traded', 'stop'):
        rows.append(dict(source=src, policy=p, **out[src][p]))
t = pd.DataFrame(rows)
print(t.to_string(index=False, float_format=lambda x: f'{x:.4f}'))
print(json.dumps(link, indent=1))
