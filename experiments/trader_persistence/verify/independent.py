"""Verifier's independent recomputation (does not import the builder's code).

1. Re-reads the episode pickles with its own parser (first fill-eligible increase by decision time, leg_id rather
   than slot, own decision count), joins to dev_episodes.parquet by account rank, and checks the builder's panel.
2. Sanity baselines straight from dev_policies.parquet.
3. P1: weighted geometric mean of next/prev first-order collateral after a previous return < -30%, and prev/prev2.
4. P2: Mantel-Haenszel risk difference (own implementation via pandas groupby) for bad -> GMX liquidation,
   bad -> reach and liq -> liq on single-decision episodes, with own trader-bootstrap.
Usage: python -B verify/independent.py OUT_DIR
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

C = DATA_ROOT + '/cf'
T = DATA_ROOT + '/deepseek/tables'
OUT = sys.argv[1]


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def parse(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        inc = sorted([r for r in e['items'] if r['kind'] == 'increase' and r['fill_eligible']],
                     key=lambda r: r['decision_time_ms'])
        f = inc[0]
        t0 = f['decision_time_ms']
        fd = [r for r in inc if r['decision_time_ms'] == t0]
        legs = {}
        carried = False
        for r in e['items']:
            if r['leg_id'] not in legs:
                legs[r['leg_id']] = fl(r['pre_size_raw']) / 1e30
                if legs[r['leg_id']] > 10:
                    carried = True
        rows.append(dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], asset=f['asset'],
                         side=int(f['side']), coll=fl(f.get('collateral_usd')), lev=fl(f.get('source_ratio')),
                         notional=fl(f['notional']), pre=fl(f['pre_size_raw']) / 1e30,
                         ndec=len({r['decision_time_ms'] for r in inc}), npairs=len({(r['asset'], r['side']) for r in fd}),
                         liq=any(r['kind'] == 'source_liquidation' for r in e['items']), carried=carried))
    return rows


def cap(tr):
    s = pd.Series(np.asarray(tr))
    return np.minimum(1.0, 10.0 / s.map(s.value_counts()).to_numpy())


def boot_w(tr, draws=200, seed=99):
    u, code = np.unique(np.asarray(tr), return_inverse=True)
    rng = np.random.default_rng(seed)
    for _ in range(draws):
        yield np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))[code]


def mh_rd(df, w):
    df = df.assign(w=w)
    df = df[df.w > 0]
    g = df.groupby(['cell', 'x'])
    n = g.w.sum().unstack(fill_value=0)
    a = (df.w * df.y).groupby([df.cell, df.x]).sum().unstack(fill_value=0)
    n = n[(n[0] > 0) & (n[1] > 0)]
    a = a.loc[n.index]
    h = n[0] * n[1] / (n[0] + n[1])
    return float((h * (a[1] / n[1] - a[0] / n[0])).sum() / h.sum())


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{C}/episodes/episodes-*.pkl'))
    rows = []
    with ProcessPoolExecutor(2) as pool:
        for r in pool.map(parse, paths):
            rows += r
    s = pd.DataFrame(rows)
    ids = {a: i for i, a in enumerate(sorted(s.account.unique()))}
    s['trader'] = s.account.map(ids)
    ep = pd.read_parquet(f'{T}/dev_episodes.parquet')
    d = s.merge(ep, on=['trader', 'episode'], validate='1:1', suffixes=('', '_t'))
    out = {'rows': len(d), 'coll_match': float(np.nanmax(np.abs(d.coll / d.first_collateral - 1))),
           'notional_match': float(np.nanmax(np.abs(d.notional / d.first_order - 1))),
           'ndec_mismatch': int((d.ndec != d.decisions).sum()), 'liq_mismatch': int((d.liq != (d.gmx_liquidations > 0)).sum()),
           'carried_in_episodes': int(d.carried.sum())}
    d.to_parquet(f'{OUT}/independent_episodes.parquet')

    # ---- 2. sanity from dev_policies ----
    pol = pd.read_parquet(f'{T}/dev_policies.parquet')
    for p in ('as_traded', 'stop'):
        f = pol[pol.policy == p]
        w = cap(f.trader)
        dd = f.max_drawdown.to_numpy()
        o = np.argsort(dd)
        cw = np.cumsum(w[o]) / w.sum()
        out[f'sanity_{p}'] = dict(reached=float(np.average(f.reached, weights=w)),
                                  depth=float(np.average(np.clip(dd - 0.1, 0, None), weights=w)),
                                  p99=float(dd[o][np.searchsorted(cw, 0.99)]),
                                  orders_cut=float(f.cut_orders.sum() / pol[pol.policy == 'as_traded'].increases.sum()))

    # ---- 3. P1 ----
    d = d.sort_values(['trader', 'episode']).reset_index(drop=True)
    g = d.groupby('trader')
    for c in ('coll', 'ret', 'episode'):
        d[f'p_{c}'] = g[c].shift(1)
        d[f'pp_{c}'] = g[c].shift(2)
    pr = d[d.p_episode.notna() & (d.episode - d.p_episode == 1)].copy()
    pr['lr'] = np.log(pr.coll / pr.p_coll)
    pr['w'] = cap(pr.trader)
    sel = pr[pr.p_ret < -0.30]
    pt = np.exp(np.average(sel.lr, weights=sel.w))
    # bootstrap over traders of the whole pair set (weights recomputed? no: fixed cap weights, as the builder)
    u, code = np.unique(pr.trader, return_inverse=True)
    rng = np.random.default_rng(1)
    m = (pr.p_ret < -0.30).to_numpy()
    bs = []
    for _ in range(200):
        k = np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))[code] * pr.w.to_numpy()
        bs.append(np.exp(np.average(pr.lr.to_numpy()[m], weights=k[m])) if k[m].sum() > 0 else np.nan)
    out['p1_next_prev_coll_lt30'] = (len(sel), pt, *np.nanpercentile(bs, [2.5, 97.5]))
    tri = d[d.p_episode.notna() & d.pp_episode.notna() & (d.episode - d.p_episode == 1)].copy()
    tri['lr'] = np.log(tri.p_coll / tri.pp_coll)
    tri['w'] = cap(tri.trader)
    t3 = tri[tri.p_ret < -0.30]
    out['p1_prev_prev2_coll_lt30'] = (len(t3), float(np.exp(np.average(t3.lr, weights=t3.w))))

    # ---- 4. P2 ----
    d['p_reached'] = g.reached.shift(1)
    d['p_liq'] = g.liq.shift(1)
    d['date'] = pd.to_datetime(d.start_ms, unit='ms', utc=True).dt.strftime('%Y-%m-%d')
    b = d[(d.ndec == 1) & (d.npairs == 1) & (d.pre <= 10) & d.p_episode.notna()].copy().reset_index(drop=True)
    b['lq'] = pd.qcut(b.lev.rank(method='first'), 5, labels=False)
    b['cq'] = pd.qcut(b.coll.rank(method='first'), 5, labels=False)
    b['cell'] = pd.factorize(b.asset + b.side.astype(str) + b.date + b.lq.astype(str) + b.cq.astype(str))[0]
    b['bad'] = (b.p_reached.astype(bool) | b.p_liq.astype(bool)).astype(int)
    b['liqprev'] = b.p_liq.astype(bool).astype(int)
    out['p2_sample'] = (len(b), int(b.trader.nunique()), int(b.carried.sum()))
    w = cap(b.trader)
    for ex, oc in (('bad', 'liq'), ('bad', 'reached'), ('liqprev', 'liq')):
        f = pd.DataFrame(dict(cell=b.cell, x=b[ex], y=b[oc].astype(float)))
        pt = mh_rd(f, w)
        bs = [mh_rd(f, w * k) for k in boot_w(b.trader)]
        out[f'p2_{ex}_{oc}'] = (pt, *np.percentile(bs, [2.5, 97.5]))
    for k, v in out.items():
        print(k, v)
    pd.Series({k: str(v) for k, v in out.items()}).to_csv(f'{OUT}/independent.csv')
