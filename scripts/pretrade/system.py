"""The risk team replayed rung by rung on the development period's real accounts.

Every episode (pretrade.accounts) that starts and ends inside the development period is
replayed with its recorded orders and Binance prices under each rung:

as_traded             no control: the account as the trader ran it
stop                  the book is closed at the first minute mark at or below the line, and no
                      new risk is admitted until the episode ends
leverage_cap          the stop, and each order cut so gross exposure stays within 2x equity
real_leverage_cap_Nx  the stop, and each order cut so the leg's notional stays within N times the
                      collateral the trader posted on GMX, for N in 10, 20 and 50
no_adds_down_5        the stop, and no new risk while equity is more than 5% below its peak
formula_gate          the stop, and each order cut to the largest part whose calibrated-formula
                      probability of reaching the line within 120 minutes is at most gamma
xgboost_gate          the same with XGBoost
xgboost_gate_monitor  the XGBoost gate, and every 120 minutes the held book cut to the largest
                      part whose probability is at most gamma; the monitor never adds
chance                the stop, and random cuts at the XGBoost gate's rate and sizes (per gamma),
                      over several seeds

The trader's later orders are applied as recorded: reductions take their recorded fraction of
whatever is held, and every increase passes the rung again. Orders and books are cut on a grid
of tenths. Outputs in --out: outcomes.parquet (one row per episode, rung, gamma and seed), and
summary.json and summary.md, where each trader counts as at most EPISODE_CAP episodes and the
intervals resample whole traders. Design: docs/design.md.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
from pathlib import Path
import pickle
import time
import zlib

import numpy as np
import pandas as pd

from .accounts import EXCHANGE, Prices, account_episodes, read_accounts, verify_inputs_once
from .baselines import calibration_inputs, formula_probability
from .fast_replay import ASSETS, MINUTE, Replay
from .rows import DRAWDOWN, SPLITS, book_sigma, ewma_moments, ewma_range_moments, market_inputs

GAMMAS = (0.01, 0.02, 0.05, 0.10)
GATE_HORIZON = 120                        # minutes, the monitor's review interval
REVIEW_MINUTES = 120
LEVERAGE_CAP = 2.0                        # gross exposure over equity
REAL_LEVERAGE_CAPS = (10.0, 20.0, 50.0)   # a leg's notional over the collateral posted on GMX
SIZE_SCALE = 10**30                       # GMX records sizes in USD x 1e30
DOWN_LIMIT = 0.05                         # no new risk below 95% of the peak
GRID = np.round(np.linspace(1.0, 0.0, 11), 2)   # fractions tried, largest first
SEEDS = 20
EPISODE_CAP = 10                          # episodes per trader at full weight in the summary
PERIOD = tuple(int(pd.Timestamp(d, tz='UTC').timestamp() * 1000) for d in SPLITS['development_test'])


class ModelFile(pickle.Unpickler):
    """Reads models.pkl; one written by `python -m pretrade.baselines` names its classes __main__.*."""

    def find_class(self, module, name):
        return super().find_class('pretrade.baselines' if module == '__main__' else module, name)


class Policy:
    """What fast_replay.Replay.run consults: the stop, the size of each order and the review of the book."""

    def __init__(self, stop=True, size=None, review=None):
        self.stop, self.size, self.review = stop, size, review
        self.review_minutes = REVIEW_MINUTES


class Context:
    """What every worker shares: minute prices, market inputs and book-volatility moments per bar, the gates."""

    def __init__(self, market_root, dataset_root, models):
        inputs = market_inputs(market_root)
        self.prices = Prices(inputs, dataset_root)
        self.columns = models['layout']['market_features']
        self.market = np.column_stack([inputs['market'][c] for c in self.columns])
        fitted = models['models'][GATE_HORIZON]
        self.formula, self.xgboost = fitted['formula'], fitted['xgboost']
        model = self.xgboost['model']
        model.set_params(n_jobs=1)
        # The fast path: the native booster on one float32 array, with only the trees up to early stopping.
        self.booster = model.get_booster()
        self.booster.set_param({'nthread': 1})
        self.trees = (0, int(model.best_iteration) + 1)
        position = {c: i for i, c in enumerate(self.columns)}
        slots = list(enumerate(self.xgboost['columns']))
        self.market_slots = np.array([j for j, c in slots if c in position])
        self.market_sources = np.array([position[c] for j, c in slots if c in position])
        self.account_slots = [(j, c) for j, c in slots if c not in position]
        highs, lows = [[inputs[a][c].to_numpy() for a in ('btc', 'eth')] for c in ('high', 'low')]
        self.moments = {}
        for name in {'book_sigma_close_hl60', 'book_sigma_range_hl60', self.formula['sigma']}:
            kind, half_life = name.removeprefix('book_sigma_').split('_hl')
            self.moments[name] = (ewma_moments(inputs['returns'], int(half_life)) if kind == 'close' else
                                  ewma_range_moments(highs, lows, inputs['returns'], int(half_life)))
        self.check_fast_path()

    def check_fast_path(self):
        """Stop before any replay if the fast XGBoost path disagrees with predict_proba on a development-period bar."""
        bar = self.bar(PERIOD[0] + 45 * 86_400_000)
        books = np.array([[10_000.0, 0.0], [6_000.0, -4_000.0], [30_000.0, 10_000.0]])
        account = self.inputs(books, np.full(3, 5.0), 10_000.0, 10_500.0, bar)
        fast, slow = self.predict_xgboost(account, bar, 3), self.predict_xgboost(account, bar, 3, fast=False)
        if not np.allclose(fast, slow, atol=1e-6):
            raise RuntimeError(f'fast XGBoost path disagrees with predict_proba: {fast} against {slow}')

    def bar(self, time_ms):
        """The bar that closes at time_ms; a decision or review then sees it and the bars before."""
        return (time_ms - self.prices.first_ms) // MINUTE - 1

    def frame(self, books, fees, equity, peak, bar):
        """Model inputs of candidate books at one bar, with the bar's market features, as one table."""
        market = pd.DataFrame(np.repeat(self.market[bar][None, :], len(books), axis=0), columns=self.columns)
        return pd.concat([pd.DataFrame(self.inputs(books, fees, equity, peak, bar)), market], axis=1)

    def predict_xgboost(self, account, bar, n, fast=True):
        if fast and getattr(self, 'booster', None) is not None:
            x = np.empty((n, len(self.xgboost['columns'])), np.float32)
            x[:, self.market_slots] = self.market[bar, self.market_sources]
            for j, name in self.account_slots:
                x[:, j] = account[name]
            return self.booster.inplace_predict(x, iteration_range=self.trees, validate_features=False)
        market = pd.DataFrame(np.repeat(self.market[bar][None, :], n, axis=0), columns=self.columns)
        frame = pd.concat([pd.DataFrame(account), market], axis=1)
        return self.xgboost['model'].predict_proba(frame[self.xgboost['columns']])[:, 1]

    def inputs(self, books, fees, equity, peak, bar):
        """Account inputs of candidate books (rows of net BTC and ETH notional) at one bar, as pretrade.rows builds them."""
        gross = np.abs(books).sum(axis=1)
        weights = books / gross[:, None]
        room = (equity - (1 - DRAWDOWN) * peak) / equity
        leverage = gross / equity
        delta = room / leverage
        columns = dict(w_btc=weights[:, 0], w_eth=weights[:, 1], room=np.full(len(books), room), leverage=leverage,
                       log_leverage=np.log(leverage), fee=fees / gross, delta=delta, log_delta=np.log(delta))
        for name, moments in self.moments.items():
            columns[name] = book_sigma(weights, np.repeat(moments[bar][None, :], len(books), axis=0))
        for kind, suffix in (('close', ''), ('range', '_range')):
            columns[f'log_delta_over_sigma{suffix}'] = np.log(delta / (columns[f'book_sigma_{kind}_hl60'] + 1e-12))
        return columns

    def probability(self, method, books, fees, equity, peak, bar):
        """Probability that each candidate book reaches the line within GATE_HORIZON: zero for a flat book, and
        one for any held book once the account is at or past the line (fills earlier in the same minute can
        take it there before the stop's next check)."""
        held = np.abs(books).sum(axis=1) > 0
        p = held.astype(np.float64)
        if held.any() and equity > (1 - DRAWDOWN) * peak:
            account = self.inputs(books[held], fees[held], equity, peak, bar)
            if method == 'formula':
                frame = pd.DataFrame(account)
                raw = formula_probability(frame, frame[self.formula['sigma']], self.formula['table'])
                p[held] = self.formula['platt'].predict(calibration_inputs(frame, raw))
            else:
                p[held] = self.predict_xgboost(account, bar, int(held.sum()))
        return p


# ---------- rungs ----------

def largest(admissible):
    """The largest grid fraction that is admissible; zero always is."""
    admissible = np.array(admissible, dtype=bool)
    admissible[-1] = True
    return float(GRID[np.argmax(admissible)])


def order_books(replay, r, k, notional):
    """The book after each grid fraction of an order, its commission, and the account before it."""
    prices = replay.opens[k]
    equity = replay._value(prices)[0]
    books = np.repeat((replay.quantity * prices)[None, :], len(GRID), axis=0)
    books[:, ASSETS[r['asset']]] += int(r['side']) * GRID * notional
    return books, GRID * notional * replay.rate, equity, max(replay.peak, equity)


def gate(ctx, method, gamma):
    def size(replay, r, k, t, notional):
        books, fees, equity, peak = order_books(replay, r, k, notional)
        return largest(ctx.probability(method, books, fees, equity, peak, ctx.bar(t)) <= gamma)
    return size


def monitor(ctx, method, gamma):
    def review(replay, k, t):
        prices = replay.opens[k]
        equity = replay._value(prices)[0]
        books = GRID[:, None] * (replay.quantity * prices)[None, :]
        return largest(ctx.probability(method, books, np.zeros(len(GRID)), equity, max(replay.peak, equity),
                                       ctx.bar(t)) <= gamma)
    return review


def leverage_cap(replay, r, k, t, notional):
    books, _, equity, _ = order_books(replay, r, k, notional)
    return largest(np.abs(books).sum(axis=1) <= LEVERAGE_CAP * equity)


def real_leverage_cap(cap):
    """Cut an increase so the leg's notional stays within cap times the collateral the trader posted.

    The GMX record gives the collateral behind the leg after the order (collateral_usd); the trader is
    taken to post it in full whatever part of the size is admitted, so the admitted part is the largest
    tenth that keeps (held + kept x notional) / collateral at or below cap. The leg's held notional is
    the replay's own, which allows for earlier cuts. A record without collateral is admitted untouched."""
    def size(replay, r, k, t, notional):
        collateral = float(r.get('collateral_usd') or 0)
        if collateral <= 0:
            return 1.0
        leg = replay.legs.get(r['leg_id'])
        held = abs(leg[2]) * replay.opens[k, ASSETS[r['asset']]] if leg else 0.0
        return largest(held + GRID * notional <= cap * collateral)
    return size


def no_adds_down(replay, r, k, t, notional):
    equity = replay._value(replay.opens[k])[0]
    return 0.0 if equity < (1 - DOWN_LIMIT) * max(replay.peak, equity) else 1.0


def chance(rate, values, probabilities, rng):
    """Cut an order with probability rate, to a fraction drawn like the gate's cuts."""
    def size(replay, r, k, t, notional):
        return float(rng.choice(values, p=probabilities)) if rng.random() < rate else 1.0
    return size


def rungs(ctx):
    """(name, gamma, policy) of every rung but chance."""
    yield 'as_traded', None, None
    yield 'stop', None, Policy()
    yield 'leverage_cap', None, Policy(size=leverage_cap)
    for cap in REAL_LEVERAGE_CAPS:
        yield f'real_leverage_cap_{cap:g}x', None, Policy(size=real_leverage_cap(cap))
    yield 'no_adds_down_5', None, Policy(size=no_adds_down)
    for gamma in GAMMAS:
        yield 'formula_gate', gamma, Policy(size=gate(ctx, 'formula', gamma))
        yield 'xgboost_gate', gamma, Policy(size=gate(ctx, 'xgboost', gamma))
        yield 'xgboost_gate_monitor', gamma, Policy(size=gate(ctx, 'xgboost', gamma),
                                                     review=monitor(ctx, 'xgboost', gamma))


def match_chance(kept_by_gamma):
    """Per gamma, the XGBoost gate's rate of cutting an order and the distribution of the fractions it kept."""
    matched = {}
    for gamma, kept in kept_by_gamma.items():
        kept = np.asarray(kept, np.float64)
        cut = kept[kept < 1]
        values = GRID[1:]
        counts = np.array([(np.isclose(cut, v)).sum() for v in values], np.float64)
        probabilities = counts / counts.sum() if counts.sum() else np.full(len(values), 1 / len(values))
        matched[gamma] = (float(len(cut) / len(kept)) if len(kept) else 0.0, values, probabilities)
    return matched


# ---------- replays ----------

def replay_episode(prices, episode, policy):
    opens, closes, prior, funding = prices.window(episode['start_ms'], episode['end_ms'])
    return Replay(opens, closes, prior, episode['start_ms'], episode['capital'], **EXCHANGE).run(
        episode['items'], funding, policy=policy)


def outcome(episode, rung, gamma, seed, replay):
    return dict(account=episode['account'], episode=episode['episode'], start_ms=episode['start_ms'], rung=rung,
                gamma=np.nan if gamma is None else gamma, seed=-1 if seed is None else seed, **replay.summary())


_CONTEXT = None


def first_pass(args):
    """Read one shard's accounts, keep their development-period episodes and replay every rung but chance."""
    shard, accounts, dataset_root, work, out = args
    started = time.time()
    out = Path(out)
    records, anchors = read_accounts(shard, accounts, dataset_root, work)
    kept_episodes, rows, failures, into_sealed = [], [], {}, 0
    kept = defaultdict(list)
    for account in accounts:
        if not records[account]:
            continue
        try:
            account_list, _ = account_episodes(account, records[account], anchors[account])
        except (ValueError, ArithmeticError, KeyError) as error:
            failures[account] = f'{type(error).__name__}: {error}'
            continue
        for index, e in enumerate(account_list):
            if not PERIOD[0] <= e['start_ms'] < PERIOD[1]:
                continue
            if e['end_ms'] > PERIOD[1]:  # its path would run into the sealed period
                into_sealed += 1
                continue
            episode = dict(account=account, episode=index, start_ms=e['start_ms'], end_ms=e['end_ms'],
                           capital=e['capital'], items=e['items'])
            kept_episodes.append(episode)
            for name, gamma, policy in rungs(_CONTEXT):
                replay = replay_episode(_CONTEXT.prices, episode, policy)
                rows.append(outcome(episode, name, gamma, None, replay))
                if name == 'xgboost_gate':
                    kept[gamma] += replay.kept
    with open(out / f'episodes-{shard:05d}.pkl', 'wb') as f:
        pickle.dump(kept_episodes, f)
    pd.DataFrame(rows).to_parquet(out / f'first-{shard:05d}.parquet')
    with open(out / f'kept-{shard:05d}.pkl', 'wb') as f:
        pickle.dump(dict(kept), f)
    notes = dict(shard=shard, accounts=len(accounts), episodes=len(kept_episodes), into_sealed=into_sealed,
                 failed_accounts=failures, seconds=round(time.time() - started, 1))
    (out / f'first-{shard:05d}.json').write_text(json.dumps(notes))
    return notes


def second_pass(args):
    """Replay one shard's kept episodes under chance, for every gamma and seed."""
    shard, out, matched, seeds = args
    out = Path(out)
    with open(out / f'episodes-{shard:05d}.pkl', 'rb') as f:
        episodes = pickle.load(f)
    rows = []
    for e in episodes:
        for gamma, (rate, values, probabilities) in matched.items():
            for seed in range(seeds):
                rng = np.random.default_rng([seed, zlib.crc32(e['account'].encode()), e['episode'], int(gamma * 1e4)])
                replay = replay_episode(_CONTEXT.prices, e, Policy(size=chance(rate, values, probabilities, rng)))
                rows.append(outcome(e, 'chance', gamma, seed, replay))
    pd.DataFrame(rows).to_parquet(out / f'second-{shard:05d}.parquet')
    return dict(shard=shard, episodes=len(episodes), replays=len(rows))


# ---------- summary ----------

def weighted_quantiles(values, weights, quantiles):
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order]) / weights.sum()
    return [float(values[order][min(np.searchsorted(cumulative, q), len(values) - 1)]) for q in quantiles]


def summarize(outcomes, cap=EPISODE_CAP, draws=200, seed=0):
    """Per rung and gamma, with each trader counted as at most cap episodes; 95% intervals resample traders.

    reached: share of episodes whose equity reached the line; depth: mean fall past the line, as a
    share of the peak; exposure_removed: share of the as-traded exposure (notional x minutes) the
    rung did not hold; orders_cut: share of risk-increasing orders cut; mean_return: final equity
    over capital, minus one; liquidations: recorded GMX liquidations per episode that closed a leg
    the rung still held, and liquidated_notional_vs_traded the notional they closed as a share of
    the as-traded figure. Chance rows are first averaged over their seeds.
    """
    o = outcomes.assign(reached=outcomes['first_breach_ms'].notna().astype(float),
                        depth=np.maximum(outcomes['max_drawdown'] - DRAWDOWN, 0.0),
                        forced=outcomes['forced_exit_ms'].notna().astype(float),
                        mean_return=outcomes['final_equity'] / outcomes['capital'] - 1,
                        gamma=outcomes['gamma'].fillna(-1.0))
    if 'liquidated_notional' not in o:  # outcomes written before the field existed
        o = o.assign(liquidated_notional=0.0)
    metrics = ['reached', 'depth', 'max_drawdown', 'forced', 'mean_return', 'exposure', 'cut_orders',
               'increase_orders', 'monitor_cut', 'liquidations', 'liquidated_notional']
    per = o.groupby(['rung', 'gamma', 'account', 'episode'], sort=False)[metrics].mean().reset_index()
    base = per[per['rung'] == 'as_traded'].set_index(['account', 'episode'])
    accounts, code = np.unique(base.index.get_level_values('account'), return_inverse=True)
    weight = np.minimum(1.0, cap / np.bincount(code))[code]
    position = pd.Series(np.arange(len(base)), index=base.index)
    rng = np.random.default_rng(seed)
    resampled = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts))
                          for _ in range(draws)])[:, code] * weight            # draws x episodes
    base_exposure = base['exposure'].to_numpy()
    base_liquidated = base['liquidated_notional'].to_numpy()
    rows = []
    for (rung, gamma), group in per.groupby(['rung', 'gamma'], sort=False):
        group = group.set_index(['account', 'episode'])
        where = position.loc[group.index].to_numpy()
        w, wd = weight[where], resampled[:, where]
        reached, exposure = group['reached'].to_numpy(), group['exposure'].to_numpy()
        removed = lambda ws: 1 - (ws @ exposure) / (ws @ base_exposure[where])
        p50, p90, p99 = weighted_quantiles(group['max_drawdown'].to_numpy(), w, (0.5, 0.9, 0.99))
        rows.append(dict(rung=rung, gamma=None if gamma < 0 else gamma, episodes=len(group),
                         traders=int(len(np.unique(code[where]))),
                         reached=float(w @ reached / w.sum()),
                         reached_95ci=[float(v) for v in np.percentile(wd @ reached / wd.sum(axis=1), [2.5, 97.5])],
                         depth=float(w @ group['depth'].to_numpy() / w.sum()),
                         drawdown_p50=p50, drawdown_p90=p90, drawdown_p99=p99,
                         exposure_removed=float(removed(w)),
                         exposure_removed_95ci=[float(v) for v in np.percentile(
                             [removed(row) for row in wd], [2.5, 97.5])],
                         orders_cut=float(w @ group['cut_orders'].to_numpy() / max(w @ group['increase_orders'].to_numpy(), 1e-12)),
                         forced=float(w @ group['forced'].to_numpy() / w.sum()),
                         mean_return=float(w @ group['mean_return'].to_numpy() / w.sum()),
                         liquidations=float(w @ group['liquidations'].to_numpy() / w.sum()),
                         liquidated_notional_vs_traded=float(
                             (w @ group['liquidated_notional'].to_numpy()) / max(w @ base_liquidated[where], 1e-12))))
    return dict(episode_cap=cap, draws=draws, rungs=rows)


def table(report):
    lines = ['| Rung | γ | Episodes | Reached the line [95% CI] | Mean depth past the line | Drawdown p50 / p90 / p99 '
             '| Exposure removed [95% CI] | Orders cut | Mean return | GMX liquidations per episode '
             '| Liquidated notional vs as traded |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in report['rungs']:
        gamma = '—' if r['gamma'] is None else f"{r['gamma']:.0%}"
        lines.append(f"| {r['rung']} | {gamma} | {r['episodes']:,} | {r['reached']:.1%} "
                     f"[{r['reached_95ci'][0]:.1%}, {r['reached_95ci'][1]:.1%}] | {r['depth']:.2%} | "
                     f"{r['drawdown_p50']:.1%} / {r['drawdown_p90']:.1%} / {r['drawdown_p99']:.1%} | "
                     f"{r['exposure_removed']:.1%} [{r['exposure_removed_95ci'][0]:.1%}, "
                     f"{r['exposure_removed_95ci'][1]:.1%}] | {r['orders_cut']:.1%} | {r['mean_return']:+.2%} | "
                     f"{r['liquidations']:.3f} | {r['liquidated_notional_vs_traded']:.1%} |")
    return '\n'.join(lines) + '\n'


# ---------- one command ----------

def run(dataset_root, market_root, accounts_dir, models, out, *, workers, seeds=SEEDS, limit=None):
    global _CONTEXT
    out, accounts_dir = Path(out), Path(accounts_dir)
    out.mkdir(parents=True, exist_ok=True)
    built = pd.read_parquet(accounts_dir / 'episodes.parquet', columns=['account', 'split'])
    wanted = set(built.loc[built['split'] == 'development_test', 'account'])
    shards = json.loads((accounts_dir / 'shards.json').read_text())['shards'][:limit]
    shards = [(i, members) for i, members in ((i, [a for a in s if a in wanted]) for i, s in enumerate(shards)) if members]
    with open(models, 'rb') as f:
        _CONTEXT = Context(market_root, dataset_root, ModelFile(f).load())
    print(f'{len(shards)} shards with {sum(len(s) for _, s in shards)} development-period accounts; '
          f'checksummed {verify_inputs_once(dataset_root)} source files', flush=True)
    context = multiprocessing.get_context('fork')
    todo = [(i, s, dataset_root, str(out / 'work'), str(out)) for i, s in shards
            if not (out / f'first-{i:05d}.json').exists()]
    with ProcessPoolExecutor(max_workers=workers, mp_context=context) as pool:
        for notes in pool.map(first_pass, todo):
            print(json.dumps(notes), flush=True)
    kept = defaultdict(list)
    for i, _ in shards:
        with open(out / f'kept-{i:05d}.pkl', 'rb') as f:
            for gamma, values in pickle.load(f).items():
                kept[gamma] += values
    matched = match_chance(kept)
    todo = [(i, str(out), matched, seeds) for i, _ in shards if not (out / f'second-{i:05d}.parquet').exists()]
    with ProcessPoolExecutor(max_workers=workers, mp_context=context) as pool:
        for notes in pool.map(second_pass, todo):
            print(json.dumps(notes), flush=True)
    outcomes = pd.concat([pd.read_parquet(out / f'{name}-{i:05d}.parquet') for name in ('first', 'second')
                          for i, _ in shards], ignore_index=True)
    outcomes.to_parquet(out / 'outcomes.parquet')
    report = summarize(outcomes)
    report.update(gammas=GAMMAS, gate_horizon=GATE_HORIZON, review_minutes=REVIEW_MINUTES, leverage_cap=LEVERAGE_CAP,
                  down_limit=DOWN_LIMIT, seeds=seeds,
                  chance={g: dict(rate=r, fractions=dict(zip(v.tolist(), p.tolist()))) for g, (r, v, p) in matched.items()},
                  notes=[json.loads((out / f'first-{i:05d}.json').read_text()) for i, _ in shards])
    (out / 'summary.json').write_text(json.dumps(report, indent=2, default=float))
    (out / 'summary.md').write_text(table(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--dataset-root', required=True, help='GMX collection root (with _control/manifests).')
    parser.add_argument('--market-root', required=True, help='Folder containing pre_processed/ and features/.')
    parser.add_argument('--accounts', required=True, help='Output folder of pretrade.accounts.')
    parser.add_argument('--models', required=True, help='models.pkl written by pretrade.baselines.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--seeds', type=int, default=SEEDS)
    parser.add_argument('--limit', type=int, help='Only the first shards, as a quick test.')
    args = parser.parse_args()
    run(args.dataset_root, args.market_root, args.accounts, args.models, args.out, workers=args.workers,
        seeds=args.seeds, limit=args.limit)
    print((Path(args.out) / 'summary.md').read_text())


if __name__ == '__main__':
    main()
