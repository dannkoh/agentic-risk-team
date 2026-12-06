"""Verifier: does the state the gate scores (candidate_state at the kept tenth) equal the leg state the engine then holds?

Patches LiqReplay._apply_increase (in this process only) to record the leg (S, E, C) right after the engine applies an
order, and wraps the gate to record the candidate's (S, E, coll) at the tenth it kept. Arms G1 q0.22 and G2 q0.22.
python -B verify/check_state.py SHARD [SHARD ...]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import pickle
import sys

HERE = REPO_ROOT + '/experiments/liquidation_policy'
os.environ.setdefault('LIQ_FIXES', 'AB')
sys.path.insert(0, HERE)
import numpy as np            # noqa: E402
import policy_lib as pl       # noqa: E402
se = pl.se
TH = json.load(open(f'{HERE}/work/thresholds.json'))['thresholds']
orig = se.LiqReplay._apply_increase
LOG = []


def patched(self, r, k, t, f):
    orig(self, r, k, t, f)
    pred = getattr(self, '_pred', {}).pop(r['_item'], None)
    if pred is None or f <= 0:
        return
    info = self.recs[r['_item']]
    L = self.current_leg(info['leg_id'])
    if L is None:
        LOG.append(dict(missing=True))
        return
    LOG.append(dict(f=f, S=(pred[0], L['S']), E=(pred[1], L['E']), C=(pred[2], L['C']), exact=L['exact']))


se.LiqReplay._apply_increase = patched


def wrap(name, ei, cache, thr, pc):
    fn = {'g1': pc.scorers.g1, 'g2': pc.scorers.g2}[name]

    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        raw, key = cs
        s = cache.scores(name, fn, raw, key)
        ok = np.append(s <= thr, True)
        i = int(np.argmax(ok))
        keep = float(pl.GRID[i])
        if keep > 0:
            if not hasattr(replay, '_pred'):
                replay._pred = {}
            # E is not in raw; recover it from remaining = coll + side*S*(P/E-1) - fee_close
            replay._pred[r['_item']] = (float(raw['S'][i]), _entry(replay, r, k, raw, i), float(raw['coll'][i]))
        return keep
    return size


def _entry(replay, r, k, raw, i):
    info = replay.recs[r['_item']]
    side = int(r['side'])
    P = replay.opens[k, se.ASSETS[r['asset']]]
    fee = raw['fee_close_rate'][i] * raw['S'][i]
    remaining = raw['rem_S'][i] * raw['S'][i]
    pnl = remaining - raw['coll'][i] + fee
    return float(P / (1 + pnl / (side * raw['S'][i])))


def main(shards):
    pc = pl.pctx()
    c = pc.c
    res = {}
    for name in shards:
        eps = [e for e in pickle.load(open(f'{se.CF}/episodes/episodes-{name}.pkl', 'rb')) if e['start_ms'] >= pl.SPLIT]
        for e in eps:
            recs_rows = c.rows_for(e, name)
            recs = se.prepare_records(e, rows=recs_rows, c=c)
            ei = pl.EpisodeInfo(e, recs_rows, pc)
            cache = pl.ScoreCache()
            for g in ('g1', 'g2'):
                se.replay_episode(e, se.LiqPolicy(size=wrap(g, ei, cache, TH[g]['0.22'], pc)), recs=recs, c=c)
    rel = lambda a, b: abs(a - b) / max(abs(b), 1e-9)
    ok = [x for x in LOG if not x.get('missing')]
    out = dict(orders=len(LOG), missing=sum(1 for x in LOG if x.get('missing')),
               S_within_1e9=float(np.mean([rel(*x['S']) < 1e-9 for x in ok])),
               E_within_1e6=float(np.mean([rel(*x['E']) < 1e-6 for x in ok])),
               C_within_1e9=float(np.mean([rel(*x['C']) < 1e-9 for x in ok])),
               C_within_1e6=float(np.mean([rel(*x['C']) < 1e-6 for x in ok])),
               partial_orders=sum(1 for x in ok if x['f'] < 1),
               partial_C_within_1e9=float(np.mean([rel(*x['C']) < 1e-9 for x in ok if x['f'] < 1])),
               partial_S_within_1e9=float(np.mean([rel(*x['S']) < 1e-9 for x in ok if x['f'] < 1])),
               worst=sorted(ok, key=lambda x: -rel(*x['C']))[:3])
    print(json.dumps(out, indent=1, default=str))
    json.dump(out, open(f'{HERE}/verify/work/check_state.json', 'w'), indent=1, default=str)


if __name__ == '__main__':
    main(sys.argv[1:])
