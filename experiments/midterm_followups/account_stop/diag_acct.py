"""When does the account line fire, and which of R0's venue liquidations does it avoid? (acct_phi25, acct_phi50; no monitor)

Without a sizing rule or monitor the account-stop arm's path is R0's path up to the stop minute, so every R0 venue
liquidation at or before the stop minute also happens in the arm, and every R0 liquidation after it is avoided (the
book is flat and locked). This script checks that identity episode by episode against the stored R0 legs
(liquidation_engine/verify/work/fixed_AB/legs_R0-*.parquet, the verifier's fixed-engine R0, whose episode rows equal
liquidation_policy's R0) and reports, episode-weighted (w = min(1, 10 / trader's test-quarter episodes)):
episodes stopped; stops that fire in the minute of an R0 venue liquidation; R0 liquidations before / at / after the stop;
hours from episode start to the stop; increase orders refused by the lock.

python -B diag_acct.py -> work/diag_acct.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
FX = REPO_ROOT + '/experiments/liquidation_engine/verify/work/fixed_AB'
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)

mine = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/work/arms_acct-*.parquet'))], ignore_index=True)
r0 = mine[mine.arm == 'R0chk'].sort_values(['account', 'episode']).reset_index(drop=True)
key = pd.MultiIndex.from_frame(r0[['account', 'episode']])
w = np.minimum(1.0, 10.0 / r0.groupby('account').episode.transform('size').to_numpy())
legs = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'closed_by', 't_liq', 'open_ms'])
                  for p in sorted(glob.glob(f'{FX}/legs_R0-*.parquet'))], ignore_index=True)
legs = legs[legs.closed_by == 'venue']
legs = legs.merge(r0[['account', 'episode', 'start_ms']], on=['account', 'episode'], how='inner')
assert (legs.start_ms >= SPLIT).all()
n_r0 = legs.groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy()
assert np.array_equal(n_r0, r0.liq_events.to_numpy()), 'stored R0 legs do not match the R0 liquidation counts'
out = {}
for arm in ('acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50'):
    a = mine[mine.arm == arm].set_index(['account', 'episode']).reindex(key)
    st = a.stopped_ms.to_numpy(float)
    stopped = np.isfinite(st)
    L = legs.merge(pd.DataFrame(dict(account=r0.account, episode=r0.episode, stop=st)), on=['account', 'episode'])
    L['w'] = L.set_index(['account', 'episode']).index.map(dict(zip(zip(r0.account, r0.episode), w))).to_numpy()
    before = L.t_liq < L.stop
    at = L.t_liq == L.stop
    after = L.t_liq > L.stop
    nostop = ~np.isfinite(L.stop)
    W0 = float(L.w.sum())
    at_ep = L[at].groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy() > 0
    prior_liq_ep = L[before | at].groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy() > 0
    hrs = (st - r0.start_ms.to_numpy()) / 3.6e6
    rec = dict(
        episodes_stopped=float(w[stopped].sum() / w.sum()), episodes_stopped_n=int(stopped.sum()),
        stops_in_minute_of_R0_liquidation=float(w[stopped & at_ep].sum() / w[stopped].sum()),
        stops_with_R0_liquidation_at_or_before=float(w[stopped & prior_liq_ep].sum() / w[stopped].sum()),
        R0_liq_events_share=dict(in_unstopped_episodes=float(L.w[nostop].sum() / W0), before_stop_minute=float(L.w[before].sum() / W0),
                                 in_stop_minute=float(L.w[at].sum() / W0), after_stop=float(L.w[after].sum() / W0)),
        hours_start_to_stop={f'weighted_p{int(q * 100)}': float(np.interp(q, np.cumsum(w[stopped][np.argsort(hrs[stopped])]) / w[stopped].sum(), np.sort(hrs[stopped])))
                             for q in (0.25, 0.5, 0.75)},
        increase_orders_refused_share=float(w @ a.refused.to_numpy() / (w @ r0.increase_orders.to_numpy())),
        orders_cut_share=float(w @ a.cut_orders.to_numpy() / (w @ r0.increase_orders.to_numpy())))
    if not arm.startswith('acctmon'):
        # identity: the arm keeps exactly R0's liquidations at or before the stop minute (all of them when it never stops)
        exp = np.where(stopped, L[before | at].groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy(), n_r0)
        rec['identity_arm_liq_equals_R0_liq_up_to_stop'] = bool(np.array_equal(exp, a.liq_events.to_numpy()))
        rec['identity_mismatch_episodes'] = int((exp != a.liq_events.to_numpy()).sum())
        rec['liq_avoided_point_from_identity'] = float(L.w[after].sum() / W0)
    out[arm] = rec
json.dump(out, open(f'{HERE}/work/diag_acct.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
