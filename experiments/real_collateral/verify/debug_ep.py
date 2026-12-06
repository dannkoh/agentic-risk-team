import pickle, glob, sys, json
import pandas as pd, numpy as np
sys.path.insert(0, 'verify')
import indep
indep._load()
acct, epn, shard = sys.argv[1], int(sys.argv[2]), sys.argv[3]
E = pickle.load(open(f'{indep.CF}/episodes/episodes-{shard}.pkl', 'rb'))
e = [x for x in E if x['account'] == acct and x['episode'] == epn][0]
legs = pd.read_parquet(f'work/legs-{shard}.parquet'); legs = legs[(legs.account == acct) & (legs.episode == epn)]
recs = pd.read_parquet(f'work/records-{shard}.parquet'); recs = recs[(recs.account == acct) & (recs.episode == epn)]
mine = {}
for i, r in enumerate(e['items']):
    if not r['fill_eligible']: continue
    x = indep.record(r)
    mine.setdefault(x['leg'], []).append((i, x))
for lid, rs in mine.items():
    loss = sum(x['charges'] - x['pnl'] + x['liq_lost'] for _, x in rs)
    b = legs[legs.leg_id == lid]
    print('LEG', lid[-12:], rs[0][1]['proto'], 'n', len(rs), 'mine loss', round(loss, 2), 'builder in/out/destroyed', b[['in_usd', 'out_main', 'destroyed', 'topup_usd', 'withdraw_usd', 'closed']].round(2).to_dict('records'))
    if abs(max(loss, 0) - float(b.destroyed.iloc[0] if len(b) else 0)) > 100:
        rr = recs[recs.leg_id == lid].set_index('item')
        for i, x in rs:
            q = rr.loc[i]
            print('   ', i, x['kind'], 'S', round(x['S'], 1), 'charges', round(x['charges'], 2), 'pnl', round(x['pnl'], 2), 'dep', round(x['deposit'], 2), 'coll', round(x['coll'], 2),
                  '| b: win', round(q.wallet_in, 2), 'proceeds', round(q.proceeds_if_liq_returns, 2), 'pre', round(q.pre_coll, 2), 'post', round(q.post_coll, 2), 'fees', round(q.fees, 2), 'base', round(q.base_pnl, 2), 'imp', round(q.impact, 2), 'pnlusd', round(q.pnl_usd, 2))
