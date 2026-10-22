"""Training rows for the frozen-book pre-trade target.

Each row is one decision time, one sampled book, one account state (room and
leverage) and one entry fee. Labels are computed from the recorded price path
alone, so no policy enters them. The primary label follows the agreed mandate:
equity may not fall below 90% of its running peak, and gains made after entry
raise that peak. See docs/design.md.

A row file is one parquet with a 'split' column, written here for sampled books and by
pretrade.accounts for real accounts; the models read either (row_layout).
"""
import argparse
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SYMBOLS = ('BTCUSDT', 'ETHUSDT')
PREFIX = dict(BTCUSDT='btc', ETHUSDT='eth')
# Market input columns are named '<symbol prefix>_<feature>' or 'pair_<feature>' (market_inputs).
MARKET_PREFIXES = tuple(f'{p}_' for p in PREFIX.values()) + ('pair_',)
KLINE_COLUMNS = ['open_time', 'open', 'high', 'low', 'close']
# Development blocks end before 2025; 2025-01-01 onward stays sealed for the final report.
SPLITS = dict(
    train=('2021-01-01', '2024-01-01'),
    validation=('2024-01-01', '2024-07-01'),
    development_test=('2024-07-01', '2025-01-01'),
    sealed_test=('2025-01-01', '2026-09-01'),
)
EWMA_HALF_LIVES = (15, 30, 60, 240, 1440)
HORIZONS = (15, 60, 120, 240)
DRAWDOWN = 0.10
# Room b = B/E and gross leverage L = G/E are sampled; delta = b / L.
ROOM_RANGE = (0.005, 0.10)
LEVERAGE_RANGE = (1.0, 20.0)
# The proposal's share of the book after the fill, and the taker commission on its notional.
PROPOSAL_SHARE_RANGE = (0.05, 1.0)
FEE_RATE = 0.0005
# Label variants kept to show what each simplification changes; 'y' is the agreed label.
LABELS = dict(y='running peak, minute closes, entry fee',
              y_nofee='running peak, minute closes, no fee',
              y_wick='running peak, bar extremes (favourable first), entry fee',
              y_fixed='fixed boundary at entry, bar extremes, no fee (superseded)')


def book_menu():
    """Four single-asset books, then twelve BTC/ETH mixes; gross weight is always 1."""
    books = [(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)]
    for share in (0.25, 0.5, 0.75):
        for sign_btc in (1, -1):
            for sign_eth in (1, -1):
                books.append((sign_btc * share, sign_eth * (1 - share)))
    return np.array(books)


def sample_books(n, rng):
    """Half single-asset books, half two-asset mixes, each uniform within its half."""
    menu = book_menu()
    single = rng.random(n) < 0.5
    pick = np.where(single, rng.integers(0, 4, n), rng.integers(4, len(menu), n))
    return menu[pick]


def sample_account(n, rng):
    """Room fraction, gross leverage and the proposal's share of the book."""
    room = rng.uniform(*ROOM_RANGE, n)
    leverage = np.exp(rng.uniform(*np.log(LEVERAGE_RANGE), n))
    share = rng.uniform(*PROPOSAL_SHARE_RANGE, n)
    return room, leverage, share


def path_ratios(open_, high, low, decisions, horizon):
    """Bar lows and highs for bars t+1..t+h as returns against entry at the open of t+1."""
    windows = np.lib.stride_tricks.sliding_window_view
    entry = open_[decisions + 1]
    lows = windows(low, horizon)[decisions + 1] / entry[:, None] - 1
    highs = windows(high, horizon)[decisions + 1] / entry[:, None] - 1
    return lows.astype(np.float32), highs.astype(np.float32)


def path_closes(open_, close, decisions, horizon):
    """Closes of bars t+1..t+h as returns against entry at the open of t+1."""
    windows = np.lib.stride_tricks.sliding_window_view
    entry = open_[decisions + 1]
    return (windows(close, horizon)[decisions + 1] / entry[:, None] - 1).astype(np.float32)


def book_mae(weights, ratios, horizons=None):
    """Largest adverse book move from entry, marking longs at bar lows and shorts at bar highs.

    Superseded as a label (it keeps today's boundary fixed) and kept for comparison.
    weights: (n, assets). ratios: per asset a (lows, highs) pair of (n, h) arrays.
    """
    book = np.zeros_like(ratios[0][0])
    for a, (lows, highs) in enumerate(ratios):
        w = weights[:, a:a + 1]
        book += w * np.where(w > 0, lows, highs)
    running = np.maximum.accumulate(-book, axis=1)
    if horizons is None:
        return np.maximum(0.0, running[:, -1])
    return np.maximum(0.0, running[:, [h - 1 for h in horizons]])


def peak_breach(weights, closes, delta, leverage, horizons, *, fee=0.0, ratios=None):
    """Whether a frozen book's equity falls to 90% of its running peak, read at each horizon.

    Book return x_j = sum_a w_a (P_a,j / p_a,0 - 1) - fee, with x_0 = -fee after the fill.
    With b = delta * L, equity / E_t = 1 + L x_j and the peak / E_t is
    max((1 - b) / 0.9, 1 + L M_j), so the boundary is reached exactly when
        x_j <= max(-delta, 0.9 M_j - 0.1 / L),   M_j = max(-fee, x_1, ..., x_j).
    The first term is today's boundary; the second is the boundary after a new peak.

    With closes only, the book is marked at minute closes, as the replay marks equity.
    With ratios (per asset bar lows and highs), each bar's favourable extreme is taken
    to come before its adverse extreme: an upper bound.
    """
    fee = np.broadcast_to(np.asarray(fee, np.float64), (len(weights),))[:, None]
    floor = -np.asarray(delta, np.float64)[:, None]
    give = DRAWDOWN / np.asarray(leverage, np.float64)[:, None]

    def book(pick):
        total = -fee
        for a in range(weights.shape[1]):
            w = weights[:, a:a + 1].astype(np.float64)
            total = total + w * pick(a, w)
        return total

    x = book(lambda a, w: closes[a])
    if ratios is None:
        adverse, best = x, x
    else:
        adverse = book(lambda a, w: np.where(w > 0, ratios[a][0], ratios[a][1]))
        best = book(lambda a, w: np.where(w > 0, ratios[a][1], ratios[a][0]))
    peak = np.maximum(-fee, np.maximum.accumulate(best, axis=1))
    breach = adverse <= np.maximum(floor, (1 - DRAWDOWN) * peak - give)
    reached = np.logical_or.accumulate(breach, axis=1)
    return reached[:, [h - 1 for h in horizons]].astype(np.int8)


def ewma_moments(returns, half_life):
    """Causal EWMA variances and covariance of one-minute log returns (zero mean)."""
    frame = pd.DataFrame(dict(bb=returns[:, 0] ** 2, ee=returns[:, 1] ** 2, be=returns[:, 0] * returns[:, 1]))
    return frame.ewm(halflife=half_life, adjust=False).mean().to_numpy(np.float32)


def ewma_range_moments(highs, lows, returns, half_life):
    """Causal EWMA Parkinson (high-low) variances per asset; the cross term uses the close-return correlation."""
    parkinson = pd.DataFrame({a: np.log(h / l) ** 2 / (4 * np.log(2)) for a, h, l in zip('be', highs, lows)})
    variance = parkinson.ewm(halflife=half_life, adjust=False).mean().to_numpy()
    close = ewma_moments(returns, half_life).astype(np.float64)
    correlation = close[:, 2] / np.sqrt(np.maximum(close[:, 0] * close[:, 1], 1e-30))
    covariance = correlation * np.sqrt(variance[:, 0] * variance[:, 1])
    return np.column_stack([variance, covariance]).astype(np.float32)


def book_sigma(weights, moments):
    """One-minute book volatility from EWMA moments (var_btc, var_eth, cov)."""
    wb, we = weights[:, 0], weights[:, 1]
    variance = wb ** 2 * moments[:, 0] + we ** 2 * moments[:, 1] + 2 * wb * we * moments[:, 2]
    return np.sqrt(np.maximum(variance, 0.0))


def load_market(root):
    """Positionally aligned klines and 128 features for both symbols; raises on any misalignment."""
    root = Path(root)
    names = json.loads((root / 'features/market_128_by_symbol/feature_columns.json').read_text())
    klines, features = {}, {}
    for symbol in SYMBOLS:
        path = root / f'pre_processed/um/{symbol}/1m/{symbol}-1m-2021-01-01-2026-08-31-klines.parquet'
        klines[symbol] = pq.read_table(path, columns=KLINE_COLUMNS).to_pandas()
        table = pq.read_table(root / f'features/market_128_by_symbol/{symbol}-features.parquet',
                              columns=['candle_end_utc'] + names)
        features[symbol] = table.to_pandas()
        expected = klines[symbol]['open_time'] + pd.Timedelta(minutes=1)
        if not (features[symbol]['candle_end_utc'].values == expected.values).all():
            raise ValueError(f'{symbol} features are not aligned with kline closes.')
    if not (klines['BTCUSDT']['open_time'].values == klines['ETHUSDT']['open_time'].values).all():
        raise ValueError('BTC and ETH klines do not share timestamps.')
    if (np.diff(klines['BTCUSDT']['open_time'].values) != np.timedelta64(60, 's')).any():
        raise ValueError('Klines contain gaps; positional windows would bridge them.')
    return klines, features, names


def split_of(candle_end, index, horizon):
    """The block each decision bar belongs to, or '' when its path t+1..t+h would cross a block boundary."""
    path_end = candle_end[index + horizon]  # close of bar t+h ends the path t+1..t+h
    split = np.full(len(index), '', dtype=object)
    for name, (start, end) in SPLITS.items():
        start, end = pd.Timestamp(start, tz='UTC'), pd.Timestamp(end, tz='UTC')
        split[(candle_end[index] >= start) & (path_end <= end)] = name
    return split


def decision_times(candle_end, valid, stride, horizon):
    """Indices t on the stride whose features are complete and whose path stays inside one split."""
    index = np.arange(0, len(candle_end) - horizon - 1, stride)
    index = index[valid[index]]
    split = split_of(candle_end, index, horizon)
    keep = split != ''
    return index[keep], split[keep]


def book_kind(w_btc, w_eth):
    return np.select([(w_btc == 0) | (w_eth == 0), w_btc * w_eth > 0], ['single', 'same_sign'], 'hedged')


def label_comparison(frame, horizons):
    """How the agreed label differs from each simplification, overall and by account state."""
    # Open outer edges: float32 storage can put a sampled value just outside its nominal range.
    groups = dict(book=book_kind(frame['w_btc'].to_numpy(), frame['w_eth'].to_numpy()),
                  room=pd.cut(frame['room'], [-np.inf, 0.025, 0.05, 0.075, 0.09, np.inf]).astype(str).to_numpy(),
                  leverage=pd.cut(frame['leverage'], [-np.inf, 2, 5, 10, np.inf]).astype(str).to_numpy())
    result = {}
    for h in horizons:
        agreed = frame[f'y_h{h}'].to_numpy()
        entry = dict(rate=float(agreed.mean()))
        for name in ('y_nofee', 'y_wick', 'y_fixed'):
            other = frame[f'{name}_h{h}'].to_numpy()
            entry[name] = dict(rate=float(other.mean()),
                               missed_share=float(((agreed == 1) & (other == 0)).sum() / max(agreed.sum(), 1)),
                               extra_share_of_rows=float(((other == 1) & (agreed == 0)).mean()))
        for label, values in groups.items():
            entry[f'by_{label}'] = {}
            for g in sorted(set(values)):
                m = np.asarray(values == g)
                fixed = frame[f'y_fixed_h{h}'].to_numpy()[m]
                entry[f'by_{label}'][g] = dict(
                    rows=int(m.sum()), rate=float(agreed[m].mean()), fixed_rate=float(fixed.mean()),
                    missed_by_fixed=float(((agreed[m] == 1) & (fixed == 0)).sum() / max(agreed[m].sum(), 1)))
        result[h] = entry
    return result


def market_inputs(root):
    """Klines, the per-bar model inputs (258 market columns), log returns and the complete-input mask."""
    klines, features, names = load_market(root)
    btc, eth = klines['BTCUSDT'], klines['ETHUSDT']
    candle_end = pd.DatetimeIndex(features['BTCUSDT']['candle_end_utc'])
    market = {}
    for symbol in SYMBOLS:
        for name in names:
            market[f'{PREFIX[symbol]}_{name}'] = features[symbol][name].to_numpy(np.float32)
    returns = np.column_stack([np.log(k['close']).diff().to_numpy() for k in (btc, eth)])
    returns[0] = 0.0
    pair = pd.DataFrame(returns, columns=['b', 'e'])
    for window in (20, 80):
        market[f'pair_return_corr_{window}'] = pair['b'].rolling(window).corr(pair['e']).to_numpy(np.float32)
    valid = np.all(np.isfinite(np.column_stack(list(market.values()))), axis=1)
    return dict(btc=btc, eth=eth, candle_end=candle_end, market=market, returns=returns, valid=valid)


def row_layout(columns):
    """Horizons, market input columns and EWMA half-lives of a row file, read from its column names."""
    return dict(horizons_minutes=sorted(int(c[3:]) for c in columns if re.fullmatch(r'y_h\d+', c)),
                market_features=[c for c in columns if c.startswith(MARKET_PREFIXES)],
                ewma_half_lives=sorted(int(c.rsplit('hl', 1)[1]) for c in columns
                                       if re.fullmatch(r'book_sigma_close_hl\d+', c)))


def labelled_columns(inputs, decisions, repeat, weights, room, leverage, fee, horizons):
    """Labels, account inputs and market inputs for books at decision bars (one row per book).

    decisions: the distinct decision bars; repeat maps each book to its decision; weights, room,
    leverage and fee describe each book. Returns a dict of columns in the training-row layout.
    """
    btc, eth, market, returns = inputs['btc'], inputs['eth'], inputs['market'], inputs['returns']
    longest = max(horizons)
    t = decisions[repeat]
    delta = room / leverage
    ratios = [path_ratios(k['open'].to_numpy(), k['high'].to_numpy(), k['low'].to_numpy(), decisions, longest)
              for k in (btc, eth)]
    closes = [path_closes(k['open'].to_numpy(), k['close'].to_numpy(), decisions, longest) for k in (btc, eth)]
    labels = {name: np.empty((len(t), len(horizons)), dtype=np.int8) for name in LABELS}
    for start in range(0, len(t), 100_000):
        rows = slice(start, start + 100_000)
        w, d, lev, k = weights[rows], delta[rows], leverage[rows], fee[rows]
        r = [(lo[repeat[rows]], hi[repeat[rows]]) for lo, hi in ratios]
        c = [close[repeat[rows]] for close in closes]
        labels['y'][rows] = peak_breach(w, c, d, lev, horizons, fee=k)
        labels['y_nofee'][rows] = peak_breach(w, c, d, lev, horizons)
        labels['y_wick'][rows] = peak_breach(w, c, d, lev, horizons, fee=k, ratios=r)
        labels['y_fixed'][rows] = (book_mae(w, r, horizons) >= d[:, None]).astype(np.int8)

    columns = dict(
        decision_time=inputs['candle_end'][t], decision_index=t,
        w_btc=weights[:, 0].astype(np.float32), w_eth=weights[:, 1].astype(np.float32),
        room=room.astype(np.float32), leverage=leverage.astype(np.float32),
        log_leverage=np.log(leverage).astype(np.float32), proposal_share=(fee / FEE_RATE).astype(np.float32),
        fee=fee.astype(np.float32), delta=delta.astype(np.float32), log_delta=np.log(delta).astype(np.float32))
    for name, values in labels.items():
        for k, h in enumerate(horizons):
            columns[f'{name}_h{h}'] = values[:, k]
    highs, lows = [k['high'].to_numpy() for k in (btc, eth)], [k['low'].to_numpy() for k in (btc, eth)]
    for half_life in EWMA_HALF_LIVES:
        columns[f'book_sigma_close_hl{half_life}'] = book_sigma(weights, ewma_moments(returns, half_life)[t])
        columns[f'book_sigma_range_hl{half_life}'] = book_sigma(
            weights, ewma_range_moments(highs, lows, returns, half_life)[t])
    # Causal, horizon-free inputs for the learned models: room relative to one-minute book volatility.
    for kind in ('close', 'range'):
        suffix = '' if kind == 'close' else '_range'
        columns[f'log_delta_over_sigma{suffix}'] = np.log(
            delta / (columns[f'book_sigma_{kind}_hl60'] + 1e-12)).astype(np.float32)
    for name, values in market.items():
        columns[name] = values[t]
    return columns


def build(root, out, *, horizons, stride, books_per_time, seed):
    rng = np.random.default_rng(seed)
    horizons = sorted(horizons)
    inputs = market_inputs(root)
    market = inputs['market']

    # Every horizon uses the same rows: eligibility follows the longest path.
    decisions, split = decision_times(inputs['candle_end'], inputs['valid'], stride, horizons[-1])
    repeat = np.repeat(np.arange(len(decisions)), books_per_time)
    weights = sample_books(len(repeat), rng)
    room, leverage, share = sample_account(len(repeat), rng)
    columns = dict(row_id=np.arange(len(repeat)), split=split[repeat],
                   **labelled_columns(inputs, decisions, repeat, weights, room, leverage, FEE_RATE * share, horizons))

    frame = pd.DataFrame(columns)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), out / 'rows.parquet')
    summary, development = {}, []
    for name in SPLITS:
        part = frame[frame['split'] == name]
        summary[name] = dict(rows=int(len(part)), decision_times=int(part['decision_index'].nunique()),
                             first=str(part['decision_time'].min()), last=str(part['decision_time'].max()))
        # Label statistics are never computed for the sealed block.
        if name != 'sealed_test':
            summary[name]['positive_rate'] = {h: float(part[f'y_h{h}'].mean()) for h in horizons}
            development.append(name)
    comparison = {name: label_comparison(frame[frame['split'] == name], horizons) for name in development}
    (out / 'label_comparison.json').write_text(json.dumps(comparison, indent=2))
    manifest = dict(horizons_minutes=horizons, stride_minutes=stride, books_per_time=books_per_time, seed=seed,
                    splits=SPLITS, drawdown=DRAWDOWN, room_range=ROOM_RANGE, leverage_range=LEVERAGE_RANGE,
                    proposal_share_range=PROPOSAL_SHARE_RANGE, fee_rate=FEE_RATE, labels=LABELS,
                    ewma_half_lives=EWMA_HALF_LIVES, market_features=list(market), summary=summary)
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--market-root', required=True, help='Folder containing pre_processed/ and features/.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--horizons', type=int, nargs='+', default=list(HORIZONS), help='Horizons in one-minute bars.')
    parser.add_argument('--stride', type=int, default=5, help='Minutes between decision times.')
    parser.add_argument('--books-per-time', type=int, default=2)
    parser.add_argument('--seed', type=int, default=20261021)
    args = parser.parse_args()
    manifest = build(args.market_root, args.out, horizons=args.horizons, stride=args.stride,
                     books_per_time=args.books_per_time, seed=args.seed)
    print(json.dumps(manifest['summary'], indent=2))


if __name__ == '__main__':
    main()
