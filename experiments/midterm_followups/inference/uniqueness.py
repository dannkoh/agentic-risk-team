"""Part (4): average label uniqueness of the 24-hour labels (Lopez de Prado, AFML ch. 4) and effective sample sizes of
the training and test decision rows (liquidation_hazard/work/rows.parquet, read only; development period H2 2024 only).

Label span. y24 = 1 if GMX records a liquidation of the leg within 24 h of the decision (t_src). The label is resolved at
  end = min(t_src + 24 h, t_final) for legs whose final event is a decrease or a recorded liquidation (after the leg's
  final event nothing can change the label; for a liquidated leg t_final = t_liq), and end = t_src + 24 h for the 2.9% of
  rows whose leg's last ledger event is an increase (the leg's end is not recorded, so the full window is kept).
  Variant 'window': every label spans the full vertical barrier [t_src, t_src + 24 h] (AFML's triple-barrier span with
  no early exit), an upper bound on overlap. Spans are on a one-minute grid: [floor(t_src), max(floor + 1, ceil(end))).
  Every span is clipped at 2025-01-01 (nothing after 2024 is read or used).

Concurrency c_t = number of labels in the same group whose span covers minute t; uniqueness of label i at t = 1 / c_t;
average uniqueness u_i = mean of 1 / c_t over i's span (AFML 4.3-4.4). Groups (what "concurrent" means):
  leg     : decisions on the same leg (their labels are the same liquidation event, the AFML case of redundant labels)
  account : decisions of the same trader on any leg
  market  : every trader's decisions on the same underlying (BTC or ETH): labels that share the same price path
  all     : every decision (the whole crypto market as one instrument)

Effective sample sizes (rows of each period, the hazard model's weights w = min(1, 10 / trader decisions in the period)
/ legs in the decision):
  N                     rows
  sum u                 AFML's uniqueness-weighted count
  Kish(w)               (sum w)^2 / sum w^2
  Kish(w; u)            (sum u w)^2 / sum u w^2: Kish's formula when row i stands for u_i independent copies of weight
                        w_i (reduces to sum u when w = 1 and to Kish(w) when u = 1)
  ESS_cluster(scheme)   p(1 - p) / Var*(p_hat): the number of independent Bernoulli(p) draws with the same variance as the
                        weighted label rate p_hat under that bootstrap (2,000 draws: rows, legs, episodes, traders,
                        calendar days of the decision, 5-day moving blocks, trader x day product), seeds 301..307.

python -B uniqueness.py -> work/uniqueness.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
MIN, DAY = 60_000, 86_400_000
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').value // 10**6)
SEAL = int(pd.Timestamp('2025-01-01', tz='UTC').value // 10**6)
DRAWS = 2000


def avg_uniqueness(g, s, e):
    """g group code, s / e integer span [s, e) with e > s. Returns u_i = mean over the span of 1 / concurrency."""
    n = len(s)
    gg = np.concatenate([g, g])
    tt = np.concatenate([s, e])
    dd = np.concatenate([np.ones(n), -np.ones(n)])
    o = np.lexsort((dd, tt, gg))                     # by group, time; at equal time ends (-1) before starts (+1)
    gg, tt, dd = gg[o], tt[o], dd[o]
    c = np.cumsum(dd)                                # every group nets to zero, so the global running sum is per group
    assert abs(c[-1]) < 0.5 and c.min() > -0.5
    same = np.r_[gg[1:] == gg[:-1], False]
    seg = np.where(same, np.r_[np.diff(tt), 0], 0).astype(float)
    inv = np.where(c > 0.5, 1.0 / np.maximum(c, 1.0), 0.0)
    F = np.r_[0.0, np.cumsum(seg * inv)[:-1]]        # integral of 1/c up to each event (gaps between groups add 0)
    pos = np.empty(2 * n, dtype=np.int64)
    pos[o] = np.arange(2 * n)
    u = (F[pos[n:]] - F[pos[:n]]) / (e - s)
    return u, c


def kish(w):
    return float(w.sum() ** 2 / (w ** 2).sum())


def boot_counts(rng, k, B):
    return np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(B)]).astype(float)


def mbb_counts(rng, k, b, B):
    nb, out = int(np.ceil(k / b)), np.empty((B, k))
    for r in range(B):
        st = rng.integers(0, k - b + 1, nb)
        out[r] = np.bincount((st[:, None] + np.arange(b)[None, :]).ravel()[:k], minlength=k)
    return out


CHUNK = 200


def ess_cluster(y, w, codes, seed):
    """p(1-p) / Var*(weighted rate) under the cluster bootstrap of each scheme (sums aggregated per cluster; draws made
    in chunks of 200 from one generator per scheme)."""
    p = float(np.average(y, weights=w))
    out = {}
    for i, (name, code) in enumerate(codes.items()):
        rng = np.random.default_rng(seed + i)
        if name == 'twoway':
            tc, dc = code
            cell, cc = np.unique(tc.astype(np.int64) * 10_000 + dc, return_inverse=True)
            ct, cd = cell // 10_000, cell % 10_000
            sy, sw = np.bincount(cc, w * y), np.bincount(cc, w)
            rng_d = np.random.default_rng(seed + 100)
            nt, nd = int(tc.max() + 1), int(dc.max() + 1)
            draw = lambda B: boot_counts(rng, nt, B)[:, ct] * boot_counts(rng_d, nd, B)[:, cd]
            k = len(sy)
        else:
            k = int(code.max() + 1)
            sy, sw = np.bincount(code, w * y, minlength=k), np.bincount(code, w, minlength=k)
            draw = (lambda B: mbb_counts(rng, k, 5, B)) if name == 'mbb5' else (lambda B: boot_counts(rng, k, B))
        ph = np.concatenate([(lambda M: (M @ sy) / (M @ sw))(draw(min(CHUNK, DRAWS - j))) for j in range(0, DRAWS, CHUNK)])
        v = float(np.var(ph, ddof=1))
        out[name] = dict(clusters=int(k), sd=float(np.sqrt(v)), ess=float(p * (1 - p) / v),
                         ci=[float(np.percentile(ph, 2.5)), float(np.percentile(ph, 97.5))])
    return p, out


if __name__ == '__main__':
    t0 = time.time()
    cols = ['period', 'account', 'episode', 'leg_id', 'asset', 't_src', 't_dec', 't_final', 'final_kind', 'liquidated', 't_liq',
            'y24', 'w', 'start_ms', 'end_ms']
    d = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=cols)
    assert d.t_src.max() < SEAL and d.end_ms.max() < SEAL and d.t_final.max() < SEAL, 'nothing from 2025 or later'
    liq = d.liquidated.to_numpy()
    assert (d.t_final[liq] == d.t_liq[liq]).all()
    s_ms = d.t_src.to_numpy()
    end_res = np.where(d.final_kind.to_numpy() == 'increase', s_ms + DAY, np.minimum(s_ms + DAY, d.t_final.to_numpy()))
    end_win = s_ms + DAY
    s = s_ms // MIN
    spans = {}
    for nm, en in (('resolved', end_res), ('window', end_win)):
        en = np.minimum(en, SEAL)
        spans[nm] = np.maximum(s + 1, -(-en // MIN))
    res = dict(rows=int(len(d)), span_definition=__doc__.split('Concurrency')[0].strip(), periods={})
    for period in ('train', 'test'):
        m = (d.period == period).to_numpy()
        dp = d[m]
        y, w = dp.y24.to_numpy(float), dp.w.to_numpy(float)
        groups = {'leg': pd.factorize(dp.leg_id)[0], 'account': pd.factorize(dp.account)[0], 'market': pd.factorize(dp.asset)[0],
                  'all': np.zeros(len(dp), dtype=np.int64)}
        R = dict(rows=int(m.sum()), traders=int(dp.account.nunique()), legs=int(dp.leg_id.nunique()),
                 episodes=int(dp[['account', 'episode']].drop_duplicates().shape[0]),
                 first_decision=str(pd.to_datetime(dp.t_src.min(), unit='ms')), last_decision=str(pd.to_datetime(dp.t_src.max(), unit='ms')),
                 weighted_y24=float(np.average(y, weights=w)), unweighted_y24=float(y.mean()), kish_w=kish(w), uniqueness={})
        for nm in ('resolved', 'window'):
            ss, ee = s[m], spans[nm][m]
            R.setdefault('span_hours', {})[nm] = dict(mean=float(((ee - ss) / 60).mean()), median=float(np.median((ee - ss) / 60)))
            for gname, g in groups.items():
                u, c = avg_uniqueness(g, ss, ee)
                assert (u > 0).all() and (u <= 1 + 1e-9).all()
                R['uniqueness'][f'{nm}|{gname}'] = dict(
                    mean_u=float(u.mean()), weighted_mean_u=float(np.average(u, weights=w)), median_u=float(np.median(u)),
                    p10_u=float(np.percentile(u, 10)), share_fully_unique=float((u > 1 - 1e-9).mean()), sum_u=float(u.sum()),
                    kish_w_u=float((u * w).sum() ** 2 / (u * w * w).sum()), max_concurrency=int(c.max()),
                    mean_u_y24_pos=float(u[y == 1].mean()), mean_u_y24_neg=float(u[y == 0].mean()))
        if period == 'train':
            ee = spans['resolved'][m] * MIN
            R['train_labels_resolved_after_split'] = dict(rows=int((ee > SPLIT).sum()), weighted_share=float(w[ee > SPLIT].sum() / w.sum()),
                                                          rows_in_episodes_ending_after_split=int((dp.end_ms > SPLIT).sum()))
        dday = (dp.t_dec.to_numpy() // DAY)
        dday = (dday - dday.min()).astype(np.int64)
        tc = pd.factorize(dp.account)[0]
        codes = {'row': np.arange(len(dp)), 'leg': groups['leg'], 'episode': pd.factorize(dp.account + '|' + dp.episode.astype(str))[0],
                 'trader': tc, 'day': dday, 'mbb5': dday, 'twoway': (tc, dday)}
        p, E = ess_cluster(y, w, codes, 301)
        R['ess_cluster'] = E
        R['days'] = int(dday.max() + 1)
        res['periods'][period] = R
        print(period, f'{time.time() - t0:.0f}s', 'rows', R['rows'], 'kish', round(R['kish_w']),
              {k: round(v['mean_u'], 3) for k, v in R['uniqueness'].items()}, {k: round(v['ess']) for k, v in E.items()}, flush=True)
    json.dump(res, open(f'{HERE}/work/uniqueness.json', 'w'), indent=1)
    print('total', f'{time.time() - t0:.0f}s')
