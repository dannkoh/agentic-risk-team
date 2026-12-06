"""Decision rows for the liquidation-hazard model (development period H2 2024 only).

One row per risk-increasing decision on one leg: one trader's increase orders on one GMX position in one decision
minute (t_dec; 0.8% of decisions touch two legs and give two rows; 0.8% place two increases on the same leg in the
same minute and are collapsed to the state after the last). Inputs are the real-collateral engine's parsed records
(work/records-*.parquet), its per-leg ledger (work/legs-*.parquet), its per-episode statics (work/static-*.parquet),
its holding-cost calibration (work/calibration.npz) and Binance minute closes (DevPrices). Nothing outside this
folder is written. Every feature is computed from information available at the decision minute (the fill is at the
Binance open of that minute; volatility uses closes up to the previous minute; trader traits use the trader's
development episodes that ended before this episode started, which is asserted).

Usage: python -B build_rows.py [n_shards]   -> work/rows.parquet (and work/episode_traits.parquet)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import glob
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import norm

RC = os.environ.get('RC_CODE', REPO_ROOT + '/experiments/real_collateral')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RC)
from common import ASSETS, MINUTE, WORK as RC_WORK, DevPrices, V1_LIQUIDATION_FEE_USD, V1_POSITION_FEE, V2_POSITION_FEE  # noqa: E402
from legs import Calibration  # noqa: E402

OUT = os.environ.get('HZ_WORK', f'{HERE}/work')   # the real-collateral inputs follow RC_WORK (see common.py)
HOUR, DAY, WEEK = 3_600_000, 86_400_000, 7 * 86_400_000
HALF_LIFE_MIN = 60
HORIZON_MIN = 1440
TOL = 1e-6
SPLIT = int(pd.Timestamp(os.environ.get('HZ_SPLIT', '2024-10-01'), tz='UTC').timestamp() * 1000)   # first day of the 'test' period
JULY1 = int(pd.Timestamp('2024-07-01', tz='UTC').timestamp() * 1000)


def load(prefix, n):
    paths = sorted(glob.glob(f'{RC_WORK}/{prefix}-*.parquet'))
    if n:
        paths = paths[:n]
    return pd.concat([pd.read_parquet(p) for p in paths], ignore_index=True)


def ewma_sigma(prices):
    """Per-minute EWMA volatility of log close returns, 60-minute half-life; sigma[i] uses closes up to minute i."""
    lr = np.vstack([np.zeros((1, 2)), np.diff(np.log(prices.closes), axis=0)])
    lam = 0.5 ** (1.0 / HALF_LIFE_MIN)
    var = np.empty_like(lr)
    var[0] = (lr[1:HALF_LIFE_MIN + 1] ** 2).mean(axis=0)
    for i in range(1, len(lr)):
        var[i] = lam * var[i - 1] + (1 - lam) * lr[i] ** 2
    return np.sqrt(var)


def main(n_shards=None):
    os.makedirs(OUT, exist_ok=True)
    prices = DevPrices()
    calib = Calibration(f'{RC_WORK}/calibration.npz')
    sigma = ewma_sigma(prices)
    rec = load('records', n_shards).sort_values(['account', 'episode', 'item']).reset_index(drop=True)
    legs = load('legs', n_shards)
    static = load('static', n_shards)
    print('records', len(rec), 'legs', len(legs), 'episodes', len(static), flush=True)

    # ---- per-leg running quantities over the leg's records (source order) ----
    key = ['account', 'episode', 'leg_id']
    g = rec.groupby(key, sort=False)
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
    rec['win'] = rec.wallet_in.fillna(0.0) + rec.topup
    # posted collateral on the leg so far: inflows only (a negative wallet_in is a withdrawal made with an increase),
    # seeded with the collateral already in the position at the leg's first in-episode record (hidden carry-in legs:
    # an increase on an already-open position, 0.4% of legs; the real-collateral ledger treats them as fresh)
    rec['win_pos'] = np.maximum(rec.wallet_in.fillna(0.0), 0.0) + rec.topup
    first_pre = g.pre_coll.transform('first').fillna(0.0).clip(lower=0.0)
    rec['C_posted'] = first_pre + g.win_pos.cumsum()
    rec['hidden_carry_in'] = (g.pre_size.transform('first') > 0).astype(float)
    rec['n_prev_inc'] = g.kind.transform(lambda s: s.eq('increase').cumsum().shift(fill_value=0))
    entry_held = rec.entry.where(rec.post_size > 0)
    rec['E_prev'] = entry_held.groupby([rec.account, rec.episode, rec.leg_id], sort=False).transform(lambda s: s.ffill().shift())
    rec['t_leg_open'] = g.t_src.transform('first')

    # ---- account state after each record (open legs and collateral held in them, within the episode) ----
    ge = rec.groupby(['account', 'episode'], sort=False)
    d_open = (rec.post_size > 0).astype(int) - (rec.pre_size > 0).astype(int)
    rec['open_legs'] = np.maximum(d_open.groupby([rec.account, rec.episode], sort=False).cumsum(), 1)
    d_coll = (rec.post_coll.fillna(0.0) - prev_post_coll.fillna(0.0)).to_numpy()
    rec['acct_coll'] = np.maximum(pd.Series(d_coll).groupby([rec.account, rec.episode], sort=False).cumsum().to_numpy(), 0.0)
    rec['t_ep_start'] = ge.t_dec.transform('first')
    # state after the whole decision minute (last record of the episode with this t_dec)
    last_in_minute = rec.groupby(['account', 'episode', 't_dec'], sort=False)[['open_legs', 'acct_coll']].transform('last')
    rec['open_legs_dec'], rec['acct_coll_dec'] = last_in_minute.open_legs, last_in_minute.acct_coll

    inc = rec[rec.kind.eq('increase')].copy()
    # collapse several increases on one leg in one minute to the last (state after the last; notional summed)
    gd = inc.groupby(['account', 'episode', 't_dec', 'leg_id'], sort=False)
    inc['order_notional'] = gd.notional.transform('sum')
    inc['orders_on_leg'] = gd.notional.transform('size')
    inc['order_fee'] = gd.fees.transform('sum')
    inc['n_prev_inc'] = gd.n_prev_inc.transform('first')
    inc['E_prev'] = gd.E_prev.transform('first')
    inc['pre_size_dec'] = gd.pre_size.transform('first')
    rows = inc[gd.cumcount(ascending=False) == 0].copy()
    legs_in_dec = rows.groupby(['account', 'episode', 't_dec'], sort=False).leg_id.transform('size')
    rows['legs_in_decision'] = legs_in_dec
    print('increase records', len(inc), 'decision-leg rows', len(rows), flush=True)

    # ---- arithmetic of the leg after the order ----
    k = ((rows.t_dec.to_numpy() - prices.first_ms) // MINUTE).astype(int)
    a = rows.asset.map(ASSETS).to_numpy()
    P = prices.opens[k, a]
    side = rows.side.to_numpy(float)
    S, coll, E = rows.post_size.to_numpy(float), rows.post_coll.to_numpy(float), rows.entry.to_numpy(float)
    C = rows.C_posted.to_numpy(float)
    isv1 = rows.protocol.eq('v1').to_numpy()
    fee_close = np.where(isv1, V1_POSITION_FEE, V2_POSITION_FEE) * S
    pnl = side * S * (P / E - 1)
    remaining = coll + pnl - fee_close
    thr = np.where(isv1, V1_LIQUIDATION_FEE_USD, np.maximum(0.005 * S, 1.0))
    # liquidation price: side*S*(P_liq/E - 1) = thr - coll + fee_close  ->  P_liq = E*(1 - side*(coll - fee_close - thr)/S)
    P_liq = E * (1 - side * (coll - fee_close - thr) / S)
    dist = side * (P - P_liq) / P                                       # adverse move (fraction of price) that liquidates
    sig1 = sigma[np.maximum(k - 1, 0), a]                                # EWMA sigma of minute log returns, through minute k-1
    sig_day = sig1 * np.sqrt(HORIZON_MIN)
    dist_sigma = dist / sig_day
    p_arith = np.where(dist <= 0, 1.0, 2 * norm.cdf(-np.maximum(dist, 0) / sig_day))    # zero-drift first passage, 24 h
    # holding cost per day as a fraction of size, backward 24 h from the calibration curves (known at t)
    t = rows.t_dec.to_numpy(float)
    hold = np.zeros(len(rows))
    market = rows.leg_id.str.split(':').str[2].to_numpy()
    for i in range(len(rows)):
        if isv1[i]:
            curve = calib.v1.get(rows.token.iat[i])
            if curve is not None:
                hold[i] = (np.interp(t[i], *curve) - np.interp(t[i] - DAY, *curve)) / 1e6
        else:
            cum = calib.v2.get(f'{market[i]}|{int(side[i])}')
            if cum is not None:
                hold[i] = np.interp(t[i], calib.grid, cum) - np.interp(t[i] - DAY, calib.grid, cum)
    with np.errstate(divide='ignore', invalid='ignore'):
        rows['C'] = C
        rows['S'] = S
        rows['coll'] = coll
        rows['lev'] = S / C
        rows['lev_coll'] = S / coll
        rows['buffer'] = remaining / C
        rows['rem_S'] = remaining / S
        rows['rem_coll'] = remaining / coll
        rows['dist'] = dist
        rows['sigma_day'] = sig_day
        rows['dist_sigma'] = dist_sigma
        rows['p_arith'] = np.clip(p_arith, 1e-6, 1.0)
        rows['fee_close_rate'] = np.where(isv1, V1_POSITION_FEE, V2_POSITION_FEE)
        rows['fee_rate'] = rows.order_fee.to_numpy() / rows.order_notional.to_numpy()
        rows['hold_rate_day'] = hold
        rows['log_C'] = np.log(C)
        rows['log_S'] = np.log(S)
        rows['log_notional'] = np.log(rows.order_notional.to_numpy())
        rows['order_vs_S'] = rows.order_notional.to_numpy() / S
        # state
        rows['asset_eth'] = (rows.asset == 'ETH').astype(float)
        rows['side_long'] = (rows.side > 0).astype(float)
        rows['protocol_v1'] = isv1.astype(float)
        rows['order_kind'] = np.where(isv1, 2, np.where(rows.order_type.eq(3), 1, 0)).astype(float)   # 0 market, 1 limit, 2 V1
        rows['volatile_collateral'] = (rows.under != 'USD').astype(float)
        tt = pd.to_datetime(rows.t_dec, unit='ms', utc=True)
        rows['hour'] = tt.dt.hour.astype(float)
        rows['weekday'] = tt.dt.weekday.astype(float)
        rows['open_legs'] = rows.open_legs_dec.astype(float)
        rows['acct_coll'] = rows.acct_coll_dec.astype(float)
        rows['log_acct_coll'] = np.log(np.maximum(rows.acct_coll_dec.to_numpy(), 1e-6))
        rows['leg_share_acct'] = coll / np.maximum(rows.acct_coll_dec.to_numpy(), coll)
        is_add = rows.pre_size_dec.to_numpy() > 0
        rows['is_add'] = is_add.astype(float)
        unreal = np.where(is_add & np.isfinite(rows.E_prev.to_numpy()), side * (P / rows.E_prev.to_numpy() - 1), 0.0)
        rows['unreal_ret'] = unreal
        rows['add_losing'] = (is_add & (unreal < 0)).astype(float)
        rows['adds_so_far'] = rows.n_prev_inc.astype(float)
        rows['hours_in_episode'] = (rows.t_dec - rows.t_ep_start) / HOUR
        rows['hours_leg_open'] = np.where(is_add, (rows.t_dec - rows.t_leg_open) / HOUR, 0.0)
        rows['legs_in_decision'] = rows.legs_in_decision.astype(float)
        rows['hidden_carry_in'] = rows.hidden_carry_in.astype(float)

    # ---- labels from the as-traded leg ledger ----
    lcols = ['account', 'episode', 'leg_id', 'liquidated', 't_liq', 'liq_pre_coll', 'liq_size', 'destroyed', 'in_usd',
             'sim_venue_hl', 'sim_venue_open', 'carry_in', 't_final', 'final_kind', 'closed']
    rows = rows.merge(legs[lcols], on=key, how='left', validate='m:1')
    assert rows.liquidated.notna().all()
    # A carry-in leg (first in-episode record not an increase) has no posted collateral in the ledger, so its rows
    # cannot be labelled. The midterm's H2-only rows had none; episodes from 2024-01 have a handful, all before Q4.
    # With HZ_SPLIT=2024-07-01 a few fall after the split; they are dropped too, but only while they stay negligible.
    carry = rows.carry_in.to_numpy(bool)
    if carry.any():
        late = carry & (rows.t_dec.to_numpy() >= SPLIT)
        print('dropped rows on carry-in legs', int(carry.sum()), 'of which after the split', int(late.sum()),
              'of', int((rows.t_dec.to_numpy() >= SPLIT).sum()), '; last decision',
              pd.Timestamp(int(rows.t_dec[carry].max()), unit='ms', tz='UTC'), flush=True)
        assert late.sum() <= 1e-3 * max((rows.t_dec.to_numpy() >= SPLIT).sum(), 1), 'too many carry-in rows after the split'
        rows = rows[~carry].reset_index(drop=True)
    dt_liq = rows.t_liq - rows.t_src
    rows['y24'] = (rows.liquidated & (dt_liq <= DAY)).astype(float)                 # recorded liquidation within 24 h
    rows['y_ep'] = rows.liquidated.astype(float)                                   # recorded liquidation within the episode
    rows['y_half'] = (rows.destroyed / rows.in_usd >= 0.5).astype(float)           # >= 50% of the leg's posted collateral destroyed
    dt_sim = rows.sim_venue_hl - rows.t_src
    rows['y_sim24'] = (np.isfinite(dt_sim) & (dt_sim > -MINUTE) & (dt_sim <= DAY)).astype(float)
    rows['hours_to_liq'] = dt_liq / HOUR
    rows['hours_to_final'] = (rows.t_final - rows.t_src) / HOUR
    rows['liq_coll'] = np.where(rows.liquidated, rows.liq_pre_coll.fillna(0.0), 0.0)
    rows['leg_destroyed'] = rows.destroyed

    # ---- episode-level quantities for the trader trait ----
    static = static.merge(rows.groupby(['account', 'episode']).agg(med_lev=('lev', 'median'), n_adds=('is_add', 'sum'),
                                                                 n_adds_losing=('add_losing', 'sum'), n_dec=('lev', 'size')).reset_index(),
                          on=['account', 'episode'], how='left')
    static['liq_ep'] = (static.liquidations > 0).astype(float)
    static['lost_half'] = (static.rec_destroyed / static.rec_in_usd >= 0.5).astype(float)
    static['posted'] = static.rec_in_usd
    static = static.sort_values(['account', 'start_ms']).reset_index(drop=True)
    gs = static.groupby('account', sort=False)
    prev_end = gs.end_ms.shift()
    assert (prev_end.isna() | (prev_end <= static.start_ms + MINUTE)).all(), 'an earlier episode ends after the next starts'
    n_prev = gs.cumcount().astype(float)
    nn = n_prev.where(n_prev > 0)
    shift_cum = lambda c: gs[c].transform(lambda s: s.fillna(0.0).cumsum().shift(fill_value=0.0))
    exp_med = lambda c: gs[c].transform(lambda s: s.expanding().median().shift())
    tr = pd.DataFrame(dict(account=static.account, episode=static.episode, start_ms=static.start_ms, end_ms=static.end_ms,
                           t_n_prev=n_prev, t_share_liq=shift_cum('liq_ep') / nn, t_share_half=shift_cum('lost_half') / nn,
                           t_med_lev=exp_med('med_lev'), t_med_posted=exp_med('posted'),
                           t_share_adds_losing=shift_cum('n_adds_losing') / shift_cum('n_adds').where(shift_cum('n_adds') > 0),
                           t_adds_per_episode=shift_cum('n_adds') / nn, t_dec_per_episode=shift_cum('n_dec') / nn))
    first_start = gs.start_ms.transform('first')
    weeks = np.maximum((static.start_ms - first_start) / WEEK, 1.0)
    tr['t_eps_per_week'] = np.where(n_prev > 0, n_prev / weeks, 0.0)
    tr['t_hours_since_prev'] = (static.start_ms - prev_end) / HOUR
    # counts behind the three history rates and the pooled rates over every trader's episodes that ended by this
    # episode's start (midterm_followups/table8/shrink.py shrinks each trader's rate towards the pooled one)
    tr['t_k_liq'], tr['t_k_half'] = shift_cum('liq_ep'), shift_cum('lost_half')
    tr['t_k_adds_losing'], tr['t_n_adds'] = shift_cum('n_adds_losing'), shift_cum('n_adds')
    ends = static.sort_values('end_ms')
    upto = np.searchsorted(ends.end_ms.to_numpy(), static.start_ms.to_numpy(), side='right')
    csum = lambda c: np.concatenate([[0.0], np.cumsum(ends[c].fillna(0.0).to_numpy(float))])[upto]
    with np.errstate(divide='ignore', invalid='ignore'):
        tr['t_pool_liq'] = np.where(upto > 0, csum('liq_ep') / upto, np.nan)
        tr['t_pool_half'] = np.where(upto > 0, csum('lost_half') / upto, np.nan)
        na = csum('n_adds')
        tr['t_pool_adds_losing'] = np.where(na > 0, csum('n_adds_losing') / na, np.nan)
    tr.to_parquet(f'{OUT}/episode_traits.parquet')
    rows = rows.merge(tr, on=['account', 'episode'], how='left', validate='m:1')
    assert rows.t_n_prev.notna().all()

    # ---- split and weights ----
    rows['period'] = np.where(rows.start_ms < SPLIT, 'train', 'test')
    rows['embargo_ok'] = (rows.end_ms <= SPLIT) | (rows.period == 'test')
    rows['decision_id'] = rows.account + '|' + rows.episode.astype(str) + '|' + rows.t_dec.astype(str)
    # Trader cap per calendar quarter of episode start for training rows, per period for test rows. With training
    # rows from July-September only (the midterm data) this is the per-period cap; with earlier quarters added it keeps
    # each trader's weight per quarter the same, so a longer training window adds weight in proportion to its rows.
    rows['quarter'] = pd.to_datetime(rows.start_ms, unit='ms', utc=True).dt.tz_localize(None).dt.to_period('Q').astype(str)
    rows['wperiod'] = np.where(rows.period == 'train', rows.quarter, 'test')
    n_dec = rows.groupby(['wperiod', 'account']).decision_id.transform('nunique')
    rows['w'] = np.minimum(1.0, 10.0 / n_dec) / rows.legs_in_decision
    rows['trader'] = pd.factorize(rows.account)[0]
    rows = rows.drop(columns=[c for c in ['open_legs_dec', 'acct_coll_dec', 'parse_issue', 'v2_pnl_check', 'prev_state_ms'] if c in rows])
    rows.to_parquet(f'{OUT}/rows.parquet')
    print('rows', len(rows), 'train', (rows.period == 'train').sum(), 'test', (rows.period == 'test').sum(),
          'traders', rows.trader.nunique())
    for c in ['y24', 'y_ep', 'y_half', 'y_sim24']:
        print(c, 'unweighted rate %.4f' % rows[c].mean(), 'weighted %.4f' % np.average(rows[c], weights=rows.w))
    print(rows[['lev', 'buffer', 'rem_S', 'dist', 'sigma_day', 'dist_sigma', 'p_arith', 'hold_rate_day', 'fee_rate',
                'open_legs', 'unreal_ret', 'adds_so_far', 't_n_prev', 't_share_liq', 't_eps_per_week']].describe(
        percentiles=[.05, .25, .5, .75, .95]).T.to_string())


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
