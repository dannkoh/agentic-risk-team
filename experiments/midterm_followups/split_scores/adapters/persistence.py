"""trader_persistence/p3_predict.py: reached, liq and big_loss on S0 .. S1H with logistic and trees. One row per episode.
p3_predict.py reads sys.argv and the panel when imported, so its feature builder and logistic design are copied here.
Frame: period by the episode's start, w = min(1, 10/n) within each period, t_n_prev = earlier development episodes, and
t_src = the episode's end, the latest time a row reads, so Study's assertion covers the labels as well.
Barrier: p_arith of the episode's first decision in liquidation_hazard/work/rows.parquet, joined on (account, episode). The
panel dropped the account, so it comes back from episode_state.parquet by panel.py's rank. Every episode joins, with the
same start and end and a first t_dec equal to first_time_ms, which load asserts. 421 first decisions have two legs (278 with
different p_arith) and the larger is used, because an episode's label fires on either leg. It is a 24 h first passage to
liquidation from the state at the first decision, so it is not a forecast of the declared-capital line or of a USD loss.
"""
import numpy as np
import pandas as pd

import core

P = f'{core.EXP}/trader_persistence/data'
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
TARGETS = ('reached', 'liq', 'big_loss')
NAMES = ('S0', 'S1', 'S0H', 'S1T', 'S1L', 'S1H')
CATEGORICAL = {'asset_eth', 'side_long', 'order_kind', 'volatile_collateral', 'first_dec_multi_leg', 'adds_existing',
               'prev_reached', 'prev_liq', 'prev_stop_loss'}
ONEHOT = {'hour': 24, 'weekday': 7, 'order_kind': 3}
BARRIER = dict(unit='episode', barrier='first-decision p_arith, larger leg when two', barrier_missing_episodes=0)


def configs():
    return [dict(tag=f'{t}__{s}__{m}', meta=dict(target=t, features=s, model=m, embargo=False, **BARRIER), name=s)
            for t in TARGETS for s in NAMES for m in ('logistic', 'hgb')]


def features(d):
    lg = lambda x: np.log(np.clip(x.astype(float), 1e-12, None))
    F = pd.DataFrame(index=d.index)
    F['asset_eth'] = (d.asset == 'ETH').astype(float)
    F['side_long'] = (d.side > 0).astype(float)
    F['hour'] = d.hour.astype(float)
    F['log_leverage'] = lg(d.first_leverage)
    F['log_collateral'] = lg(d.first_collateral)
    F['log_capital'] = lg(d.capital)
    F['log_size_vs_capital'] = lg(d.first_vs_capital)
    S0 = list(F.columns)
    F['order_kind'] = d.order_kind.map({'market': 0, 'limit': 1, 'v1': 2}).astype(float)
    F['volatile_collateral'] = (d.collateral_kind == 'volatile').astype(float)
    F['first_dec_orders'] = d.first_dec_orders.astype(float)
    F['first_dec_multi_leg'] = (d.first_dec_pairs > 1).astype(float)
    F['adds_existing'] = d.adds_existing.astype(float)
    F['weekday'] = d.weekday.astype(float)
    F['vol_1h'] = d.vol_1h
    F['vol_24h'] = d.vol_24h
    F['signed_ret_1h'] = d.signed_ret_1h
    F['signed_ret_24h'] = d.signed_ret_24h
    S1 = list(F.columns)
    n = d.n_prev_dev.astype(float)
    nn = n.where(n > 0)
    F['log1p_prior_episodes'] = np.log1p(d.episode.astype(float))
    F['log1p_prev_dev'] = np.log1p(n)
    F['share_reached'] = d.cum_reached / nn
    F['share_liq_eps'] = d.cum_liq_eps / nn
    F['share_big_loss'] = d.cum_big_loss / nn
    F['cum_reached'] = d.cum_reached
    F['cum_liq_eps'] = d.cum_liq_eps
    F['cum_liq'] = d.cum_liq
    F['cum_ret_mean'] = d.cum_ret_mean
    F['cum_maxdd_max'] = d.cum_maxdd_max
    F['lev_vs_hist'] = lg(d.first_leverage) - lg(d.hist_med_leverage)
    F['coll_vs_hist'] = lg(d.first_collateral) - lg(d.hist_med_collateral)
    F['notional_vs_hist'] = lg(d.first_notional) - lg(d.hist_med_notional)
    F['hist_med_decisions'] = d.hist_med_decisions
    LONG = [c for c in F.columns if c not in S1]
    F['prev_reached'] = d.prev_reached.astype(float)
    F['prev_liq'] = d.prev_liq.astype(float)
    F['prev_ret'] = d.prev_ret
    F['prev_max_drawdown'] = d.prev_max_drawdown
    F['prev_loss_frac'] = d.prev_loss_frac
    F['prev_log_decisions'] = lg(d.prev_decisions)
    F['prev_stop_loss'] = (d.prev_stop_loss_closes > 0).astype(float).where(d.prev_stop_loss_closes.notna())
    F['prev_log_duration'] = np.log1p(d.prev_duration_hours.astype(float))
    F['log_gap_hours'] = np.log1p(np.clip(d.gap_hours.astype(float), 0, None))
    F['coll_vs_prev'] = lg(d.first_collateral) - lg(d.prev_first_collateral)
    F['notional_vs_prev'] = lg(d.first_notional) - lg(d.prev_first_notional)
    F['lev_vs_prev'] = lg(d.first_leverage) - lg(d.prev_median_leverage)
    F['capital_vs_prev'] = lg(d.capital) - lg(d.prev_capital)
    F['log_hours_since_reach'] = np.log1p(np.clip(d.hours_since_reach.astype(float), 0, None))
    F['log_hours_since_liq'] = np.log1p(np.clip(d.hours_since_liq.astype(float), 0, None))
    F['eps_last_7d'] = d.eps_last_7d
    F['eps_last_30d'] = d.eps_last_30d
    RECENT = [c for c in F.columns if c not in S1 + LONG]
    F = F.replace([np.inf, -np.inf], np.nan)
    DEVIATION = ['lev_vs_hist', 'coll_vs_hist', 'notional_vs_hist']
    TRAIT = [c for c in LONG if c not in DEVIATION]
    return F, dict(S0=S0, S1=S1, S0H=S0 + LONG + RECENT, S1T=S1 + TRAIT, S1L=S1 + LONG, S1H=S1 + LONG + RECENT)


def fit_prep(Ff, cols):
    """The fit-row half of p3's lr_matrix: clip bounds, mean, sd and whether the column has missing values."""
    prep = {}
    for c in cols:
        if c not in ONEHOT:
            xf = Ff[c].to_numpy(float)
            lo, hi = np.nanpercentile(xf, [0.5, 99.5])
            xc = np.clip(xf, lo, hi)
            prep[c] = (np.isnan(xf).any(), lo, hi, np.nanmean(xc), np.nanstd(xc) or 1.0)
    return prep


def lr_design(X, cols, prep):
    blocks = []
    for c in cols:
        if c in ONEHOT:
            v = X[c].fillna(-1).astype(int).to_numpy()
            blocks.append(np.eye(ONEHOT[c] + 1)[np.clip(v, -1, ONEHOT[c] - 1) + 1][:, 1:])
            continue
        miss, lo, hi, mu, sd = prep[c]
        z = (np.clip(X[c].to_numpy(float), lo, hi) - mu) / sd
        if miss:
            blocks.append(np.isnan(z)[:, None].astype(float))
        blocks.append(np.nan_to_num(z)[:, None])
    return np.hstack(blocks)


def first_decision_barrier(d):
    st = pd.read_parquet(f'{P}/episode_state.parquet', columns=['account', 'episode', 'start_ms', 'end_ms', 'first_time_ms'])
    st['trader'] = st.account.map({a: i for i, a in enumerate(sorted(st.account.unique()))})
    a = d[['trader', 'episode', 'start_ms', 'end_ms', 'first_time_ms']].merge(st, on=['trader', 'episode'], how='left', validate='1:1', suffixes=('', '_st'))
    assert (a.start_ms == a.start_ms_st).all() and (a.end_ms == a.end_ms_st).all() and (a.first_time_ms == a.first_time_ms_st).all()
    r = pd.read_parquet(f'{core.HZ}/work/rows.parquet', columns=['account', 'episode', 't_dec', 't_src', 'p_arith', 'start_ms', 'end_ms'])
    assert r.t_src.max() < core.END_2024, 'row from the sealed period'
    first = r[r.t_dec == r.groupby(['account', 'episode']).t_dec.transform('min')]
    g = first.groupby(['account', 'episode'], as_index=False).agg(t0=('t_dec', 'first'), s=('start_ms', 'first'), e=('end_ms', 'first'), p=('p_arith', 'max'))
    j = a.merge(g, on=['account', 'episode'], how='left', validate='1:1')
    assert (j.t0 == j.first_time_ms).all() and (j.s == j.start_ms).all() and (j.e == j.end_ms).all() and j.p.notna().all()
    assert BARRIER['barrier_missing_episodes'] == 0 and (j.trader == d.trader).all() and (j.episode == d.episode).all()
    return j.p.to_numpy(float)


def load(smoke, c):
    d = pd.read_parquet(f'{P}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)
    barrier = first_decision_barrier(d)
    d['period'] = np.where(d.start_ms < SPLIT, 'train', 'test')
    d['w'] = np.minimum(1.0, 10.0 / d.groupby(['period', 'trader']).trader.transform('size').to_numpy())
    d['t_src'] = d.end_ms
    d['t_n_prev'] = d.n_prev_dev
    if smoke:
        keep = core.smoke_filter(d)
        d, barrier = d[keep].reset_index(drop=True), barrier[keep]
    F, sets = features(d)
    return dict(d=d, F=F, sets=sets, st=core.Study(d, draws=20 if smoke else 200, barrier=barrier))


def fit(env, c, smoke):
    F, st, m, cols = env['F'], env['st'], c['meta'], env['sets'][c['name']]
    y = env['d'][m['target']].astype(float).to_numpy()
    if m['model'] == 'hgb':
        preds, info = core.fit_hgb(st, F, cols, y, CATEGORICAL, cap=150 if smoke else 600)
    else:
        preds, info = core.fit_lr(st, F, cols, y, fit_prep, lr_design)
    return preds, info, {m['target']: y}
