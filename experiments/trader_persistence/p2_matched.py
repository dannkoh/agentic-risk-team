"""Part 2: price-path-matched persistence on single-decision episodes.

Sample: development episodes with exactly one decision (all risk-increasing fills in the first minute, no adds,
so no gate or add rule could have changed them), one asset and side in that decision, and not adding to a
position already open at the start; and with a previous development episode of the same account (always
consecutive in the all-period numbering).
Exposure ("bad previous episode"), four definitions:
  bad      the previous episode reached the line or contained a recorded GMX liquidation (primary)
  reach    the previous episode reached the line
  liq      the previous episode contained a recorded GMX liquidation
  ret<-10% the previous episode lost more than 10% of its declared capital
Comparison: single-decision episodes whose previous episode was not bad under the same definition.
Outcomes: reached the line (as traded); recorded GMX liquidation; USD loss above 10% of declared capital.
Cells: asset x side x UTC start day x first-order leverage quintile x first-order posted-collateral quintile
(quintiles over the sample). Estimator: Mantel-Haenszel risk difference and risk ratio with trader-cap weights
(min(1, 10/n episodes in the sample)), over cells holding both groups; 200 whole-trader bootstrap draws.
Sensitivities: + first-order-size-vs-declared-capital tercile; 4-hour start blocks; leverage deciles + collateral
kind (stablecoin or not) + order kind (market / limit / V1); controls that include episodes with no previous
development episode; outcome excess over matched peers within the same trader (read it only against the
permutation null of p2b_permutation.py: within-trader contrasts of finite sequences are biased negative).
Balance of start-state covariates inside the cells.
Writes results/p2_*.csv and results/p2_tables.md.
"""
import sys

import numpy as np
import pandas as pd

from common import boot_counts, cap_weights, ci, trader_codes

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
R = sys.argv[2] if len(sys.argv) > 2 else 'results'
d = pd.read_parquet(f'{D}/panel.parquet')
OUTCOMES = dict(reached='reached', liq='liq', big_loss='big_loss')
base = d[(d.decisions == 1) & (d.first_dec_pairs == 1) & ~d.adds_existing].copy()
base['has_prev'] = base.prev_episode.notna()
base['bad'] = (base.prev_reached.astype(float).fillna(0) + base.prev_liq.astype(float).fillna(0)) > 0
base['reach_prev'] = base.prev_reached.astype(float).fillna(0) > 0
base['liq_prev'] = base.prev_liq.astype(float).fillna(0) > 0
base['ret_prev'] = base.prev_ret.fillna(0) < -0.10
EXPOSURES = dict(bad='bad', reach='reach_prev', liq='liq_prev', ret10='ret_prev')


def quint(x, q=5):
    return pd.qcut(x.rank(method='first'), q, labels=False)


def cells(s, time='start_date', extra=None, lev_bins=5, kind=False):
    key = s.asset + '|' + s.side.astype(str) + '|' + s[time] + '|' + quint(s.first_leverage, lev_bins).astype(str) + '|' + \
        quint(s.first_collateral).astype(str)
    if extra is not None:
        key = key + '|' + quint(s[extra], 3).astype(str)
    if kind:
        key = key + '|' + s.collateral_kind + '|' + s.order_kind
    return pd.factorize(key)[0]


BALANCE = dict(log_leverage=lambda s: np.log(s.first_leverage), log_collateral=lambda s: np.log(s.first_collateral),
               log_capital=lambda s: np.log(s.capital), log_size_vs_capital=lambda s: np.log(s.first_vs_capital),
               vol_24h=lambda s: s.vol_24h, signed_ret_24h=lambda s: s.signed_ret_24h,
               volatile_collateral=lambda s: (s.collateral_kind == 'volatile').astype(float),
               limit_order=lambda s: (s.order_kind == 'limit').astype(float), v1=lambda s: (s.protocol == 'v1').astype(float),
               prior_episodes_log1p=lambda s: np.log1p(s.episode))


def balance(s, exposure, cell, label):
    """MH-weighted means of start-state covariates in exposed and control episodes inside cells holding both,
    and the standardized difference (difference / pooled unweighted SD in the sample)."""
    t = s[exposure].to_numpy(float)
    w = cap_weights(s.trader)
    nc = cell.max() + 1
    n1 = np.bincount(cell, w * t, nc)
    n0 = np.bincount(cell, w * (1 - t), nc)
    ok = (n1 > 0) & (n0 > 0)
    h = np.where(ok, n1 * n0 / np.where(n1 + n0 > 0, n1 + n0, 1), 0)
    rows = []
    for name, f in BALANCE.items():
        x = f(s).to_numpy(float)
        m1 = np.bincount(cell, w * t * x, nc) / np.where(n1 > 0, n1, 1)
        m0 = np.bincount(cell, w * (1 - t) * x, nc) / np.where(n0 > 0, n0, 1)
        e1, e0 = (h * m1).sum() / h.sum(), (h * m0).sum() / h.sum()
        r1 = np.average(x[t == 1], weights=w[t == 1])
        r0 = np.average(x[t == 0], weights=w[t == 0])
        sd = np.nanstd(x)
        rows.append(dict(analysis=label, exposure=exposure, covariate=name, raw_exposed=r1, raw_control=r0,
                         raw_std_diff=(r1 - r0) / sd, cell_exposed=e1, cell_control=e0, cell_std_diff=(e1 - e0) / sd))
    return rows


def mh(y, t, cell, w):
    """Weighted Mantel-Haenszel risk difference and ratio, MH-weighted group rates, and cell counts.
    y, t: 0/1 arrays; cell: integer cell ids; w: weights (may be a 2-D draws x n array)."""
    w = np.atleast_2d(w)
    nc = cell.max() + 1
    out = []
    for wi in w:
        n1 = np.bincount(cell, wi * t, nc)
        n0 = np.bincount(cell, wi * (1 - t), nc)
        a = np.bincount(cell, wi * t * y, nc)
        c = np.bincount(cell, wi * (1 - t) * y, nc)
        N = n1 + n0
        ok = (n1 > 0) & (n0 > 0)
        h = np.where(ok, n1 * n0 / np.where(N > 0, N, 1), 0)
        p1 = np.where(ok, a / np.where(n1 > 0, n1, 1), 0)
        p0 = np.where(ok, c / np.where(n0 > 0, n0, 1), 0)
        rd = (h * (p1 - p0)).sum() / h.sum()
        num = np.where(ok, a * n0 / np.where(N > 0, N, 1), 0).sum()
        den = np.where(ok, c * n1 / np.where(N > 0, N, 1), 0).sum()
        out.append((rd, num / den if den > 0 else np.nan, (h * p1).sum() / h.sum(), (h * p0).sum() / h.sum()))
    return np.array(out)


def analyse(s, exposure, outcome, cell, label, counts=None, code=None):
    y = s[outcome].to_numpy(float)
    t = s[exposure].to_numpy(float)
    w = cap_weights(s.trader)
    if counts is None:
        code, nt = trader_codes(s.trader)
        counts = boot_counts(nt, seed=11)
    point = mh(y, t, cell, w)[0]
    draws = mh(y, t, cell, w[None, :] * counts[:, code])
    # unstratified contrast for comparison
    naive = np.average(y[t == 1], weights=w[t == 1]) - np.average(y[t == 0], weights=w[t == 0])
    nd = []
    for i in range(len(counts)):
        wi = w * counts[i, code]
        nd.append(np.average(y[t == 1], weights=wi[t == 1]) - np.average(y[t == 0], weights=wi[t == 0])
                  if wi[t == 1].sum() > 0 and wi[t == 0].sum() > 0 else np.nan)
    nc = cell.max() + 1
    n1 = np.bincount(cell, t, nc)
    n0 = np.bincount(cell, 1 - t, nc)
    inf = (n1 > 0) & (n0 > 0)
    used = inf[cell]
    return dict(analysis=label, exposure=exposure, outcome=outcome, episodes=len(s), traders=s.trader.nunique(),
                exposed=int(t.sum()), informative_cells=int(inf.sum()), exposed_in_cells=int((t * used).sum()),
                controls_in_cells=int(((1 - t) * used).sum()),
                traders_in_cells=int(s.trader[used].nunique()),
                naive_rate_exposed=float(np.average(y[t == 1], weights=w[t == 1])),
                naive_rate_control=float(np.average(y[t == 0], weights=w[t == 0])),
                naive_rd=float(naive), naive_rd_ci=ci(nd),
                mh_rate_exposed=float(point[2]), mh_rate_control=float(point[3]),
                mh_rd=float(point[0]), mh_rd_ci=ci(draws[:, 0]), mh_rr=float(point[1]), mh_rr_ci=ci(draws[:, 1]))


def within_trader(s_all, exposure, outcome, draws=200):
    """Peer-adjusted excess: outcome minus the weighted mean outcome of other traders' single-decision episodes in
    the same cell (asset x side x day x leverage quintile x collateral quintile). Then, among traders with both
    an exposed and an unexposed episode (after a previous episode), the mean over traders (equal weight) of
    mean excess when exposed minus mean excess when not."""
    s = s_all.copy()
    s['cell'] = cells(s)
    y = s[outcome].to_numpy(float)
    w = cap_weights(s.trader)
    # leave-own-trader-out cell mean
    key = pd.DataFrame(dict(cell=s.cell, trader=s.trader, wy=w * y, w=w))
    cs = key.groupby('cell')[['wy', 'w']].transform('sum')
    ts = key.groupby(['cell', 'trader'])[['wy', 'w']].transform('sum')
    peer_w = cs.w - ts.w
    s['peer'] = np.where(peer_w > 0, (cs.wy - ts.wy) / peer_w.where(peer_w > 0, 1), np.nan)
    s['excess'] = y - s.peer
    s = s[s.has_prev & s.peer.notna()]
    by = s.groupby(['trader', s[exposure]]).excess.mean().unstack()
    by = by.dropna()
    if not len(by) or True not in by.columns:
        return None
    diff = (by[True] - by[False]).to_numpy()
    rng = np.random.default_rng(13)
    bd = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(draws)]
    # also the between-group contrast of excess on the same sample (exposed vs not), trader-cap weights
    return dict(exposure=exposure, outcome=outcome, traders_with_both=len(by), within_diff=float(diff.mean()),
                within_ci=ci(bd), mean_excess_exposed=float(by[True].mean()), mean_excess_unexposed=float(by[False].mean()))


if __name__ == '__main__':
    import os
    os.makedirs(R, exist_ok=True)
    rows = []
    s = base[base.has_prev].reset_index(drop=True)
    code, nt = trader_codes(s.trader)
    counts = boot_counts(nt, seed=11)
    cell = cells(s)
    for ex in EXPOSURES.values():
        for oc in OUTCOMES:
            rows.append(analyse(s, ex, oc, cell, 'primary: asset x side x day x lev5 x coll5', counts, code))
    # sensitivities on the primary exposure
    cell_size = cells(s, extra='first_vs_capital')
    cell_4h = cells(s, time='start_block4h')
    for oc in OUTCOMES:
        rows.append(analyse(s, 'bad', oc, cell_size, '+ size-vs-capital tercile', counts, code))
        rows.append(analyse(s, 'bad', oc, cell_4h, '4-hour start block instead of day', counts, code))
        rows.append(analyse(s, 'reach_prev', oc, cell_size, '+ size-vs-capital tercile', counts, code))
    cell_fine = cells(s, lev_bins=10, kind=True)
    for ex in ('bad', 'reach_prev', 'liq_prev'):
        for oc in OUTCOMES:
            rows.append(analyse(s, ex, oc, cell_fine, 'leverage deciles + collateral kind + order kind', counts, code))
    bal = []
    for ex in ('bad', 'reach_prev', 'liq_prev'):
        bal += balance(s, ex, cell, 'primary cells')
        bal += balance(s, ex, cell_fine, 'leverage deciles + collateral kind + order kind')
    bal = pd.DataFrame(bal)
    bal.to_csv(f'{R}/p2_balance.csv', index=False)
    s2 = base.reset_index(drop=True)
    c2 = cells(s2)
    for oc in OUTCOMES:
        rows.append(analyse(s2, 'bad', oc, c2, 'controls include episodes with no previous dev episode'))
    res = pd.DataFrame(rows)
    res.to_csv(f'{R}/p2_mh.csv', index=False)
    wt = [within_trader(base.reset_index(drop=True), ex, oc) for ex in ('bad', 'reach_prev', 'liq_prev') for oc in OUTCOMES]
    wt = pd.DataFrame([x for x in wt if x])
    wt.to_csv(f'{R}/p2_within_trader.csv', index=False)

    pct = lambda v: f'{100 * v:+.2f}'
    lines = [f'Single-decision sample: {len(base):,} episodes ({base.trader.nunique():,} traders); with a previous development '
             f'episode: {len(s):,} episodes ({s.trader.nunique():,} traders).', '',
             '| Analysis | Exposure | Outcome | Exposed / all | Cells with both | Exposed / controls in them | Naive RD pp [CI] | '
             'MH rate exposed | MH rate control | MH RD pp [CI] | MH RR [CI] |', '|' + '---|' * 11]
    for _, r in res.iterrows():
        lines.append(f"| {r.analysis} | {r.exposure} | {r.outcome} | {r.exposed:,} / {r.episodes:,} | {r.informative_cells:,} | "
                     f"{r.exposed_in_cells:,} / {r.controls_in_cells:,} | {pct(r.naive_rd)} [{pct(r.naive_rd_ci[0])}, {pct(r.naive_rd_ci[1])}] | "
                     f"{r.mh_rate_exposed:.1%} | {r.mh_rate_control:.1%} | {pct(r.mh_rd)} [{pct(r.mh_rd_ci[0])}, {pct(r.mh_rd_ci[1])}] | "
                     f"{r.mh_rr:.2f} [{r.mh_rr_ci[0]:.2f}, {r.mh_rr_ci[1]:.2f}] |")
    lines += ['', 'Within-trader (time-varying part): outcome minus the matched-peer cell mean, exposed minus unexposed episodes '
              'of the same trader, mean over traders with both (equal weight per trader), percentage points.', '',
              '| Exposure | Outcome | Traders with both | Mean excess exposed | Mean excess unexposed | Within-trader diff pp [CI] |',
              '|---|---|---|---|---|---|']
    for _, r in wt.iterrows():
        lines.append(f"| {r.exposure} | {r.outcome} | {r.traders_with_both:,} | {pct(r.mean_excess_exposed)} | {pct(r.mean_excess_unexposed)} | "
                     f"{pct(r.within_diff)} [{pct(r.within_ci[0])}, {pct(r.within_ci[1])}] |")
    lines += ['', 'Balance of start-state covariates (standardized differences, exposed minus control; raw = whole sample, '
              'cell = MH-weighted inside cells holding both groups).', '',
              '| Cells | Exposure | Covariate | Raw exposed | Raw control | Raw std diff | Cell exposed | Cell control | Cell std diff |',
              '|---|---|---|---|---|---|---|---|---|']
    for _, r in bal.iterrows():
        lines.append(f"| {r.analysis} | {r.exposure} | {r.covariate} | {r.raw_exposed:.3f} | {r.raw_control:.3f} | {r.raw_std_diff:+.2f} | "
                     f"{r.cell_exposed:.3f} | {r.cell_control:.3f} | {r.cell_std_diff:+.2f} |")
    open(f'{R}/p2_tables.md', 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))
