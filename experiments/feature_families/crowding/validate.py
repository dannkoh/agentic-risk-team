"""Validation of the crowding reconstruction. Writes work/validation.json and work/validation_*.csv.

1. Open notional over time (hourly, all panel accounts): level, smoothness, the largest hourly jumps and the single
   position behind each, warm-up after 2024-07-01 and the thinning before 2025-01-01.
2. Liquidations per day: the sweep's liquidation events against the leg ledger (legs.t_liq), and the share of recorded
   liquidations that hit a position present in the reconstructed (non-stale) book, with its size.
3. Reconstructed liquidation prices: at each recorded liquidation of a position in the book, the Binance adverse
   extreme of the liquidation minute (and of the previous 15 minutes) relative to the position's liquidation price.
4. Independent recomputation of a sample of features from the raw ledger (direct filters, no sweep).
5. Own liquidation distance against the hazard rows' dist (stable vs volatile collateral).
6. Feature distributions by period (train / test).
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DAY, HERE, HOUR, MINUTE, ROWS, Candles, liq_price, load_ledger  # noqa: E402
from build_features import H_STALE  # noqa: E402

W = f'{HERE}/work'
out = {}
cand = Candles(hilo=True)
rec = load_ledger('records').sort_values(['t_src', 'account', 'episode', 'item'], kind='stable').reset_index(drop=True)
legs = load_ledger('legs')
oi = pd.read_parquet(f'{W}/oi_hourly.parquet')
lq = pd.read_parquet(f'{W}/liq_events.parquet')
feat = pd.read_parquet(f'{HERE}/features.parquet')
diag = pd.read_parquet(f'{W}/row_diag.parquet')
rows = pd.read_parquet(ROWS, columns=['account', 'episode', 'leg_id', 't_src', 't_dec', 'asset', 'side', 'dist', 'under',
                                      'period', 'S', 'coll', 'entry', 'protocol'])

# ---------- 1. open notional ----------
oi['total'] = oi[['btc_long', 'btc_short', 'eth_long', 'eth_short']].sum(1)
oi['day'] = pd.to_datetime(oi.hour_ms, unit='ms', utc=True).dt.floor('D')
daily = oi.groupby('day').agg(total_M=('total', lambda s: s.mean() / 1e6))
daily['btc_M'] = oi.groupby('day').apply(lambda d: (d.btc_long + d.btc_short).mean() / 1e6, include_groups=False)
daily['eth_M'] = oi.groupby('day').apply(lambda d: (d.eth_long + d.eth_short).mean() / 1e6, include_groups=False)
daily['long_share'] = oi.groupby('day').apply(lambda d: (d.btc_long + d.eth_long).sum() / d.total.sum(), include_groups=False)
daily['open_legs'] = oi.groupby('day').apply(lambda d: (d.btc_open_legs + d.eth_open_legs).mean(), include_groups=False)
daily.to_csv(f'{W}/validation_daily_oi.csv')
tot = oi.total.to_numpy()
dl = np.diff(np.log(np.maximum(tot, 1)))
steady = (oi.hour_ms >= oi.hour_ms.iloc[0] + 7 * DAY).to_numpy()[1:]
out['oi_hourly_abs_dlog_quantiles_after_day7'] = {str(q): float(np.quantile(np.abs(dl[steady]), q)) for q in (.5, .9, .99, 1)}
out['oi_level_M'] = dict(first_day=float(daily.total_M.iloc[0]), day7=float(daily.total_M.iloc[7]),
                         jul8_sep30_mean=float(daily.total_M.iloc[7:92].mean()), oct_dec_mean=float(daily.total_M.iloc[92:].mean()),
                         dec25_31_mean=float(daily.total_M.iloc[-7:].mean()), dec1_24_mean=float(daily.total_M.iloc[153:177].mean()))
# largest hourly jumps and the largest single size change inside that hour
rec['dS'] = np.where(rec.kind.eq('source_liquidation'), np.nan, rec.post_size.fillna(0) - rec.pre_size.fillna(0))
liq_size_map = lq.set_index('leg_id')['size']
last_t = rec.groupby('leg_id').t_src.transform('max')
is_last_open = rec.t_src.eq(last_t) & (rec.post_size > 0)
stale_t = last_t + H_STALE
jumps = []
mid = steady & (oi.hour_ms.to_numpy()[1:] < int(pd.Timestamp('2024-12-19', tz='UTC').timestamp() * 1000))
out['oi_hourly_abs_dlog_quantiles_jul8_dec18'] = {str(q): float(np.quantile(np.abs(dl[mid]), q)) for q in (.5, .9, .99, 1)}
for j in np.argsort(-np.abs(dl * mid))[:10]:
    t1, t2 = oi.hour_ms.iloc[j], oi.hour_ms.iloc[j + 1]
    r_in = rec[(rec.t_src >= t1) & (rec.t_src < t2)]
    big = r_in.dS.abs().max() if len(r_in) else 0.0
    lq_in = lq[(lq.t_src >= t1) & (lq.t_src < t2)]['size'].sum()
    expired = rec[(stale_t >= t1) & (stale_t < t2) & is_last_open].post_size.sum()
    jumps.append(dict(hour=str(pd.Timestamp(t2, unit='ms', tz='UTC')), oi_before_M=tot[j] / 1e6, oi_after_M=tot[j + 1] / 1e6,
                      largest_single_record_dS_M=big / 1e6, top3_records_abs_dS_M=r_in.dS.abs().nlargest(3).sum() / 1e6,
                      liquidated_M=lq_in / 1e6, stale_expired_M=expired / 1e6, records=len(r_in)))
pd.DataFrame(jumps).to_csv(f'{W}/validation_oi_jumps.csv', index=False)
out['oi_top_jumps'] = jumps

# ---------- 2. liquidations per day ----------
lq['day'] = pd.to_datetime(lq.t_src, unit='ms', utc=True).dt.floor('D')
lg = legs[legs.liquidated].copy()
lg['day'] = pd.to_datetime(lg.t_liq, unit='ms', utc=True).dt.floor('D')
cmp = pd.DataFrame({'sweep': lq.groupby('day').size(), 'ledger_legs': lg.groupby('day').size()}).fillna(0)
cmp['diff'] = cmp.sweep - cmp.ledger_legs
cmp.to_csv(f'{W}/validation_liq_per_day.csv')
# was the liquidated position in the reconstructed, non-stale book? (previous record of the leg within 7 days)
rl = rec[['leg_id', 't_src', 'kind', 'post_size']].copy()
rl['prev_t'] = rl.groupby('leg_id').t_src.shift()
rl['prev_size'] = rl.groupby('leg_id').post_size.shift()
liqr = rl[rl.kind.eq('source_liquidation')]
in_book = liqr.prev_t.notna() & (liqr.t_src - liqr.prev_t <= H_STALE) & (liqr.prev_size > 0)
m = lq.had_state.to_numpy()
lsz = legs[legs.liquidated].groupby('leg_id').liq_size.first()
rel_size = (lq['size'][m].to_numpy() / lsz.reindex(lq.leg_id[m]).to_numpy() - 1)
out['liquidations'] = dict(sweep_total=int(len(lq)), ledger_total=int(len(lg)), days=int(len(cmp)),
                           days_with_count_mismatch=int((cmp['diff'] != 0).sum()), max_abs_daily_diff=int(cmp['diff'].abs().max()),
                           daily_corr=float(np.corrcoef(cmp.sweep, cmp.ledger_legs)[0, 1]),
                           share_in_nonstale_book=float(in_book.mean()), share_with_size_from_book=float(m.mean()),
                           size_vs_ledger_liq_size_abs_rel_err_median=float(np.nanmedian(np.abs(rel_size))),
                           size_vs_ledger_liq_size_within_1pct=float(np.nanmean(np.abs(rel_size) < 0.01)),
                           daily_count_quantiles={str(q): float(cmp.sweep.quantile(q)) for q in (0, .5, .9, 1)})

# ---------- 3. reconstructed liquidation prices at recorded liquidations ----------
e = lq[lq.had_state & np.isfinite(lq.L)].copy()
a = e.asset.to_numpy().astype(int)
k = ((e.t_src.to_numpy() // MINUTE * MINUTE) - cand.first_ms) // MINUTE
s = e.side.to_numpy()
adv1 = np.where(s == 1, cand.lows[k, a], cand.highs[k, a])
lo15 = np.min(np.stack([cand.lows[k - j, a] for j in range(16)]), 0)
hi15 = np.max(np.stack([cand.highs[k - j, a] for j in range(16)]), 0)
adv15 = np.where(s == 1, lo15, hi15)
gap1 = s * (adv1 / e.L.to_numpy() - 1)          # > 0: price stayed on the safe side of L (by this fraction)
gap15 = s * (adv15 / e.L.to_numpy() - 1)
# placebo: same positions, prices 3 days earlier
kp = k - 3 * 1440
advp = np.where(s == 1, np.min(np.stack([cand.lows[kp - j, a] for j in range(16)]), 0),
                np.max(np.stack([cand.highs[kp - j, a] for j in range(16)]), 0))
gapp = s * (advp / e.L.to_numpy() - 1)
q = (.1, .25, .5, .75, .9)
out['liq_price_check'] = dict(n=int(len(e)),
                              gap_liq_minute_quantiles={str(x): float(np.quantile(gap1, x)) for x in q},
                              gap_15min_quantiles={str(x): float(np.quantile(gap15, x)) for x in q},
                              share_within_1pct_15min=float(np.mean(gap15 <= 0.01)),
                              share_within_0p5pct_15min=float(np.mean(gap15 <= 0.005)),
                              placebo_3d_earlier_share_within_1pct=float(np.mean(gapp <= 0.01)),
                              placebo_3d_earlier_gap_median=float(np.median(gapp)))

# ---------- 4. independent recomputation on a sample of rows ----------
rng = np.random.default_rng(0)
smp = rng.choice(len(rows), 300, replace=False)
rec_live = rec[~rec.kind.eq('source_liquidation')]
liq_rec = rec[rec.kind.eq('source_liquidation')]
L_all = liq_price(rec.post_size.to_numpy(), rec.entry.to_numpy(), rec.post_coll.to_numpy(), rec.side.to_numpy(),
                  rec.protocol.eq('v1').to_numpy(), rec.under.ne('USD').to_numpy(),
                  cand.close_before(rec.t_src.to_numpy(), rec.asset.map({'BTC': 0, 'ETH': 1}).to_numpy()))
rec['L'] = L_all
P_rows = cand.close_before(rows.t_src.to_numpy(), rows.asset.map({'BTC': 0, 'ETH': 1}).to_numpy())
errs = {c: [] for c in ['crowding_oi_skew_own', 'crowding_log_oi_asset', 'crowding_same_near_2pct', 'crowding_share_lev20',
                        'crowding_liq_n_60m', 'crowding_flow_same_60m', 'crowding_oi_chg_1h']}


def book(T, asset, own):
    r = rec[(rec.t_src < T) & rec.asset.eq(asset)]
    last = r.groupby('leg_id').tail(1)
    last = last[~last.kind.eq('source_liquidation') & (last.post_size > 0) & (last.t_src >= T - H_STALE) & last.account.ne(own)]
    return last


for i in smp:
    rw = rows.iloc[i]
    T, asset, own, sd = rw.t_src, rw.asset, rw.account, rw.side
    b = book(T, asset, own)
    OI = b.post_size.sum()
    same = b.side.eq(sd)
    L0 = liq_price(rw.S, rw.entry, rw.coll, sd, rw.protocol == 'v1', rw.under != 'USD', P_rows[i])
    lev = b.post_size / b.post_coll
    lq_w = liq_rec[(liq_rec.t_src < T) & (liq_rec.t_src >= T - HOUR) & liq_rec.asset.eq(asset) & liq_rec.account.ne(own)]
    fl = rec[(rec.t_src < T) & (rec.t_src >= T - HOUR) & rec.kind.eq('increase') & rec.asset.eq(asset) & rec.account.ne(own) & rec.side.eq(sd)]
    b1 = book(T - HOUR, asset, own)
    naive = {'crowding_oi_skew_own': (b.post_size[same].sum() - b.post_size[~same].sum()) / OI,
             'crowding_log_oi_asset': np.log(OI),
             'crowding_same_near_2pct': b.post_size[same & (np.abs(b.L / L0 - 1) <= 0.02)].sum() / OI if np.isfinite(L0) else np.nan,
             'crowding_share_lev20': b.post_size[lev > 20].sum() / OI,
             'crowding_liq_n_60m': float(len(lq_w)),
             'crowding_flow_same_60m': fl.notional.sum() / OI,
             'crowding_oi_chg_1h': np.clip(OI / b1.post_size.sum() - 1, -1, 5)}
    for c, v in naive.items():
        fv = feat[c].iloc[i]
        errs[c].append(0.0 if (np.isnan(v) and np.isnan(fv)) else abs(fv - v))
out['independent_recompute'] = {c: dict(n=len(v), max_abs_err=float(np.nanmax(v)), n_err_gt_1e9=int(np.sum(np.array(v) > 1e-9)))
                                for c, v in errs.items()}

# ---------- 5. own liquidation distance vs the hazard rows ----------
my_dist = rows.side.to_numpy() * (P_rows - diag.L0.to_numpy()) / P_rows
stable = rows.under.eq('USD').to_numpy()
ok = np.isfinite(my_dist) & np.isfinite(rows.dist.to_numpy())
dd = my_dist - rows.dist.to_numpy()
out['own_dist_vs_rows'] = dict(stable_median_abs_diff=float(np.median(np.abs(dd[ok & stable]))),
                               stable_corr=float(np.corrcoef(my_dist[ok & stable], rows.dist[ok & stable])[0, 1]),
                               volatile_median_diff=float(np.median(dd[ok & ~stable])),
                               volatile_share=float((~stable).mean()), own_L_missing=float(np.isnan(diag.L0).mean()))

# ---------- 6. distributions by period ----------
cols = [c for c in feat.columns if c.startswith('crowding_')]
byp = feat[cols].groupby(rows.period.to_numpy()).median().T
byp.to_csv(f'{W}/validation_feature_medians_by_period.csv')
out['early_july_rows'] = int((rows.t_src < int(pd.Timestamp('2024-07-08', tz='UTC').timestamp() * 1000)).sum())
out['late_december_rows'] = int((rows.t_src >= int(pd.Timestamp('2024-12-25', tz='UTC').timestamp() * 1000)).sum())
with open(f'{W}/validation.json', 'w') as f:
    json.dump(out, f, indent=1, default=float)
print(json.dumps(out, indent=1, default=float))
print(daily.round(2).to_string())
