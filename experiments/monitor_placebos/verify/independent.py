"""Verifier: an independent implementation of the monitors (own price loader, own EWMA by recursion, own CPPI chance,
own size cap, own random trim with a different RNG) on the engine scripts/pretrade/fast_replay.Replay (unchanged), on the
same 12 shards as verify/rerun.py. Writes verify/independent/shard-*.parquet. At most 2 workers. Development data only."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, os, pickle, sys, time, zlib
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np, pandas as pd
from scipy.signal import lfilter
from scipy.stats import norm
sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.fast_replay import Replay, MINUTE   # noqa: E402
from pretrade.accounts import EXCHANGE            # noqa: E402
from pretrade.system import Policy                # noqa: E402

CF = DATA_ROOT + '/cf'
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T0 = int(pd.Timestamp('2024-06-29', tz='UTC').value // 10**6)
T1 = int(pd.Timestamp('2025-01-01', tz='UTC').value // 10**6)
SHARDS = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))[::9][:12]
TENTHS = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1]
G = {}


def init():
    kl = []
    lo, hi = pd.Timestamp(T0, unit='ms', tz='UTC'), pd.Timestamp(T1, unit='ms', tz='UTC')
    for s in ('BTC', 'ETH'):
        d = pd.read_parquet(f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'close'],
                            filters=[('open_time', '>=', lo), ('open_time', '<', hi)])
        d = d.assign(ms=d['open_time'].astype('datetime64[ms, UTC]').astype('int64')).sort_values('ms')
        assert d.ms.min() >= T0 and d.ms.max() < T1
        kl.append(d)
    assert np.array_equal(kl[0].ms.to_numpy(), kl[1].ms.to_numpy()) and (np.diff(kl[0].ms.to_numpy()) == MINUTE).all()
    G['first'] = int(kl[0].ms.iloc[0])
    G['opens'] = np.column_stack([k.open.to_numpy(float) for k in kl])
    G['closes'] = np.column_stack([k.close.to_numpy(float) for k in kl])
    import pyarrow.dataset as ds
    f = ds.dataset(f'{CF}/funding', format='parquet', partitioning='hive').to_table(
        columns=['symbol', 'settlement_time_ms', 'funding_rate_raw'],
        filter=(ds.field('settlement_time_ms') >= T0) & (ds.field('settlement_time_ms') < T1)).to_pandas()
    f['symbol'] = f['symbol'].astype(str)
    f = f[f.symbol.isin(['BTCUSDT', 'ETHUSDT'])].drop_duplicates(['symbol', 'settlement_time_ms']).sort_values(['settlement_time_ms', 'symbol'])
    G['fms'] = (f.settlement_time_ms.to_numpy(np.int64) // MINUTE) * MINUTE
    G['fund'] = [dict(time_ms=int(t), asset=s[:3], rate=str(r)) for t, s, r in zip(G['fms'], f.symbol, f.funding_rate_raw)]
    lr = np.vstack([np.zeros((1, 2)), np.diff(np.log(G['closes']), axis=0)])
    a = 1 - np.exp(-np.log(2) / 60)
    cov = []
    for x in (lr[:, 0] ** 2, lr[:, 1] ** 2, lr[:, 0] * lr[:, 1]):
        y, _ = lfilter([a], [1, -(1 - a)], x, zi=[(1 - a) * x[0]])
        cov.append(y)
    G['cov'] = np.column_stack(cov)


def window(s, e):
    i0, i1 = (s - G['first']) // MINUTE, (e - G['first']) // MINUTE
    prior = G['closes'][i0 - 1]
    lo, hi = np.searchsorted(G['fms'], s), np.searchsorted(G['fms'], e)
    return G['opens'][i0:i1], G['closes'][i0:i1], prior, G['fund'][lo:hi]


def my_cppi(gamma):
    def review(rp, k, t):
        px = rp.opens[k]
        b = rp.quantity * px
        eq = rp.cash - rp.entry_cost + px @ rp.quantity
        c = eq - 0.9 * max(rp.peak, eq)
        bb, ee, be = G['cov'][(t - G['first']) // MINUTE - 1]       # EWMA through the bar that closes at t
        sd1 = np.sqrt(max(b[0] ** 2 * bb + b[1] ** 2 * ee + 2 * b[0] * b[1] * be, 1e-30) * 120)
        for keep in TENTHS:
            if (c > 0 and 2 * norm.sf(c / (keep * sd1)) <= gamma):
                return keep
        return 0.0
    return review


def my_size(m):
    def review(rp, k, t):
        gross = rp.opens[k] @ (rp.long + rp.short)
        for keep in TENTHS:
            if keep * gross <= m * rp.capital * (1 + 1e-12):
                return keep
        return 0.0
    return review


def my_random(rate, probs, seed, acct, ep):
    rs = np.random.RandomState((seed * 1_000_003 + zlib.crc32(f'{acct}|{ep}'.encode())) % 2**32)
    cdf = np.cumsum(probs)
    def review(rp, k, t):
        if rs.uniform() < rate:
            return float(min(np.searchsorted(cdf, rs.uniform() * cdf[-1], side='right'), 9)) / 10
        return 1.0
    return review


import json
MATCH = json.load(open(f'{HERE}/match.json'))['g5x1']


def arms(e):
    yield 'stop', Policy(), 120
    yield 'cppi_g5_T120', Policy(review=my_cppi(0.05)), 120
    yield 'cppi_g5_T5', Policy(review=my_cppi(0.05)), 5
    yield 'cppi_g5_T1124', Policy(review=my_cppi(0.05)), 1124
    yield 'size_m1', Policy(review=my_size(1.0)), 120
    for s in range(10):
        yield f'myrandom_s{s}', Policy(review=my_random(MATCH['rate'], np.array(MATCH['probabilities']), s, e['account'], e['episode'])), 120


def shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        o, c, p, f = window(e['start_ms'], e['end_ms'])
        assert len(o) == (e['end_ms'] - e['start_ms']) // MINUTE
        for name, pol, T in arms(e):
            pol.review_minutes = T
            rp = Replay(o, c, p, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], f, policy=pol)
            s = rp.summary()
            rows.append(dict(account=e['account'], episode=e['episode'], arm=name, reached=s['first_breach_ms'] is not None,
                             max_drawdown=s['max_drawdown'], monitor_cut=s['monitor_cut'], reviews=s['reviews'],
                             exposure=s['exposure'], ret=s['final_equity'] / e['capital'] - 1, cut_orders=s['cut_orders']))
    tag = os.path.basename(path).split('-')[1].split('.')[0]
    pd.DataFrame(rows).to_parquet(f'{HERE}/verify/independent/shard-{tag}.parquet')
    return tag, len(rows)


if __name__ == '__main__':
    os.makedirs(f'{HERE}/verify/independent', exist_ok=True)
    t0 = time.time()
    with ProcessPoolExecutor(2, initializer=init) as pool:
        for fu in as_completed([pool.submit(shard, p) for p in SHARDS]):
            print(fu.result(), round(time.time() - t0), flush=True)
