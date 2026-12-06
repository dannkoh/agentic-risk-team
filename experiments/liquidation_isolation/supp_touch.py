"""Supplementary: what is the in-band information about, the price path or the trader?

y24 mixes two things: whether the price reaches the leg's liquidation level, and whether the trader lets it happen
(does not close, reduce or top up first) or makes it more likely (adds). The first-passage formula models only the first,
for a frozen leg under a zero-drift random walk. For every test decision this script computes, from Binance minute
highs / lows of the development window only:
  touch_adv: the frozen leg's liquidation price (P x (1 - side x dist), holding costs ignored as in the formula) is
             reached within 24 h of the decision minute (minutes k .. k+1439, the decision minute's own high / low
             included, as the fill is at its open);
  touch_fav: the price moves the same distance in the trader's favour within 24 h (a mirror event with the same
             volatility exposure and the opposite direction).
Rows whose 24 h window runs past the end of the development data (decisions after 2024-12-31 00:00 UTC) are excluded.
Then: within-bin AUROC (10 in-band bins of the first-passage score; 20 bins over all rows) of the formula and the
models for touch_adv, for touch_fav, and for y24 among the rows that touched (the trader's part). If the models' extra
in-band ranking is about the price path in the adverse direction, it shows in touch_adv and not in touch_fav; if it is
volatility, in both; if it is behaviour, in y24 given touch and in neither touch label.
Intervals: whole-trader bootstrap (as elsewhere) and a calendar-day block bootstrap (200 draws each, seed 0).
Writes results/supp_touch.csv.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from iso_common import BAND, FP, R, SCORES, SRCW, auc_strata, boot_counts, ci, first_passage_rank, load_rows, weighted_bins

t0 = time.time()
CF = DATA_ROOT + '/cf/klines'
START, END = pd.Timestamp('2024-06-29', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
H = 1440
frames = []
for s in ('BTC', 'ETH'):
    t = pq.read_table(f'{CF}/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'high', 'low'],
                      filters=[('open_time', '>=', START), ('open_time', '<', END)])
    t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64())).to_pandas().sort_values('open_time')
    frames.append(t.reset_index(drop=True))
times = frames[0].open_time.to_numpy(np.int64)
assert all(np.array_equal(times, f.open_time.to_numpy(np.int64)) for f in frames)
assert (np.diff(times) == 60_000).all() and times[-1] < END.value // 10**6
opens = np.column_stack([f.open.to_numpy() for f in frames])
highs = np.column_stack([f.high.to_numpy() for f in frames])
lows = np.column_stack([f.low.to_numpy() for f in frames])
fwd_min = np.column_stack([pd.Series(lows[::-1, j]).rolling(H, min_periods=1).min().to_numpy()[::-1] for j in range(2)])
fwd_max = np.column_stack([pd.Series(highs[::-1, j]).rolling(H, min_periods=1).max().to_numpy()[::-1] for j in range(2)])

rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
k = ((te.t_dec.to_numpy() - times[0]) // 60_000).astype(int)
a = (te.asset == 'ETH').to_numpy().astype(int)
P = opens[k, a]
full = (k + H - 1) <= (len(times) - 1)
side = te.side.to_numpy(float)
dist = te.dist.to_numpy(float)
# check: the price read here reproduces the stored distance (build_rows.py's formula)
S_, coll_, E_ = te.post_size.to_numpy(float), te.post_coll.to_numpy(float), te.entry.to_numpy(float)
isv1 = te.protocol.eq('v1').to_numpy()
fee_close = np.where(isv1, 0.001, 0.0007) * S_
thr = np.where(isv1, 5.0, np.maximum(0.005 * S_, 1.0))
P_liq = E_ * (1 - side * (coll_ - fee_close - thr) / S_)
dist_check = float(np.nanmax(np.abs(side * (P - P_liq) / P - dist)))
lo_f, hi_f = fwd_min[k, a], fwd_max[k, a]
lvl_adv = P * (1 - side * dist)
lvl_fav = P * (1 + side * dist)
touch_adv = np.where(side > 0, lo_f <= lvl_adv, hi_f >= lvl_adv) | (dist <= 0)
touch_fav = np.where(side > 0, hi_f >= lvl_fav, lo_f <= lvl_fav) | (dist <= 0)
keep = full
te, pt = te[keep].reset_index(drop=True), pt[keep].reset_index(drop=True)
touch_adv, touch_fav = touch_adv[keep].astype(float), touch_fav[keep].astype(float)
y24 = te.y24.to_numpy(float)
w = te.w.to_numpy(float)
counts, code = boot_counts(te.trader.to_numpy())
Wm = counts[:, code] * w
# calendar-day block bootstrap (price-path outcomes are shared by traders on the same day)
dcode = np.unique(te.t_dec.to_numpy() // 86_400_000, return_inverse=True)[1]
nd = dcode.max() + 1
drng = np.random.default_rng(0)
dcounts = np.vstack([np.ones(nd), np.stack([np.bincount(drng.integers(0, nd, nd), minlength=nd) for _ in range(200)])])
WmD = dcounts[:, dcode] * w
fp = first_passage_rank(te)
pa = te.p_arith.to_numpy()
band = (pa >= BAND[0]) & (pa <= BAND[1])
bins_band = np.full(len(te), -1)
bins_band[band] = weighted_bins(fp[band], w[band], 10)
bins20 = weighted_bins(fp, w, 20)
sc = {'first-passage (-dist/sigma)': fp}
sc.update({kk: pt[v].to_numpy() for kk, v in SCORES.items() if kk != FP})
stats = dict(rows_kept=int(keep.sum()), rows_dropped_incomplete_window=int((~keep).sum()), dist_recomputed_max_abs_diff=dist_check)
for lab, m in (('all', np.ones(len(te), bool)), ('in_band', band)):
    stats[f'{lab}: weighted rate touch_adv'] = float(np.average(touch_adv[m], weights=w[m]))
    stats[f'{lab}: weighted rate touch_fav'] = float(np.average(touch_fav[m], weights=w[m]))
    stats[f'{lab}: mean p_arith (zero-drift prediction of touch_adv and of touch_fav)'] = float(np.average(pa[m], weights=w[m]))
    stats[f'{lab}: weighted rate y24'] = float(np.average(y24[m], weights=w[m]))
    stats[f'{lab}: share of y24 that touched'] = float(np.average(touch_adv[m & (y24 > 0)], weights=w[m & (y24 > 0)]))
    stats[f'{lab}: share of touched that are y24'] = float(np.average(y24[m & (touch_adv > 0)], weights=w[m & (touch_adv > 0)]))
print(stats, flush=True)

out = []
targets = {'touch_adv (frozen leg reaches its liquidation price, 24 h)': (touch_adv, np.ones(len(te), bool)),
           'touch_fav (same distance in the favourable direction, 24 h)': (touch_fav, np.ones(len(te), bool)),
           'y24 among rows that touched (trader lets it be liquidated)': (y24, touch_adv > 0),
           'y24 (reference)': (y24, np.ones(len(te), bool))}
for tname, (yy, cond) in targets.items():
    for dname, mask, strata in (('in band, 10 bins', band & cond, bins_band), ('all rows, 20 bins', cond, bins20),
                                ('in band, unstratified', band & cond, np.zeros(len(te), np.int64))):
        Ws = Wm[:, mask]
        draws = {kk: auc_strata(s[mask], yy[mask], Ws, strata[mask]) for kk, s in sc.items()}
        WsD = WmD[:, mask]
        drawsD = {kk: auc_strata(s[mask], yy[mask], WsD, strata[mask]) for kk, s in sc.items()}
        f = draws['first-passage (-dist/sigma)']
        for kk, d in draws.items():
            dd = d - f
            ddD = drawsD[kk] - drawsD['first-passage (-dist/sigma)']
            out.append(dict(target=tname, design=dname, score=kk, rows=int(mask.sum()), positive_rows=int(yy[mask].sum()),
                            prevalence=float(np.average(yy[mask], weights=w[mask])),
                            auroc=float(d[0]), auroc_lo=ci(d[1:])[0], auroc_hi=ci(d[1:])[1],
                            d_vs_first_passage=float(dd[0]), d_lo=ci(dd[1:])[0], d_hi=ci(dd[1:])[1],
                            auroc_lo_day_block=ci(drawsD[kk][1:])[0], auroc_hi_day_block=ci(drawsD[kk][1:])[1],
                            d_lo_day_block=ci(ddD[1:])[0], d_hi_day_block=ci(ddD[1:])[1]))
    # adverse minus favourable touch AUROC, paired (a direction test): computed below
df = pd.DataFrame(out)
# paired adverse - favourable within in-band bins, per score
rows_dir = []
side_long = (te.side.to_numpy() > 0).astype(np.int64)
for dname, mask, strata in (('in band, 10 bins', band, bins_band), ('all rows, 20 bins', np.ones(len(te), bool), bins20),
                            ('in band, 10 bins x side (long / short)', band, bins_band * 2 + side_long),
                            ('in band, 10 bins x side x UTC day', band, (bins_band * 2 + side_long) * 1000 + (te.t_dec.to_numpy() // 86_400_000 - te.t_dec.min() // 86_400_000))):
    Ws = Wm[:, mask]
    for kk, s in sc.items():
        d = auc_strata(s[mask], touch_adv[mask], Ws, strata[mask]) - auc_strata(s[mask], touch_fav[mask], Ws, strata[mask])
        WsD = WmD[:, mask]
        dD = auc_strata(s[mask], touch_adv[mask], WsD, strata[mask]) - auc_strata(s[mask], touch_fav[mask], WsD, strata[mask])
        rows_dir.append(dict(target='touch_adv minus touch_fav (direction)', design=dname, score=kk, rows=int(mask.sum()),
                             d_vs_first_passage=float(d[0]), d_lo=ci(d[1:])[0], d_hi=ci(d[1:])[1],
                             d_lo_day_block=ci(dD[1:])[0], d_hi_day_block=ci(dD[1:])[1]))
df = pd.concat([df, pd.DataFrame(rows_dir)], ignore_index=True)
df.to_csv(f'{R}/supp_touch.csv', index=False)
pd.Series(stats).to_json(f'{R}/supp_touch_stats.json', indent=1)
pd.set_option('display.width', 250)
print(df.round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
