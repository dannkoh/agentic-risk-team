"""Extra checks: draws outside frontier range for phi25 (exposure, destroyed), and the same-minute stop identity."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, json
import numpy as np, pandas as pd
exec(open(REPO_ROOT + '/experiments/midterm_followups/account_stop/verify/verify_acct.py').read().split("out = dict(checks=chk)")[0])
res = {}
for a in ['acct_phi25', 'acctmon_phi25', 'acct_phi50']:
    for fam in ['g1', 'cap_dense']:
        for xm in ['exposure_removed', 'destroyed_pct']:
            iv = frontier_at(fam, xm, 'liq_avoided', m(a)[xm])
            res[f'{a}|{fam}|{xm}'] = dict(point_nan=bool(np.isnan(iv[0])), draws_outside=int(np.isnan(iv[1:]).sum()))
# same-minute identity
FX = REPO_ROOT + '/experiments/liquidation_engine/verify/work/fixed_AB'
legs = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'closed_by', 't_liq']) for p in sorted(glob.glob(f'{FX}/legs_R0-*.parquet'))])
legs = legs[legs.closed_by == 'venue'].merge(r0[['account', 'episode']], on=['account', 'episode'])
n0 = legs.groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy()
res['R0_legs_match_liq_events'] = bool(np.array_equal(n0, col('R0', 'liq_events')))
for a in ['acct_phi25', 'acct_phi50']:
    st = col(a, 'stopped_ms')
    sdf = pd.DataFrame(dict(account=r0.account, episode=r0.episode, stop=st))
    L = legs.merge(sdf, on=['account', 'episode'])
    keep_before = L[L.t_liq < L.stop].groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy()
    keep_at = L[L.t_liq <= L.stop].groupby(['account', 'episode']).size().reindex(key).fillna(0).to_numpy()
    arm = col(a, 'liq_events'); stopped = np.isfinite(st)
    e_at = np.where(stopped, keep_at, n0); e_before = np.where(stopped, keep_before, n0)
    ok = (arm >= e_before) & (arm <= e_at)
    lav_at = 1 - (w @ e_at) / (w @ n0); lav_arm = 1 - (w @ arm) / (w @ n0)
    res[a] = dict(mismatch_vs_at_or_before=int((arm != e_at).sum()), within_before_and_at_bounds=bool(ok.all()),
                  arm_liq_avoided=round(100 * lav_arm, 3), liq_avoided_if_same_minute_kept=round(100 * lav_at, 3),
                  shift_pts=round(100 * (lav_arm - lav_at), 3))
print(json.dumps(res, indent=1))
json.dump(res, open(REPO_ROOT + '/experiments/midterm_followups/account_stop/verify/verify_extra_out.json', 'w'), indent=1)
