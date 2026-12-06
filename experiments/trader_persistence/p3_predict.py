"""Part 3: does trader history predict the next episode beyond the episode's own state at its start?

Rows: every development episode. Split by start: train 2024-07-01 .. 2024-09-30, test 2024-10-01 .. 2024-12-31.
Targets (as traded):
  reached   the episode touches the 10% running-peak line on declared capital
  liq       the episode contains a recorded GMX liquidation
  big_loss  the episode's USD loss exceeds 10% of its declared capital (declared capital is itself the median
            peak position of the account's episodes that ended in the previous 30 days)
Feature sets (all known at the episode's first decision):
  S0  state (task list): asset, side, hour, log first-order leverage, log first-order posted collateral,
      log declared capital, log first order / declared capital
  S1  S0 + protocol / order kind (market, limit, V1), collateral kind (stablecoin or not), orders and legs in the
      first decision, first order adds to an open position, weekday, asset volatility over the last 1 h and 24 h,
      side-signed asset return over the last 1 h and 24 h
  S0H S0 + all history (the task's literal "(ii)")
  S1L S1 + long-run history only: all-period count of earlier episodes, development episodes so far, shares and
      counts of earlier reaches / GMX-liquidation episodes / big losses, liquidation count, mean return, worst
      drawdown, current leverage / collateral / notional against the trader's earlier medians
  S1T S1L without the three comparisons of this order with the trader's earlier medians (trait only)
  S1H S1L + recent history: previous episode's reach, liquidation, return, max drawdown, loss share, decisions,
      stop-loss use, duration, gap to this start, ratios of this first order's collateral / notional / leverage
      and capital to the previous episode's, hours since the last reach and last liquidation, episodes ending
      in the last 7 and 30 days
Models: L2 logistic regression (standardized, clipped numeric inputs; one-hot categoricals; C chosen on a
validation set of 20% of training traders) and sklearn HistGradientBoostingClassifier (iterations chosen on the
same validation traders, then refit on all training rows). Training and test weights: each trader counts at
most 10 episodes within the period (min(1, 10/n)). Metrics on the test period: weighted AUROC, log loss and
Brier; 200 whole-trader bootstrap draws of the test set, paired across models. Diagnostic: log loss after one
constant logit shift per model fitted on the test rows (the base rate moves from 12.7% to 18.4% reached and from
15.4% to 25.3% GMX liquidation between the periods), which isolates what is not calibration-in-the-large.
Sensitivity: training rows whose episode ends after 2024-10-01 dropped (embargo).
Writes results/p3_*.csv and results/p3_tables.md.
"""
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from scipy.optimize import minimize_scalar
from scipy.special import expit

from common import boot_counts, cap_weights, ci, trader_codes

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
R = sys.argv[2] if len(sys.argv) > 2 else 'results'
EMBARGO = len(sys.argv) > 3 and sys.argv[3] == 'embargo'
TAG = '_embargo' if EMBARGO else ''
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
d = pd.read_parquet(f'{D}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)

# ---- features ----
lg = lambda x: np.log(np.clip(x.astype(float), 1e-12, None))
F = pd.DataFrame(index=d.index)
F['asset_eth'] = (d.asset == 'ETH').astype(float)
F['side_long'] = (d.side > 0).astype(float)
F['hour'] = d.hour.astype(float)
F['log_leverage'] = lg(d.first_leverage)
F['log_collateral'] = lg(d.first_collateral)
F['log_capital'] = lg(d.capital)
F['log_size_vs_capital'] = lg(d.first_vs_capital)
S0 = list(F.columns)
F['order_kind'] = d.order_kind.map({'market': 0, 'limit': 1, 'v1': 2}).astype(float)
F['volatile_collateral'] = (d.collateral_kind == 'volatile').astype(float)
F['first_dec_orders'] = d.first_dec_orders.astype(float)
F['first_dec_multi_leg'] = (d.first_dec_pairs > 1).astype(float)
F['adds_existing'] = d.adds_existing.astype(float)
F['weekday'] = d.weekday.astype(float)
F['vol_1h'] = d.vol_1h
F['vol_24h'] = d.vol_24h
F['signed_ret_1h'] = d.signed_ret_1h
F['signed_ret_24h'] = d.signed_ret_24h
S1 = list(F.columns)
n = d.n_prev_dev.astype(float)
nn = n.where(n > 0)
F['log1p_prior_episodes'] = np.log1p(d.episode.astype(float))
F['log1p_prev_dev'] = np.log1p(n)
F['share_reached'] = d.cum_reached / nn
F['share_liq_eps'] = d.cum_liq_eps / nn
F['share_big_loss'] = d.cum_big_loss / nn
F['cum_reached'] = d.cum_reached
F['cum_liq_eps'] = d.cum_liq_eps
F['cum_liq'] = d.cum_liq
F['cum_ret_mean'] = d.cum_ret_mean
F['cum_maxdd_max'] = d.cum_maxdd_max
F['lev_vs_hist'] = lg(d.first_leverage) - lg(d.hist_med_leverage)
F['coll_vs_hist'] = lg(d.first_collateral) - lg(d.hist_med_collateral)
F['notional_vs_hist'] = lg(d.first_notional) - lg(d.hist_med_notional)
F['hist_med_decisions'] = d.hist_med_decisions
LONG = [c for c in F.columns if c not in S1]
F['prev_reached'] = d.prev_reached.astype(float)
F['prev_liq'] = d.prev_liq.astype(float)
F['prev_ret'] = d.prev_ret
F['prev_max_drawdown'] = d.prev_max_drawdown
F['prev_loss_frac'] = d.prev_loss_frac
F['prev_log_decisions'] = lg(d.prev_decisions)
F['prev_stop_loss'] = (d.prev_stop_loss_closes > 0).astype(float).where(d.prev_stop_loss_closes.notna())
F['prev_log_duration'] = np.log1p(d.prev_duration_hours.astype(float))
F['log_gap_hours'] = np.log1p(np.clip(d.gap_hours.astype(float), 0, None))
F['coll_vs_prev'] = lg(d.first_collateral) - lg(d.prev_first_collateral)
F['notional_vs_prev'] = lg(d.first_notional) - lg(d.prev_first_notional)
F['lev_vs_prev'] = lg(d.first_leverage) - lg(d.prev_median_leverage)
F['capital_vs_prev'] = lg(d.capital) - lg(d.prev_capital)
F['log_hours_since_reach'] = np.log1p(np.clip(d.hours_since_reach.astype(float), 0, None))
F['log_hours_since_liq'] = np.log1p(np.clip(d.hours_since_liq.astype(float), 0, None))
F['eps_last_7d'] = d.eps_last_7d
F['eps_last_30d'] = d.eps_last_30d
RECENT = [c for c in F.columns if c not in S1 + LONG]
F = F.replace([np.inf, -np.inf], np.nan)
DEVIATION = ['lev_vs_hist', 'coll_vs_hist', 'notional_vs_hist']
TRAIT = [c for c in LONG if c not in DEVIATION]
SETS = dict(S0=S0, S1=S1, S0H=S0 + LONG + RECENT, S1T=S1 + TRAIT, S1L=S1 + LONG, S1H=S1 + LONG + RECENT)
CATEGORICAL = {'asset_eth', 'side_long', 'order_kind', 'volatile_collateral', 'first_dec_multi_leg', 'adds_existing',
               'prev_reached', 'prev_liq', 'prev_stop_loss'}
ONEHOT = {'hour': 24, 'weekday': 7, 'order_kind': 3}
TARGETS = dict(reached=d.reached.astype(float).to_numpy(), liq=d.liq.astype(float).to_numpy(),
               big_loss=d.big_loss.astype(float).to_numpy())

train = (d.start_ms < SPLIT).to_numpy()
if EMBARGO:
    train &= (d.end_ms <= SPLIT).to_numpy()
test = (d.start_ms >= SPLIT).to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_tr = cap_weights(d.trader.to_numpy()[tr_idx])
w_te = cap_weights(d.trader.to_numpy()[te_idx])
rng = np.random.default_rng(5)
tr_traders = np.unique(d.trader.to_numpy()[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in d.trader.to_numpy()[tr_idx]])


def lr_matrix(cols, fit_rows, rows):
    """Design matrix for the logistic regression: one-hot hour / weekday / order kind, clipped and standardized
    numerics, missing values set to 0 with an indicator per column that has missing values."""
    blocks, names = [], []
    X = F.iloc[rows][cols]
    Xf = F.iloc[fit_rows][cols]
    for c in cols:
        if c in ONEHOT:
            v = X[c].fillna(-1).astype(int).to_numpy()
            blocks.append(np.eye(ONEHOT[c] + 1)[np.clip(v, -1, ONEHOT[c] - 1) + 1][:, 1:])
            names += [f'{c}={k}' for k in range(ONEHOT[c])]
            continue
        x = X[c].to_numpy(float)
        xf = Xf[c].to_numpy(float)
        miss_fit = np.isnan(xf).any()
        lo, hi = np.nanpercentile(xf, [0.5, 99.5])
        xc = np.clip(xf, lo, hi)
        mu, sd = np.nanmean(xc), np.nanstd(xc) or 1.0
        z = (np.clip(x, lo, hi) - mu) / sd
        if miss_fit:
            blocks.append(np.isnan(z)[:, None].astype(float))
            names.append(f'{c}_missing')
        blocks.append(np.nan_to_num(z)[:, None])
        names.append(c)
    return np.hstack(blocks)


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_lr(cols, y):
    Xtr = lr_matrix(cols, tr_idx[~is_val], tr_idx)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000)
        m.fit(Xtr[~is_val], y[tr_idx][~is_val], sample_weight=w_tr[~is_val])
        ll = wlogloss(y[tr_idx][is_val], m.predict_proba(Xtr[is_val])[:, 1], w_tr[is_val])
        if best is None or ll < best[0]:
            best = (ll, C)
    X_all = lr_matrix(cols, tr_idx, np.r_[tr_idx, te_idx])
    m = LogisticRegression(C=best[1], max_iter=3000).fit(X_all[:len(tr_idx)], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X_all[len(tr_idx):])[:, 1], dict(C=best[1], val_logloss=best[0])


def fit_hgb(cols, y):
    X = F[cols].to_numpy(float)
    cat = [c in CATEGORICAL for c in cols]
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=np.array(cat) if any(cat) else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = int(np.argmin(losses)) + 1
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], dict(iterations=it, val_logloss=float(min(losses))), m


class Scorer:
    """Weighted AUROC, log loss and Brier on the test rows, under bootstrap multiplicities."""

    def __init__(self, y, rows_mask, counts, code):
        self.y, self.mask = y[rows_mask], rows_mask
        self.code = code[rows_mask]
        self.w = w_te[rows_mask]
        self.W = np.vstack([self.w, counts[:, self.code] * self.w])  # row 0: point estimate

    def __call__(self, p):
        p = np.clip(p[self.mask], 1e-6, 1 - 1e-6)
        y = self.y
        u, inv = np.unique(p, return_inverse=True)
        out = []
        ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
        br_i = (p - y) ** 2
        # Diagnostic: log loss after shifting every logit by one constant fitted on the test rows (point weights),
        # which removes the change in base rate between the periods and leaves what the ranking and spread carry.
        z = np.log(p / (1 - p))
        shift = minimize_scalar(lambda a: wlogloss(y, expit(z + a), self.w), bounds=(-5, 5), method='bounded').x
        q = np.clip(expit(z + shift), 1e-6, 1 - 1e-6)
        rl_i = -(y * np.log(q) + (1 - y) * np.log(1 - q))
        for w in self.W:
            pos = np.bincount(inv, w * y, len(u))
            neg = np.bincount(inv, w * (1 - y), len(u))
            below = np.cumsum(neg) - neg
            auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
            out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum(), (w * rl_i).sum() / w.sum()))
        return np.array(out)  # (1 + draws) x 4


if __name__ == '__main__':
    import os
    os.makedirs(R, exist_ok=True)
    t0 = time.time()
    trader_te = d.trader.to_numpy()[te_idx]
    code, nt = trader_codes(trader_te)
    counts = boot_counts(nt, seed=17)
    subsets = dict(all=np.ones(len(te_idx), bool), with_history=(d.n_prev_dev.to_numpy()[te_idx] > 0))
    preds, info, scores = {}, [], {}
    imp_rows = []
    for tname, y in TARGETS.items():
        scorers = {s: Scorer(y[te_idx], m, counts, code) for s, m in subsets.items()}
        for sname, cols in SETS.items():
            p_lr, i_lr = fit_lr(cols, y)
            p_hgb, i_hgb, model = fit_hgb(cols, y)
            for mname, p, i in (('logistic', p_lr, i_lr), ('hgb', p_hgb, i_hgb)):
                preds[(tname, sname, mname)] = p
                info.append(dict(target=tname, features=sname, model=mname, n_features=len(cols), **i))
                for sub, sc in scorers.items():
                    scores[(tname, sname, mname, sub)] = sc(p)
            if sname == 'S1H':
                # grouped permutation importance on the test rows (increase in weighted log loss), 5 repeats
                X = F[cols].to_numpy(float)[te_idx]
                base_ll = wlogloss(y[te_idx], p_hgb, w_te)
                groups = dict(state_S0=S0, state_extra=[c for c in S1 if c not in S0], long_history=LONG, recent_history=RECENT)
                r2 = np.random.default_rng(3)
                for gname, gcols in groups.items():
                    j = [cols.index(c) for c in gcols]
                    inc = []
                    for _ in range(5):
                        Xp = X.copy()
                        Xp[:, j] = Xp[r2.permutation(len(Xp))][:, j]
                        inc.append(wlogloss(y[te_idx], model.predict_proba(Xp)[:, 1], w_te) - base_ll)
                    imp_rows.append(dict(target=tname, group=gname, logloss_increase=float(np.mean(inc)),
                                         sd=float(np.std(inc))))
            print(f'{tname} {sname} done {time.time() - t0:.0f}s', flush=True)
    pd.DataFrame(info).to_csv(f'{R}/p3_fits{TAG}.csv', index=False)
    pd.DataFrame(imp_rows).to_csv(f'{R}/p3_importance{TAG}.csv', index=False)
    np.save(f'{R}/p3_preds{TAG}.npy', dict(preds=preds, test_rows=te_idx))
    rows = []
    for (tname, sname, mname, sub), a in scores.items():
        r = dict(target=tname, features=sname, model=mname, subset=sub, test_episodes=int(subsets[sub].sum()),
                 test_traders=int(len(np.unique(trader_te[subsets[sub]]))),
                 prevalence=float(np.average(TARGETS[tname][te_idx][subsets[sub]], weights=w_te[subsets[sub]])))
        for k, mname_ in enumerate(('auroc', 'logloss', 'brier', 'recal_logloss')):
            r[mname_] = float(a[0, k])
            r[f'{mname_}_ci'] = ci(a[1:, k])
        rows.append(r)
    res = pd.DataFrame(rows)
    res.to_csv(f'{R}/p3_scores{TAG}.csv', index=False)
    # paired gains
    COMPARE = [('S0H', 'S0', 'history over the task state (ii) - (i)'), ('S1H', 'S1', 'history over the wider state'),
               ('S1L', 'S1', 'long-run history over the wider state'), ('S1H', 'S1L', 'recent history over long-run history'),
               ('S1T', 'S1', 'trader trait (rates, counts) over the wider state'),
               ('S1L', 'S1T', 'deviation of this order from own earlier medians over the trait'),
               ('S1', 'S0', 'wider state over the task state')]
    gains = []
    for tname in TARGETS:
        for mname in ('logistic', 'hgb'):
            for sub in subsets:
                for a_, b_, lab in COMPARE:
                    A, B = scores[(tname, a_, mname, sub)], scores[(tname, b_, mname, sub)]
                    diff = A - B
                    g = dict(target=tname, model=mname, subset=sub, comparison=f'{a_} - {b_}', meaning=lab)
                    for k, m_ in enumerate(('auroc', 'logloss', 'brier', 'recal_logloss')):
                        g[f'd_{m_}'] = float(diff[0, k])
                        g[f'd_{m_}_ci'] = ci(diff[1:, k])
                    # Brier skill of A relative to B
                    g['brier_skill'] = float(1 - A[0, 2] / B[0, 2])
                    g['brier_skill_ci'] = ci(1 - A[1:, 2] / B[1:, 2])
                    gains.append(g)
    gains = pd.DataFrame(gains)
    gains.to_csv(f'{R}/p3_gains{TAG}.csv', index=False)

    f3 = lambda v, c, k=3: f'{v:.{k}f} [{c[0]:.{k}f}, {c[1]:.{k}f}]'
    lines = [f'Train rows {len(tr_idx):,} ({len(tr_traders):,} traders; 20% of traders held out for model selection), '
             f'test rows {len(te_idx):,} ({nt:,} traders).' + (' Embargo: training episodes that end after 2024-10-01 dropped.' if EMBARGO else ''), '',
             '| Target | Subset | Features | Model | Test episodes | Prevalence (w) | AUROC [CI] | Log loss [CI] | Brier [CI] | Log loss, base-rate shifted [CI] |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for _, r in res.iterrows():
        lines.append(f'| {r.target} | {r.subset} | {r.features} | {r.model} | {r.test_episodes:,} | {r.prevalence:.3f} | '
                     f'{f3(r.auroc, r.auroc_ci)} | {f3(r.logloss, r.logloss_ci, 4)} | {f3(r.brier, r.brier_ci, 4)} | '
                     f'{f3(r.recal_logloss, r.recal_logloss_ci, 4)} |')
    lines += ['', 'Paired gains (A - B) on the test period; log loss and Brier: negative is better. Brier skill = 1 - Brier(A)/Brier(B).', '',
              '| Target | Model | Subset | Comparison | dAUROC [CI] | dLog loss [CI] | dBrier [CI] | Brier skill [CI] | dLog loss, base-rate shifted [CI] |', '|---|---|---|---|---|---|---|---|---|']
    for _, g in gains.iterrows():
        lines.append(f'| {g.target} | {g.model} | {g.subset} | {g.comparison} ({g.meaning}) | {f3(g.d_auroc, g.d_auroc_ci)} | '
                     f'{f3(g.d_logloss, g.d_logloss_ci, 4)} | {f3(g.d_brier, g.d_brier_ci, 4)} | '
                     f'{g.brier_skill:+.1%} [{g.brier_skill_ci[0]:+.1%}, {g.brier_skill_ci[1]:+.1%}] | '
                     f'{f3(g.d_recal_logloss, g.d_recal_logloss_ci, 4)} |')
    imp = pd.DataFrame(imp_rows)
    lines += ['', 'Grouped permutation importance of the HGB S1H model on the test rows (increase in weighted log loss, mean of 5).', '',
              '| Target | Group | Log-loss increase | SD |', '|---|---|---|---|']
    for _, r in imp.iterrows():
        lines.append(f'| {r.target} | {r.group} | {r.logloss_increase:.4f} | {r.sd:.4f} |')
    fits = pd.DataFrame(info)
    lines += ['', 'Model selection on validation traders:', '', '```\n' + fits.to_string(index=False) + '\n```']
    open(f'{R}/p3_tables{TAG}.md', 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines[:60]))
    print(f'total {time.time() - t0:.0f}s')
