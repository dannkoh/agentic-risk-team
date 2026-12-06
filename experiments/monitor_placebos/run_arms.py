"""Monitor placebos on the development period: does the CPPI monitor contain anything a trim-to-size rule does not?

Every arm keeps the stop and the lock (flatten at the first minute mark at or below 90% of the running peak, then
refuse every risk-increasing order until the episode's recorded end); arms differ only in the monitor, which at
each review returns the fraction of every leg to keep (it never adds). No arm has an order gate.

Arm names (parsed by `policy_for`):
  as_traded               no control at all (sanity baseline)
  stop                    stop + lock, no monitor
  const_q{q}              every review keeps fraction q of every leg (q < 1 is an action at every review)
  size_m{m}               every review keeps the largest tenth with gross x tenth <= m x declared capital
  cppi_g{g}_T{T}          closed-form CPPI monitor of analysis/cppi.py with gamma = g% and a review every
                          T minutes; T=120 is the briefing's monitor, T=5 is the event-triggered monitor (it checks
                          every 5 minutes and acts only when the full book's chance exceeds gamma)
  cushion_M{M}            (added control, not in the brief) every review keeps the largest tenth with
                          gross x tenth <= M x (equity - 90% of the running peak): CPPI's trigger without volatility
  ..._T{T}                 const_q / size_m / cushion_M arms with a review every T minutes instead of 120
  random_{key}_s{seed}    at each review, with probability rate trim to a random tenth drawn from a fixed
                          distribution; rate, distribution and review interval are read from match.json[key]

Output: one parquet per shard and phase in parts/<phase>/, one row per (episode, arm), plus parts/<phase>/meta
rows (one per episode) with the as-traded increase notional. Run with the project venv and -B; at most 2 workers.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse, glob, json, os, pickle, sys, time, zlib
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from scipy.special import ndtr

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import ASSETS, MINUTE, DRAWDOWN, Replay  # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy, GRID                           # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CF = DATA_ROOT + '/cf'
EPISODES = f'{CF}/episodes'
KLINES = [f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
FUNDING = f'{CF}/funding'
to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
# Same start as cppi.py (the EWMA warm-up starts here). The end is the development period's end: every development
# episode ends on or before 2025-01-01 00:00 (checked per episode below), so nothing from 2025 is read or used.
LOAD_START, LOAD_END = to_ms('2024-06-29'), to_ms('2025-01-01')
H = 120  # CPPI horizon in minutes, as in cppi.py, for every review cadence


class DevPrices(MinutePrices):
    """MinutePrices.__init__ line for line, except that funding settlements are read only inside [start, end)
    (the parent reads every year of funding and slices later). window() is inherited unchanged."""

    @classmethod
    def load(cls, klines, funding, start_ms, end_ms):
        obj = cls.__new__(cls)
        frames = []
        bounds = [pd.Timestamp(ms, unit='ms', tz='UTC') for ms in (start_ms, end_ms)]
        for path in klines:
            table = pq.read_table(path, columns=['open_time', 'open', 'close'],
                                  filters=[('open_time', '>=', bounds[0]), ('open_time', '<', bounds[1])])
            table = table.set_column(0, 'open_time', table.column('open_time').cast(pa.int64()))
            frames.append(table.to_pandas().sort_values('open_time').reset_index(drop=True))
        times = frames[0]['open_time'].to_numpy(np.int64)
        if not all(np.array_equal(times, f['open_time'].to_numpy(np.int64)) for f in frames):
            raise ValueError('BTC and ETH minutes differ')
        if (np.diff(times) != MINUTE).any():
            raise ValueError('minute candles are not contiguous')
        obj.first_ms = int(times[0])
        obj.last_ms = int(times[-1])
        obj.opens = np.column_stack([f['open'].to_numpy(np.float64) for f in frames])
        obj.closes = np.column_stack([f['close'].to_numpy(np.float64) for f in frames])
        dataset = ds.dataset(funding, format='parquet', partitioning='hive')
        when = (ds.field('settlement_time_ms') >= start_ms) & (ds.field('settlement_time_ms') < end_ms)
        rates = dataset.to_table(columns=['symbol', 'settlement_time_ms', 'funding_rate_raw'], filter=when).to_pandas()
        rates = rates[rates['symbol'].isin(['BTCUSDT', 'ETHUSDT'])].drop_duplicates(['symbol', 'settlement_time_ms'])
        rates = rates.sort_values('settlement_time_ms')
        obj.funding_ms = (rates['settlement_time_ms'].to_numpy(np.int64) // MINUTE) * MINUTE
        obj.funding = [dict(time_ms=int(t), asset=s.removesuffix('USDT'), rate=str(r)) for t, s, r in
                       zip(obj.funding_ms, rates['symbol'], rates['funding_rate_raw'])]
        return obj


_P = _COV = None
_MATCH = {}


def _load(match_path):
    """Worker initializer: prices once, the EWMA covariance of cppi.py, and the random-trim specifications."""
    global _P, _COV, _MATCH
    _P = DevPrices.load(KLINES, FUNDING, LOAD_START, LOAD_END)
    r = np.vstack([np.zeros((1, 2)), np.diff(np.log(_P.closes), axis=0)])
    f = pd.DataFrame(dict(bb=r[:, 0] ** 2, ee=r[:, 1] ** 2, be=r[:, 0] * r[:, 1])).ewm(halflife=60, adjust=False).mean()
    _COV = f.to_numpy()
    if match_path and os.path.exists(match_path):
        _MATCH = json.load(open(match_path))


# ---------- the CPPI closed form, copied from analysis/cppi.py ----------

def chance(books, cushion, t):
    g = max(0, (t - _P.first_ms) // MINUTE - 1)
    bb, ee, be = _COV[g]
    var = books[:, 0] ** 2 * bb + books[:, 1] ** 2 * ee + 2 * books[:, 0] * books[:, 1] * be
    sd = np.sqrt(np.maximum(var, 1e-30) * H)
    p = np.where(cushion > 0, 2 * ndtr(-cushion / sd), 1.0)
    p[np.abs(books).sum(axis=1) == 0] = 0.0
    return p


def largest(ok):
    ok = np.array(ok, bool); ok[-1] = True
    return float(GRID[np.argmax(ok)])


def cppi_monitor(gamma):
    def review(replay, k, t):
        prices = replay.opens[k]
        equity = replay._value(prices)[0]
        books = GRID[:, None] * (replay.quantity * prices)[None, :]
        cushion = np.full(len(GRID), equity - (1 - DRAWDOWN) * max(replay.peak, equity))
        return largest(chance(books, cushion, t) <= gamma)
    return review


# ---------- the placebo monitors ----------

def constant_trim(q):
    return lambda replay, k, t: q


def size_only(m):
    def review(replay, k, t):
        gross = replay._value(replay.opens[k])[1]
        return largest(GRID * gross <= m * replay.capital * (1 + 1e-12))
    return review


def cushion_multiple(M):
    """Vol-free CPPI (an added control): keep the largest tenth with gross x tenth <= M x remaining cushion, where the
    cushion is equity minus 90% of the running peak. Same proximity-to-the-line trigger as the closed form, no volatility."""
    def review(replay, k, t):
        equity, gross = replay._value(replay.opens[k])
        cushion = max(equity - (1 - DRAWDOWN) * max(replay.peak, equity), 0.0)
        return largest(GRID * gross <= M * cushion)
    return review


def random_trim(rate, values, probabilities, rng):
    def review(replay, k, t):
        return float(rng.choice(values, p=probabilities)) if rng.random() < rate else 1.0
    return review


# ---------- the replay with the monitor's actions counted ----------

class Counted(Replay):
    """Replay plus counts of acted reviews (kept fraction < 1), the kept tenths they chose, and the gross they acted on."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.acted = 0
        self.acted_keep = np.zeros(10, np.int64)   # kept fraction binned to tenths 0.0, 0.1, ..., 0.9 (floor)
        self.acted_gross = 0.0                     # gross notional at the acted reviews, before the trim
        self.first_act_ms = None
        self.stop_gross = 0.0                      # gross notional the stop flattened (0 if it never fired)

    def _flatten(self, prices, time_ms):
        self.stop_gross = self._value(prices)[1]   # recorded only; the parent does the flatten unchanged
        super()._flatten(prices, time_ms)


def counted(review):
    def f(replay, k, t):
        keep = float(review(replay, k, t))
        if keep < 1:
            replay.acted += 1
            replay.acted_keep[min(int(np.floor(keep * 10 + 1e-9)), 9)] += 1   # tenth bin (floor) of the kept fraction
            replay.acted_gross += replay._value(replay.opens[k])[1]
            if replay.first_act_ms is None:
                replay.first_act_ms = t
        return keep
    return f


def policy_for(name, episode):
    if name == 'as_traded':
        return None
    if name == 'stop':
        return Policy()
    minutes = 120
    if name.startswith(('const_q', 'size_m', 'cushion_M')) and '_T' in name:   # e.g. size_m1_T5: another cadence
        name, T = name.split('_T')
        minutes = int(T)
    if name.startswith('const_q'):
        review = constant_trim(float(name[7:]))
    elif name.startswith('size_m'):
        review = size_only(float(name[6:]))
    elif name.startswith('cushion_M'):
        review = cushion_multiple(float(name[9:]))
    elif name.startswith('cppi_g'):
        g, T = name[6:].split('_T')
        review, minutes = cppi_monitor(float(g) / 100), int(T)
    elif name.startswith('random_'):
        key, seed = name[7:].rsplit('_s', 1)
        spec = _MATCH[key]
        rng = np.random.default_rng([int(seed), zlib.crc32(episode['account'].encode()), episode['episode'],
                                     zlib.crc32(key.encode())])
        review = random_trim(spec['rate'], np.array(spec['values']), np.array(spec['probabilities']), rng)
        minutes = int(spec.get('minutes', 120))
    else:
        raise ValueError(name)
    policy = Policy(review=counted(review))
    policy.review_minutes = minutes
    return policy


def _shard(args):
    path, arms, out_dir = args
    started = time.time()
    rows, meta = [], []
    for e in pickle.load(open(path, 'rb')):
        assert LOAD_START + 2 * 86_400_000 <= e['start_ms'] and e['end_ms'] <= LOAD_END, (e['account'], e['end_ms'])
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        assert len(opens) == (e['end_ms'] - e['start_ms']) // MINUTE
        inc = [r for r in e['items'] if r['kind'] == 'increase' and r['fill_eligible']]
        meta.append(dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'],
                         capital=e['capital'], inc_orders=len(inc), inc_notional=sum(float(r['notional']) for r in inc)))
        for name in arms:
            rp = Counted(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE)
            rp.run(e['items'], funding, policy=policy_for(name, e))
            s = rp.summary()
            row = dict(account=e['account'], episode=e['episode'], arm=name, capital=e['capital'],
                       reached=s['first_breach_ms'] is not None, first_breach_ms=s['first_breach_ms'],
                       stopped=s['stopped_ms'] is not None, forced=s['forced_exit_ms'] is not None,
                       max_drawdown=s['max_drawdown'], ret=s['final_equity'] / e['capital'] - 1,
                       exposure=s['exposure'], increases=s['increase_orders'], filled=s['filled_increases'],
                       cut_orders=s['cut_orders'], cut_notional=s['cut_notional'], monitor_cut=s['monitor_cut'],
                       reviews=s['reviews'], acted=rp.acted, acted_gross=rp.acted_gross,
                       first_act_ms=rp.first_act_ms, stop_gross=rp.stop_gross,
                       liquidations=s['liquidations'], rejections=s['rejections'])
            for j in range(10):
                row[f'k{j}'] = int(rp.acted_keep[j])
            rows.append(row)
    shard = os.path.basename(path).split('-')[1].split('.')[0]
    pd.DataFrame(rows).to_parquet(f'{out_dir}/shard-{shard}.parquet')
    pd.DataFrame(meta).to_parquet(f'{out_dir}/meta-{shard}.parquet')
    return shard, len(meta), round(time.time() - started, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--phase', required=True)
    ap.add_argument('--arms', required=True, help='comma-separated arm names')
    ap.add_argument('--limit', type=int, default=None, help='first N shards only (smoke test)')
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--match', default=os.path.join(HERE, 'match.json'))
    a = ap.parse_args()
    assert a.workers <= 2
    arms = a.arms.split(',')
    out_dir = os.path.join(HERE, 'parts', a.phase)
    os.makedirs(out_dir, exist_ok=True)
    json.dump(dict(arms=arms, limit=a.limit), open(os.path.join(out_dir, 'arms.json'), 'w'))
    paths = sorted(glob.glob(EPISODES + '/episodes-*.pkl'))[:a.limit]
    todo = [p for p in paths if not os.path.exists(f"{out_dir}/shard-{os.path.basename(p).split('-')[1].split('.')[0]}.parquet")]
    print(f'{a.phase}: {len(arms)} arms, {len(todo)}/{len(paths)} shards to do', flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(a.workers, initializer=_load, initargs=(a.match,)) as pool:
        futures = [pool.submit(_shard, (p, arms, out_dir)) for p in todo]
        for i, f in enumerate(as_completed(futures)):
            shard, n, sec = f.result()
            print(f'  shard {shard}: {n} episodes in {sec}s  [{i + 1}/{len(todo)}, {time.time() - t0:.0f}s elapsed]', flush=True)
    print(f'{a.phase}: done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
