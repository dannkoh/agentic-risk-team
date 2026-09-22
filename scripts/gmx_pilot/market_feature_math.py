"""Small causal numerical primitives with dependency-specific missingness.

Pandas supplies rolling algorithms; no future rows enter a calculation. Recursive
averages use an explicit SMA seed and restart after an unavailable input.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

REASON_NAMES = [None, 'insufficient_history', 'missing_source_field', 'invalid_source_value',
                'source_gap', 'undefined_zero_denominator', 'undefined_zero_variance']
REASON_CODES = {v:i for i,v in enumerate(REASON_NAMES)}


class Signal:
    def __init__(self, values, reasons=None):
        self.v = pd.Series(values, dtype='float64').reset_index(drop=True)
        self.r = np.zeros(len(self.v), dtype=np.uint8) if reasons is None else np.asarray(reasons, dtype=np.uint8).copy()
        self.v.iloc[self.r != 0] = np.nan

    def __len__(self): return len(self.v)
    def _binary(self, other, operation, zero=False):
        if isinstance(other, Signal):
            rhs, reasons = other.v, np.maximum(self.r, other.r)
        else: rhs, reasons = other, self.r.copy()
        with np.errstate(all='ignore'): values = operation(self.v, rhs)
        if zero:
            mask = np.asarray(rhs == 0) & (reasons == 0)
            reasons = np.where(mask, REASON_CODES['undefined_zero_denominator'], reasons)
        bad = ~np.isfinite(values) & (reasons == 0)
        reasons = np.where(bad, REASON_CODES['invalid_source_value'], reasons)
        return Signal(values, reasons)
    def __add__(self, other): return self._binary(other, lambda a,b:a+b)
    __radd__ = __add__
    def __sub__(self, other): return self._binary(other, lambda a,b:a-b)
    def __rsub__(self, other): return self * -1 + other
    def __mul__(self, other): return self._binary(other, lambda a,b:a*b)
    __rmul__ = __mul__
    def __truediv__(self, other): return self._binary(other, lambda a,b:a/b, True)
    def __neg__(self): return self * -1
    def map(self, fn):
        with np.errstate(all='ignore'): values = fn(self.v)
        reasons = self.r.copy()
        reasons[(~np.isfinite(values)) & (reasons == 0)] = 3
        return Signal(values, reasons)
    def abs(self): return self.map(np.abs)
    def log(self): return self.map(np.log)
    def sqrt(self): return self.map(lambda v: np.sqrt(v.clip(lower=0)))
    def clip(self, lower=None, upper=None): return self.map(lambda v:v.clip(lower,upper))
    def shift(self, n=1):
        return Signal(self.v.shift(n), pd.Series(self.r).shift(n, fill_value=1).to_numpy())
    def rolling(self, n, operation='mean', **kwargs):
        if n < 1: raise ValueError('Positive complete-window length required.')
        roller = self.v.rolling(n, min_periods=n)
        values = getattr(roller, operation)(**kwargs)
        reasons = pd.Series(self.r).rolling(n,min_periods=1).max().to_numpy(dtype=np.uint8)
        reasons[:n-1] = 1
        reasons[(~np.isfinite(values)) & (reasons == 0)] = 3
        return Signal(values, reasons)
    def smooth(self, n, *, wilder=False):
        alpha = 1/n if wilder else 2/(n+1)
        values = self.v.to_numpy(); out = np.full(len(values), np.nan)
        causes = np.ones(len(values), dtype=np.uint8)
        count, total, prior, seed_cause = 0, 0., np.nan, 1
        for i, (value, cause) in enumerate(zip(values, self.r)):
            if cause or not np.isfinite(value):
                count, total, prior = 0, 0., np.nan
                seed_cause = int(cause) or 3
                causes[i] = seed_cause
                continue
            count += 1
            if count <= n:
                total += value
                if count < n:
                    causes[i] = seed_cause
                    continue
                prior = total / n
            else:
                prior = alpha * value + (1-alpha) * prior
            out[i], causes[i] = prior, 0
        return Signal(out, causes)
    def as_arrow(self):
        import pyarrow as pa
        return pa.array(self.v.to_numpy(), mask=self.r != 0, type=pa.float64()), pa.array(
            [REASON_NAMES[int(x)] for x in self.r], type=pa.string())


def maximum(*signals):
    values = np.maximum.reduce([s.v.to_numpy() for s in signals])
    return Signal(values, np.maximum.reduce([s.r for s in signals]))


def correlation(x, y, n, *, beta=False):
    values = x.v.rolling(n,min_periods=n).cov(y.v,ddof=0)
    vx = x.v.rolling(n,min_periods=n).var(ddof=0)
    vy = y.v.rolling(n,min_periods=n).var(ddof=0)
    denominator = vx if beta else np.sqrt(vx.clip(lower=0)*vy.clip(lower=0))
    reasons = np.maximum(x.rolling(n).r, y.rolling(n).r)
    reasons[(denominator <= 0) & (reasons == 0)] = 6
    with np.errstate(all='ignore'): result = values/denominator
    if not beta: result = result.clip(-1,1)
    reasons[(~np.isfinite(result)) & (reasons == 0)] = 6
    return Signal(result,reasons)
