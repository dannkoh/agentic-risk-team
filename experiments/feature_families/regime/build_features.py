"""Feature family "regime": regime-change and distribution statistics of minute returns before each decision.

For every decision row of ../../liquidation_hazard/work/rows.parquet the features describe the Binance USD-M minute
candles of the position's asset ("own"), the other asset ("oth") and the pair ("x"), using only candles that closed at
or before floor(t_src to the minute): the last candle used is the one whose open_time is floor(t_src) - 1 minute (its
feature_available_at equals floor(t_src); asserted). Side-aware columns ("adv") take the adverse direction of the leg
(downside for longs, upside for shorts). No labels, no ledger information and nothing after t_src are read.

Everything is a deterministic function of the minute series up to the evaluation candle j (the same value that a rolling
computation over the full series would give at j); it is evaluated only at the candles that some decision uses.
No normalisation is fitted (the features are scale-free by construction: ratios, z-scores, p-values, shares).

Usage: OMP_NUM_THREADS=2 python -B build_features.py [smoke] [check]
  smoke: the first 4,000 evaluation candles only (no parquet written); check: compare the vectorised tests with scipy.
Writes features.parquet (one row per decision row, same order) and work/build.log.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.signal import lfilter
from scipy.stats import chi2, kstwobign, norm
from scipy.stats import f as fdist
from scipy.stats import t as tdist

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = REPO_ROOT + '/experiments/liquidation_hazard/work/rows.parquet'
KL = (DATA_ROOT + '/cf/'
      'klines/{}USDT-1m-2021-01-01-2026-08-31-klines.parquet')
ASSETS = ['BTC', 'ETH']
MINUTE = 60_000
START, END = pd.Timestamp('2024-05-01', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
LOOK = 1680                                   # longest matrix window: 240 + 1440 returns
PAIRS = [(30, 240), (60, 240), (60, 1440), (240, 1440)]   # (recent window, preceding reference window)
EDGES = np.array([-3, -2, -1.5, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 1.5, 2, 3], float)   # histogram bins, sd units
CHUNK = 2000
PREFIX = 'regime_'
SMOKE, CHECK = 'smoke' in sys.argv[1:], 'check' in sys.argv[1:]


def nlp(p):
    return -np.log10(np.clip(p, 1e-300, 1.0))


def load_klines():
    out = {}
    for a in ASSETS:
        t = pq.read_table(KL.format(a), columns=['open_time', 'feature_available_at', 'open', 'high', 'low', 'close', 'volume',
                                                 'trade_count', 'taker_buy_base_volume'],
                          filters=[('open_time', '>=', START), ('open_time', '<', END)]).to_pandas()
        t = t.sort_values('open_time').reset_index(drop=True)
        t['open_time'] = t.open_time.astype('datetime64[ms, UTC]').astype('int64')
        t['feature_available_at'] = t.feature_available_at.astype('datetime64[ms, UTC]').astype('int64')
        out[a] = t
    ot = out['BTC'].open_time.to_numpy()
    assert np.array_equal(ot, out['ETH'].open_time.to_numpy()), 'BTC and ETH minutes differ'
    assert (np.diff(ot) == MINUTE).all(), 'minute candles are not contiguous'
    return out


def bincount_rows(b, nb):
    E = b.shape[0]
    return np.bincount((b + nb * np.arange(E)[:, None]).ravel(), minlength=E * nb).reshape(E, nb).astype(float)


def welch(X, Y):
    n, m = X.shape[1], Y.shape[1]
    vx, vy = X.var(1, ddof=1) / n, Y.var(1, ddof=1) / m
    t = (X.mean(1) - Y.mean(1)) / np.sqrt(vx + vy)
    df = (vx + vy) ** 2 / (vx ** 2 / (n - 1) + vy ** 2 / (m - 1))
    return t, 2 * tdist.sf(np.abs(t), df)


def two_sample(X, Y):
    """Recent window X (E x n) against reference window Y (E x m), row-wise."""
    E, n = X.shape
    m = Y.shape[1]
    N = n + m
    o = {}
    vx, vy = X.var(1, ddof=1), Y.var(1, ddof=1)
    sy = np.sqrt(vy)
    F = vx / vy
    o['logF'] = np.log(F)
    o['nlpF'] = nlp(2 * np.minimum(fdist.cdf(F, n - 1, m - 1), fdist.sf(F, n - 1, m - 1)))
    t, p = welch(np.abs(X), np.abs(Y))
    o['tabs'], o['nlp_tabs'] = t, nlp(p)
    o['tmean'] = welch(X, Y)[0]
    # Brown-Forsythe / Levene (median-centred) and Fligner-Killeen (median-centred, normal scores)
    zx = np.abs(X - np.median(X, 1, keepdims=True))
    zy = np.abs(Y - np.median(Y, 1, keepdims=True))
    zxb, zyb = zx.mean(1), zy.mean(1)
    zb = (n * zxb + m * zyb) / N
    num = n * (zxb - zb) ** 2 + m * (zyb - zb) ** 2
    den = ((zx - zxb[:, None]) ** 2).sum(1) + ((zy - zyb[:, None]) ** 2).sum(1)
    o['nlp_lev'] = nlp(fdist.sf((N - 2) * num / den, 1, N - 2))
    a_vals = norm.ppf(0.5 + np.arange(1, N + 1) / (2.0 * (N + 1)))
    isx = np.argsort(np.concatenate([zx, zy], 1), 1, kind='stable') < n
    ax_mean = (isx * a_vals[None, :]).sum(1) / n
    ay_mean = (a_vals.sum() - n * ax_mean) / m
    abar, va = a_vals.mean(), a_vals.var(ddof=1)
    o['nlp_fk'] = nlp(chi2.sf((n * (ax_mean - abar) ** 2 + m * (ay_mean - abar) ** 2) / va, 1))
    # two-sample KS and Wasserstein-1 (in units of the reference sd) from one pooled sort
    V = np.concatenate([X, Y], 1)
    order = np.argsort(V, 1)
    sv = np.take_along_axis(V, order, 1)
    cum = np.cumsum(np.where(order < n, 1.0 / n, -1.0 / m), 1)
    gap = np.diff(sv, axis=1)
    valid = np.concatenate([gap > 0, np.ones((E, 1), bool)], 1)
    D = np.max(np.abs(cum) * valid, 1)
    en = np.sqrt(n * m / N)
    o['ksD'] = D
    o['nlp_ks'] = nlp(kstwobign.sf((en + 0.12 + 0.11 / en) * D))
    o['w1'] = (np.abs(cum[:, :-1]) * gap).sum(1) / sy
    # Jensen-Shannon divergence of histograms on bins in units of the reference sd
    nb = len(EDGES) + 1
    P = bincount_rows(np.searchsorted(EDGES, X / sy[:, None]), nb) / n
    Q = bincount_rows(np.searchsorted(EDGES, Y / sy[:, None]), nb) / m
    M = 0.5 * (P + Q)
    with np.errstate(divide='ignore', invalid='ignore'):
        kl = lambda A: np.where(A > 0, A * np.log(A / M), 0.0).sum(1)
        o['jsd'] = 0.5 * kl(P) + 0.5 * kl(Q)
    # tail occupancy and jumps relative to the reference sd
    u = X / sy[:, None]
    o['tail2'] = (np.abs(u) > 2).mean(1)
    o['tail3'] = (np.abs(u) > 3).mean(1)
    o['down2'], o['up2'] = (u < -2).mean(1), (u > 2).mean(1)
    o['maxabs'] = np.abs(u).max(1)
    o['maxdown'], o['maxup'] = (-u).max(1), u.max(1)
    o['quiet_diff'] = (np.abs(u) <= 0.1).mean(1) - (np.abs(Y / sy[:, None]) <= 0.1).mean(1)
    return o


def moments(Z):
    d = Z - Z.mean(1, keepdims=True)
    m2 = (d ** 2).mean(1)
    return (d ** 3).mean(1) / m2 ** 1.5, (d ** 4).mean(1) / m2 ** 2 - 3


def acf(Z, k):
    d = Z - Z.mean(1, keepdims=True)
    return (d[:, k:] * d[:, :-k]).sum(1) / (d ** 2).sum(1)


def cusum(Z):
    n = Z.shape[1]
    d = Z - Z.mean(1, keepdims=True)
    S = np.abs(np.cumsum(d, 1))
    k = S.argmax(1)
    stat = S.max(1) / (Z.std(1, ddof=1) * np.sqrt(n))
    C = np.cumsum(Z ** 2, 1) / (Z ** 2).sum(1, keepdims=True)
    dev = np.abs(C - np.arange(1, n + 1)[None, :] / n)
    k2 = dev.argmax(1)
    return stat, (n - 1 - k) / n, dev.max(1), (n - 1 - k2) / n


def single(Mx):
    """Single-window statistics on the last LOOK returns (E x 1680, column -1 is the evaluation candle)."""
    o = {}
    L240, L1440, R1440 = Mx[:, -240:], Mx[:, -1440:], Mx[:, :1440]
    s1440 = L1440.std(1, ddof=1)
    o['skew240'], o['kurt240'] = moments(L240)
    o['skew1440'], o['kurt1440'] = moments(L1440)
    o['dskew240v1440'] = o['skew240'] - moments(R1440)[0]
    q10, q50, q90 = np.quantile(L240, [0.1, 0.5, 0.9], axis=1)
    o['rskew240'] = (q90 + q10 - 2 * q50) / (q90 - q10)
    for k in (1, 5):
        a, b = acf(L240, k), acf(R1440, k)
        o[f'ac{k}_240'], o[f'ac{k}_prev1440'], o[f'dac{k}'] = a, b, a - b
    za, zb = np.arctanh(np.clip(o['ac1_240'], -0.999, 0.999)), np.arctanh(np.clip(o['ac1_prev1440'], -0.999, 0.999))
    o['nlp_dac1'] = nlp(2 * norm.sf(np.abs(za - zb) / np.sqrt(1 / 237 + 1 / 1437)))
    o['acabs1_240'] = acf(np.abs(L240), 1)
    for q, Z, nm in ((10, L1440, 'vr10_1440'), (5, L240, 'vr5_240')):
        d = Z - Z.mean(1, keepdims=True)
        cs = np.concatenate([np.zeros((len(Z), 1)), np.cumsum(d, 1)], 1)
        sq = cs[:, q:] - cs[:, :-q]
        o[nm] = (sq ** 2).mean(1) / (q * (d ** 2).mean(1))
    # entropy: histogram (own-sd bins, normalised) and permutation entropy (order 3)
    nb = len(EDGES) + 1
    s240 = L240.std(1, ddof=1)
    Ph = bincount_rows(np.searchsorted(EDGES, (L240 - L240.mean(1, keepdims=True)) / s240[:, None]), nb) / 240
    with np.errstate(divide='ignore', invalid='ignore'):
        o['hent240'] = -np.where(Ph > 0, Ph * np.log(Ph), 0).sum(1) / np.log(nb)
    a, b, c = L240[:, :-2], L240[:, 1:-1], L240[:, 2:]
    code = (a < b) * 1 + (b < c) * 2 + (a < c) * 4
    Pp = bincount_rows(code, 8) / code.shape[1]
    with np.errstate(divide='ignore', invalid='ignore'):
        o['pent240'] = -np.where(Pp > 0, Pp * np.log(Pp), 0).sum(1) / np.log(6)
    # quiet periods and jumps relative to the 1440-minute sd
    q = np.abs(L240) <= 0.5 * s1440[:, None]
    starts = q[:, 0].astype(int) + (q[:, 1:] & ~q[:, :-1]).sum(1)
    o['quiet_share240'] = q.mean(1)
    o['quiet_run240'] = q.sum(1) / np.maximum(starts, 1)
    big = np.abs(L1440) > 3 * s1440[:, None]
    has = big.any(1)
    o['since_jump3'] = np.where(has, big[:, ::-1].argmax(1), 1440)
    o['njump3_1440'] = big.sum(1)
    o['tail2own_1440'] = (np.abs(L1440) > 2 * s1440[:, None]).mean(1)
    for Z, nm in ((L240, '240'), (L1440, '1440')):
        bv = (np.pi / 2) * (np.abs(Z[:, 1:]) * np.abs(Z[:, :-1])).sum(1) * Z.shape[1] / (Z.shape[1] - 1)
        o[f'rv_bv{nm}'] = (Z ** 2).sum(1) / bv
        o[f'cusum{nm}'], o[f'cusum_rec{nm}'], o[f'cusumsq{nm}'], o[f'cusumsq_rec{nm}'] = cusum(Z)
    for n in (15, 60, 240, 1440):
        o[f'drift{n}'] = Mx[:, -n:].sum(1) / (s1440 * np.sqrt(n))
    d = L240 - L240.mean(1, keepdims=True)
    cs = np.cumsum(d, 1)
    o['rs240'] = (cs.max(1) - np.minimum(cs.min(1), 0)) / (s240 * np.sqrt(240))
    for n in (240, 1440):
        P = np.concatenate([np.zeros((len(Mx), 1)), np.cumsum(Mx[:, -n:], 1)], 1)       # log price relative to n minutes ago
        o[f'dd_down{n}'] = (P.max(1) - P[:, -1]) / (s1440 * np.sqrt(n))                 # fall from the window high
        o[f'dd_up{n}'] = (P[:, -1] - P.min(1)) / (s1440 * np.sqrt(n))                   # rise from the window low
    k = 72                                                                               # 5% of 1440
    part = np.partition(L1440, [k, 1440 - k - 1], axis=1)
    o['es_down1440'] = -part[:, :k].mean(1) / s1440
    o['es_up1440'] = part[:, -k:].mean(1) / s1440
    r2 = L240 ** 2
    o['semidown240'] = (r2 * (L240 < 0)).sum(1) / r2.sum(1)
    return o


def asset_features(args):
    """Matrix-based features of one asset at the evaluation candles J."""
    a, r, J = args
    t0 = time.time()
    cols = {}
    for s in range(0, len(J), CHUNK):
        j = J[s:s + CHUNK]
        Mx = r[j[:, None] + np.arange(-LOOK + 1, 1)[None, :]]
        assert np.isfinite(Mx).all()
        part = {}
        for (sw, lw) in PAIRS:
            for k, v in two_sample(Mx[:, -sw:], Mx[:, -(sw + lw):-sw]).items():
                part[f'{k}_{sw}v{lw}'] = v
        part.update(single(Mx))
        for k, v in part.items():
            cols.setdefault(k, []).append(v)
        if s // CHUNK % 10 == 0:
            print(f'  {a}: {s + len(j):,}/{len(J):,} candles {time.time() - t0:.0f}s', flush=True)
    return a, pd.DataFrame({k: np.concatenate(v) for k, v in cols.items()})


def rolling_sum(x, W):
    cs = np.concatenate([[0.0], np.cumsum(x)])
    out = np.full(len(x), np.nan)
    out[W - 1:] = cs[W:] - cs[:-W]
    return out


def series_features(kl, r, J):
    """Features from rolling sums over the full minute series, read at the evaluation candles J."""
    o = {}
    day = 1440
    for a in ASSETS:
        k = kl[a]
        ra = r[a]
        f = {}
        r2 = ra ** 2
        for W in (5, 15, 30, 60, 240, 1440, 4320, 10080):
            f[f'lrv{W}'] = 0.5 * np.log(rolling_sum(r2, W)[J] / W * day)
        lam = 0.5 ** (1 / 60)
        v0 = r2[1:61].mean()
        ew = lfilter([1 - lam], [1, -lam], r2, zi=[lam * v0])[0]                          # EWMA variance through each minute
        f['lewma'] = 0.5 * np.log(ew[J] * day)
        for W in (5, 15, 60, 240, 1440, 10080):
            f[f'rv{W}_ewma'] = f[f'lrv{W}'] - f['lewma']
        f['ts60_1440'] = f['lrv60'] - f['lrv1440']
        f['ts240_4320'] = f['lrv240'] - f['lrv4320']
        f['ts1440_10080'] = f['lrv1440'] - f['lrv10080']
        R60, R10 = rolling_sum(r2, 60), rolling_sum(r2, 10)
        lb60 = np.log(np.stack([R60[J - 60 * i] for i in range(24)], 1) + 1e-20)
        lb10 = np.log(np.stack([R10[J - 10 * i] for i in range(36)], 1) + 1e-20)
        f['vov_hour24'] = 0.5 * lb60.std(1, ddof=1)
        f['vov_10m6h'] = 0.5 * lb10.std(1, ddof=1)
        hl2 = np.log(k.high / k.low).to_numpy() ** 2
        co2 = np.log(k.close / k.open).to_numpy() ** 2
        gk = 0.5 * hl2 - (2 * np.log(2) - 1) * co2
        for W in (60, 240, 1440):
            f[f'lpk{W}'] = 0.5 * np.log(rolling_sum(hl2, W)[J] / W / (4 * np.log(2)) * day + 1e-20)
        for W in (60, 1440):
            f[f'pk_rv{W}'] = f[f'lpk{W}'] - f[f'lrv{W}']
        for W in (60, 240):
            f[f'lgk{W}'] = 0.5 * np.log(np.maximum(rolling_sum(gk, W)[J], 1e-20) / W * day)
        vol, trd, tbv = k.volume.to_numpy(float), k.trade_count.to_numpy(float), k.taker_buy_base_volume.to_numpy(float)
        V1440_prev = lambda x, s: rolling_sum(x, 1440)[J - s]                             # 1440 minutes before the recent s
        for s in (30, 60, 240):
            f[f'volsurge{s}'] = np.log((rolling_sum(vol, s)[J] / s) / (V1440_prev(vol, s) / 1440))
        for s in (30, 60):
            f[f'trdsurge{s}'] = np.log((rolling_sum(trd, s)[J] / s) / (V1440_prev(trd, s) / 1440))
        f['tradesize60'] = np.log((rolling_sum(vol, 60)[J] / rolling_sum(trd, 60)[J]) / (V1440_prev(vol, 60) / V1440_prev(trd, 60)))
        for s in (30, 60, 240):
            share = rolling_sum(tbv, s)[J] / rolling_sum(vol, s)[J]
            f[f'taker{s}'] = share - 0.5
            f[f'dtaker{s}'] = share - V1440_prev(tbv, s) / V1440_prev(vol, s)
        o[a] = pd.DataFrame(f)
    # cross-asset: correlation level / change, co-jumps
    rb, re = r['BTC'], r['ETH']
    x = {}

    def corr(W, lag=0):
        sb, se = rolling_sum(rb, W)[J - lag], rolling_sum(re, W)[J - lag]
        sbb, see, sbe = rolling_sum(rb * rb, W)[J - lag], rolling_sum(re * re, W)[J - lag], rolling_sum(rb * re, W)[J - lag]
        return (sbe - sb * se / W) / np.sqrt((sbb - sb ** 2 / W) * (see - se ** 2 / W))
    x['corr60'], x['corr240'], x['corr_prev1440'] = corr(60), corr(240), corr(1440, 240)
    x['dcorr240'] = np.arctanh(np.clip(x['corr240'], -0.999, 0.999)) - np.arctanh(np.clip(x['corr_prev1440'], -0.999, 0.999))
    sdb = np.sqrt(np.concatenate([[np.nan], (rolling_sum(rb ** 2, 1440) / 1440)[:-1]]))   # sd through the previous minute
    sde = np.sqrt(np.concatenate([[np.nan], (rolling_sum(re ** 2, 1440) / 1440)[:-1]]))
    with np.errstate(invalid='ignore'):
        cj = ((np.abs(rb) > 2 * sdb) & (np.abs(re) > 2 * sde)).astype(float)
    x['cojump240'] = rolling_sum(np.nan_to_num(cj), 240)[J]
    return o, pd.DataFrame(x)


def scipy_check(r, J):
    """Compare the vectorised two-sample statistics with scipy on a few evaluation candles."""
    from scipy import stats
    rng = np.random.default_rng(0)
    worst = {}
    for j in rng.choice(J, 25, replace=False):
        for (sw, lw) in PAIRS:
            X, Y = r[j - sw + 1:j + 1], r[j - sw - lw + 1:j - sw + 1]
            o = two_sample(X[None, :], Y[None, :])
            ref = dict(nlp_fk=nlp(stats.fligner(X, Y).pvalue), nlp_lev=nlp(stats.levene(X, Y).pvalue),
                       ksD=stats.ks_2samp(X, Y).statistic, w1=stats.wasserstein_distance(X, Y) / Y.std(ddof=1),
                       tabs=stats.ttest_ind(np.abs(X), np.abs(Y), equal_var=False).statistic,
                       nlp_tabs=nlp(stats.ttest_ind(np.abs(X), np.abs(Y), equal_var=False).pvalue),
                       tmean=stats.ttest_ind(X, Y, equal_var=False).statistic)
            for k, v in ref.items():
                worst[k] = max(worst.get(k, 0), float(abs(o[k][0] - v)))
        Mx = r[j - LOOK + 1:j + 1][None, :]
        s = single(Mx)
        worst['skew240'] = max(worst.get('skew240', 0), abs(s['skew240'][0] - stats.skew(Mx[0, -240:])))
        worst['kurt240'] = max(worst.get('kurt240', 0), abs(s['kurt240'][0] - stats.kurtosis(Mx[0, -240:])))
    return worst


def main():
    t0 = time.time()
    kl = load_klines()
    first_ms = int(kl['BTC'].open_time.iloc[0])
    r = {}
    for a in ASSETS:
        c = kl[a].close.to_numpy(float)
        r[a] = np.concatenate([[0.0], np.diff(np.log(c))])
    rows = pd.read_parquet(ROWS, columns=['account', 'episode', 'leg_id', 't_src', 'side', 'asset'])
    m_src = (rows.t_src.to_numpy() // MINUTE) * MINUTE
    j_row = (m_src - first_ms) // MINUTE - 1                                       # last candle closed at or before floor(t_src)
    fa = kl['BTC'].feature_available_at.to_numpy()
    assert (fa[j_row] <= m_src).all() and (fa[j_row] <= rows.t_src.to_numpy()).all(), 'candle closes after t_src'
    assert (fa[j_row] == m_src).all()
    assert j_row.min() >= 10080 + 1440, 'not enough history'
    J, inv = np.unique(j_row, return_inverse=True)
    if SMOKE:
        J = J[:4000]
    print(f'rows {len(rows):,}, evaluation candles {len(J):,}, load {time.time() - t0:.0f}s', flush=True)
    if CHECK:
        print('max |vectorised - scipy|:', {k: f'{v:.2e}' for k, v in scipy_check(r['BTC'], J).items()}, flush=True)
    with Pool(2) as pool:
        mats = dict(pool.map(asset_features, [(a, r[a], J) for a in ASSETS]))
    print(f'matrix features done {time.time() - t0:.0f}s', flush=True)
    ser, cross = series_features(kl, r, J)
    per_asset = {a: pd.concat([mats[a], ser[a]], axis=1) for a in ASSETS}
    print(f'series features done {time.time() - t0:.0f}s; per-asset columns {per_asset["BTC"].shape[1]}', flush=True)
    if SMOKE:
        d = per_asset['BTC']
        print(d.describe().T.to_string())
        print('non-finite share', (~np.isfinite(d.to_numpy())).mean(0).max())
        return

    # ---------- map to rows: own asset, other asset, side-aware, cross ----------
    ai = rows.asset.map({'BTC': 0, 'ETH': 1}).to_numpy()
    side = rows.side.to_numpy(float)
    A = [per_asset['BTC'], per_asset['ETH']]

    def own(c):
        return np.where(ai == 0, A[0][c].to_numpy()[inv], A[1][c].to_numpy()[inv])

    def oth(c):
        return np.where(ai == 0, A[1][c].to_numpy()[inv], A[0][c].to_numpy()[inv])

    out = rows[['account', 'episode', 'leg_id', 't_src']].copy()
    feats = {}
    sym_pair = ['logF', 'nlpF', 'tabs', 'nlp_tabs', 'nlp_lev', 'nlp_fk', 'ksD', 'nlp_ks', 'w1', 'jsd', 'tail2', 'tail3',
                'maxabs', 'quiet_diff']
    for (sw, lw) in PAIRS:
        for k in sym_pair:
            feats[f'own_{k}_{sw}v{lw}'] = own(f'{k}_{sw}v{lw}')
        sfx = f'{sw}v{lw}'
        feats[f'adv_tail2_{sfx}'] = np.where(side > 0, own(f'down2_{sfx}'), own(f'up2_{sfx}'))
        feats[f'adv_maxjump_{sfx}'] = np.where(side > 0, own(f'maxdown_{sfx}'), own(f'maxup_{sfx}'))
        feats[f'adv_tmean_{sfx}'] = -side * own(f'tmean_{sfx}')
    single_cols = ['skew240', 'kurt240', 'skew1440', 'kurt1440', 'dskew240v1440', 'rskew240', 'ac1_240', 'ac1_prev1440',
                   'dac1', 'ac5_240', 'ac5_prev1440', 'dac5', 'nlp_dac1', 'acabs1_240', 'vr10_1440', 'vr5_240', 'hent240',
                   'pent240', 'quiet_share240', 'quiet_run240', 'since_jump3', 'njump3_1440', 'tail2own_1440', 'rv_bv240',
                   'rv_bv1440', 'cusum240', 'cusum_rec240', 'cusumsq240', 'cusumsq_rec240', 'cusum1440', 'cusum_rec1440',
                   'cusumsq1440', 'cusumsq_rec1440', 'drift15', 'drift60', 'drift240', 'drift1440', 'rs240',
                   'lrv5', 'lrv15', 'lrv30', 'lrv60', 'lrv240', 'lrv1440', 'lrv4320', 'lrv10080', 'lewma',
                   'rv5_ewma', 'rv15_ewma', 'rv60_ewma', 'rv240_ewma', 'rv1440_ewma', 'rv10080_ewma',
                   'ts60_1440', 'ts240_4320', 'ts1440_10080', 'vov_hour24', 'vov_10m6h', 'lpk60', 'lpk240', 'lpk1440',
                   'pk_rv60', 'pk_rv1440', 'lgk60', 'lgk240', 'volsurge30', 'volsurge60', 'volsurge240', 'trdsurge30',
                   'trdsurge60', 'tradesize60', 'taker30', 'taker60', 'taker240', 'dtaker30', 'dtaker60', 'dtaker240']
    for c in single_cols:
        feats[f'own_{c}'] = own(c)
    # side-aware single-window columns
    for n in (15, 60, 240, 1440):
        feats[f'adv_drift{n}'] = -side * own(f'drift{n}')
    feats['adv_skew240'] = -side * own('skew240')
    feats['adv_rskew240'] = -side * own('rskew240')
    feats['adv_semivar240'] = np.where(side > 0, own('semidown240'), 1 - own('semidown240'))
    feats['adv_es1440'] = np.where(side > 0, own('es_down1440'), own('es_up1440'))
    feats['adv_es_asym1440'] = np.where(side > 0, own('es_down1440') - own('es_up1440'), own('es_up1440') - own('es_down1440'))
    for n in (240, 1440):
        feats[f'adv_dd{n}'] = np.where(side > 0, own(f'dd_down{n}'), own(f'dd_up{n}'))
    for s in (30, 60, 240):
        feats[f'adv_taker{s}'] = -side * own(f'taker{s}')
    feats['adv_dtaker60'] = -side * own('dtaker60')
    # the other asset
    for c in ['lrv60', 'lrv1440', 'logF_60v1440', 'nlp_fk_60v1440', 'ksD_60v1440', 'tail2_60v1440', 'maxabs_60v1440',
              'drift60', 'drift240', 'volsurge60', 'dtaker60', 'ts60_1440']:
        feats[f'oth_{c}'] = oth(c)
    feats['adv_oth_drift60'] = -side * oth('drift60')
    feats['adv_oth_drift240'] = -side * oth('drift240')
    feats['adv_oth_tail2_60v1440'] = np.where(side > 0, oth('down2_60v1440'), oth('up2_60v1440'))
    # cross-asset
    for c in cross.columns:
        feats[f'x_{c}'] = cross[c].to_numpy()[inv]
    feats['x_relvol_shift'] = (own('lrv60') - oth('lrv60')) - (own('lrv1440') - oth('lrv1440'))
    F = pd.DataFrame({PREFIX + k: np.asarray(v, float) for k, v in feats.items()})
    F = F.replace([np.inf, -np.inf], np.nan)
    out = pd.concat([out.reset_index(drop=True), F], axis=1)
    assert len(out) == len(rows)
    out.to_parquet(f'{HERE}/features.parquet', index=False)
    nn = F.isna().mean()
    print(f'wrote features.parquet: {len(out):,} rows, {F.shape[1]} features; columns with NaN: '
          f'{(nn > 0).sum()} (max share {nn.max():.4f}); {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
