"""Tables the DeepSeek seats may query: development period (H2 2024) only, traders as integer ids."""
import glob, json, pickle, sys
import numpy as np, pandas as pd
S, P = sys.argv[1], sys.argv[2]
meta = []
for p in sorted(glob.glob(f'{S}/cf/episodes/episodes-*.pkl')):
    for e in pickle.load(open(p, 'rb')):
        inc = [r for r in e['items'] if r.get('kind') == 'increase' and r.get('fill_eligible')]
        lev = [float(r['source_ratio']) for r in inc if r.get('source_ratio') and 0 < float(r['source_ratio']) < 1000]
        coll = sum(float(r['collateral_usd'] or 0) for r in inc[:1])
        types = [r.get('source_order_type') for r in e['items'] if r.get('kind') != 'increase']
        meta.append(dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'],
                         capital=e['capital'], protocol=e['items'][0].get('protocol'),
                         first_order=float(inc[0]['notional']) if inc else np.nan, first_collateral=coll,
                         median_order_leverage=float(np.median(lev)) if lev else np.nan,
                         stop_loss_closes=sum(t == 6 for t in types), limit_closes=sum(t == 5 for t in types),
                         market_closes=sum(t == 4 for t in types), gmx_liquidations=sum(r.get('kind') == 'source_liquidation' for r in e['items'])))
meta = pd.DataFrame(meta)
ids = {a: i for i, a in enumerate(sorted(meta.account.unique()))}
pol = pd.concat([pd.read_parquet(f'{S}/verify/{f}.parquet') for f in ('behaviour', 'frontier', 'cppi')], ignore_index=True)
pol = pol.drop_duplicates(['account', 'episode', 'policy'])
base = pol[pol.policy == 'as_traded'][['account', 'episode', 'reached', 'max_drawdown', 'ret', 'loss_usd', 'decisions', 'exposure', 'forced', 'liquidations']]
ep = meta.merge(base, on=['account', 'episode']).sort_values(['account', 'start_ms'])
g = ep.groupby('account')
ep['prev_reached'] = g.reached.shift(); ep['prev_ret'] = g.ret.shift()
ep['capital_vs_prev'] = ep.capital / g.capital.shift()
ep['gap_hours'] = (ep.start_ms - g.end_ms.shift()) / 3.6e6
ep['duration_hours'] = (ep.end_ms - ep.start_ms) / 3.6e6
ep['first_order_vs_capital'] = ep.first_order / ep.capital
ep['capital_vs_first_collateral'] = ep.capital / ep.first_collateral.replace(0, np.nan)
ep['prior_episodes'] = ep.episode
n = ep.groupby('account').size()
ep['w'] = np.minimum(1.0, 10 / ep.account.map(n))
ep['start_date'] = pd.to_datetime(ep.start_ms, unit='ms').dt.date.astype(str)
ep['trader'] = ep.account.map(ids)
ep.drop(columns=['account', 'start_ms', 'end_ms']).to_parquet(f'{P}/tables/dev_episodes.parquet')
pol['trader'] = pol.account.map(ids)
pol['w'] = np.minimum(1.0, 10 / pol.account.map(n))
pol.drop(columns=['account']).to_parquet(f'{P}/tables/dev_policies.parquet')
adds = pd.read_parquet(f'{S}/cf/out/orders.parquet')
adds['trader'] = adds.account.map(ids)
adds.drop(columns=[c for c in ('account', 'time_ms', 'index') if c in adds]).to_parquet(f'{P}/tables/dev_adds.parquet')
ladder = pd.DataFrame(json.load(open(f'{S}/results/summary.json'))['rungs'])
ladder.to_parquet(f'{P}/tables/system_ladder.parquet')
for name in ('dev_episodes', 'dev_policies', 'dev_adds', 'system_ladder'):
    t = pd.read_parquet(f'{P}/tables/{name}.parquet'); print(name, t.shape, list(t.columns))
