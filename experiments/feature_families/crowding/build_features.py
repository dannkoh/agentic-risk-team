"""Crowding feature family: what the whole (panel-wide) venue looks like around each risk-increasing decision.

One causal sweep through time over the ledger records of ALL development-period traders (real-collateral engine,
records-*.parquet, 359,060 records on 135,002 GMX positions). At each decision row (time T = the order's t_src):

  * the open book is the state left by every record with t_src < T (strictly), one entry per position (leg_id):
    side, asset, size S (USD), collateral, leverage S/collateral, and its venue liquidation price L (common.liq_price);
    a position is dropped when its last record is older than H_STALE (7 days; 4,333 positions are never closed in the
    records, so without a staleness rule they would accumulate);
  * positions of the decision's own account are excluded from every crowding quantity;
  * the current price P is the close of the last Binance candle that closed at or before floor(T, minute);
  * the decision's own liquidation price L0 uses the order's own post-fill state (allowed: the order itself, <= T).

Liquidation and increase events enter windows [T - W, T) with t_src < T. Open interest one hour and one day before
the decision is the same reconstruction evaluated at T - 60 min / T - 24 h (own account excluded).
Hourly snapshots of open notional (all accounts) are written for the validation script.

Usage: python -B build_features.py [pilot]   (pilot: every 25th row, prints threshold diagnostics)
Writes features.parquet (one row per rows.parquet row, same order), work/oi_hourly.parquet, work/liq_events.parquet,
work/row_diag.parquet.
"""
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DAY, HERE, HOUR, MINUTE, ROWS, Candles, liq_price, load_ledger  # noqa: E402

PILOT = 'pilot' in sys.argv[1:]
H_STALE = 7 * DAY
NEAR = (0.005, 0.01, 0.02, 0.05)              # liquidation-price neighbourhoods around the own liquidation price
BIN, WIN = 0.0025, 0.30                       # liquidation-price histogram: 0.25% log bins within +-30% of P
NB = int(round(2 * WIN / BIN))
CENTERS = -WIN + (np.arange(NB) + 0.5) * BIN
DENSE = 0.05                                  # dense cluster: >= 5% of the asset open notional within 0.75% (3 bins)
LIQ_WIN = (15, 60, 240)                       # minutes
CAP = 80_000
PFX = 'crowding_'
t0 = time.time()


def log(msg):
    print(f'[{time.time() - t0:6.0f}s] {msg}', flush=True)


def main():
    cand = Candles()
    rec = load_ledger('records').sort_values(['t_src', 'account', 'episode', 'item'], kind='stable').reset_index(drop=True)
    legs = load_ledger('legs')
    rows = pd.read_parquet(ROWS, columns=['account', 'episode', 'leg_id', 't_src', 'asset', 'side', 'protocol', 'S', 'coll',
                                          'entry', 'under', 'period'])
    log(f'records {len(rec):,}  legs {len(legs):,}  rows {len(rows):,}')
    acct_codes, acct_uni = pd.factorize(pd.concat([rec.account, rows.account], ignore_index=True))
    r_acct, row_acct = acct_codes[:len(rec)], acct_codes[len(rec):]
    r_leg, leg_uni = pd.factorize(rec.leg_id)
    n_leg = len(leg_uni)

    # ---- per-record state after the record ----
    r_t = rec.t_src.to_numpy(np.int64)
    kind = rec.kind.map({'increase': 0, 'decrease': 1, 'source_liquidation': 2}).to_numpy(np.int8)
    r_a = rec.asset.map({'BTC': 0, 'ETH': 1}).to_numpy(np.int8)
    r_side = rec.side.to_numpy(np.int8)
    r_S = rec.post_size.to_numpy(float)
    r_coll = rec.post_coll.to_numpy(float)
    live = (kind != 2) & (r_S > 0)
    P_rec = cand.close_before(r_t, r_a)
    r_L = liq_price(r_S, rec.entry.to_numpy(float), r_coll, r_side, rec.protocol.eq('v1').to_numpy(),
                    rec.under.ne('USD').to_numpy(), P_rec)
    with np.errstate(divide='ignore', invalid='ignore'):
        r_lev = np.where(r_coll > 0, r_S / r_coll, np.inf)
    r_notional = rec.notional.to_numpy(float)
    # size at liquidation from the leg ledger, used only if the leg is not in the reconstructed book
    fb = legs.set_index(['account', 'episode', 'leg_id']).liq_size
    liq_fb = np.full(len(rec), np.nan)
    li = np.flatnonzero(kind == 2)
    liq_fb[li] = fb.reindex(pd.MultiIndex.from_arrays([rec.account.to_numpy()[li], rec.episode.to_numpy()[li],
                                                       rec.leg_id.to_numpy()[li]])).to_numpy(float)
    log(f'record states built; liquidation price missing on {np.isnan(r_L[live]).mean():.2%} of live records')

    # ---- rows: own liquidation price, current price, volatility ----
    sel = np.arange(len(rows)) if not PILOT else np.arange(0, len(rows), 25)
    q_t = rows.t_src.to_numpy(np.int64)
    q_a = rows.asset.map({'BTC': 0, 'ETH': 1}).to_numpy(np.int8)
    q_s = rows.side.to_numpy(np.int8)
    q_P = cand.close_before(q_t, q_a)
    q_sig = cand.sigma_day_before(q_t, q_a)
    q_L = liq_price(rows.S.to_numpy(float), rows.entry.to_numpy(float), rows.coll.to_numpy(float), q_s,
                    rows.protocol.eq('v1').to_numpy(), rows.under.ne('USD').to_numpy(), q_P)
    q_Sown = rows.S.to_numpy(float)

    # ---- query stream: 0 = decision row at T, 1 = lag 1 h, 3 = lag 24 h, 2 = hourly snapshot ----
    h0 = int(pd.Timestamp('2024-07-01', tz='UTC').timestamp() * 1000)
    hours = h0 + HOUR * np.arange(184 * 24 + 1)
    qt = np.concatenate([q_t[sel], q_t[sel] - HOUR, q_t[sel] - DAY, hours])
    qk = np.concatenate([np.zeros(len(sel)), np.ones(len(sel)), np.full(len(sel), 3), np.full(len(hours), 2)]).astype(np.int8)
    qr = np.concatenate([sel, sel, sel, np.arange(len(hours))])
    order = np.lexsort((qr, qk, qt))
    log(f'{len(order):,} queries')

    # ---- book: one pool per asset, swap-remove ----
    p_leg = np.zeros((2, CAP), np.int64)
    p_acct = np.zeros((2, CAP), np.int64)
    p_side = np.zeros((2, CAP), np.int8)
    p_S, p_L, p_lev = np.zeros((2, CAP)), np.zeros((2, CAP)), np.zeros((2, CAP))
    p_t = np.zeros((2, CAP), np.int64)
    n = [0, 0]
    slot_of = np.full(n_leg, -1, np.int64)
    # event lists
    NL, NF = int((kind == 2).sum()), int((kind == 0).sum())
    lq_t, lq_a, lq_s = np.zeros(NL, np.int64), np.zeros(NL, np.int8), np.zeros(NL, np.int8)
    lq_size, lq_acct, lq_had, lq_L = np.zeros(NL), np.zeros(NL, np.int64), np.zeros(NL, bool), np.full(NL, np.nan)
    lq_rec = np.zeros(NL, np.int64)
    fl_t, fl_a, fl_s = np.zeros(NF, np.int64), np.zeros(NF, np.int8), np.zeros(NF, np.int8)
    fl_N, fl_acct = np.zeros(NF), np.zeros(NF, np.int64)
    cnt = {'lq': 0, 'fl': 0}
    by_as = {(a, sd): ([], []) for a in (0, 1) for sd in (-1, 1)}      # liquidation times / accounts per asset and side

    def remove(a, sl):
        last = n[a] - 1
        slot_of[p_leg[a, sl]] = -1
        if sl != last:
            for arr in (p_leg, p_acct, p_side, p_S, p_L, p_lev, p_t):
                arr[a, sl] = arr[a, last]
            slot_of[p_leg[a, sl]] = sl
        n[a] = last

    def apply(i):
        g, a, k = r_leg[i], r_a[i], kind[i]
        sl = slot_of[g]
        if k == 2:
            c = cnt['lq']
            lq_t[c], lq_a[c], lq_acct[c], lq_rec[c] = r_t[i], a, r_acct[i], i
            if sl >= 0:
                lq_size[c], lq_s[c], lq_had[c], lq_L[c] = p_S[a, sl], p_side[a, sl], True, p_L[a, sl]
                remove(a, sl)
            else:
                lq_size[c], lq_s[c] = liq_fb[i], r_side[i]
            lst = by_as[(int(a), int(lq_s[c]))]
            lst[0].append(r_t[i])
            lst[1].append(r_acct[i])
            cnt['lq'] = c + 1
            return
        if live[i]:
            if sl < 0:
                sl = n[a]
                n[a] += 1
                slot_of[g], p_leg[a, sl], p_acct[a, sl] = sl, g, r_acct[i]
            p_side[a, sl], p_S[a, sl], p_L[a, sl], p_lev[a, sl], p_t[a, sl] = r_side[i], r_S[i], r_L[i], r_lev[i], r_t[i]
        elif sl >= 0:
            remove(a, sl)
        if k == 0:
            c = cnt['fl']
            fl_t[c], fl_a[c], fl_s[c], fl_N[c], fl_acct[c] = r_t[i], a, r_side[i], r_notional[i], r_acct[i]
            cnt['fl'] = c + 1

    def purge(T):
        for a in (0, 1):
            k = n[a]
            keep = p_t[a, :k] >= T - H_STALE
            if keep.all():
                continue
            slot_of[p_leg[a, :k][~keep]] = -1
            m = int(keep.sum())
            for arr in (p_leg, p_acct, p_side, p_S, p_L, p_lev, p_t):
                arr[a, :m] = arr[a, :k][keep]
            slot_of[p_leg[a, :m]] = np.arange(m)
            n[a] = m

    names = []
    for x in NEAR:
        names += [f'same_near_{x * 100:g}pct', f'opp_near_{x * 100:g}pct']
    names += ['same_between', 'same_past_liq', 'opp_within_own_dist', 'same_adverse_1sigma', 'opp_favorable_1sigma',
              'cluster_dist_pct', 'cluster_dist_sigma', 'adv_cluster_dist_pct', 'adv_cluster_ratio', 'adv_cluster_mass',
              'adv_max_cluster_5pct', 'oi_skew_own', 'log_oi_asset', 'own_share', 'share_lev20', 'share_lev50',
              'same_share_lev20', 'same_share_lev50', 'log_same_agg_lev', 'log_opp_agg_lev', 'log1p_same_traders',
              'same_top_acct_share']
    for w in LIQ_WIN:
        names += [f'liq_n_{w}m', f'liq_usd_share_{w}m']
    names += ['liq_same_n_60m', 'liq_opp_n_60m', 'liq_same_usd_share_60m', 'liq_all_assets_n_60m', 'log_mins_since_same_liq',
              'flow_same_60m', 'flow_opp_60m', 'flow_imbalance_60m', 'oi_chg_1h', 'oi_same_chg_1h', 'oi_opp_chg_1h',
              'skew_chg_1h', 'oi_chg_24h', 'skew_chg_24h']
    col = {nm: j for j, nm in enumerate(names)}
    X = np.full((len(rows), len(names)), np.nan)
    lag1 = np.full((len(rows), 2), np.nan)      # OI same, opp at T - 1h
    lag24 = np.full((len(rows), 2), np.nan)
    diag = np.full((len(rows), 4), np.nan)      # n other open (asset), OI asset, max smoothed cluster / OI (+-10%), n dense
    snap = np.zeros((len(hours), 6))            # BTC long, BTC short, ETH long, ETH short, open legs BTC, ETH

    nrec, ptr = len(rec), 0
    for qi, q in enumerate(order):
        T, typ, r = qt[q], qk[q], qr[q]
        while ptr < nrec and r_t[ptr] < T:
            apply(ptr)
            ptr += 1
        if qi % 5000 == 0:
            purge(T)
        if typ == 2:
            for a in (0, 1):
                k = n[a]
                m = p_t[a, :k] >= T - H_STALE
                sd, S_ = p_side[a, :k][m], p_S[a, :k][m]
                snap[r, 2 * a], snap[r, 2 * a + 1], snap[r, 4 + a] = S_[sd == 1].sum(), S_[sd == -1].sum(), m.sum()
            continue
        a, s, own = q_a[r], q_s[r], row_acct[r]
        k = n[a]
        m = (p_acct[a, :k] != own) & (p_t[a, :k] >= T - H_STALE)
        S_, sd = p_S[a, :k][m], p_side[a, :k][m]
        same = sd == s
        OI_same, OI_opp = S_[same].sum(), S_[~same].sum()
        if typ == 1 or typ == 3:
            (lag1 if typ == 1 else lag24)[r] = (OI_same, OI_opp)
            continue
        L_, lev_, ac_ = p_L[a, :k][m], p_lev[a, :k][m], p_acct[a, :k][m]
        OI = OI_same + OI_opp
        P, L0, sig = q_P[r], q_L[r], q_sig[r]
        x = X[r]
        diag[r, 0], diag[r, 1] = len(S_), OI
        if OI <= 0:
            continue
        opp = ~same
        with np.errstate(divide='ignore', invalid='ignore'):
            if np.isfinite(L0):
                rel = np.abs(L_ / L0 - 1)
                for xx in NEAR:
                    near = rel <= xx
                    x[col[f'same_near_{xx * 100:g}pct']] = S_[near & same].sum() / OI
                    x[col[f'opp_near_{xx * 100:g}pct']] = S_[near & opp].sum() / OI
                d0 = s * (P - L0) / P                                    # own adverse distance (fraction of P)
                if s == 1:
                    btw = same & (L_ > L0) & (L_ < P)
                    fav = opp & (L_ > P) & (L_ < P * (1 + d0))
                else:
                    btw = same & (L_ < L0) & (L_ > P)
                    fav = opp & (L_ < P) & (L_ > P * (1 - d0))
                x[col['same_between']] = S_[btw].sum() / OI
                x[col['opp_within_own_dist']] = S_[fav].sum() / OI if d0 > 0 else np.nan
            dj = s * (P - L_) / P                                        # adverse distance of other positions (same side)
            x[col['same_past_liq']] = S_[same & (dj <= 0)].sum() / OI
            x[col['same_adverse_1sigma']] = S_[same & (dj > 0) & (dj <= sig)].sum() / OI
            x[col['opp_favorable_1sigma']] = S_[opp & (-dj > 0) & (-dj <= sig)].sum() / OI
            # liquidation-price histogram of every other position on the asset (both sides), +-30% of P
            v = np.isfinite(L_)
            rr = np.log(L_[v] / P)
            w_ = np.abs(rr) < WIN
            hist = np.bincount(((rr[w_] + WIN) / BIN).astype(np.int64), weights=S_[v][w_], minlength=NB)[:NB]
            sm = np.convolve(hist, np.ones(3), 'same') / OI
            dense = sm >= DENSE
            mid = np.abs(CENTERS) <= 0.10
            diag[r, 2], diag[r, 3] = sm[mid].max(), dense.sum()
            r0 = np.log(L0 / P) if np.isfinite(L0) else np.nan
            if dense.any() and np.isfinite(r0):
                x[col['cluster_dist_pct']] = np.abs(CENTERS[dense] - r0).min() * 100
                x[col['cluster_dist_sigma']] = x[col['cluster_dist_pct']] / 100 / sig
            adv = (CENTERS * s < 0)
            da = dense & adv
            if da.any():
                j = np.flatnonzero(da)[np.argmin(np.abs(CENTERS[da]))]
                x[col['adv_cluster_dist_pct']] = abs(CENTERS[j]) * 100
                x[col['adv_cluster_mass']] = sm[j]
                if np.isfinite(r0) and -s * r0 > 0:
                    x[col['adv_cluster_ratio']] = abs(CENTERS[j]) / (-s * r0)
            a5 = adv & (np.abs(CENTERS) <= 0.05)
            x[col['adv_max_cluster_5pct']] = sm[a5].max()
            OI_long = OI_same if s == 1 else OI_opp
            x[col['oi_skew_own']] = (OI_same - OI_opp) / OI
            x[col['log_oi_asset']] = np.log(OI)
            x[col['own_share']] = q_Sown[r] / (OI + q_Sown[r])
            x[col['share_lev20']] = S_[lev_ > 20].sum() / OI
            x[col['share_lev50']] = S_[lev_ > 50].sum() / OI
            x[col['same_share_lev20']] = S_[same & (lev_ > 20)].sum() / OI_same if OI_same > 0 else np.nan
            x[col['same_share_lev50']] = S_[same & (lev_ > 50)].sum() / OI_same if OI_same > 0 else np.nan
            coll_ = S_ / lev_
            cs, co = coll_[same].sum(), coll_[opp].sum()
            x[col['log_same_agg_lev']] = np.log(OI_same / cs) if OI_same > 0 and cs > 0 else np.nan
            x[col['log_opp_agg_lev']] = np.log(OI_opp / co) if OI_opp > 0 and co > 0 else np.nan
            if OI_same > 0:
                u, inv = np.unique(ac_[same], return_inverse=True)
                x[col['log1p_same_traders']] = np.log1p(len(u))
                x[col['same_top_acct_share']] = np.bincount(inv, weights=S_[same]).max() / OI_same
            else:
                x[col['log1p_same_traders']] = 0.0
            # liquidations of other accounts in [T - w, T)
            c = cnt['lq']
            lo240 = np.searchsorted(lq_t[:c], T - 240 * MINUTE, 'left')
            tt, aa, ss, zz, acc = lq_t[lo240:c], lq_a[lo240:c], lq_s[lo240:c], lq_size[lo240:c], lq_acct[lo240:c]
            oth = acc != own
            for w in LIQ_WIN:
                mm = oth & (aa == a) & (tt >= T - w * MINUTE)
                x[col[f'liq_n_{w}m']] = mm.sum()
                x[col[f'liq_usd_share_{w}m']] = np.nansum(zz[mm]) / OI
            m60 = oth & (tt >= T - 60 * MINUTE)
            x[col['liq_same_n_60m']] = (m60 & (aa == a) & (ss == s)).sum()
            x[col['liq_opp_n_60m']] = (m60 & (aa == a) & (ss != s)).sum()
            x[col['liq_same_usd_share_60m']] = np.nansum(zz[m60 & (aa == a) & (ss == s)]) / OI
            x[col['liq_all_assets_n_60m']] = m60.sum()
            # minutes since the last same-asset same-side liquidation of another account (capped at 7 days)
            lt, la = by_as[(int(a), int(s))]
            j, since = len(lt) - 1, 7 * 1440.0
            while j >= 0 and T - lt[j] <= 7 * DAY:
                if la[j] != own:
                    since = (T - lt[j]) / MINUTE
                    break
                j -= 1
            x[col['log_mins_since_same_liq']] = np.log1p(since)
            # increase flow of other accounts in the last hour
            c = cnt['fl']
            lo = np.searchsorted(fl_t[:c], T - HOUR, 'left')
            mm = (fl_a[lo:c] == a) & (fl_acct[lo:c] != own)
            fs, fo = fl_N[lo:c][mm & (fl_s[lo:c] == s)].sum(), fl_N[lo:c][mm & (fl_s[lo:c] != s)].sum()
            x[col['flow_same_60m']], x[col['flow_opp_60m']] = fs / OI, fo / OI
            x[col['flow_imbalance_60m']] = (fs - fo) / (fs + fo) if fs + fo > 0 else 0.0
        if qi % 100_000 == 0:
            log(f'query {qi:,}/{len(order):,}  pools {n}')

    # ---- lag-based features ----
    with np.errstate(divide='ignore', invalid='ignore'):
        OIs = np.where(np.isfinite(diag[:, 1]), diag[:, 1], np.nan)
        skew = X[:, col['oi_skew_own']]
        for lag, tag in ((lag1, '1h'), (lag24, '24h')):
            OI_lag = lag.sum(1)
            X[:, col[f'oi_chg_{tag}']] = np.where(OI_lag > 0, OIs / OI_lag - 1, np.nan)
            X[:, col[f'skew_chg_{tag}']] = np.where(OI_lag > 0, skew - (lag[:, 0] - lag[:, 1]) / OI_lag, np.nan)
        # same / opposite side OI change over the hour (same-side OI now from skew and OI)
        OI_same_now = OIs * (1 + skew) / 2
        OI_opp_now = OIs * (1 - skew) / 2
        X[:, col['oi_same_chg_1h']] = np.where(lag1[:, 0] > 0, OI_same_now / lag1[:, 0] - 1, np.nan)
        X[:, col['oi_opp_chg_1h']] = np.where(lag1[:, 1] > 0, OI_opp_now / lag1[:, 1] - 1, np.nan)
    for c_ in ('oi_chg_1h', 'oi_same_chg_1h', 'oi_opp_chg_1h', 'oi_chg_24h'):
        X[:, col[c_]] = np.clip(X[:, col[c_]], -1, 5)
    log(f'sweep done; liquidations with reconstructed state {lq_had[:cnt["lq"]].mean():.2%}')

    out = rows[['account', 'episode', 'leg_id', 't_src']].copy()
    for nm in names:
        out[PFX + nm] = X[:, col[nm]]
    tag = '_pilot' if PILOT else ''
    if PILOT:
        out = out.iloc[sel]
        d = pd.DataFrame(diag[sel], columns=['n_other', 'oi', 'max_sm_10pct', 'n_dense'])
        print(d.describe(percentiles=[.05, .25, .5, .75, .95]).round(4).T.to_string())
        print(out.drop(columns=['account', 'episode', 'leg_id', 't_src']).describe().T.round(4).to_string())
    os.makedirs(f'{HERE}/work', exist_ok=True)
    out.reset_index(drop=True).to_parquet(f'{HERE}/features{tag}.parquet' if not PILOT else f'{HERE}/work/features_pilot.parquet', index=False)
    pd.DataFrame(dict(hour_ms=hours, btc_long=snap[:, 0], btc_short=snap[:, 1], eth_long=snap[:, 2], eth_short=snap[:, 3],
                      btc_open_legs=snap[:, 4], eth_open_legs=snap[:, 5])).to_parquet(f'{HERE}/work/oi_hourly{tag}.parquet', index=False)
    c = cnt['lq']
    pd.DataFrame(dict(t_src=lq_t[:c], asset=lq_a[:c], side=lq_s[:c], size=lq_size[:c], had_state=lq_had[:c], L=lq_L[:c],
                      leg_id=rec.leg_id.to_numpy()[lq_rec[:c]], account=rec.account.to_numpy()[lq_rec[:c]],
                      episode=rec.episode.to_numpy()[lq_rec[:c]])).to_parquet(f'{HERE}/work/liq_events{tag}.parquet', index=False)
    pd.DataFrame(dict(P=q_P, L0=q_L, sigma_day=q_sig, n_other=diag[:, 0], oi_asset=diag[:, 1], max_sm_10pct=diag[:, 2],
                      n_dense=diag[:, 3])).to_parquet(f'{HERE}/work/row_diag{tag}.parquet', index=False)
    log('written')


if __name__ == '__main__':
    main()
