"""Shared loaders for the crowding feature family (venue-wide state reconstructed from the panel ledger).

Read-only inputs:
  - ledger records and legs of the real-collateral engine (all development-period traders),
  - the decision rows of the liquidation-hazard experiment,
  - Binance BTCUSDT / ETHUSDT minute candles (2024-05-01 .. 2024-12-31 only, read with a pyarrow filter).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

EXP = REPO_ROOT + '/experiments'
RC_WORK = f'{EXP}/real_collateral/work'
ROWS = f'{EXP}/liquidation_hazard/work/rows.parquet'
HERE = f'{EXP}/feature_families/crowding'
KL = DATA_ROOT + '/cf/klines/{}USDT-1m-2021-01-01-2026-08-31-klines.parquet'
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
ASSETS = {'BTC': 0, 'ETH': 1}
V1_FEE, V2_FEE, V1_LIQ_USD = 0.001, 0.0007, 5.0
K_START = pd.Timestamp('2024-05-01', tz='UTC')
K_END = pd.Timestamp('2024-12-31', tz='UTC')         # candles opening on 2024-12-31 are included (filter < 2025-01-01)
HALF_LIFE_MIN = 60


def load_ledger(prefix):
    return pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC_WORK}/{prefix}-*.parquet'))], ignore_index=True)


class Candles:
    """Minute closes of BTC and ETH. close_before(t) = close of the last candle that closed at or before floor(t, minute)."""

    def __init__(self, hilo=False):
        frames = []
        cols = ['open_time', 'close'] + (['high', 'low'] if hilo else [])
        for sym in ('BTC', 'ETH'):
            t = pq.read_table(KL.format(sym), columns=cols,
                              filters=[('open_time', '>=', K_START), ('open_time', '<', K_END + pd.Timedelta(days=1))])
            t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64()))
            frames.append(t.to_pandas().sort_values('open_time').reset_index(drop=True))
        times = frames[0].open_time.to_numpy(np.int64)
        assert all(np.array_equal(times, f.open_time.to_numpy(np.int64)) for f in frames), 'BTC/ETH minutes differ'
        assert (np.diff(times) == MINUTE).all(), 'candles not contiguous'
        self.first_ms = int(times[0])
        self.closes = np.column_stack([f.close.to_numpy(float) for f in frames])
        if hilo:     # used only by the validation script (marks recorded liquidations), never by a feature
            self.highs = np.column_stack([f.high.to_numpy(float) for f in frames])
            self.lows = np.column_stack([f.low.to_numpy(float) for f in frames])
        # EWMA variance of minute log close returns, 60-minute half-life; sig[i] uses closes up to candle i
        lr = np.vstack([np.zeros((1, 2)), np.diff(np.log(self.closes), axis=0)])
        lam = 0.5 ** (1.0 / HALF_LIFE_MIN)
        var = np.empty_like(lr)
        var[0] = (lr[1:HALF_LIFE_MIN + 1] ** 2).mean(axis=0)
        for i in range(1, len(lr)):
            var[i] = lam * var[i - 1] + (1 - lam) * lr[i] ** 2
        self.sig_min = np.sqrt(var)

    def idx_before(self, t_ms):
        """Index of the last candle whose close time <= floor(t, minute): open_time = floor(t) - 1 minute."""
        t_ms = np.asarray(t_ms, np.int64)
        return (t_ms // MINUTE * MINUTE - MINUTE - self.first_ms) // MINUTE

    def close_before(self, t_ms, asset_idx):
        return self.closes[self.idx_before(t_ms), asset_idx]

    def sigma_day_before(self, t_ms, asset_idx):
        return self.sig_min[self.idx_before(t_ms), asset_idx] * np.sqrt(1440.0)


def liq_price(S, E, coll, side, v1, vol_coll, P_u_rec):
    """Venue liquidation price of a position held unchanged (no accrued holding cost).

    S size USD, E average entry, coll collateral USD at the record, side +1/-1, v1 bool, vol_coll bool (collateral is the
    traded asset itself: WETH/wstETH on ETH, WBTC/tBTC on BTC), P_u_rec the asset price when coll was valued.
    Fixed-USD collateral: side*S*(L/E - 1) = thr + fee - coll  ->  L = E*(1 - side*(coll - fee - thr)/S).
    Same-asset collateral worth a*L at price L, a = coll/P_u_rec:  a*L + side*S*(L/E - 1) - fee = thr
      ->  L = (side*S + fee + thr) / (a + side*S/E); no liquidation price when the denominator <= 0 (a short fully
      hedged by its own collateral).
    Thresholds as validated in the real-collateral experiment: V2 max(0.5% of S, $1), V1 $5; closing fee 7 / 10 bp.
    """
    S, E, coll, side = (np.asarray(x, float) for x in (S, E, coll, side))
    v1, vol_coll = np.asarray(v1, bool), np.asarray(vol_coll, bool)
    fee = np.where(v1, V1_FEE, V2_FEE) * S
    thr = np.where(v1, V1_LIQ_USD, np.maximum(0.005 * S, 1.0))
    with np.errstate(divide='ignore', invalid='ignore'):
        L_fixed = E * (1 - side * (coll - fee - thr) / S)
        a = coll / np.asarray(P_u_rec, float)
        den = a + side * S / E
        L_vol = np.where(den > 0, (side * S + fee + thr) / den, np.nan)
    L = np.where(vol_coll & ~v1, L_vol, L_fixed)
    L = np.where(np.isfinite(L) & (L > 0), L, np.nan)
    return L
