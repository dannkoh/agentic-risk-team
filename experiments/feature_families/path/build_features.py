"""Feature family "path": the position's and the account's own history up to each risk-increasing decision.

One output row per row of liquidation_hazard/work/rows.parquet (same order), keyed by account, episode, leg_id, t_src.

Information rule (asserted where it can be):
* ledger: only records with source time t_src < T (T = the row's own order source time), plus the order itself
  (the row's own record and the earlier increases on the same leg in the same decision minute, which the rows collapse
  into one order). Records with t_src == T on other legs are not used.
* prices: only Binance minute candles that closed at or before floor(T to the minute), i.e. candle open_time <=
  floor(T) - 1 min. Because the decision minute t_dec is the next minute boundary after T (1..60 s later),
  floor(T) = t_dec - 1 min and the last usable candle opens at t_dec - 2 min. P0 = its close.
* path minutes of a leg: candle m is valued with the leg state of the last record whose fill minute t_dec <= m.
  For a row the path runs over candles m <= t_dec_row - 2 min, so every record used there has t_src < T.
No labels, no ledger outcome fields (legs-*.parquet is not read), no test-period statistics.

Usage: OMP_NUM_THREADS=2 python -B build_features.py   -> features.parquet, work/build.log
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import bisect
import glob
import os
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
RC_WORK = REPO_ROOT + '/experiments/real_collateral/work'
ROWS = REPO_ROOT + '/experiments/liquidation_hazard/work/rows.parquet'
KL = (DATA_ROOT + '/cf/'
      'klines/{}USDT-1m-2021-01-01-2026-08-31-klines.parquet')
MIN, HOUR, DAY = 60_000, 3_600_000.0, 86_400_000
V1_FEE, V2_FEE, V1_LIQ = 0.001, 0.0007, 5.0
TOL = 1e-6
ASSET = {'BTC': 0, 'ETH': 1}
NEAR = (0.01, 0.02, 0.05)
WINDOWS_H = (1, 4, 24)
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:7.1f}s]', *a, flush=True)


# ---------------------------------------------------------------- prices
def load_prices():
    lo, hi = pd.Timestamp('2024-05-01', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
    first = int(lo.timestamp() * 1000)
    n = int((hi.timestamp() * 1000 - first) // MIN)
    O, H, L, C = (np.full((n, 2), np.nan) for _ in range(4))
    for a, j in ASSET.items():
        t = pq.read_table(KL.format(a), columns=['open_time', 'open', 'high', 'low', 'close'],
                          filters=[('open_time', '>=', lo), ('open_time', '<', hi)])
        t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64()))
        d = t.to_pandas()
        assert d.open_time.min() >= first and d.open_time.max() < first + n * MIN
        k = ((d.open_time.to_numpy() - first) // MIN).astype(int)
        O[k, j], H[k, j], L[k, j], C[k, j] = d.open, d.high, d.low, d.close
    miss = np.isnan(C).sum(axis=0)
    C = pd.DataFrame(C).ffill().to_numpy()
    for X in (O, H, L):
        m = np.isnan(X)
        X[m] = C[m]
    log('prices', n, 'minutes from', lo.date(), 'missing minutes filled', miss.tolist())
    return first, O, H, L, C


FIRST, O, H, L, C = load_prices()


def kidx(ms):
    return ((np.asarray(ms, np.int64) - FIRST) // MIN).astype(np.int64)


# ---------------------------------------------------------------- records (ledger)
rec = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC_WORK}/records-*.parquet'))], ignore_index=True)
rec = rec.sort_values(['account', 'episode', 'item']).reset_index(drop=True)
assert (rec.t_dec % MIN == 0).all() and ((rec.t_dec - rec.t_src) > 0).all() and ((rec.t_dec - rec.t_src) <= MIN).all()
key = ['account', 'episode', 'leg_id']
g = rec.groupby(key, sort=False)
# collateral top-ups / withdrawals revealed between records (same rule as liquidation_hazard/build_rows.py)
prev_post_tok, prev_post_coll = g.post_tok.shift(), g.post_coll.shift()
v2 = rec.protocol.eq('v2').to_numpy()
d_tok = (rec.pre_tok - prev_post_tok).to_numpy()
ok_tok = np.abs(d_tok) > TOL * np.maximum.reduce([np.abs(rec.pre_tok.to_numpy()), np.abs(prev_post_tok.to_numpy()), np.full(len(rec), 1e-12)])
gap_v2 = np.where(np.isfinite(d_tok) & ok_tok, d_tok * rec.coll_price.to_numpy(), 0.0)
d_usd = (rec.pre_coll - prev_post_coll).to_numpy()
ok_usd = np.abs(d_usd) > TOL * np.maximum(np.abs(rec.pre_coll.to_numpy()), 1e-9) + 1e-9
gap_v1 = np.where(np.isfinite(d_usd) & ok_usd, d_usd, 0.0)
gap = np.where(v2, gap_v2, gap_v1)
rec['topup'] = np.maximum(gap, 0.0)
rec['withdraw'] = np.maximum(-gap, 0.0)
rec['win_pos'] = np.maximum(rec.wallet_in.fillna(0.0), 0.0) + rec.topup
first_pre = g.pre_coll.transform('first').fillna(0.0).clip(lower=0.0)
rec['C_post'] = first_pre + g.win_pos.cumsum()
rec['E_post'] = rec.entry.where(rec.post_size > 0).groupby([rec.account, rec.episode, rec.leg_id], sort=False).ffill()
rec['S_post'] = rec.post_size.fillna(0.0).clip(lower=0.0)
rec['coll_post'] = rec.post_coll.fillna(0.0)
rec['hold'] = rec.borrow_fee.fillna(0.0) + rec.funding_fee.fillna(0.0)
rec['asset_i'] = rec.asset.map(ASSET).astype(int)
rec['v1'] = rec.protocol.eq('v1')
log('records', len(rec))

# ---------------------------------------------------------------- rows
rcols = ['account', 'episode', 'leg_id', 't_src', 't_dec', 'item', 'side', 'asset', 'protocol', 'order_notional', 'S', 'C',
         'coll', 'entry', 'lev', 'dist', 'is_add', 'adds_so_far', 'open_legs', 'hours_leg_open', 'period']
rows = pd.read_parquet(ROWS, columns=rcols)
NR = len(rows)
rec['rec_i'] = np.arange(len(rec))
rows = rows.merge(rec[['account', 'episode', 'item', 'rec_i', 'kind', 'leg_id', 't_src', 'C_post']].rename(
    columns={'leg_id': 'leg_chk', 't_src': 't_chk'}), on=['account', 'episode', 'item'], how='left', validate='1:1')
assert len(rows) == NR and rows.rec_i.notna().all() and (rows.kind == 'increase').all()
assert (rows.leg_chk == rows.leg_id).all() and (rows.t_chk == rows.t_src).all()
assert np.allclose(rows.C_post, rows.C, rtol=1e-9, atol=1e-9), 'posted collateral differs from the rows'
log('rows', NR)

# ================================================================ part 1: ledger event loop (account / episode / leg)
LEG_F = ['leg_hours_open', 'leg_prev_incs', 'leg_partials', 'leg_dec_share', 'leg_size_growth', 'leg_order_vs_first',
         'leg_order_vs_last', 'leg_adds_losing', 'add_losing_now', 'unreal_pre_C', 'avg_shift', 'leg_net_C', 'leg_fees_C',
         'leg_hold_C', 'leg_topups', 'leg_topup_C', 'leg_withdraw_C', 'order_newcoll_share', 'order_lev_marginal',
         'lev_jump', 'buf_pre', 'dist_pre', 'dist_post', 'dist_jump']
EP_F = ['ep_hours', 'ep_legs_opened', 'ep_decisions', 'ep_open_other', 'ep_same_side_asset_other', 'ep_opp_side_other',
        'ep_btc_eth_same_side', 'ep_net_dir_share', 'ep_gross_lev_post', 'ep_gross_over_posted', 'ep_leg_share_S',
        'ep_ret_pre', 'ep_realised_ret_pre', 'ep_unreal_ret_pre', 'ep_liqs', 'ep_liq_coll_share', 'ep_posted_vs_hist',
        'ep_posted_post']
AC_F = ['acct_dec_10m', 'acct_dec_1h', 'acct_dec_24h', 'acct_red_1h', 'acct_h_since_dec', 'acct_h_since_red',
        'acct_h_since_liq', 'acct_liqs_24h', 'acct_liqs_7d', 'esc_ep_med', 'esc_ep_max', 'esc_hist_med', 'esc_hist_max',
        'esc_last', 'esc_lev_ep', 'esc_lev_hist', 'esc_newcoll_hist', 'esc_newcoll_ep']
F1 = LEG_F + EP_F + AC_F
FI = {f: i for i, f in enumerate(F1)}
X1 = np.full((NR, len(F1)), np.nan)

R = {c: rec[c].tolist() for c in ['account', 'episode', 'leg_id', 'kind', 't_src', 't_dec', 'side', 'asset_i', 'v1', 'notional',
                                  'S_post', 'coll_post', 'E_post', 'C_post', 'proceeds', 'fees', 'hold', 'topup', 'withdraw',
                                  'pre_coll']}
rows_by_rec = {}
for r, ri in enumerate(rows.rec_i.astype(int).tolist()):
    rows_by_rec.setdefault(ri, []).append(r)
RW = {c: rows[c].tolist() for c in ['t_src', 't_dec', 'leg_id', 'order_notional', 'S', 'C', 'coll', 'entry', 'side', 'asset']}
RW['ai'] = [ASSET[a] for a in RW['asset']]
RW['v1'] = rows.protocol.eq('v1').tolist()


def med(x):
    return float(np.median(x)) if len(x) else np.nan


def dist_of(S, coll, E, side, v1, P):
    if not (S > 0 and E > 0 and P > 0):
        return np.nan
    fc = (V1_FEE if v1 else V2_FEE) * S
    thr = V1_LIQ if v1 else max(0.005 * S, 1.0)
    pl = E * (1 - side * (coll - fc - thr) / S)
    return side * (P - pl) / P


def buf_of(S, coll, E, side, v1, P, Cp):
    if not (S > 0 and E > 0 and Cp > 0):
        return np.nan
    fc = (V1_FEE if v1 else V2_FEE) * S
    return (coll + side * S * (P / E - 1) - fc) / Cp


LEG_KEYS = ['S', 'coll', 'E', 'C', 'proceeds', 'fees', 'hold', 'topups', 'topup', 'withdraw', 'n_inc', 'n_partial',
            'dec_notional', 'peak_S', 'n_adds_losing', 'first_notional', 'last_inc_notional']


def new_leg(k):
    return dict(S=0.0, coll=0.0, E=np.nan, C=0.0, proceeds=0.0, fees=0.0, hold=0.0, topups=0, topup=0.0, withdraw=0.0,
                n_inc=0, n_partial=0, dec_notional=0.0, peak_S=0.0, n_adds_losing=0, first_notional=np.nan,
                last_inc_notional=np.nan, first_t=R['t_src'][k], side=R['side'][k], ai=R['asset_i'][k], v1=R['v1'][k],
                open=True, last_kind=None, last_tdec=None, snap=None, ep=R['episode'][k])


def leg_val(leg, P, side):
    """cash value change of a leg so far (proceeds + collateral in the position - posted) and its unrealised PnL at P"""
    unreal = side * leg['S'] * (P / leg['E'] - 1) if (leg['S'] > 0 and leg['E'] > 0) else 0.0
    return leg['proceeds'] + leg['coll'] - leg['C'], unreal


def row_features(r, acc, P0):
    T, td, lid = RW['t_src'][r], RW['t_dec'][r], RW['leg_id'][r]
    ep_id = acc['cur_ep']
    ep = acc['eps'][ep_id]
    lk = (ep_id, lid)
    leg = acc['legs'].get(lk)
    side, ai, v1 = RW['side'][r], RW['ai'][r], RW['v1'][r]
    Sx, Cx, collx, Ex, onot = RW['S'][r], RW['C'][r], RW['coll'][r], RW['entry'][r], RW['order_notional'][r]
    out = X1[r]
    # pre-order state of this leg: before the first record of this decision group
    if leg is not None and leg['last_kind'] == 'increase' and leg['last_tdec'] == td and leg['snap'] is not None:
        pre = leg['snap']
    else:
        pre = leg
    P = P0[ai]
    fresh = pre is None or pre['S'] <= 0
    # ---------- leg ----------
    out[FI['leg_hours_open']] = (T - leg['first_t']) / HOUR if leg is not None else 0.0
    out[FI['leg_prev_incs']] = pre['n_inc'] if pre is not None else 0
    out[FI['leg_partials']] = pre['n_partial'] if pre is not None else 0
    if not fresh:
        out[FI['leg_dec_share']] = pre['dec_notional'] / pre['peak_S'] if pre['peak_S'] > 0 else np.nan
        out[FI['leg_size_growth']] = pre['S'] / pre['first_notional']
        out[FI['leg_order_vs_first']] = onot / pre['first_notional']
        out[FI['leg_order_vs_last']] = onot / pre['last_inc_notional']
        out[FI['leg_adds_losing']] = pre['n_adds_losing']
        unreal = side * (P / pre['E'] - 1)
        out[FI['add_losing_now']] = float(unreal < 0)
        out[FI['unreal_pre_C']] = side * pre['S'] * (P / pre['E'] - 1) / pre['C'] if pre['C'] > 0 else np.nan
        out[FI['avg_shift']] = side * (pre['E'] - Ex) / pre['E'] if Ex > 0 else np.nan
        if pre['C'] > 0:
            out[FI['leg_net_C']] = (pre['proceeds'] + pre['coll'] - pre['C']) / pre['C']
            out[FI['leg_fees_C']] = pre['fees'] / pre['C']
            out[FI['leg_hold_C']] = pre['hold'] / pre['C']
            out[FI['leg_topup_C']] = pre['topup'] / pre['C']
            out[FI['leg_withdraw_C']] = pre['withdraw'] / pre['C']
            out[FI['lev_jump']] = (Sx / Cx) / (pre['S'] / pre['C']) if Cx > 0 else np.nan
        out[FI['leg_topups']] = pre['topups']
        out[FI['buf_pre']] = buf_of(pre['S'], pre['coll'], pre['E'], side, v1, P, pre['C'])
        out[FI['dist_pre']] = dist_of(pre['S'], pre['coll'], pre['E'], side, v1, P)
    C_pre = pre['C'] if pre is not None else 0.0
    newcoll = max(Cx - C_pre, 0.0)
    out[FI['order_newcoll_share']] = newcoll / Cx if Cx > 0 else np.nan
    out[FI['order_lev_marginal']] = min(onot / max(newcoll, 1e-9), 1e4)
    dpost = dist_of(Sx, collx, Ex, side, v1, P)
    out[FI['dist_post']] = dpost
    if not fresh:
        dpre = out[FI['dist_pre']]
        out[FI['dist_jump']] = dpost / dpre if (dpre is not None and dpre > 0) else np.nan
    # ---------- episode book ----------
    out[FI['ep_hours']] = (T - ep['first_t']) / HOUR if ep['first_t'] is not None else 0.0
    out[FI['ep_legs_opened']] = ep['n_legs'] - (1 if (leg is not None and pre is not None and pre['n_inc'] == 0) else 0)
    out[FI['ep_decisions']] = len(ep['row_notional'])
    n_other = same_sa = opp = 0
    gross_S, gross_coll = Sx, collx
    net = side * Sx
    sides_by_asset = {ai: {side}}
    posted_other, net_other, unreal_other = 0.0, 0.0, 0.0
    for ok in ep['open']:
        if ok == lk:
            continue
        o = acc['legs'][ok]
        if o['S'] <= 0:
            continue
        n_other += 1
        same_sa += (o['ai'] == ai and o['side'] == side)
        opp += (o['side'] != side)
        gross_S += o['S']
        gross_coll += o['coll']
        net += o['side'] * o['S']
        sides_by_asset.setdefault(o['ai'], set()).add(o['side'])
        cv, un = leg_val(o, P0[o['ai']], o['side'])
        net_other += cv
        unreal_other += un
        posted_other += o['C']
    out[FI['ep_open_other']] = n_other
    out[FI['ep_same_side_asset_other']] = same_sa
    out[FI['ep_opp_side_other']] = opp
    out[FI['ep_btc_eth_same_side']] = float(len(sides_by_asset) == 2 and len(sides_by_asset[0] & sides_by_asset[1]) > 0)
    out[FI['ep_net_dir_share']] = abs(net) / gross_S if gross_S > 0 else np.nan
    out[FI['ep_gross_lev_post']] = gross_S / gross_coll if gross_coll > 0 else np.nan
    ep_posted_post = ep['posted_closed'] + posted_other + Cx
    out[FI['ep_posted_post']] = ep_posted_post
    out[FI['ep_gross_over_posted']] = gross_S / ep_posted_post if ep_posted_post > 0 else np.nan
    out[FI['ep_leg_share_S']] = Sx / gross_S if gross_S > 0 else np.nan
    if pre is not None and pre['S'] > 0:
        cv, un = leg_val(pre, P, side)
        pre_posted = pre['C']
    elif pre is not None:
        cv, un, pre_posted = pre['proceeds'] + pre['coll'] - pre['C'], 0.0, pre['C']
    else:
        cv, un, pre_posted = 0.0, 0.0, 0.0
    ep_posted_pre = ep['posted_closed'] + posted_other + pre_posted
    realised = ep['net_closed'] + net_other + cv
    unreal = unreal_other + un
    if ep_posted_pre > 0:
        out[FI['ep_ret_pre']] = (realised + unreal) / ep_posted_pre
        out[FI['ep_realised_ret_pre']] = realised / ep_posted_pre
        out[FI['ep_unreal_ret_pre']] = unreal / ep_posted_pre
        out[FI['ep_liq_coll_share']] = ep['liq_coll'] / ep_posted_pre
    out[FI['ep_liqs']] = ep['liqs']
    if acc['hist_posted']:
        out[FI['ep_posted_vs_hist']] = ep_posted_post / max(med(acc['hist_posted']), 1e-9)
    # ---------- account urgency and escalation ----------
    dt = acc['dec_t']                       # t_src of earlier decisions (distinct decision minutes), increasing
    dm = acc['dec_m']
    n_before = len(dt)
    if n_before and dm[-1] == td:           # another leg of this same decision minute was ordered earlier: not a past decision
        n_before -= 1
    for w, f in ((10 * MIN, 'acct_dec_10m'), (HOUR, 'acct_dec_1h'), (DAY, 'acct_dec_24h')):
        out[FI[f]] = n_before - bisect.bisect_right(dt, T - w, 0, n_before)
    if n_before:
        out[FI['acct_h_since_dec']] = (T - dt[n_before - 1]) / HOUR
    rt = acc['red_t']
    out[FI['acct_red_1h']] = len(rt) - bisect.bisect_right(rt, T - HOUR)
    if rt:
        out[FI['acct_h_since_red']] = (T - rt[-1]) / HOUR
    lt = acc['liq_t']
    if lt:
        out[FI['acct_h_since_liq']] = (T - lt[-1]) / HOUR
    out[FI['acct_liqs_24h']] = len(lt) - bisect.bisect_right(lt, T - DAY)
    out[FI['acct_liqs_7d']] = len(lt) - bisect.bisect_right(lt, T - 7 * DAY)
    lev_x = Sx / Cx if Cx > 0 else np.nan
    en, el, ec = ep['row_notional'], ep['row_lev'], ep['row_newcoll']
    if en:
        out[FI['esc_ep_med']] = onot / med(en)
        out[FI['esc_ep_max']] = onot / max(en)
        out[FI['esc_lev_ep']] = lev_x / med(el)
        mc = med(ec)
        out[FI['esc_newcoll_ep']] = newcoll / mc if mc > 0 else np.nan
    hn, hl, hc = acc['hist_notional'], acc['hist_lev'], acc['hist_newcoll']
    if hn:
        out[FI['esc_hist_med']] = onot / med(hn)
        out[FI['esc_hist_max']] = onot / max(hn)
        out[FI['esc_lev_hist']] = lev_x / med(hl)
        mc = med(hc)
        out[FI['esc_newcoll_hist']] = newcoll / mc if mc > 0 else np.nan
    if acc['last_notional'] is not None:
        out[FI['esc_last']] = onot / acc['last_notional']
    return newcoll, lev_x


def close_episode(acc):
    ep_id = acc['cur_ep']
    if ep_id is None:
        return
    ep = acc['eps'][ep_id]
    posted = ep['posted_closed'] + sum(acc['legs'][k]['C'] for k in ep['open'])
    acc['hist_posted'].append(posted)
    acc['hist_notional'].extend(ep['row_notional'])
    acc['hist_lev'].extend(ep['row_lev'])
    acc['hist_newcoll'].extend(ep['row_newcoll'])
    # free leg memory of the finished episode
    for k in [k for k in acc['legs'] if k[0] == ep_id]:
        del acc['legs'][k]


def apply_record(k, acc):
    ep_id = R['episode'][k]
    ep = acc['eps'][ep_id]
    lk = (ep_id, R['leg_id'][k])
    leg = acc['legs'].get(lk)
    kind, td = R['kind'][k], R['t_dec'][k]
    if leg is None:
        leg = acc['legs'][lk] = new_leg(k)
        ep['n_legs'] += 1
        ep['open'].add(lk)
    if ep['first_t'] is None:
        ep['first_t'] = R['t_src'][k]
    if kind == 'increase':
        if not (leg['last_kind'] == 'increase' and leg['last_tdec'] == td):     # first record of a decision group
            leg['snap'] = {x: leg[x] for x in LEG_KEYS}
            if leg['S'] > 0 and leg['E'] > 0:
                # price known at this earlier order: last candle closed by floor(t_src) (index of t_dec - 2 min)
                kk = (td - 2 * MIN - FIRST) // MIN
                if leg['side'] * (C[kk, leg['ai']] / leg['E'] - 1) < 0:
                    leg['n_adds_losing'] += 1
            leg['n_inc'] += 1
            if np.isnan(leg['first_notional']):
                leg['first_notional'] = R['notional'][k]
            leg['last_inc_notional'] = R['notional'][k]
        else:
            leg['last_inc_notional'] += R['notional'][k]
            if leg['n_inc'] == 1:
                leg['first_notional'] += R['notional'][k]
    elif kind == 'decrease':
        if R['S_post'][k] > 0:
            leg['n_partial'] += 1
        leg['dec_notional'] += R['notional'][k]
        acc['red_t'].append(R['t_src'][k])
    else:   # source_liquidation
        ep['liqs'] += 1
        pc = R['pre_coll'][k]
        ep['liq_coll'] += pc if pc == pc else 0.0
        acc['liq_t'].append(R['t_src'][k])
    leg['S'], leg['coll'], leg['C'] = R['S_post'][k], R['coll_post'][k], R['C_post'][k]
    e = R['E_post'][k]
    if e == e:
        leg['E'] = e
    leg['proceeds'] += R['proceeds'][k] if R['proceeds'][k] == R['proceeds'][k] else 0.0
    leg['fees'] += R['fees'][k] if R['fees'][k] == R['fees'][k] else 0.0
    leg['hold'] += R['hold'][k]
    if R['topup'][k] > 0:
        leg['topups'] += 1
        leg['topup'] += R['topup'][k]
    leg['withdraw'] += R['withdraw'][k]
    leg['peak_S'] = max(leg['peak_S'], leg['S'])
    leg['last_kind'], leg['last_tdec'] = kind, td
    if leg['S'] <= 0 and lk in ep['open']:
        ep['open'].discard(lk)
        ep['posted_closed'] += leg['C']
        ep['net_closed'] += leg['proceeds'] + leg['coll'] - leg['C']
        leg['open'] = False


def new_account():
    return dict(legs={}, eps={}, cur_ep=None, hist_posted=[], hist_notional=[], hist_lev=[], hist_newcoll=[], dec_t=[], dec_m=[],
                red_t=[], liq_t=[], last_notional=None)


def new_episode():
    return dict(first_t=None, n_legs=0, open=set(), posted_closed=0.0, net_closed=0.0, liqs=0, liq_coll=0.0,
                row_notional=[], row_lev=[], row_newcoll=[])


# event order: by account, then source time (episodes of an account do not overlap), then item
order = np.lexsort((rec.item.to_numpy(), rec.t_src.to_numpy(), pd.factorize(rec.account, sort=True)[0]))
acct_l, ep_l, ts_l = R['account'], R['episode'], R['t_src']
N = len(order)
i = 0
acc, cur_acct = None, None
n_rows_done = 0
while i < N:
    k = order[i]
    if acct_l[k] != cur_acct:
        cur_acct, acc = acct_l[k], new_account()
    if ep_l[k] != acc['cur_ep']:
        close_episode(acc)
        acc['cur_ep'] = ep_l[k]
        acc['eps'][ep_l[k]] = new_episode()
    # group: all records of this account with the same source time
    j = i
    T = ts_l[k]
    while j < N and acct_l[order[j]] == cur_acct and ts_l[order[j]] == T:
        assert ep_l[order[j]] == acc['cur_ep']
        j += 1
    group = order[i:j]
    rws = [r for kk in group for r in rows_by_rec.get(kk, [])]
    if rws:
        P0 = None
        done = []
        for r in rws:
            kc = (RW['t_dec'][r] - 2 * MIN - FIRST) // MIN
            assert FIRST + kc * MIN + MIN <= (RW['t_src'][r] // MIN) * MIN      # candle closed by floor(T)
            P0 = C[kc]
            done.append((r,) + row_features(r, acc, P0))
            n_rows_done += 1
    for kk in group:
        apply_record(kk, acc)
    if rws:
        ep = acc['eps'][acc['cur_ep']]
        for r, newcoll, lev_x in done:
            ep['row_notional'].append(RW['order_notional'][r])
            ep['row_lev'].append(lev_x)
            ep['row_newcoll'].append(newcoll)
            acc['last_notional'] = RW['order_notional'][r]
            if not acc['dec_m'] or acc['dec_m'][-1] != RW['t_dec'][r]:
                acc['dec_t'].append(RW['t_src'][r])
                acc['dec_m'].append(RW['t_dec'][r])
    i = j
assert n_rows_done == NR
log('ledger features done')

# ================================================================ part 2: price path of each leg since it opened
F2 = (['mae_C', 'mfe_C', 'min_dist', 'min_dist_rel', 'giveback', 'recovery', 'h_since_worst', 'path_hours', 'buf_now', 'dist_now']
      + [f'hours_near{int(x * 100)}' for x in NEAR] + ['share_near5']
      + [f'{q}_{h}h' for h in WINDOWS_H for q in ('buf_min', 'dist_min', 'buf_slope', 'dist_slope')])
FJ = {f: i for i, f in enumerate(F2)}
X2 = np.full((NR, len(F2)), np.nan)
lk_rec = (rec.account + '|' + rec.episode.astype(str) + '|' + rec.leg_id).to_numpy()
lk_row = (rows.account + '|' + rows.episode.astype(str) + '|' + rows.leg_id).to_numpy()
rec_first_tdec = pd.Series(rec.t_dec.to_numpy(), index=lk_rec).groupby(level=0).first()
row_end = rows.t_dec.to_numpy() - 2 * MIN
need = row_end >= rec_first_tdec.reindex(lk_row).to_numpy()
log('rows with a leg path', int(need.sum()), 'of', NR)
leg_recs = pd.Series(np.arange(len(rec))).groupby(lk_rec).indices   # positions of each leg's records, in item order
need_rows = pd.Series(np.flatnonzero(need), index=lk_row[need]).groupby(level=0)
tdec_a, S_a, coll_a, E_a, C_a = (rec[c].to_numpy(float) for c in ['t_dec', 'S_post', 'coll_post', 'E_post', 'C_post'])
side_a, ai_a, v1_a = rec.side.to_numpy(), rec.asset_i.to_numpy(), rec.v1.to_numpy()
tdec_row = rows.t_dec.to_numpy()
total_minutes = 0


def nanmin_or(x):
    x = x[np.isfinite(x)]
    return x.min() if len(x) else np.nan


for lk, ridx in need_rows:
    pos = np.sort(leg_recs[lk])
    a0 = pos[0]
    ridx = ridx.to_numpy()
    m0 = int(tdec_a[a0])
    mend = int(row_end[ridx].max())
    n = (mend - m0) // MIN + 1
    total_minutes += n
    k0 = (m0 - FIRST) // MIN
    side, ai, v1 = side_a[a0], ai_a[a0], v1_a[a0]
    cl = C[k0:k0 + n, ai]
    adv = (L if side > 0 else H)[k0:k0 + n, ai]
    fav = (H if side > 0 else L)[k0:k0 + n, ai]
    mgrid = m0 + MIN * np.arange(n, dtype=np.int64)
    assert (np.diff(tdec_a[pos]) >= 0).all()
    si = pos[np.searchsorted(tdec_a[pos], mgrid, side='right') - 1]
    S, coll, E, Cp = S_a[si], coll_a[si], E_a[si], C_a[si]
    ok = (S > 0) & (E > 0) & (Cp > 0)
    with np.errstate(divide='ignore', invalid='ignore'):
        fc = (V1_FEE if v1 else V2_FEE) * S
        thr = np.full(n, V1_LIQ) if v1 else np.maximum(0.005 * S, 1.0)
        pl = E * (1 - side * (coll - fc - thr) / S)
        buf_c = np.where(ok, (coll + side * S * (cl / E - 1) - fc) / Cp, np.nan)
        buf_a = np.where(ok, (coll + side * S * (adv / E - 1) - fc) / Cp, np.nan)
        buf_f = np.where(ok, (coll + side * S * (fav / E - 1) - fc) / Cp, np.nan)
        dist_c = np.where(ok, side * (cl - pl) / cl, np.nan)
        dist_a = np.where(ok, side * (adv - pl) / adv, np.nan)
    cmin_buf = np.fmin.accumulate(buf_a)
    cmax_fav = np.fmax.accumulate(buf_f)
    cmax_buf = np.fmax.accumulate(buf_c)
    cmin_dist = np.fmin.accumulate(dist_a)
    near = [np.cumsum(np.nan_to_num(dist_a, nan=np.inf) < x) for x in NEAR]
    nvalid = np.cumsum(ok)
    d0 = dist_c[np.argmax(ok)] if ok.any() else np.nan
    for r in ridx:
        e = int((row_end[r] - m0) // MIN)
        out = X2[r]
        if nvalid[e] == 0:
            continue
        out[FJ['mae_C']] = 1 - cmin_buf[e]
        out[FJ['mfe_C']] = cmax_fav[e] - 1
        out[FJ['min_dist']] = cmin_dist[e]
        out[FJ['min_dist_rel']] = cmin_dist[e] / d0 if d0 > 0 else np.nan
        out[FJ['buf_now']] = buf_c[e]
        out[FJ['dist_now']] = dist_c[e]
        out[FJ['giveback']] = cmax_buf[e] - buf_c[e]
        out[FJ['recovery']] = buf_c[e] - cmin_buf[e]
        seg = buf_a[:e + 1]
        out[FJ['h_since_worst']] = (e - int(np.nanargmin(seg))) / 60.0
        out[FJ['path_hours']] = (e + 1) / 60.0
        for x, c in zip(NEAR, near):
            out[FJ[f'hours_near{int(x * 100)}']] = c[e] / 60.0
        out[FJ['share_near5']] = near[2][e] / nvalid[e]
        for h in WINDOWS_H:
            lo = max(0, e - 60 * h + 1)
            out[FJ[f'buf_min_{h}h']] = nanmin_or(buf_a[lo:e + 1])
            out[FJ[f'dist_min_{h}h']] = nanmin_or(dist_a[lo:e + 1])
            if e > lo and np.isfinite(buf_c[lo]):
                span = (e - lo) / 60.0
                out[FJ[f'buf_slope_{h}h']] = (buf_c[e] - buf_c[lo]) / span
                out[FJ[f'dist_slope_{h}h']] = (dist_c[e] - dist_c[lo]) / span
log('path features done; leg-minutes evaluated', total_minutes)

# ================================================================ assemble
feat = pd.DataFrame(np.hstack([X1, X2]), columns=['path_' + c for c in F1 + F2])
feat = feat.replace([np.inf, -np.inf], np.nan)
out = pd.concat([rows[['account', 'episode', 'leg_id', 't_src']].reset_index(drop=True), feat], axis=1)
# the same order as rows.parquet
chk = pd.read_parquet(ROWS, columns=['account', 'episode', 'leg_id', 't_src'])
assert chk.equals(out[['account', 'episode', 'leg_id', 't_src']])
out.to_parquet(f'{HERE}/features.parquet', index=False)
log('wrote features.parquet', out.shape)
desc = feat.describe(percentiles=[.01, .5, .99]).T
desc['nan_share'] = feat.isna().mean()
print(desc.to_string())
# consistency checks against the rows' own columns (computed by build_rows.py from the fill-minute open)
print('corr(dist_post at P0, rows.dist):', np.corrcoef(np.nan_to_num(feat.path_dist_post), rows.dist)[0, 1],
      'median abs diff', float(np.nanmedian(np.abs(feat.path_dist_post - rows.dist))))
print('leg_prev_incs == rows.adds_so_far:', float((feat.path_leg_prev_incs == rows.adds_so_far).mean()))
print('add_losing_now nan where not add:', float(feat.path_add_losing_now[rows.is_add == 0].isna().mean()))
