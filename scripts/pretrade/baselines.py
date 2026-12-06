"""Fit formula and learned baselines at every horizon and write development-test scores.

B1   arithmetic only: logistic regression on room, leverage, delta and the entry fee; no market data.
B2   the breach probability if one-minute book returns were independent Gaussian with the EWMA
     volatility, from close-to-close ('close') or high-low range ('range') volatility. The
     half-life is chosen on validation.
B2+  the better B2 recalibrated on validation with the room and book variables. It is the
     strongest formula baseline and the reference in pretrade.evaluate.
B3   logistic regression and XGBoost on all inputs; XGBoost also on two smaller input sets
     (room and book with volatility-scaled room; plus volatility features) as a feature-group ablation.

Each baseline is a separate model per horizon, fitted on the training block of one row
file (--rows, for example rows_real.parquet from pretrade.accounts). Selection and
calibration use its validation block only, scores are written for its development-test
block, and the sealed test block is never read. pretrade.evaluate computes the metrics.
The calibrated formula and the all-input XGBoost of every horizon are kept in models.pkl
for the gate in pretrade.system.
"""
import argparse
import json
from pathlib import Path
import pickle
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.preprocessing import StandardScaler

from .rows import DRAWDOWN, ROOM_RANGE, book_kind, row_layout

EPS = 1e-6
BOOK = ['w_btc', 'w_eth']
ARITHMETIC = ['log_delta', 'room', 'log_leverage', 'fee']
SCALED_ROOM = ['log_delta_over_sigma', 'log_delta_over_sigma_range']
ACCOUNT_INPUTS = BOOK + ARITHMETIC + SCALED_ROOM
VOLATILITY_PATTERNS = ('return_vol_', 'atr_normalized_', 'bb_width_', 'downside_deviation_', 'candle_range',
                       'pair_return_corr_')
KEEP = ['row_id', 'decision_time', 'w_btc', 'w_eth', 'log_delta', 'room', 'leverage', 'weight']
# Carried into score files when present, so real-book results can be grouped by replay run.
IDENTIFIERS = ['split', 'account', 'episode', 'capital', 'flat_start', 'source_id', 'asset', 'notional']


def breach_tables(horizons, *, paths=200_000, bins=800, seed=0):
    """Joint distribution of two statistics of a Gaussian random walk with unit steps, per horizon.

    R_h = max_{j<=h} (-x_j) is the largest fall from entry; Q_h = max_{j<=h} (0.9 M_j - x_j), with
    M_j the running maximum of 0, x_1..x_j. A frozen book marked each minute reaches the running-peak
    boundary within h exactly when R_h >= (delta - fee) / sigma or Q_h >= (0.1 / L - 0.1 fee) / sigma.
    All horizons read the same paths and share bin edges, so probabilities never fall as h grows.
    Returns, per horizon, the edges of R and Q and below[i, k] = P(R_h < r_i, Q_h < q_k).
    """
    rng = np.random.default_rng(seed)
    longest = max(horizons)
    r, q = {h: [] for h in horizons}, {h: [] for h in horizons}
    for start in range(0, paths, 50_000):
        x = np.cumsum(rng.standard_normal((min(50_000, paths - start), longest), dtype=np.float32), axis=1)
        fall = np.maximum.accumulate(-x, axis=1)
        new_peak = np.maximum.accumulate((1 - DRAWDOWN) * np.maximum.accumulate(np.maximum(x, 0), axis=1) - x, axis=1)
        # A path that never dips below entry has a negative statistic; it breaches no threshold >= 0,
        # so it is counted in the lowest bin rather than dropped from the histogram.
        for h in horizons:
            r[h].append(np.maximum(fall[:, h - 1], 0))
            q[h].append(np.maximum(new_peak[:, h - 1], 0))
    r, q = {h: np.concatenate(v) for h, v in r.items()}, {h: np.concatenate(v) for h, v in q.items()}
    r_edges = np.linspace(0, r[longest].max() * 1.0001, bins + 1)
    q_edges = np.linspace(0, q[longest].max() * 1.0001, bins + 1)
    tables = {}
    for h in horizons:
        below = np.zeros((bins + 1, bins + 1))
        below[1:, 1:] = np.histogram2d(r[h], q[h], bins=[r_edges, q_edges])[0].cumsum(0).cumsum(1) / paths
        tables[h] = (r_edges, q_edges, below)
    return tables


def formula_probability(frame, sigma, table):
    """Gaussian-walk breach probability for each row, read from a breach_tables entry.

    The joint distribution is interpolated bilinearly between bin edges, which keeps the
    probability monotone in room and in leverage.
    """
    r_edges, q_edges, below = table
    sigma = np.asarray(sigma, np.float64) + 1e-12
    fee = frame['fee'].to_numpy(np.float64)
    fall = (frame['delta'].to_numpy(np.float64) - fee) / sigma
    new_peak = (DRAWDOWN / frame['leverage'].to_numpy(np.float64) - DRAWDOWN * fee) / sigma

    def position(edges, values):
        return np.clip((values - edges[0]) / (edges[1] - edges[0]), 0, len(edges) - 1)

    u, v = position(r_edges, fall), position(q_edges, new_peak)
    i, k = np.minimum(u.astype(int), len(r_edges) - 2), np.minimum(v.astype(int), len(q_edges) - 2)
    du, dv = u - i, v - k
    inside = (below[i, k] * (1 - du) * (1 - dv) + below[i + 1, k] * du * (1 - dv)
              + below[i, k + 1] * (1 - du) * dv + below[i + 1, k + 1] * du * dv)
    return np.clip(1 - inside, EPS, 1 - EPS)


class Platt:
    """Logistic recalibration of a score (and optional extra columns), fitted on validation."""
    def fit(self, x, y, sample_weight=None):
        x = np.asarray(x, np.float64).reshape(len(y), -1)
        self.scale = StandardScaler().fit(x)
        self.model = LogisticRegression(C=1e6, max_iter=2000).fit(self.scale.transform(x), y, sample_weight=sample_weight)
        return self

    def predict(self, x):
        x = np.asarray(x, np.float64).reshape(-1, self.scale.n_features_in_)
        return np.clip(self.model.predict_proba(self.scale.transform(x))[:, 1], EPS, 1 - EPS)


def more_room(frame, inputs, factor=1.1):
    """The same rows with 10% more room at the same leverage, capped at the largest sampled room."""
    wider = frame[inputs].copy()
    room = np.minimum(frame['room'] * factor, ROOM_RANGE[1])
    step = np.log(room / frame['room'])
    for column in ('log_delta', *SCALED_ROOM):
        if column in wider:
            wider[column] += step
    if 'room' in wider:
        wider['room'] = room
    return wider


def room_violations(predict, frame, inputs):
    """Share of rows whose breach probability rises when the room grows by 10%; more room can only help."""
    return float((predict(more_room(frame, inputs)) > predict(frame[inputs]) + 1e-6).mean())


def calibration_inputs(frame, p):
    """B2+ inputs: the formula's logit plus the arithmetic and book-kind variables."""
    kind = book_kind(frame['w_btc'].to_numpy(), frame['w_eth'].to_numpy())
    return np.column_stack([logit(p), frame[ARITHMETIC].to_numpy(np.float64), kind == 'single', kind == 'hedged'])


def input_sets(layout):
    market = layout['market_features']
    volatility = [c for c in market if any(p in c for p in VOLATILITY_PATTERNS)]
    return dict(formula_inputs=ACCOUNT_INPUTS, volatility=ACCOUNT_INPUTS + volatility,
                all=market + ACCOUNT_INPUTS)


def load(rows, splits=('train', 'validation', 'development_test')):
    """The file's layout (rows.row_layout) and its blocks, each with a 'weight' column.

    rows: one parquet with a 'split' column, such as rows_real.parquet from pretrade.accounts.
    The sealed block is never read. A 'weight' column in the file weights fitting, early
    stopping and calibration; without one, every row counts once.
    """
    layout = row_layout(pq.read_schema(rows).names)
    frame = pq.read_table(rows, filters=[('split', 'in', list(splits))]).to_pandas()
    if 'weight' not in frame:
        frame['weight'] = 1.0
    return layout, {name: frame[frame['split'] == name].reset_index(drop=True) for name in splits}


def write_scores(out, frame, horizons, scores, notes):
    """Development-test scores, one column per method and horizon, beside the labels and account columns."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    keep = KEEP + [c for c in IDENTIFIERS if c in frame] + [f'y_h{h}' for h in horizons]
    pd.concat([frame[keep].reset_index(drop=True), pd.DataFrame(scores)], axis=1).to_parquet(out / 'scores.parquet')
    (out / 'notes.json').write_text(json.dumps(notes, indent=2, default=float))


def run(rows, out, *, threads, seed, table_paths=200_000, sets=('all', 'formula_inputs', 'volatility')):
    """sets: the input sets XGBoost is fitted on; 'all' is always fitted, the others form the input-group ablation."""
    import xgboost as xgb

    layout, parts = load(rows)
    horizons = layout['horizons_minutes']
    sets = {k: v for k, v in input_sets(layout).items() if k == 'all' or k in sets}
    inputs = sets['all']
    train, val, test = parts['train'], parts['validation'], parts['development_test']
    weight = {k: v['weight'].to_numpy() for k, v in parts.items()}
    scaler = StandardScaler().fit(train[inputs].to_numpy())
    x = {k: scaler.transform(v[inputs].to_numpy()) for k, v in parts.items() if k != 'development_test'}
    arithmetic = StandardScaler().fit(train[ARITHMETIC].to_numpy())
    tables = breach_tables(horizons, paths=table_paths, seed=seed)
    scores, fitted = {}, {}
    notes = dict(rows=str(rows), inputs=len(inputs), input_sets={k: len(v) for k, v in sets.items()},
                 horizons=horizons, block_rows={k: len(v) for k, v in parts.items()}, per_horizon={})

    def clip(p):
        return np.clip(p, EPS, 1 - EPS)

    for h in horizons:
        y = {k: v[f'y_h{h}'].to_numpy() for k, v in parts.items()}
        note = notes['per_horizon'][h] = {}
        predictors = {}

        # B1: arithmetic only, fitted on train.
        b1 = LogisticRegression(C=1e6, max_iter=2000).fit(arithmetic.transform(train[ARITHMETIC].to_numpy()), y['train'],
                                                          sample_weight=weight['train'])
        predictors['B1_arithmetic'] = lambda f, m=b1: clip(m.predict_proba(arithmetic.transform(f[ARITHMETIC].to_numpy()))[:, 1])

        # B2: Gaussian-walk formula; half-life and volatility kind chosen on validation log loss.
        table = tables[h]
        losses = {}
        for kind in ('close', 'range'):
            for hl in layout['ewma_half_lives']:
                losses[f'{kind}_hl{hl}'] = log_loss(
                    y['validation'], formula_probability(val, val[f'book_sigma_{kind}_hl{hl}'], table),
                    sample_weight=weight['validation'])
            choice = min((k for k in losses if k.startswith(kind)), key=losses.get)
            predictors[f'B2_{kind}'] = lambda f, c=choice, t=table: formula_probability(f, f[f'book_sigma_{c}'], t)
            note[f'B2_{kind}_choice'] = choice
        note['B2_validation_log_loss'] = losses
        choice = note['B2_plus_base'] = min(losses, key=losses.get)
        b2_plus = Platt().fit(calibration_inputs(val, formula_probability(val, val[f'book_sigma_{choice}'], table)),
                              y['validation'], sample_weight=weight['validation'])
        predictors['B2_plus'] = lambda f, c=choice, t=table, m=b2_plus: m.predict(
            calibration_inputs(f, formula_probability(f, f[f'book_sigma_{c}'], t)))
        fitted[h] = dict(formula=dict(sigma=f'book_sigma_{choice}', table=table, platt=b2_plus))

        # B3a: logistic regression on all inputs, C chosen on validation.
        started, chosen = time.time(), None
        for c in (0.01, 0.1, 1.0):
            model = LogisticRegression(C=c, max_iter=3000).fit(x['train'], y['train'], sample_weight=weight['train'])
            loss = log_loss(y['validation'], model.predict_proba(x['validation'])[:, 1], sample_weight=weight['validation'])
            if chosen is None or loss < chosen[0]:
                chosen = (loss, c, model)
        note['B3_logistic_C'], note['B3_logistic_seconds'] = chosen[1], time.time() - started
        predictors['B3_logistic'] = lambda f, m=chosen[2]: clip(m.predict_proba(scaler.transform(f[inputs].to_numpy()))[:, 1])
        note['B3_logistic_room_violations'] = room_violations(
            lambda f, m=chosen[2]: m.predict_proba(scaler.transform(f.to_numpy()))[:, 1], test, inputs)

        # B3b: XGBoost with early stopping on validation, on each input set.
        for name, columns in sets.items():
            started = time.time()
            booster = xgb.XGBClassifier(n_estimators=3000, learning_rate=0.05, max_depth=6, subsample=0.8,
                                        colsample_bytree=0.5, min_child_weight=50, tree_method='hist',
                                        eval_metric='logloss', early_stopping_rounds=100, n_jobs=threads,
                                        random_state=seed)
            booster.fit(train[columns], y['train'], sample_weight=weight['train'],
                        eval_set=[(val[columns], y['validation'])], sample_weight_eval_set=[weight['validation']],
                        verbose=False)
            method = 'B3_xgboost' if name == 'all' else f'B3_xgboost_{name}'
            predictors[method] = lambda f, b=booster, c=columns: clip(b.predict_proba(f[c])[:, 1])
            note[f'{method}_trees'] = int(booster.best_iteration + 1)
            note[f'{method}_seconds'] = time.time() - started
            note[f'{method}_room_violations'] = room_violations(
                lambda f, b=booster: b.predict_proba(f)[:, 1], test, columns)
            if name == 'all':
                importance = pd.Series(booster.feature_importances_, index=columns).sort_values(ascending=False)
                note['B3_xgboost_top_features'] = importance.head(15).round(4).to_dict()
                fitted[h]['xgboost'] = dict(model=booster, columns=columns)

        for method, predict in predictors.items():
            scores[f'{method}__h{h}'] = predict(test)
        print(f'h={h}: B2+ on {note["B2_plus_base"]}, logistic C {chosen[1]}, '
              f'xgboost trees {note["B3_xgboost_trees"]}', flush=True)

    write_scores(out, test, horizons, scores, notes)
    with open(Path(out) / 'models.pkl', 'wb') as f:
        pickle.dump(dict(layout=layout, models=fitted), f)
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--rows', required=True, help='Row file with a split column, e.g. rows_real.parquet.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--seed', type=int, default=20261021)
    parser.add_argument('--sets', nargs='+', default=['all', 'formula_inputs', 'volatility'],
                        help="XGBoost input sets; 'all' alone skips the input-group ablation.")
    args = parser.parse_args()
    notes = run(args.rows, args.out, threads=args.threads, seed=args.seed, sets=args.sets)
    print(json.dumps({h: {k: v for k, v in n.items() if 'top_features' not in k and 'log_loss' not in k}
                      for h, n in notes['per_horizon'].items()}, indent=2, default=float))


if __name__ == '__main__':
    # Run the imported module, so pickled classes in models.pkl are pretrade.baselines.*, not __main__.*.
    from pretrade.baselines import main
    main()
