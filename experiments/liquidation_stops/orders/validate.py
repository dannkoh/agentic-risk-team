"""Local checks of stop_orders.parquet (development data only; Binance minutes 2024-06-01 .. 2024-12-31).

1. Census: the job recomputed the census tables from the same events (cluster/out/census_repro_*.csv, compared cell by
   cell in report.json); here the parquet's counts by type and status are compared with the census-style period table
   (period_lifecycle.csv) and bounded by the saved census tables (../census/tables).
2. Prices: every USD trigger / execution / index price against the asset's Binance range; every execution price against
   the Binance low-high of its own minute (the independent check of the 10^(30 - decimals) scaling).
3. Executed stop-losses: |execution / trigger in force - 1| for a random sample of 200 (seed 0) and for all.
4. Keys and time: computed position key = recorded one; position keys found among the hazard rows' V2 legs;
   created / updated / terminal times ordered and inside the period.
Writes checks.json next to this file and prints a summary.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import json
import os

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{HERE}/cluster/out'
CENSUS = REPO_ROOT + '/experiments/census/tables'
ROWS = REPO_ROOT + '/experiments/liquidation_hazard/work/rows.parquet'
KL = DATA_ROOT + '/cf/klines'
START, SEALED = 1717200000, 1735689600
STATUS_TO_CENSUS = {'executed': 'executed', 'cancelled': 'cancelled', 'frozen': 'frozen only', 'live': 'created only'}


def klines(sym):
    b = [pd.Timestamp('2024-06-01', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')]
    t = pq.read_table(f'{KL}/{sym}USDT-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'low', 'high', 'close'],
                      filters=[('open_time', '>=', b[0]), ('open_time', '<', b[1])])
    ms = t.column('open_time').cast('int64').to_numpy()          # timestamp[ms, tz=UTC] -> epoch ms
    t = t.drop_columns(['open_time']).to_pandas()
    t['minute'] = ms // 60000
    return t.set_index('minute')


def main():
    o = pq.read_table(f'{HERE}/stop_orders.parquet').to_pandas()
    rep = json.load(open(f'{OUT}/report.json'))
    c = {'rows': len(o), 'orders_unique': int(o['order_key'].is_unique)}

    # 1. census
    c['census_reproduction_mismatched_rows'] = {k: v['mismatched_rows'] if isinstance(v, dict) else v
                                                for k, v in rep['census_reproduction'].items()}
    per = pd.read_csv(f'{OUT}/period_lifecycle.csv')
    mine = o.assign(terminal=o['status'].map(STATUS_TO_CENSUS)).groupby(['order_type', 'kind', 'terminal']).agg(
        n=('order_key', 'size'), accounts=('account', 'nunique')).reset_index()
    j = per.merge(mine, on=['order_type', 'kind', 'terminal'], how='outer', suffixes=('_period_table', '_parquet'))
    c['parquet_vs_period_table'] = j[['order_type', 'kind', 'terminal', 'n_period_table', 'n_parquet', 'accounts_period_table',
                                      'accounts_parquet']].astype(str).values.tolist()
    c['parquet_vs_period_table_all_equal'] = bool((j['n_period_table'] == j['n_parquet']).all()
                                                  and (j['accounts_period_table'] == j['accounts_parquet']).all())
    cen = pd.read_csv(f'{CENSUS}/v2_lifecycle_by_kind_terminal.csv')
    b = mine.groupby(['kind', 'terminal'])['n'].sum().reset_index().merge(cen, on=['kind', 'terminal'], how='left',
                                                                          suffixes=('_period', '_census_pre2025'))
    b['share_of_census'] = (b['n_period'] / b['n_census_pre2025']).round(3)
    c['period_within_census_pre2025'] = b[['kind', 'terminal', 'n_period', 'n_census_pre2025', 'share_of_census']].astype(str).values.tolist()
    c['period_never_exceeds_census'] = bool((b['n_period'] <= b['n_census_pre2025']).all())
    yr = pd.read_csv(f'{CENSUS}/v2_lifecycle_by_year.csv')
    y24 = yr[yr['year'].astype(str).isin(['2024', '2025'])].groupby(['kind', 'terminal'])['n'].sum()
    b2 = mine.groupby(['kind', 'terminal'])['n'].sum().to_frame('n_period').join(y24.rename('n_census_2024'))
    c['period_vs_census_first_event_in_2024'] = b2.reset_index().astype(str).values.tolist()
    sl = pd.read_csv(f'{CENSUS}/v2_stop_loss_summary.csv')
    psl = pd.read_csv(f'{OUT}/period_stop_loss_summary.csv')
    c['stop_loss_summary_census_vs_period'] = sl.merge(psl, on='terminal', how='outer', suffixes=('_census', '_period')).astype(str).values.tolist()

    # 2. prices
    kl = {s: klines(s) for s in ('BTC', 'ETH')}
    rng = {s: (float(kl[s]['low'].min()), float(kl[s]['high'].max())) for s in kl}
    c['binance_range'] = rng
    for s, (lo, hi) in rng.items():
        m = o['asset'] == s
        for col in ('trigger_price_usd', 'trigger_price_usd_at_terminal', 'execution_price_usd', 'exec_index_price_min_usd',
                    'exec_index_price_max_usd', 'cancel_index_price_min_usd'):
            v = o.loc[m, col].dropna()
            c[f'{s}_{col}_in_binance_range'] = {'in': int(v.between(lo, hi).sum()), 'n': int(len(v)),
                                                'in_0.5x_2x': int(v.between(lo / 2, hi * 2).sum()),
                                                'zero': int((v == 0).sum()), 'min': float(v.min()), 'max': float(v.max())}
        v = o.loc[m, 'trigger_price_usd']
        # a wrong decimal exponent would put whole markets 10x or more away; count triggers outside [low/10, high*10]
        c[f'{s}_trigger_outside_tenth_low_to_10x_high'] = int((v[v > 0] < lo / 10).sum() + (v > hi * 10).sum())
        c[f'{s}_trigger_outside_by_market'] = o.loc[m].assign(out=~v.between(lo / 2, hi * 2)).groupby('market')['out'].agg(
            ['sum', 'size']).astype(int).reset_index().values.tolist()
        ups = [u['trigger_price_usd'] for us in o.loc[m, 'updates'] for u in us]
        ups = pd.Series(ups, dtype=float)
        c[f'{s}_update_trigger_in_binance_range'] = {'in': int(ups.between(lo, hi).sum()), 'n': int(len(ups)),
                                                     'in_0.5x_2x': int(ups.between(lo / 2, hi * 2).sum())}
    ex = o[o['status'] == 'executed'].copy()
    ex['minute'] = ex['executed_ts'].astype('int64') // 60
    lo_hi = []
    for s in ('BTC', 'ETH'):
        e = ex[ex['asset'] == s]
        k = kl[s].reindex(e['minute'])
        lo_hi.append(pd.DataFrame({'p': e['execution_price_usd'].to_numpy(), 'lo': k['low'].to_numpy(), 'hi': k['high'].to_numpy(),
                                   'close': k['close'].to_numpy(), 'asset': s}, index=e.index))
    lh = pd.concat(lo_hi)
    dev = np.maximum(lh['lo'] / lh['p'] - 1, lh['p'] / lh['hi'] - 1).clip(lower=0)
    c['exec_price_vs_binance_minute'] = {
        'n': int(len(lh)), 'missing_minute': int(lh['lo'].isna().sum()),
        'inside_low_high': int((dev == 0).sum()), 'within_0.25pct': int((dev <= 0.0025).sum()),
        'within_1pct': int((dev <= 0.01).sum()),
        'abs_dev_from_close_quantiles_50_90_99_max': (lh['p'] / lh['close'] - 1).abs().quantile([.5, .9, .99, 1]).round(5).tolist(),
        'ratio_to_close_median_by_asset': lh.assign(r=lh['p'] / lh['close']).groupby('asset')['r'].median().round(5).to_dict()}

    # 3. executed stop-losses
    exs = o[(o['status'] == 'executed') & (o['kind'] == 'stop-loss decrease')]
    r_all = (exs['execution_price_usd'] / exs['trigger_price_usd_at_terminal'] - 1).abs()
    samp = exs.sample(n=200, random_state=0)
    r = (samp['execution_price_usd'] / samp['trigger_price_usd_at_terminal'] - 1).abs()
    r0 = (samp['execution_price_usd'] / samp['trigger_price_usd'] - 1).abs()
    c['executed_sl_sample200'] = {'within_2pct': int((r <= 0.02).sum()), 'n': 200,
                                  'abs_dev_quantiles_50_90_99_max': r.quantile([.5, .9, .99, 1]).round(5).tolist(),
                                  'within_2pct_using_creation_trigger_ignoring_updates': int((r0 <= 0.02).sum()),
                                  'with_updates': int((samp['n_updates'] > 0).sum())}
    c['executed_sl_all'] = {'within_2pct': int((r_all <= 0.02).sum()), 'n': int(len(r_all)),
                            'within_0.5pct': int((r_all <= 0.005).sum()),
                            'abs_dev_quantiles_50_90_99_999_max': r_all.quantile([.5, .9, .99, .999, 1]).round(5).tolist()}
    # side of the trigger: a long's stop fires at or below its trigger, a short's at or above; take-profits the reverse
    side_ok = {}
    for (t, lg), g in o[o['status'] == 'executed'].groupby(['order_type', 'is_long']):
        rel = g['execution_price_usd'] / g['trigger_price_usd_at_terminal'] - 1
        worse = rel if (t == 6) != bool(lg) else -rel     # positive = beyond the trigger in the triggering direction
        side_ok[f'type{t}_{"long" if lg else "short"}'] = {
            'n': int(len(g)), 'beyond_trigger_or_within_0.1pct': int((worse >= -0.001).sum()),
            'median_rel_exec_minus_trigger': round(float(rel.median()), 5)}
    c['executed_side_of_trigger'] = side_ok
    ex_tp = o[(o['status'] == 'executed') & (o['kind'] == 'limit decrease (take profit)')]
    r_tp = (ex_tp['execution_price_usd'] / ex_tp['trigger_price_usd_at_terminal'] - 1).abs()
    c['executed_tp_all'] = {'within_2pct': int((r_tp <= 0.02).sum()), 'n': int(len(r_tp)),
                            'abs_dev_quantiles_50_90_99_max': r_tp.quantile([.5, .9, .99, 1]).round(5).tolist()}

    # 4. keys and time
    c['position_key_matches_recorded'] = [int(o['position_key_matches_recorded'].sum()), len(o)]
    rows = pq.read_table(ROWS, columns=['leg_id', 'protocol', 'account']).to_pandas()
    v2 = rows[rows['protocol'] == 'v2']
    legs = pd.DataFrame({'pk': v2['leg_id'].str.split('|').str[0].str.split(':').str[3], 'account': v2['account']}).drop_duplicates()
    pk_set = set(o['position_key'])
    c['hazard_v2_legs'] = int(legs['pk'].nunique())
    c['hazard_v2_legs_whose_position_has_a_type5or6_order'] = int(legs['pk'].isin(pk_set).sum())
    c['orders_on_a_hazard_leg_position'] = int(o['position_key'].isin(set(legs['pk'])).sum())
    # time-window join: the real-collateral records give each tracked V2 leg its first and last record time
    import glob
    recs = pd.concat([pq.read_table(f, columns=['leg_id', 'protocol', 't_src', 'kind']).to_pandas()
                      for f in sorted(glob.glob(REPO_ROOT + '/experiments/real_collateral/work/records-*.parquet'))])
    recs = recs[recs['protocol'] == 'v2']
    win = recs.groupby('leg_id').agg(t0=('t_src', 'min'), t1=('t_src', 'max'),
                                     liquidated=('kind', lambda k: bool((k == 'source_liquidation').any()))).reset_index()
    win['pk'] = win['leg_id'].str.split('|').str[0].str.split(':').str[3]
    win = win.sort_values(['pk', 't0'])
    oo = o[['order_key', 'position_key', 'created_ts', 'terminal_ts', 'order_type', 'status']].copy()
    oo['t_ms'] = oo['created_ts'] * 1000
    m = pd.merge_asof(oo.sort_values('t_ms'), win.sort_values('t0'), left_on='t_ms', right_on='t0', left_by='position_key',
                      right_by='pk', direction='backward')
    inside = m['t1'].notna() & (m['t_ms'] <= m['t1'])
    # an order placed with the opening increase is created before the keeper executes that increase: attach an order
    # not inside an open leg to the same position key's next leg if that leg opens within 10 minutes
    f = pd.merge_asof(oo.sort_values('t_ms'), win.sort_values('t0'), left_on='t_ms', right_on='t0', left_by='position_key',
                      right_by='pk', direction='forward').set_index('order_key').reindex(m['order_key'])
    pre = (~inside.to_numpy()) & f['t0'].notna().to_numpy() & ((f['t0'] - f['t_ms']).to_numpy() <= 600_000)
    leg = np.where(inside, m['leg_id'], np.where(pre, f['leg_id'].to_numpy(), None))
    liq = np.where(inside, m['liquidated'], np.where(pre, f['liquidated'].to_numpy(), False)).astype(bool)
    att = pd.Series(leg).notna().to_numpy()
    c['orders_created_while_a_tracked_leg_was_open'] = [int(inside.sum()), len(oo)]
    c['orders_created_up_to_10min_before_a_tracked_leg_opened'] = int(pre.sum())
    c['orders_attached_to_a_tracked_leg_by_type'] = pd.Series(att).groupby(m['order_type'].to_numpy()).agg(['sum', 'size']).astype(int).reset_index().values.tolist()
    c['orders_attached_by_created_month'] = pd.Series(att).groupby(pd.to_datetime(m['created_ts'].to_numpy(), unit='s').strftime('%Y-%m')).agg(
        ['sum', 'size']).astype(int).reset_index().values.tolist()
    c['tracked_v2_legs'] = int(len(win))
    c['tracked_v2_legs_with_an_attached_order'] = int(pd.Series(leg[att]).nunique())
    c['tracked_v2_legs_with_an_attached_stop_loss'] = int(pd.Series(leg[att & (m['order_type'].to_numpy() == 6)]).nunique())
    c['tracked_v2_liquidated_legs'] = int(win['liquidated'].sum())
    c['tracked_v2_liquidated_legs_with_an_attached_stop_loss'] = int(pd.Series(leg[att & liq & (m['order_type'].to_numpy() == 6)]).nunique())
    c['created_in_period'] = bool(o['created_ts'].between(START, SEALED - 1).all())
    t = o['terminal_ts'].dropna()
    c['terminal_before_2025'] = bool((t < SEALED).all())
    c['terminal_not_before_created'] = int((o['terminal_ts'] < o['created_ts']).sum())
    upd_bad = sum(1 for us, cr in zip(o['updates'], o['created_ts'])
                  if any(u['ts'] < cr or u['ts'] >= SEALED for u in us) or any(us[i]['ts'] > us[i + 1]['ts'] for i in range(len(us) - 1)))
    c['orders_with_updates_out_of_order_or_period'] = upd_bad
    c['updates_after_terminal'] = int(o['updates_after_terminal'].sum())
    c['status_by_type'] = o.groupby(['order_type', 'kind', 'status']).size().reset_index(name='n').astype(str).values.tolist()
    c['cancel_reasons'] = o.groupby(['order_type', 'cancel_reason'], dropna=True).size().reset_index(name='n').astype(str).values.tolist()
    c['frozen_reasons'] = o.groupby(['order_type', 'status', 'frozen_reason'], dropna=True).size().reset_index(name='n').astype(str).values.tolist()
    c['updates_per_order'] = o['n_updates'].describe().round(3).to_dict()
    c['orders_with_updates'] = int((o['n_updates'] > 0).sum())
    json.dump(c, open(f'{HERE}/checks.json', 'w'), indent=1, default=str)
    print(json.dumps(c, indent=1, default=str))


if __name__ == '__main__':
    main()
