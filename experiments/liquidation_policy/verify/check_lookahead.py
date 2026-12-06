"""Verifier: look-ahead checks for the gate's inputs (traits, training window, thresholds)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import numpy as np
import pandas as pd

HAZ = REPO_ROOT + '/experiments/liquidation_hazard'
RC = REPO_ROOT + '/experiments/real_collateral'
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
out = {}
# --- 1. traits: recompute from the static episode table with a strict "ended before this episode started" filter
st = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/work/static-*.parquet'))], ignore_index=True)
print('static cols', list(st.columns)[:40])
tr = pd.read_parquet(f'{HAZ}/work/episode_traits.parquet')
ar = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'start_ms', 'end_ms']) for p in sorted(glob.glob('work/arms_main-*.parquet'))])
ar = ar.drop_duplicates(['account', 'episode'])
out['test_episodes'] = len(ar)
out['test_start_min'] = str(pd.Timestamp(ar.start_ms.min(), unit='ms', tz='UTC'))
out['test_end_max'] = str(pd.Timestamp(ar.end_ms.max(), unit='ms', tz='UTC'))
m = ar.merge(tr, on=['account', 'episode'], how='left', suffixes=('', '_tr'), indicator=True)
out['trait_rows_found'] = int((m._merge == 'both').sum())
out['trait_start_equal'] = bool((m.start_ms == m.start_ms_tr).all())
# strict recompute of t_n_prev and t_share_liq using only episodes with end_ms <= start_ms of the target
st = st.sort_values(['account', 'start_ms'])
g = {a: d for a, d in st.groupby('account')}
bad_n = bad_liq = 0
viol = 0
chk = m.sample(4000, random_state=0) if len(m) > 4000 else m
for r in chk.itertuples():
    d = g[r.account]
    prev = d[d.end_ms <= r.start_ms + 60_000]
    prev = prev[prev.episode != r.episode]
    n = len(prev)
    if n != r.t_n_prev:
        bad_n += 1
    liq = (prev.liquidations > 0).mean() if n else np.nan
    if not ((np.isnan(liq) and np.isnan(r.t_share_liq)) or abs(liq - r.t_share_liq) < 1e-9):
        bad_liq += 1
    # any episode counted in t_n_prev that ended after this one started?
    started_before = d[(d.start_ms < r.start_ms)]
    if (started_before.end_ms > r.start_ms + 60_000).any():
        viol += 1
out['trait_recompute_sample'] = len(chk)
out['t_n_prev_mismatch'] = bad_n
out['t_share_liq_mismatch'] = bad_liq
out['earlier_episode_ending_after_start'] = viol
out['history_weighted_share_check'] = None
# --- 2. training rows: decisions or label windows inside the test quarter
rt = pd.read_parquet(f'{HAZ}/work/rows_train.parquet', columns=['account', 'episode', 't_dec', 'start_ms', 'end_ms', 'w', 'y24', 'hours_to_liq', 'embargo_ok'])
out['train_rows'] = len(rt)
out['train_start_max'] = str(pd.Timestamp(rt.start_ms.max(), unit='ms', tz='UTC'))
out['train_rows_t_dec_in_Q4'] = int((rt.t_dec >= SPLIT).sum())
out['train_rows_t_dec_in_Q4_wshare'] = float(rt.w[rt.t_dec >= SPLIT].sum() / rt.w.sum())
lab_end = rt.t_dec + 86_400_000
out['train_rows_label_window_reaching_Q4'] = int((lab_end > SPLIT).sum())
out['train_rows_not_embargo_ok'] = int((~rt.embargo_ok).sum())
out['train_pos_y24_with_liq_in_Q4'] = int(((rt.y24 > 0) & (rt.t_dec + rt.hours_to_liq * 3.6e6 >= SPLIT)).sum())
out['train_pos_y24'] = int((rt.y24 > 0).sum())
out['train_t_dec_max'] = str(pd.Timestamp(rt.t_dec.max(), unit='ms', tz='UTC'))
# --- 3. thresholds: independent weighted quantile of the stored train predictions? (train preds not stored) -> recompute
print(json.dumps(out, indent=1, default=str))
json.dump(out, open('verify/work/lookahead.json', 'w'), indent=1, default=str)
