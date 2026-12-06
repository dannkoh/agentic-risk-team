"""Replay every development episode under every arm of the lock/restart and review-cadence experiment.

Usage: python -B run_arms.py OUT_DIR [--limit N] [--workers 2]
Writes OUT_DIR/arms-<shard>.parquet (one row per episode and arm) and OUT_DIR/time-<shard>.json.
Shards already written are skipped, so the command can be resumed.

Arms (all on engine.Tracked; gamma = 5% for every CPPI arm):
  as_traded                     no control (full per-minute record, the pairing reference)
  lock / restart / cooloff_60 / cooloff_1440      the stop variants of part (a)
  cppi_gate                     stop+lock + CPPI gate, H = 120, no monitor
  cppi_gm_d{D}, cppi_mon_d{D}   stop+lock + CPPI gate+monitor / monitor only, review every D minutes, H = 120
  cppi_gm_d{D}_h{D}, cppi_mon_d{D}_h{D}   the same with the horizon matched to the review interval (H = D)
  cppi_gm_d120_restart, cppi_mon_d120_restart     the reported CPPI rungs with RESTART instead of the lock
Validation arms on the unmodified pretrade.fast_replay.Replay (summary fields only):
  base_as_traded, base_lock, base_cppi_gm_d120 (cppi.py's monitor without the fast path)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse
import glob
import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, REPO_ROOT + '/scripts')
import engine                                                      # noqa: E402
from engine import Tracked, cppi_gate, cppi_monitor, chance, largest  # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.fast_replay import MINUTE, DRAWDOWN, Replay          # noqa: E402
from pretrade.system import Policy, GRID                           # noqa: E402

CF = DATA_ROOT + '/cf'
EPISODES = f'{CF}/episodes'
KLINES = [f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
FUNDING = f'{CF}/funding_2024'          # copy of the year=2024 partitions only: no 2025+ file is opened
to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)  # noqa: E731
START, END = to_ms('2024-06-29'), to_ms('2025-01-01')
GAMMA = 0.05
DELTAS = (5, 15, 30, 60, 120, 240)
TWINS = ('lock', 'cppi_gm_d120', 'cppi_gm_d5', 'cppi_mon_d15_h15', 'cppi_gate')     # tracked arms compared field by field with base_lock / base_cppi_gm_d120
KEYS = ('fill_eligible', 'decision_time_ms', 'leg_id', 'asset', 'side', 'kind', 'notional',
        'fraction_numerator_raw', 'fraction_denominator_raw', 'full_close', 'source_id')


def policy(size=None, review=None, minutes=120):
    p = Policy(stop=True, size=size, review=review)
    p.review_minutes = minutes
    return p


def cppi_monitor_plain(gamma, H):
    """cppi.py's monitor exactly (no fast path), for validation."""
    def review(replay, k, t):
        prices_k = replay.opens[k]
        equity = replay._value(prices_k)[0]
        books = GRID[:, None] * (replay.quantity * prices_k)[None, :]
        cushion = np.full(len(GRID), equity - (1 - DRAWDOWN) * max(replay.peak, equity))
        return largest(chance(books, cushion, t, H) <= gamma)
    return review


def arms():
    """(name, cooloff, policy) of every tracked arm after as_traded."""
    out = [('lock', None, policy()), ('restart', 0, policy()), ('cooloff_60', 60, policy()),
           ('cooloff_1440', 1440, policy()), ('cppi_gate', None, policy(size=cppi_gate(GAMMA, 120)))]
    for d in DELTAS:
        out.append((f'cppi_gm_d{d}', None, policy(cppi_gate(GAMMA, 120), cppi_monitor(GAMMA, 120), d)))
        out.append((f'cppi_mon_d{d}', None, policy(None, cppi_monitor(GAMMA, 120), d)))
    for d in DELTAS:
        if d != 120:
            out.append((f'cppi_gm_d{d}_h{d}', None, policy(cppi_gate(GAMMA, d), cppi_monitor(GAMMA, d), d)))
            out.append((f'cppi_mon_d{d}_h{d}', None, policy(None, cppi_monitor(GAMMA, d), d)))
    out.append(('cppi_gm_d120_restart', 0, policy(cppi_gate(GAMMA, 120), cppi_monitor(GAMMA, 120), 120)))
    out.append(('cppi_mon_d120_restart', 0, policy(None, cppi_monitor(GAMMA, 120), 120)))
    return out


def validation():
    out = [('base_as_traded', None), ('base_lock', policy()),
           ('base_cppi_gm_d120', policy(cppi_gate(GAMMA, 120), cppi_monitor_plain(GAMMA, 120), 120))]
    if os.environ.get('LC_VALIDATE_ALL'):          # smoke test only: base twins of the fast and restart-free arms
        out += [('base_cppi_gm_d5', policy(cppi_gate(GAMMA, 120), cppi_monitor_plain(GAMMA, 120), 5)),
                ('base_cppi_mon_d15_h15', policy(None, cppi_monitor_plain(GAMMA, 15), 15)),
                ('base_cppi_gate', policy(size=cppi_gate(GAMMA, 120)))]
    return out


def lean(episode):
    return [{k: r.get(k) for k in KEYS} for r in episode['items']]


def summary_fields(s):
    return {k: (np.nan if v is None else float(v)) for k, v in s.items()}


def _shard(path):
    name = Path(path).stem.replace('episodes-', '')
    out = Path(os.environ['LC_OUT'])
    target = out / f'arms-{name}.parquet'
    if target.exists():
        return dict(shard=name, skipped=True)
    started = time.time()
    with open(path, 'rb') as f:
        episodes = pickle.load(f)
    episodes = [dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'],
                     capital=e['capital'], items=lean(e)) for e in episodes]
    load_seconds = time.time() - started
    P = engine.prices()
    tracked, checks = arms(), validation()
    seconds = {n: 0.0 for n in ['as_traded'] + [a[0] for a in tracked] + [c[0] for c in checks]}
    rows, worst_g = [], 0.0
    for e in episodes:
        assert START < e['start_ms'] and e['end_ms'] <= END, 'episode outside the development window'
        opens, closes, prior, funding = P.window(e['start_ms'], e['end_ms'])
        common = dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], capital=e['capital'])
        t0 = time.time()
        base = Tracked(opens, closes, prior, e['start_ms'], e['capital'], full=True, **EXCHANGE).run(e['items'], funding)
        seconds['as_traded'] += time.time() - t0
        g0, n = base.g, base.n
        above = base.e > (1 - DRAWDOWN) * base.pk                  # NaN (after an exchange forced exit) -> False
        above_prev = np.concatenate([[True], above[:-1]])          # state carried into each minute
        kb0 = n if base.first_breach_ms is None else (base.first_breach_ms - e['start_ms']) // MINUTE
        after = above[kb0 + 1:] if kb0 < n else above[:0]
        s = base.summary()
        rows.append(dict(common, arm='as_traded', reached=s['first_breach_ms'] is not None, max_dd=s['max_drawdown'],
                         stops=0, first_stop_ms=np.nan, final_equity=s['final_equity'], exposure=s['exposure'],
                         increases=s['increase_orders'], cut_orders=0, cut_notional=0.0, monitor_cut=0.0, reviews=0,
                         forced=s['forced_exit_ms'] is not None, liquidations=s['liquidations'], lock_cuts=0,
                         lock_cut_notional=0.0, rejections=s['rejections'], removed_total=0.0, removed_within=0.0,
                         removed_before_breach0=0.0, removed_before_stop=0.0, cut_orders_within=0,
                         cut_notional_within=0.0, recovered_any0=bool(after.any()),
                         ends_above0=bool(above[-1]) if n else True, minutes_above_after_breach0=int(after.sum()),
                         first_breach0_ms=np.nan if base.first_breach_ms is None else base.first_breach_ms,
                         increase_notional=sum(float(r['notional']) for r in e['items']
                                               if r['fill_eligible'] and r['kind'] == 'increase')))
        rows[-1].update({f'v_{k}': v for k, v in summary_fields(s).items()})
        worst_g = max(worst_g, abs(g0.sum() - base.exposure) / max(base.exposure, 1e-9))
        for arm, cooloff, pol in tracked:
            t0 = time.time()
            r = Tracked(opens, closes, prior, e['start_ms'], e['capital'], cooloff=cooloff, **EXCHANGE).run(
                e['items'], funding, policy=pol)
            seconds[arm] += time.time() - t0
            worst_g = max(worst_g, abs(r.g.sum() - r.exposure) / max(r.exposure, 1e-9))
            s = r.summary()
            breach, maxdd = r.overall()
            removed = g0 - r.g
            ks = n if r.first_stop_ms is None else (r.first_stop_ms - e['start_ms']) // MINUTE
            cuts_within = [(k, x) for k, x in r.cut_log if above_prev[k]]
            rows.append(dict(common, arm=arm, reached=breach is not None, max_dd=maxdd, stops=r.stops,
                             first_stop_ms=np.nan if r.first_stop_ms is None else r.first_stop_ms,
                             final_equity=s['final_equity'], exposure=s['exposure'], increases=s['increase_orders'],
                             cut_orders=s['cut_orders'], cut_notional=s['cut_notional'], monitor_cut=s['monitor_cut'],
                             reviews=s['reviews'], forced=s['forced_exit_ms'] is not None,
                             liquidations=s['liquidations'], lock_cuts=r.lock_cuts,
                             lock_cut_notional=r.lock_cut_notional, rejections=s['rejections'],
                             removed_total=float(removed.sum()), removed_within=float(removed[above].sum()),
                             removed_before_breach0=float(removed[:kb0].sum()),
                             removed_before_stop=float(removed[:ks].sum()), cut_orders_within=len(cuts_within),
                             cut_notional_within=float(sum(x for _, x in cuts_within)),
                             recovered_any0=np.nan, ends_above0=np.nan, minutes_above_after_breach0=np.nan,
                             first_breach0_ms=np.nan, liquidated_notional=s.get('liquidated_notional', np.nan)))
            if arm in TWINS:
                rows[-1].update({f'v_{k}': v for k, v in summary_fields(s).items()})
        for arm, pol in checks:
            t0 = time.time()
            s = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=pol).summary()
            seconds[arm] += time.time() - t0
            rows.append(dict(common, arm=arm, **{f'v_{k}': v for k, v in summary_fields(s).items()}))
    frame = pd.DataFrame(rows)
    frame.to_parquet(target)
    notes = dict(shard=name, episodes=len(episodes), load_seconds=round(load_seconds, 1),
                 seconds={k: round(v, 1) for k, v in seconds.items()}, worst_exposure_record_rel_err=worst_g,
                 total_seconds=round(time.time() - started, 1))
    (out / f'time-{name}.json').write_text(json.dumps(notes))
    return notes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('out')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    os.environ['LC_OUT'] = str(out)
    paths = sorted(glob.glob(f'{EPISODES}/episodes-*.pkl'))
    if args.limit:
        paths = paths[:args.limit]
    paths.sort(key=lambda p: -os.path.getsize(p))       # largest first, for balance
    import hashlib
    code = {f: hashlib.md5(Path(f).read_bytes()).hexdigest() for f in
            [f'{REPO_ROOT}/scripts/pretrade/{m}.py' for m in ('fast_replay', 'system', 'accounts', 'escalation')]
            + [str(HERE / 'engine.py'), str(HERE / 'run_arms.py')]}
    (out / 'manifest.json').write_text(json.dumps(dict(code_md5=code, shards=len(paths), klines=KLINES, funding=FUNDING,
                                                       window=[START, END], gamma=GAMMA, deltas=DELTAS,
                                                       arms=['as_traded'] + [a[0] for a in arms()],
                                                       validation=[c[0] for c in validation()]), indent=1))
    started = time.time()
    with ProcessPoolExecutor(args.workers, initializer=engine.load_prices, initargs=(KLINES, FUNDING, START, END)) as pool:
        for notes in pool.map(_shard, paths):
            print(json.dumps(notes), f'{time.time() - started:.0f}s', flush=True)


if __name__ == '__main__':
    main()
