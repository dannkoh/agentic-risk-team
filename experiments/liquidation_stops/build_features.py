"""Order (O) features for the liquidation-hazard decision rows: what the trader has already committed to do, as known at
the decision (development period H2 2024 only).

Inputs (read only): the hazard rows (../liquidation_hazard/work/rows.parquet, one row per risk-increasing decision on
one leg), the GMX V2 BTC/ETH stop-loss (orderType 6) and take-profit (orderType 5) orders created 2024-06-01 ..
2024-12-31 (orders/stop_orders.parquet, see orders/README.md), the real-collateral leg ledger and episode statics
(../real_collateral/work/legs-*.parquet, static-*.parquet) and the Binance minute opens (the same DevPrices the hazard
rows use, for the price P at the decision minute open).

Position-level features (V2 rows only; V1 rows get NaN). A V2 position is (account, market, collateral token, side);
its key keccak256(abi.encode(account, market, collateralToken, isLong)) is the 4th ':' field of the hazard leg_id
(before '|'), and the orders carry the same key (computed = recorded for all 91,584). An order is LIVE on the row's
position at the decision when it was created at or before the decision record's source time t_src and has no
execution or cancellation strictly before t_src (a frozen order still rests and counts as live). Its trigger is the
one in force at t_src: the creation trigger, replaced by the last OrderUpdated at or before t_src. P is the Binance
open of the decision minute t_dec (the same P as the row's `dist`).
  o_sl_live          a stop-loss (type 6) is live on the position
  o_sl_trig_dist     nearest live stop's trigger distance as a fraction of P: side x (P - trigger) / P (positive =
                     the stop lies on the adverse side, ahead of the price); NaN without a live stop
  o_sl_before_liq    the nearest live stop's trigger distance < dist (it fires before the venue liquidation level)
  o_sl_ratio         o_sl_trig_dist / dist (NaN when dist <= 0 or no live stop)
  o_tp_live          a take-profit / limit decrease (type 5) is live on the position
  o_n_live_dec       number of live decrease orders (types 5 and 6) on the position
Trader-level features (all rows), from the trader's development episodes that ENDED before this episode started (the
same history window as the T block; cold on 1 July):
  o_t_share_sl       share of the trader's earlier V2 legs that had a stop-loss live at some point of the leg (an
                     order on the leg's position key created at or before the leg's last record and not executed or
                     cancelled before its first record); NaN without earlier V2 legs
  o_t_n_topup        number of earlier legs (V1 and V2) with a revealed collateral top-up (ledger `topups` > 0: a
                     collateral gap between consecutive records of the leg, as in the real-collateral ledger)
  o_t_share_topup    o_t_n_topup / earlier legs; NaN without earlier legs
Descriptive columns (not model inputs): number of live stops, whether the nearest live stop was created before the
leg opened (a 'stale' order resting on the reused key), the nearest stop's size cover (sizeDeltaUsd in force / S,
capped at 1), the size cover of all live stops lying before the liquidation level, and the ambiguity check (a live
order of the same account, market and side under a different collateral token).

Usage: python -B build_features.py   -> work/rows.parquet (hazard rows + O columns), work/order_pairs.parquet
(row x live order pairs), results/features_check.json
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
HAZ_WORK = os.environ.get('HZ_WORK', os.path.join(os.path.dirname(HERE), 'liquidation_hazard', 'work'))
RC = os.environ.get('RC_CODE', os.path.join(os.path.dirname(HERE), 'real_collateral'))
sys.path.insert(0, RC)
from common import ASSETS, MINUTE, WORK as RC_WORK, DevPrices  # noqa: E402

OUT, RES = os.environ.get('STOPS_WORK', f'{HERE}/work'), os.environ.get('STOPS_RESULTS', f'{HERE}/results')
ORDERS = os.environ.get('STOPS_ORDERS', f'{HERE}/orders/stop_orders.parquet')
PRE_OPEN_MS = 10 * MINUTE
END_2024_S = 1735689600


def load(prefix, cols=None):
    return pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(f'{RC_WORK}/{prefix}-*.parquet'))], ignore_index=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(RES, exist_ok=True)
    chk = {}
    rows = pd.read_parquet(f'{HAZ_WORK}/rows.parquet')
    rows['row'] = np.arange(len(rows))
    orders = pd.read_parquet(ORDERS)
    assert orders.created_ts.max() < END_2024_S and (orders.terminal_ts.dropna() < END_2024_S).all()
    assert orders.position_key_matches_recorded.all()

    # ---- price at the decision minute open (same P as the row's dist) ----
    prices = DevPrices()
    k = ((rows.t_dec.to_numpy() - prices.first_ms) // MINUTE).astype(int)
    P = prices.opens[k, rows.asset.map(ASSETS).to_numpy()]
    rows['P_dec'] = P
    side = rows.side.to_numpy(float)
    S, coll, E = rows.post_size.to_numpy(float), rows.post_coll.to_numpy(float), rows.entry.to_numpy(float)
    isv1 = rows.protocol.eq('v1').to_numpy()
    fee_close = np.where(isv1, 0.001, 0.0007) * S
    thr = np.where(isv1, 5.0, np.maximum(0.005 * S, 1.0))
    P_liq = E * (1 - side * (coll - fee_close - thr) / S)
    dist_re = side * (P - P_liq) / P
    chk['dist_recomputed_max_abs_diff'] = float(np.nanmax(np.abs(dist_re - rows.dist.to_numpy())))
    assert chk['dist_recomputed_max_abs_diff'] < 1e-9
    rows['P_liq'] = P_liq

    # ---- V2 rows x orders on the same position key ----
    v2 = rows[~isv1]
    parts = v2.leg_id.str.split(':')
    pos = pd.DataFrame(dict(row=v2.row.to_numpy(), account=v2.account.to_numpy(), market=parts.str[2].to_numpy(),
                            pkey=parts.str[3].str.split('|').str[0].to_numpy(), side=v2.side.to_numpy(), token=v2.token.to_numpy(),
                            t_src=v2.t_src.to_numpy(), t_leg_open=v2.t_leg_open.to_numpy(), P=v2.P_dec.to_numpy(), S=v2.S.to_numpy(),
                            dist=v2.dist.to_numpy()))
    oc = ['order_key', 'account', 'market', 'is_long', 'collateral_token', 'position_key', 'order_type', 'created_ts', 'executed_ts',
          'cancelled_ts', 'trigger_price_usd', 'size_delta_usd']
    pr = pos.merge(orders[oc].rename(columns={'account': 'o_account', 'market': 'o_market'}), left_on='pkey', right_on='position_key', how='inner')
    chk['pairs_on_key'] = int(len(pr))
    chk['pairs_key_consistent_account_market_side_token'] = bool(((pr.account == pr.o_account) & (pr.market == pr.o_market)
                                                                  & ((pr.side > 0) == pr.is_long) & (pr.token == pr.collateral_token)).all())
    assert chk['pairs_key_consistent_account_market_side_token']
    ts = pr.t_src.to_numpy() // 1000
    term = np.fmin(pr.executed_ts.to_numpy(), pr.cancelled_ts.to_numpy())          # execution or cancellation (frozen is not terminal)
    live = (pr.created_ts.to_numpy() <= ts) & ~(term < ts)
    chk['live_pairs'] = int(live.sum())
    chk['live_pairs_terminal_at_the_decision_second'] = int((live & (term == ts)).sum())
    pr = pr[live].copy()
    pr['t_s'] = pr.t_src // 1000

    # trigger and size in force at t_src: the last update at or before t_src, else the creation values
    up = orders[['order_key', 'updates']].explode('updates').dropna(subset=['updates'])
    up = pd.DataFrame(dict(order_key=up.order_key.to_numpy(), u_ts=[u['ts'] for u in up.updates],
                           u_trig=[u['trigger_price_usd'] for u in up.updates], u_size=[u['size_delta_usd'] for u in up.updates]))
    up = up.sort_values(['u_ts']).reset_index(drop=True)
    pr = pr.sort_values('t_s').reset_index(drop=True)
    pr = pd.merge_asof(pr, up, left_on='t_s', right_on='u_ts', by='order_key', direction='backward', allow_exact_matches=True)
    pr['trig'] = pr.u_trig.fillna(pr.trigger_price_usd)
    pr['size_in_force'] = pr.u_size.fillna(pr.size_delta_usd)
    chk['live_pairs_with_an_update_in_force'] = int(pr.u_ts.notna().sum())
    is_sl = pr.order_type.eq(6).to_numpy()
    sgn = pr.side.to_numpy(float)
    pr['trig_dist'] = np.where(is_sl, sgn * (pr.P - pr.trig) / pr.P, sgn * (pr.trig - pr.P) / pr.P)
    pr['stale'] = (pr.created_ts * 1000 < pr.t_leg_open - PRE_OPEN_MS)
    pr['before_liq'] = is_sl & (pr.trig_dist < pr.dist)
    pr['cover'] = np.clip(pr.size_in_force / pr.S, 0, 1)
    pr.drop(columns=['u_ts', 'u_trig', 'u_size']).to_parquet(f'{OUT}/order_pairs.parquet')

    sl = pr[is_sl].sort_values(['row', 'trig_dist'])
    near = sl.groupby('row').first()
    agg = pd.DataFrame(index=pd.Index(pos.row, name='row'))
    agg['o_n_sl'] = sl.groupby('row').size()
    agg['o_n_tp'] = pr[~is_sl].groupby('row').size()
    agg = agg.fillna(0.0)
    agg['o_sl_live'] = (agg.o_n_sl > 0).astype(float)
    agg['o_tp_live'] = (agg.o_n_tp > 0).astype(float)
    agg['o_n_live_dec'] = agg.o_n_sl + agg.o_n_tp
    agg['o_sl_trig_dist'] = near.trig_dist
    agg['o_sl_before_liq'] = np.where(agg.o_sl_live > 0, (near.trig_dist.reindex(agg.index) < near.dist.reindex(agg.index)).astype(float), 0.0)
    d = pos.set_index('row').dist
    agg['o_sl_ratio'] = np.where(d.reindex(agg.index) > 0, agg.o_sl_trig_dist / d.reindex(agg.index), np.nan)
    agg['o_sl_stale'] = near.stale.astype(float)
    agg['o_sl_cover_nearest'] = near.cover
    agg['o_sl_cover_before_liq'] = np.clip(sl[sl.before_liq].groupby('row').size_in_force.sum() / pos.set_index('row').S, 0, 1).reindex(agg.index)
    agg['o_sl_crossed'] = (agg.o_sl_trig_dist < 0).astype(float).where(agg.o_sl_live > 0)

    # ambiguity: would account + market + side (without the collateral token) pick up a live order of another position?
    amb = pos[['row', 'account', 'market', 'side', 'pkey', 't_src']].merge(
        orders[['account', 'market', 'is_long', 'position_key', 'created_ts', 'executed_ts', 'cancelled_ts']].assign(side=lambda o: np.where(o.is_long, 1, -1)),
        on=['account', 'market', 'side'])
    amb = amb[amb.pkey != amb.position_key]
    ts_a = amb.t_src // 1000
    live_a = (amb.created_ts <= ts_a) & ~(np.fmin(amb.executed_ts, amb.cancelled_ts) < ts_a)
    amb_rows = set(amb.row[live_a])
    chk['v2_rows'] = int(len(pos))
    chk['v2_rows_ambiguous_without_collateral_token'] = int(len(amb_rows))
    chk['v2_rows_ambiguous_with_a_live_order_on_own_key'] = int(len(amb_rows & set(agg.index[agg.o_n_live_dec > 0])))

    O_POS = ['o_sl_live', 'o_sl_trig_dist', 'o_sl_before_liq', 'o_sl_ratio', 'o_tp_live', 'o_n_live_dec']
    DESC = ['o_n_sl', 'o_n_tp', 'o_sl_stale', 'o_sl_cover_nearest', 'o_sl_cover_before_liq', 'o_sl_crossed']
    rows = rows.merge(agg[O_POS + DESC].reset_index(), on='row', how='left')
    assert rows.loc[~isv1, 'o_sl_live'].notna().all() and rows.loc[isv1, O_POS].isna().all().all()

    # ---- trader-level history: earlier legs with a stop-loss / with a top-up ----
    legs = load('legs', ['account', 'episode', 'leg_id', 'protocol', 't_open', 't_last', 'topups', 'carry_in'])
    static = load('static', ['account', 'episode', 'start_ms', 'end_ms'])
    lv2 = legs[legs.protocol.eq('v2')].copy()
    lv2['pkey'] = lv2.leg_id.str.split(':').str[3].str.split('|').str[0]
    sl_orders = orders[orders.order_type.eq(6)][['position_key', 'created_ts', 'executed_ts', 'cancelled_ts']]
    lp = lv2[['account', 'episode', 'leg_id', 'pkey', 't_open', 't_last']].merge(sl_orders, left_on='pkey', right_on='position_key')
    lterm = np.fmin(lp.executed_ts, lp.cancelled_ts) * 1000
    had = (lp.created_ts * 1000 <= lp.t_last) & ~(lterm < lp.t_open)
    had_keys = set(zip(lp.account[had], lp.episode[had], lp.leg_id[had]))
    legs['had_sl'] = [float((a, e, l) in had_keys) for a, e, l in zip(legs.account, legs.episode, legs.leg_id)]
    legs['is_v2'] = legs.protocol.eq('v2').astype(float)
    legs['had_topup'] = (legs.topups > 0).astype(float)
    chk['dev_legs'] = int(len(legs))
    chk['dev_v2_legs_with_a_live_stop_at_some_point'] = [int(legs.had_sl.sum()), float(legs.had_sl.sum() / legs.is_v2.sum())]
    chk['dev_legs_with_a_revealed_topup'] = [int(legs.had_topup.sum()), float(legs.had_topup.mean())]
    ep = legs.groupby(['account', 'episode']).agg(n_legs=('leg_id', 'size'), n_v2=('is_v2', 'sum'), n_sl=('had_sl', 'sum'),
                                                   n_topup=('had_topup', 'sum')).reset_index()
    ep = static.merge(ep, on=['account', 'episode'], how='left').fillna({'n_legs': 0, 'n_v2': 0, 'n_sl': 0, 'n_topup': 0})
    ep = ep.sort_values(['account', 'start_ms']).reset_index(drop=True)
    gs = ep.groupby('account', sort=False)
    prev_end = gs.end_ms.shift()
    assert (prev_end.isna() | (prev_end <= ep.start_ms + MINUTE)).all()
    cum = {c: gs[c].transform(lambda s: s.cumsum().shift(fill_value=0.0)) for c in ['n_legs', 'n_v2', 'n_sl', 'n_topup']}
    ep['o_t_share_sl'] = cum['n_sl'] / cum['n_v2'].where(cum['n_v2'] > 0)
    ep['o_t_n_topup'] = cum['n_topup']
    ep['o_t_share_topup'] = cum['n_topup'] / cum['n_legs'].where(cum['n_legs'] > 0)
    ep['o_t_prev_legs'] = cum['n_legs']
    rows = rows.merge(ep[['account', 'episode', 'o_t_share_sl', 'o_t_n_topup', 'o_t_share_topup', 'o_t_prev_legs']],
                      on=['account', 'episode'], how='left', validate='m:1')
    assert rows.o_t_n_topup.notna().all()
    assert ((rows.o_t_prev_legs > 0) == (rows.t_n_prev > 0)).all()

    # ---- coverage and descriptive checks ----
    w = rows.w.to_numpy()
    te = rows.period.eq('test').to_numpy()
    cov = {}
    for name, m in (('all', np.ones(len(rows), bool)), ('train', ~te), ('test', te)):
        r = rows[m]
        ww = w[m]
        cov[name] = dict(rows=int(m.sum()), v2_rows=int((r.protocol == 'v2').sum()),
                         weighted_share_with_order_data=float(np.average(r.o_sl_live.notna(), weights=ww)),
                         weighted_share_sl_live=float(np.average(r.o_sl_live.fillna(0), weights=ww)),
                         weighted_share_sl_before_liq=float(np.average(r.o_sl_before_liq.fillna(0), weights=ww)),
                         weighted_share_tp_live=float(np.average(r.o_tp_live.fillna(0), weights=ww)),
                         unweighted_share_sl_live_v2=float(r.o_sl_live.mean()),
                         weighted_share_with_t_share_sl=float(np.average(r.o_t_share_sl.notna(), weights=ww)),
                         weighted_share_with_any_earlier_topup=float(np.average(r.o_t_n_topup > 0, weights=ww)))
    chk['coverage'] = cov
    s = rows[rows.o_sl_live > 0]
    chk['rows_with_live_sl'] = int(len(s))
    chk['live_sl_nearest_trig_dist_quantiles_5_25_50_75_95'] = [float(x) for x in s.o_sl_trig_dist.quantile([.05, .25, .5, .75, .95])]
    chk['live_sl_ratio_quantiles_5_25_50_75_95'] = [float(x) for x in s.o_sl_ratio.quantile([.05, .25, .5, .75, .95])]
    chk['live_sl_share_before_liq'] = float(s.o_sl_before_liq.mean())
    chk['live_sl_share_crossed_trigger'] = float(s.o_sl_crossed.mean())
    chk['live_sl_share_stale_key'] = float(s.o_sl_stale.mean())
    chk['live_sl_nearest_cover_share_full'] = float((s.o_sl_cover_nearest >= 0.999).mean())
    chk['live_sl_before_liq_cover_quantiles_5_25_50'] = [float(x) for x in s[s.o_sl_before_liq > 0].o_sl_cover_before_liq.quantile([.05, .25, .5])]
    chk['rows_by_n_live_dec'] = rows.o_n_live_dec.value_counts(dropna=False).sort_index().head(8).rename(str).to_dict()
    # raw 24 h liquidation rates by stop status (weighted, V2 rows; not matched)
    v = rows[rows.protocol == 'v2']
    grp = np.select([v.o_sl_before_liq > 0, v.o_sl_live > 0], ['stop before liq', 'stop beyond liq'], 'no live stop')
    chk['raw_y24_rate_by_stop_status_v2'] = {g: dict(rows=int((grp == g).sum()), y24=float(np.average(v.y24[grp == g], weights=v.w[grp == g])),
                                                     mean_p_arith=float(np.average(v.p_arith[grp == g], weights=v.w[grp == g])),
                                                     median_lev=float(v.lev[grp == g].median()))
                                              for g in ['no live stop', 'stop before liq', 'stop beyond liq']}
    rows.drop(columns=['row']).to_parquet(f'{OUT}/rows.parquet')
    json.dump(chk, open(f'{RES}/features_check.json', 'w'), indent=1, default=float)
    print(json.dumps(chk, indent=1, default=float))


if __name__ == '__main__':
    main()
