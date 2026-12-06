"""Descriptive only (uses what happened AFTER the decision, so never a feature): decisions that had a live stop-loss
before the liquidation level and were still liquidated within 24 h. What became of their stops by the liquidation?

For each such decision, every stop-loss live on the position at the decision is followed to the leg's recorded
liquidation time t_liq and classified by its first relevant event: cancelled before t_liq (by the trader or
auto-cancelled), executed before t_liq (the leg survived the stop: a partial decrease, or the stop closed part and the
rest was liquidated), frozen before t_liq (GMX could not execute it, e.g. LiquidatablePosition), still resting at
t_liq with its trigger moved beyond the liquidation level by an update, or still resting at t_liq with a trigger
before the liquidation level (the price passed both within one oracle step or the stop did not fire in time).
A decision takes the class of its nearest stop. Writes results/stop_failures.json.
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
rows = pd.read_parquet(f'{HERE}/work/rows.parquet', columns=['account', 'episode', 'leg_id', 't_src', 'side', 'P_dec', 'P_liq', 'dist', 'w', 'period',
                                                             'y24', 't_liq', 'o_sl_before_liq', 'o_sl_cover_nearest', 'o_sl_cover_before_liq'])
rows['row'] = np.arange(len(rows))
pairs = pd.read_parquet(f'{HERE}/work/order_pairs.parquet')
orders = pd.read_parquet(f'{HERE}/orders/stop_orders.parquet', columns=['order_key', 'updates', 'frozen_ts', 'frozen_reason', 'cancel_reason',
                                                                         'executed_size_delta_usd', 'position_size_after_exec_usd'])
fail = rows[(rows.o_sl_before_liq > 0) & (rows.y24 > 0)]
sl = pairs[(pairs.order_type == 6) & pairs.row.isin(fail.row)].merge(orders, on='order_key', how='left')
sl = sl.merge(fail[['row', 't_liq', 'P_liq', 'w']], on='row')
sl = sl.sort_values(['row', 'trig_dist']).groupby('row').first().reset_index()
tl = sl.t_liq / 1000.0


def trig_at_liq(r):
    trig = r.trig
    for u in r.updates:
        if r.t_s < u['ts'] <= r.t_liq / 1000.0:
            trig = u['trigger_price_usd']
    return trig


sl['trig_liq'] = [trig_at_liq(r) for r in sl.itertuples()]
beyond = np.where(sl.side > 0, sl.trig_liq < sl.P_liq, sl.trig_liq > sl.P_liq)
cls = np.select([sl.cancelled_ts <= tl, sl.executed_ts <= tl, sl.frozen_ts <= tl, beyond],
                ['cancelled before the liquidation', 'executed before the liquidation (partial; the rest liquidated)',
                 'frozen before the liquidation', 'resting, trigger moved beyond the liquidation level'],
                'resting with the trigger before the liquidation level at the liquidation')
out = dict(decisions_with_stop_before_liq=int((rows.o_sl_before_liq > 0).sum()), of_which_y24=int(len(fail)),
           y24_rate_unweighted=float(len(fail) / (rows.o_sl_before_liq > 0).sum()),
           classes={c: dict(rows=int((cls == c).sum()), weighted_share=float(sl.w[cls == c].sum() / sl.w.sum())) for c in np.unique(cls)},
           nearest_stop_full_size_share=float((fail.o_sl_cover_nearest >= 0.999).mean()),
           frozen_reasons=sl[cls == 'frozen before the liquidation'].frozen_reason.value_counts().to_dict(),
           cancel_reasons=sl[cls == 'cancelled before the liquidation'].cancel_reason.value_counts().to_dict(),
           hours_decision_to_liq_median=float(((fail.t_liq - fail.t_src) / 3.6e6).median()))
json.dump(out, open(f'{HERE}/results/stop_failures.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
