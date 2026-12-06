"""The leverage GMX traders actually used, and how it compares with the capital we declare (pre-2025 only)."""
import json
import sys

import numpy as np

code, dataset, accounts_dir, work = sys.argv[1:5]
sys.path.insert(0, f'{code}/scripts')
from pretrade.accounts import account_episodes, read_accounts, verify_inputs_once  # noqa: E402

SEALED_MS = 1735689600000  # 2025-01-01
shards = json.load(open(f'{accounts_dir}/shards.json'))['shards']
verify_inputs_once(dataset)
leverage, by_trader, capital_over_collateral = [], {}, []
for shard in (3, 27, 51, 75, 99):
    records, anchors = read_accounts(shard, shards[shard], dataset, work)
    for account, recs in records.items():
        by_source = {}
        for r in recs:
            if (r.get('kind') == 'increase' and r.get('asset') in ('BTC', 'ETH') and r.get('source_ratio')
                    and r.get('source_time_ms') is not None and r['source_time_ms'] < SEALED_MS):
                x = float(r['source_ratio'])
                if 0 < x < 1000:
                    leverage.append(x)
                    by_trader.setdefault(account, []).append(x)
                    by_source[r.get('source_id')] = float(r['collateral_usd'] or 0)
        try:
            episode_list, _ = account_episodes(account, recs, anchors[account])
        except (ValueError, ArithmeticError, KeyError):
            continue
        for e in episode_list:
            if e['start_ms'] >= SEALED_MS:
                continue
            collateral = by_source.get(e['items'][0].get('source_id'), 0)
            if collateral > 0:
                capital_over_collateral.append(e['capital'] / collateral)

q = (0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99)
leverage = np.array(leverage)
trader_median = np.array([np.median(v) for v in by_trader.values()])
ratio = np.array(capital_over_collateral)
print(json.dumps(dict(
    orders=len(leverage), traders=len(trader_median), episodes=len(ratio),
    order_leverage_quantiles=dict(zip(q, np.quantile(leverage, q).round(2).tolist())),
    trader_median_leverage_quantiles=dict(zip(q, np.quantile(trader_median, q).round(2).tolist())),
    share_of_orders_at_or_above={k: float((leverage >= k).mean()) for k in (2, 5, 10, 20, 30, 50)},
    declared_capital_over_gmx_collateral_quantiles=dict(zip(q, np.quantile(ratio, q).round(2).tolist()))), indent=1))
