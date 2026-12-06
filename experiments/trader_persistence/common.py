"""Shared helpers: trader-cap weights, weighted medians and means, and whole-trader bootstrap draws."""
import numpy as np
import pandas as pd

DRAWS = 200
SEED = 20261022


def cap_weights(traders, cap=10):
    """min(1, cap / n) with n the trader's number of rows in this frame."""
    n = pd.Series(traders).map(pd.Series(traders).value_counts()).to_numpy()
    return np.minimum(1.0, cap / n)


def trader_codes(traders):
    uniq, code = np.unique(np.asarray(traders), return_inverse=True)
    return code, len(uniq)


def boot_counts(n_traders, draws=DRAWS, seed=SEED):
    """draws x n_traders multiplicities of a whole-trader bootstrap."""
    rng = np.random.default_rng(seed)
    return np.stack([np.bincount(rng.integers(0, n_traders, n_traders), minlength=n_traders) for _ in range(draws)]).astype(np.float64)


def wmedian(x, w):
    x, w = np.asarray(x, float), np.asarray(w, float)
    ok = np.isfinite(x) & (w > 0)
    x, w = x[ok], w[ok]
    if not len(x):
        return np.nan
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o])
    return float(x[o][np.searchsorted(c, 0.5 * c[-1])])


def wmedian_draws(x, w, code, counts):
    """Weighted median under each bootstrap draw (rows of counts index traders through code)."""
    x, w, code = np.asarray(x, float), np.asarray(w, float), np.asarray(code)
    ok = np.isfinite(x)
    x, w, code = x[ok], w[ok], code[ok]
    if not len(x):
        return np.full(len(counts), np.nan)
    o = np.argsort(x, kind='stable')
    W = counts[:, code[o]] * w[o]
    c = np.cumsum(W, axis=1)
    tot = c[:, -1]
    idx = np.array([np.searchsorted(c[i], 0.5 * tot[i]) if tot[i] > 0 else -1 for i in range(len(c))])
    out = np.where(idx >= 0, x[o][np.clip(idx, 0, len(x) - 1)], np.nan)
    return out


def wmean_draws(x, w, code, counts):
    x, w, code = np.asarray(x, float), np.asarray(w, float), np.asarray(code)
    ok = np.isfinite(x)
    W = counts[:, code[ok]] * w[ok]
    s = W.sum(axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        return (W @ x[ok]) / s


def ci(draws):
    d = np.asarray(draws, float)
    d = d[np.isfinite(d)]
    if not len(d):
        return (np.nan, np.nan)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return (float(lo), float(hi))


def fmt_ci(v, lo, hi, f='{:.2f}'):
    if not np.isfinite(v):
        return 'n/a'
    return f'{f.format(v)} [{f.format(lo)}, {f.format(hi)}]'
