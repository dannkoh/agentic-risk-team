"""Check the account-stop rows against the stored rows of the same arms: R0chk vs liquidation_policy/work/arms_main R0,
acct_phi25 / acct_phi50 vs the verifier's fixed-engine development-period run (liquidation_engine/verify/work/fixed_AB,
arms R1_acct_phi25 / R1_acct_phi50), acctmon arms: no stored counterpart. Max abs difference per numeric column.
python -B check_smoke.py -> work/check_vs_stored.json"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob, json, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
POLW = REPO_ROOT + '/experiments/liquidation_policy/work'
FX = REPO_ROOT + '/experiments/liquidation_engine/verify/work/fixed_AB'
COLS = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'liq_events', 'liq_coll', 'policy_closes', 'policy_trims',
        'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure', 'K', 'final_equity', 'refused_on_held']
files = sorted(glob.glob(f'{HERE}/work/arms_acct-*.parquet'))
mine = pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)
shards = [os.path.basename(p)[len('arms_acct-'):-len('.parquet')] for p in files]
r0 = pd.concat([pd.read_parquet(f'{POLW}/arms_main-{s}.parquet') for s in shards], ignore_index=True)
fx = pd.concat([pd.read_parquet(f'{FX}/arms_main-{s}.parquet') for s in shards], ignore_index=True)
out = dict(shards=len(shards), episodes=int((mine.arm == 'R0chk').sum()))
for m, src, a in (('R0chk', r0, 'R0'), ('acct_phi25', fx, 'R1_acct_phi25'), ('acct_phi50', fx, 'R1_acct_phi50')):
    x = mine[mine.arm == m].set_index(['account', 'episode'])
    y = src[src.arm == a].set_index(['account', 'episode']).reindex(x.index)
    d = {}
    for c in COLS:
        if c in y:
            u, v = x[c].to_numpy(float), y[c].to_numpy(float)
            d[c] = float(np.nanmax(np.abs(np.where(np.isnan(u) & np.isnan(v), 0, u - v))))
    st = (x.stopped_ms.isna() == y.stopped_ms.isna()).mean() if 'stopped_ms' in y else None
    out[m] = dict(stored_arm=a, found=int(y.destroyed.notna().sum()), max_abs_diff=d, stopped_flag_agree=float(st) if st is not None else None)
json.dump(out, open(f'{HERE}/work/check_vs_stored.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
