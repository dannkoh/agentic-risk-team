"""Re-derive labels and arithmetic features for the first 3 shards directly from the engine's parquet files and prices."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import sys, glob, numpy as np, pandas as pd
from scipy.stats import norm
RC = REPO_ROOT + '/experiments/real_collateral'
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, RC)
from common import DevPrices, ASSETS, MINUTE
prices = DevPrices()
DAY = 86_400_000
rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
legs = pd.concat([pd.read_parquet(f'{RC}/work/legs-{s}.parquet') for s in ('00001', '00002', '00003')])
rec = pd.concat([pd.read_parquet(f'{RC}/work/records-{s}.parquet') for s in ('00001', '00002', '00003')])
accts = set(legs.account)
r = rows[rows.account.isin(accts)].copy()
print('rows in 3 shards', len(r), 'increase records', int(rec.kind.eq('increase').sum()), 'legs', len(legs))
# labels
m = r.merge(legs[['account', 'episode', 'leg_id', 'liquidated', 't_liq', 'destroyed', 'in_usd', 'sim_venue_hl']], on=['account', 'episode', 'leg_id'], suffixes=('', '_L'))
y24 = (m.liquidated_L & ((m.t_liq_L - m.t_src) <= DAY)).astype(float)
print('y24 mismatches', int((y24 != m.y24).sum()), ' y_ep mismatches', int((m.liquidated_L.astype(float) != m.y_ep).sum()),
      ' y_half mismatches', int(((m.destroyed_L / m.in_usd_L >= 0.5).astype(float) != m.y_half).sum()))
# is t_liq ever before t_src (label from a liquidation before the decision)?
print('y24 rows with t_liq < t_src:', int(((m.t_liq_L < m.t_src) & (m.y24 > 0)).sum()))
# arithmetic recomputed from the record itself
k = ((r.t_dec - prices.first_ms) // MINUTE).astype(int).to_numpy(); a = r.asset.map(ASSETS).to_numpy()
P = prices.opens[k, a]; S = r.post_size.to_numpy(); coll = r.post_coll.to_numpy(); E = r.entry.to_numpy(); side = r.side.to_numpy(float)
v1 = r.protocol.eq('v1').to_numpy()
fee = np.where(v1, 0.001, 0.0007) * S; thr = np.where(v1, 5.0, np.maximum(0.005 * S, 1.0))
rem = coll + side * S * (P / E - 1) - fee
Pliq = E * (1 - side * (coll - fee - thr) / S); dist = side * (P - Pliq) / P
# check: at P = Pliq remaining == thr
rem_at = coll + side * S * (Pliq / E - 1) - fee
print('remaining at P_liq equals threshold: max abs err', float(np.abs(rem_at - thr).max()))
print('dist mismatch max', float(np.abs(dist - r.dist.to_numpy()).max()), ' rem_S mismatch max', float(np.abs(rem / S - r.rem_S.to_numpy()).max()))
# own EWMA sigma with explicit no-look-ahead: uses closes of minutes <= k-1
lr = np.diff(np.log(prices.closes), axis=0)  # lr[i] = log(close[i+1]/close[i]) -> known at end of minute i+1
lam = 0.5 ** (1 / 60)
# var after observing return ending at minute j (close of j): recursive
var = np.zeros_like(prices.closes); var[0] = (lr[:60] ** 2).mean(axis=0)
for i in range(1, len(var)):
    var[i] = lam * var[i - 1] + (1 - lam) * lr[i - 1] ** 2
sig = np.sqrt(var)  # sig[j] uses closes up to minute j
sd = sig[k - 1, a] * np.sqrt(1440)
print('sigma_day mismatch max rel', float(np.max(np.abs(sd - r.sigma_day.to_numpy()) / r.sigma_day.to_numpy())))
# timing: minute k-1's close is at time first_ms + k*MINUTE == t_dec; decision source time t_src < t_dec
print('t_dec - t_src seconds: min %.0f median %.0f max %.0f' % ((r.t_dec - r.t_src).min() / 1e3, (r.t_dec - r.t_src).median() / 1e3, (r.t_dec - r.t_src).max() / 1e3))
p = np.where(dist <= 0, 1.0, 2 * norm.cdf(-np.maximum(dist, 0) / sd))
print('p_arith mismatch max', float(np.abs(np.clip(p, 1e-6, 1) - r.p_arith.to_numpy()).max()))
# C_posted check for fresh legs with a single increase and no top-up: C == wallet_in
one = r[(r.n_prev_inc == 0) & (r.hidden_carry_in == 0) & (r.topup == 0) & (r.orders_on_leg == 1)]
print('fresh single-increase legs: C == wallet_in share', float(np.isclose(one.C, one.wallet_in.clip(lower=0)).mean()), 'n', len(one))
# buffer for fresh legs
print('fresh legs buffer quantiles', one.buffer.quantile([.05, .5, .95]).round(4).to_dict())
# traits: recompute t_share_liq for the 3 shards from static
static = pd.concat([pd.read_parquet(f'{RC}/work/static-{s}.parquet') for s in ('00001', '00002', '00003')]).sort_values(['account', 'start_ms'])
static['liq'] = (static.liquidations > 0).astype(float)
g = static.groupby('account')
static['n_prev'] = g.cumcount(); static['share'] = g.liq.transform(lambda s: s.cumsum().shift()) / static.n_prev.where(static.n_prev > 0)
static['prev_end'] = g.end_ms.shift()
print('episodes whose previous episode (by start) ends after this start:', int((static.prev_end > static.start_ms).sum()))
mm = r.drop_duplicates(['account', 'episode']).merge(static[['account', 'episode', 'n_prev', 'share']], on=['account', 'episode'])
print('t_n_prev mismatches', int((mm.n_prev != mm.t_n_prev).sum()), ' t_share_liq mismatches', int((~np.isclose(mm.share.fillna(-1), mm.t_share_liq.fillna(-1))).sum()))
# any trait episode in rows from after SPLIT used for a training row? (period by start)
print('train rows whose episode ends after 2024-09-30:', int(((rows.period == 'train') & ~rows.embargo_ok).sum()))
