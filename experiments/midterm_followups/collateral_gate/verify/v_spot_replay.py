"""Verifier: local (macOS) re-replay of ONE small shard for a few collateral-gate arms with the verifier's own gate closure
(scores: y_half HGB; refitted GC from work/gc_model.pkl; G1 prob x max(coll, 0)), thresholds read from work/thresholds_*.json,
compared row for row with the cluster's work/arms_cgate_*-SHARD.parquet. python -B v_spot_replay.py SHARD"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json, os, pickle, sys, time
os.environ['LIQ_FIXES'] = 'AB'
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/experiments/liquidation_policy')
import policy_lib as pl
se = pl.se
HERE = os.path.dirname(os.path.abspath(__file__)); CG = os.path.dirname(HERE)
SH = sys.argv[1]
TH = {}
for f in ('thresholds_he.json', 'thresholds_gc.json'):
    TH.update(json.load(open(f'{CG}/work/{f}'))['thresholds'])
pc = pl.pctx(); c = pc.c
half = pc.hm.bundle['models'][('y_half', 'A+S+T', 'hgb')]
g1m = pc.hm.bundle['models'][('y24', 'A+S+T', 'hgb')]
gcm = pickle.load(open(f'{CG}/work/gc_model.pkl', 'rb'))['model']
def score(fam, raw):
    X = pl.fast_transform(raw)
    if fam == 'gh': return half.predict_proba(X)[:, 1]
    if fam == 'gc': return gcm.predict_proba(X)[:, 1]
    return g1m.predict_proba(X)[:, 1] * np.maximum(np.asarray(raw['coll'], float), 0.0)
def mygate(fam, thr, ei):
    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None: return 1.0
        s = score(fam, cs[0])
        for f, ok in zip(pl.TENTHS, s <= thr):
            if ok: return float(f)
        return 0.0
    return size
ARMS = [('gh', '0.1'), ('gh', '0.45'), ('gc', '0.1'), ('gc', '0.45'), ('ge', '0.1'), ('ge', '0.3')]
path = f'{se.CF}/episodes/episodes-{SH}.pkl'
eps = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
t0 = time.time(); rows = []
for e in eps:
    rr = c.rows_for(e, SH); recs = se.prepare_records(e, rows=rr, c=c); ei = pl.EpisodeInfo(e, rr, pc)
    for fam, q in ARMS:
        s = se.replay_episode(e, se.LiqPolicy(size=mygate(fam, TH[fam][q], ei)), recs=recs, c=c)
        rows.append(dict(account=e['account'], episode=e['episode'], arm=f'{fam}_q{q}', **{k: v for k, v in s.items() if k != 'legs'}))
mine = pd.DataFrame(rows)
cl = pd.concat([pd.read_parquet(f'{CG}/work/arms_cgate_ghge-{SH}.parquet'), pd.read_parquet(f'{CG}/work/arms_cgate_gc-{SH}.parquet')])
out = dict(shard=SH, episodes=len(eps), secs=round(time.time() - t0, 1), fixes=str(se.FIXES), arms={})
for arm, g in mine.groupby('arm'):
    a = g.set_index(['account', 'episode']); b = cl[cl.arm == arm].set_index(['account', 'episode']).reindex(a.index)
    num = [k for k in ('destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'increase_orders', 'exposure', 'ledger_net') if k in a]
    out['arms'][arm] = dict(found=int(b.destroyed.notna().sum()), maxabs={k: float(np.nanmax(np.abs(a[k].astype(float) - b[k].astype(float)))) for k in num},
                            cut_orders_total=float(a.cut_orders.sum()))
json.dump(out, open(f'{HERE}/v_spot_replay_{SH}.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
