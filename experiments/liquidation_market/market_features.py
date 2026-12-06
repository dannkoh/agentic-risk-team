"""Market feature groups and side alignment for the liquidation-market experiment.

Two sources, both read from features/ (cut to candle ends 2024-06-28T00:00Z .. 2025-01-01T00:00Z):
* by-symbol: the 128 per-asset minute features of ML815 (feature_columns.json; formulas in
  features/docs/ML815_feature_eng/feature_specification_128.md). Every window is in one-minute candles, so the longest
  look-back is 160 minutes. These define the primary groups Mdir and Mmag.
* shared: the minute-aligned shared market features (features/shared_feature_columns.json; formulas in
  features/docs/shared_market_128/catalogue/catalogue.md), on hour / 4-hour / day / week bars. Two of them, the ETH/BTC
  correlations over 7 and 30 days, join Mmag; the directional ones with horizons of 1 hour and longer form the
  supplementary group Mdir_long.

A feature is DIRECTIONAL when reflecting the price path (log price -> -log price, buyers <-> sellers) changes its value;
it is then written as x, oriented so that x > 0 is bullish (for bounded oscillators, centred first: RSI - 50, stochastic
- 50, MFI - 50, Bollinger / range position - 0.5), and the model column is side * x (side +1 long, -1 short), so that a
positive value means the market has been moving in the position's favour. Pairs that swap under reflection (upper and
lower wick; downside and upside deviation) are split into a symmetric part (MAGNITUDE) and an antisymmetric part
(DIRECTIONAL). Every other feature is MAGNITUDE and enters unchanged.
"""
import numpy as np
import pandas as pd

# ---------- by-symbol 128 ----------
# directional: name -> centre (x = raw - centre)
BY_DIR_SIGN = {}
for h in (1, 2, 3, 5, 10, 20, 40, 80):
    BY_DIR_SIGN[f'log_return_{h}'] = 0.0
BY_DIR_SIGN['candle_body'] = 0.0
for n in (5, 10, 20, 40, 80, 160):
    BY_DIR_SIGN[f'ema_distance_{n}'] = 0.0
for n in (10, 20, 50, 100):
    BY_DIR_SIGN[f'sma_distance_{n}'] = 0.0
for n in (10, 20, 40, 80, 160):
    BY_DIR_SIGN[f'log_slope_{n}'] = 0.0
for n in (5, 7, 14, 21, 28, 42):
    BY_DIR_SIGN[f'rsi_{n}'] = 50.0
for n in (7, 14, 21, 28):
    BY_DIR_SIGN[f'stoch_k_{n}'] = 50.0
    BY_DIR_SIGN[f'stoch_d_{n}'] = 50.0
for n in (10, 20, 40, 80):
    BY_DIR_SIGN[f'cci_{n}'] = 0.0
for s in ('6_13_5', '12_26_9', '24_52_18'):
    BY_DIR_SIGN[f'macd_line_{s}'] = 0.0
    BY_DIR_SIGN[f'macd_hist_{s}'] = 0.0
for n in (10, 20, 40, 80):
    BY_DIR_SIGN[f'bb_position_{n}'] = 0.5
for n in (10, 20, 40, 80):
    BY_DIR_SIGN[f'obv_balance_{n}'] = 0.0
for n in (7, 14, 28, 56):
    BY_DIR_SIGN[f'mfi_{n}'] = 50.0
for n in (10, 20, 40, 80):
    BY_DIR_SIGN[f'cmf_{n}'] = 0.0
for n in (1, 5, 10, 20, 40):
    BY_DIR_SIGN[f'taker_buy_imbalance_{n}'] = 0.0
for n in (20, 40, 80):
    BY_DIR_SIGN[f'return_volume_corr_{n}'] = 0.0
for n in (20, 80):
    BY_DIR_SIGN[f'mean_change_{n}'] = 0.0
for n in (20, 40, 80, 160):
    BY_DIR_SIGN[f'return_skew_{n}'] = 0.0          # reflection flips the sign of skewness
# derived directional (antisymmetric parts of reflection pairs)
BY_DIR_DERIVED = ['wick_lower_minus_upper', 'up_share_20', 'up_share_80']
BY_MAG = (['candle_range'] + [f'return_vol_{n}' for n in (5, 10, 20, 40, 80, 160)]
          + [f'atr_normalized_{n}' for n in (7, 14, 28, 56)] + [f'bb_width_{n}' for n in (10, 20, 40, 80)]
          + [f'log_r2_{n}' for n in (10, 20, 40, 80, 160)] + [f'relative_volume_{n}' for n in (5, 10, 20, 40, 80, 160)]
          + [f'volume_zscore_{n}' for n in (20, 40, 80, 160)] + ['log1p_volume', 'log1p_trade_count']
          + [f'return_excess_kurtosis_{n}' for n in (20, 40, 80, 160)] + [f'return_autocorr_80_lag_{k}' for k in (1, 2, 3, 5)]
          + ['log_variance_ratio_20', 'log_variance_ratio_80', 'time_of_day_sin', 'time_of_day_cos', 'time_of_week_sin', 'time_of_week_cos'])
BY_MAG_DERIVED = ['wick_total']
SHARED_MAG = ['eth_btc_correlation_7d', 'eth_btc_correlation_30d']   # the two cross-asset correlations
# raw by-symbol columns consumed by derived features and not used directly
BY_CONSUMED = ['upper_wick', 'lower_wick', 'downside_deviation_20', 'downside_deviation_80']

MDIR = [f'd_{c}' for c in list(BY_DIR_SIGN) + BY_DIR_DERIVED]
MMAG = [f'm_{c}' for c in BY_MAG + BY_MAG_DERIVED + SHARED_MAG]

# ---------- shared set: supplementary long-horizon directional group ----------
SH_DIR_SIGN = {}
for c in ['log_return_1h', 'log_return_4h', 'log_return_24h', 'log_return_7d', 'log_return_30d', 'log_return_90d', 'log_return_365d',
          'candle_body_1h', 'distance_sma_24h', 'distance_sma_7d', 'distance_sma_20d', 'distance_sma_50d', 'distance_sma_200d',
          'distance_sma_52w', 'sma_separation_24h_7d', 'sma_separation_change_24h', 'sma_separation_20d_50d', 'sma_separation_50d_200d',
          'distance_ema_20h', 'distance_ema_20_4h', 'distance_ema_20d', 'distance_ema_50d', 'distance_ema_26w', 'ema_20_4h_change_24h',
          'ema_20d_change_5d', 'log_slope_7d', 'log_slope_30d', 'log_slope_90d', 'macd_line_4h', 'macd_signal_4h', 'macd_histogram_4h',
          'macd_line_1d', 'macd_signal_1d', 'macd_histogram_1d', 'cci_20_1h', 'cci_20_1d', 'directional_balance_14_1d',
          'distance_from_high_24h', 'distance_from_low_24h', 'distance_from_high_365d', 'taker_buy_quote_imbalance_1h',
          'taker_buy_quote_imbalance_24h', 'taker_buy_quote_imbalance_7d', 'distance_vwap_24h', 'distance_vwap_7d', 'obv_balance_24h',
          'obv_balance_7d', 'cmf_20_1h', 'cmf_20_1d', 'return_skew_24h', 'return_skew_7d', 'return_skew_30d',
          'return_volume_correlation_7d', 'mean_change_24h', 'mean_change_7d', 'last_settled_funding_rate', 'settled_funding_sum_24h',
          'settled_funding_sum_7d', 'settled_funding_sum_30d', 'settled_funding_mean_30d', 'settled_funding_deviation_30d']:
    SH_DIR_SIGN[c] = 0.0
for c in ['rsi_14_1h', 'rsi_14_4h', 'rsi_14_1d', 'rsi_14_1w', 'stoch_k_14_1h', 'stoch_d_14_1h', 'stoch_k_14_1d', 'stoch_d_14_1d',
          'mfi_14_1h', 'mfi_14_1d']:
    SH_DIR_SIGN[c] = 50.0
for c in ['bollinger_position_20_1h', 'bollinger_position_20_1d', 'range_location_24h', 'range_location_7d',
          'settled_funding_positive_share_30d']:
    SH_DIR_SIGN[c] = 0.5
SH_DIR_DERIVED = ['up_variation_share_24h', 'up_variation_share_7d',                       # 0.5 - downside share
                  'own_minus_other_log_return_24h', 'own_minus_other_log_return_7d', 'own_minus_other_log_return_30d']
MDIR_LONG = [f'l_{c}' for c in list(SH_DIR_SIGN) + SH_DIR_DERIVED]


def by_symbol_x(raw):
    """Raw by-symbol (+ shared correlation) frame -> (directional x, bullish-positive; magnitude) frames."""
    x = pd.DataFrame({f'd_{c}': raw[c].to_numpy(float) - ctr for c, ctr in BY_DIR_SIGN.items()}, index=raw.index)
    x['d_wick_lower_minus_upper'] = raw['lower_wick'].to_numpy(float) - raw['upper_wick'].to_numpy(float)
    for n in (20, 80):
        down2 = raw[f'downside_deviation_{n}'].to_numpy(float) ** 2
        second = raw[f'return_vol_{n}'].to_numpy(float) ** 2 + (raw[f'log_return_{n}'].to_numpy(float) / n) ** 2
        up2 = np.clip(second - down2, 0, None)
        tot = up2 + down2
        with np.errstate(invalid='ignore', divide='ignore'):
            x[f'd_up_share_{n}'] = np.where(tot > 0, up2 / tot, np.nan) - 0.5
    col = lambda c: raw[c] if c in raw.columns else raw[f'sh_{c}']        # shared columns may carry an sh_ prefix
    m = pd.DataFrame({f'm_{c}': col(c).to_numpy(float) for c in BY_MAG + SHARED_MAG}, index=raw.index)
    m['m_wick_total'] = raw['lower_wick'].to_numpy(float) + raw['upper_wick'].to_numpy(float)
    return x[MDIR], m[MMAG]


def shared_x(raw, asset_eth):
    """Raw shared frame -> directional x (bullish-positive) for the long-horizon group."""
    x = pd.DataFrame({f'l_{c}': raw[c].to_numpy(float) - ctr for c, ctr in SH_DIR_SIGN.items()}, index=raw.index)
    for h in ('24h', '7d'):
        x[f'l_up_variation_share_{h}'] = 0.5 - raw[f'downside_variation_share_{h}'].to_numpy(float)
    own = np.where(np.asarray(asset_eth) > 0, 1.0, -1.0)
    for h in ('24h', '7d', '30d'):
        x[f'l_own_minus_other_log_return_{h}'] = own * raw[f'eth_minus_btc_log_return_{h}'].to_numpy(float)
    return x[MDIR_LONG]


def align(x, side):
    """Side-align directional x: positive = the market has moved in the position's favour."""
    return x.mul(np.asarray(side, float), axis=0)


def mapping():
    """The published classification, one record per raw input."""
    rec = []
    for c, ctr in BY_DIR_SIGN.items():
        rec.append(dict(source='by_symbol', raw=c, group='DIRECTIONAL', model_column=f'd_{c}', centre=ctr, transform=f'side * ({c} - {ctr:g})'))
    rec += [dict(source='by_symbol', raw='lower_wick, upper_wick', group='DIRECTIONAL', model_column='d_wick_lower_minus_upper', centre=0.0,
                 transform='side * (lower_wick - upper_wick)'),
            dict(source='by_symbol', raw='lower_wick, upper_wick', group='MAGNITUDE', model_column='m_wick_total', centre=None,
                 transform='lower_wick + upper_wick')]
    for n in (20, 80):
        rec.append(dict(source='by_symbol', raw=f'downside_deviation_{n}, return_vol_{n}, log_return_{n}', group='DIRECTIONAL',
                        model_column=f'd_up_share_{n}', centre=0.5,
                        transform=f'side * (up2 / (up2 + down2) - 0.5); down2 = downside_deviation_{n}^2; up2 = return_vol_{n}^2 + (log_return_{n}/{n})^2 - down2 '
                                  '(the upside semideviation; its symmetric part is return_vol, already in MAGNITUDE)'))
    for c in BY_MAG:
        rec.append(dict(source='by_symbol', raw=c, group='MAGNITUDE', model_column=f'm_{c}', centre=None, transform='unchanged'))
    for c in SHARED_MAG:
        rec.append(dict(source='shared', raw=c, group='MAGNITUDE', model_column=f'm_{c}', centre=None, transform='unchanged (cross-asset correlation)'))
    for c, ctr in SH_DIR_SIGN.items():
        rec.append(dict(source='shared', raw=c, group='DIRECTIONAL_LONG (supplementary)', model_column=f'l_{c}', centre=ctr,
                        transform=f'side * ({c} - {ctr:g})'))
    for h in ('24h', '7d'):
        rec.append(dict(source='shared', raw=f'downside_variation_share_{h}', group='DIRECTIONAL_LONG (supplementary)',
                        model_column=f'l_up_variation_share_{h}', centre=0.5, transform=f'side * (0.5 - downside_variation_share_{h})'))
    for h in ('24h', '7d', '30d'):
        rec.append(dict(source='shared', raw=f'eth_minus_btc_log_return_{h}', group='DIRECTIONAL_LONG (supplementary)',
                        model_column=f'l_own_minus_other_log_return_{h}', centre=0.0,
                        transform=f'side * (+1 for an ETH leg, -1 for a BTC leg) * eth_minus_btc_log_return_{h}'))
    return rec
