"""Sanity checks for the liquidation-hazard rows against the real-collateral engine's validated numbers.

Reproduces (trader-capped, w = min(1, 10 / development episodes of the trader)): posted collateral $872.5M, collateral
destroyed $85.415M, 18.6% of episodes with a recorded liquidation; then checks the decision rows: every increase record
is covered, labels agree with the leg ledger, the simulated (venue, hl) 24 h label against the recorded one, trait
features use only episodes that ended before the episode started, and the leverage distribution against the
briefing's order-leverage quantiles. Writes results/sanity.json and prints it.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RC = REPO_ROOT + '/experiments/real_collateral/work'
out = {}
static = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/static-*.parquet'))], ignore_index=True)
legs = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/legs-*.parquet'))], ignore_index=True)
rec = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'kind', 't_dec', 'leg_id']) for p in sorted(glob.glob(f'{RC}/records-*.parquet'))], ignore_index=True)
n = static.groupby('account').episode.transform('size')
static['w'] = np.minimum(1.0, 10.0 / n)
legs = legs.merge(static[['account', 'episode', 'w']], on=['account', 'episode'])
legs = legs[~legs.carry_in]
out['episodes'] = int(len(static))
out['traders'] = int(static.account.nunique())
out['posted_collateral_musd_w'] = float((legs.in_usd * legs.w).sum() / 1e6)
out['destroyed_musd_w'] = float((legs.destroyed * legs.w).sum() / 1e6)
out['episodes_with_recorded_liquidation_w'] = float(np.average(static.liquidations > 0, weights=static.w))
out['recorded_liquidations_on_tracked_legs'] = int(legs.liquidated.sum())

rows = pd.read_parquet(f'{HERE}/work/rows.parquet')
inc = rec[rec.kind.eq('increase')]
out['increase_records'] = int(len(inc))
out['decision_leg_rows'] = int(len(rows))
out['decisions'] = int(rows.decision_id.nunique())
out['increase_records_covered_by_rows'] = int(rows.orders_on_leg.sum())
out['rows_per_period'] = rows.groupby('period').size().to_dict()
out['decisions_per_period'] = rows.groupby('period').decision_id.nunique().to_dict()
out['traders_per_period'] = rows.groupby('period').trader.nunique().to_dict()
out['weighted_decisions_per_period'] = rows.groupby('period').w.sum().round(1).to_dict()
# labels against the ledger
liq_legs = legs[legs.liquidated]
out['liquidated_legs_with_a_decision_row'] = int(rows[rows.y_ep > 0].groupby(['account', 'episode', 'leg_id']).ngroups)
out['liquidated_legs_tracked'] = int(len(liq_legs))
out['label_rates_unweighted'] = {c: float(rows[c].mean()) for c in ['y24', 'y_ep', 'y_half', 'y_sim24']}
out['label_rates_weighted'] = {c: float(np.average(rows[c], weights=rows.w)) for c in ['y24', 'y_ep', 'y_half', 'y_sim24']}
ct = pd.crosstab(rows.y24, rows.y_sim24)
out['y24_vs_y_sim24_crosstab'] = {f'y24={int(i)}': {f'sim={int(j)}': int(ct.loc[i, j]) for j in ct.columns} for i in ct.index}
out['share_of_y24_positives_also_sim24'] = float(rows.y_sim24[rows.y24 > 0].mean())
out['share_of_sim24_positives_also_y24'] = float(rows.y24[rows.y_sim24 > 0].mean())
out['hours_to_recorded_liquidation_quantiles_y24'] = rows.hours_to_liq[rows.y24 > 0].quantile([.1, .25, .5, .75, .9]).round(2).to_dict()
# trait: only earlier episodes (ended before this episode's start)
tr = pd.read_parquet(f'{HERE}/work/episode_traits.parquet').sort_values(['account', 'start_ms'])
prev_end = tr.groupby('account').end_ms.shift()
out['trait_episodes_prev_end_after_start'] = int((prev_end > tr.start_ms + 60_000).sum())
out['rows_with_history_share'] = float((rows.t_n_prev > 0).mean())
out['rows_with_history_share_w'] = float(np.average(rows.t_n_prev > 0, weights=rows.w))
# leverage against the briefing (order leverage quantiles 10/25/50/75/90/99: 2.0, 6.1, 17.8, 30.5, 50, 99.6, unweighted, pre-2025 sample)
out['decision_leverage_S_over_C_quantiles_unweighted'] = rows.lev.quantile([.1, .25, .5, .75, .9, .99]).round(2).to_dict()
out['decision_leverage_S_over_current_collateral_quantiles_unweighted'] = rows.lev_coll.quantile([.1, .25, .5, .75, .9, .99]).round(2).to_dict()
out['hidden_carry_in_rows'] = int(rows.hidden_carry_in.sum())
out['rows_already_liquidatable_dist_le_0'] = int((rows.dist <= 0).sum())
out['multi_leg_decision_rows'] = int((rows.legs_in_decision > 1).sum())
out['multi_order_same_leg_rows'] = int((rows.orders_on_leg > 1).sum())
json.dump(out, open(f'{HERE}/results/sanity.json', 'w'), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
