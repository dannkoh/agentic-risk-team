"""Tables for results.md: sanity baselines, step 1 (collateral harm), step 2 (liquidation re-simulation), step 3 (arms).

Every episode summary weights an episode by min(1, 10 / the trader's development episodes); leg-level shares use the
weight of the leg's episode (and are also given unweighted). 95% intervals: 200 bootstrap draws resampling whole
traders (seed 0). Writes tables.md and results.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from common import weighted_quantile
WORK = REPO_ROOT + '/experiments/real_collateral/work'
OUT = REPO_ROOT + '/experiments/real_collateral/verify'

DRAWS, SEED = 200, 0
read = lambda pat: pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{WORK}/{pat}'))], ignore_index=True)
static, legs = read('static-*.parquet'), read('legs-*.parquet')
arms = pd.concat([read('arms_a-*.parquet'), read('arms_b-*.parquet'), read('arms_c-*.parquet')], ignore_index=True)

# ---------- weights and the trader bootstrap ----------
static = static.sort_values(['account', 'episode']).reset_index(drop=True)
accounts, code = np.unique(static.account, return_inverse=True)
static['w'] = np.minimum(1.0, 10 / np.bincount(code)[code])
static['code'] = code
rng = np.random.default_rng(SEED)
counts = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts))
                   for _ in range(DRAWS)])                                    # draws x traders
pos = pd.Series(np.arange(len(static)), index=pd.MultiIndex.from_frame(static[['account', 'episode']]))


def wmat(frame):
    """Point weights and bootstrap weights (draws x rows) for rows keyed by account, episode."""
    i = pos.loc[pd.MultiIndex.from_frame(frame[['account', 'episode']])].to_numpy()
    return static.w.to_numpy()[i], counts[:, static.code.to_numpy()[i]] * static.w.to_numpy()[i]


def ci(stat, w, W):
    """stat(weights) -> scalar; point estimate and 95% interval over the bootstrap weights."""
    draws = np.array([stat(row) for row in W])
    return float(stat(w)), [float(np.nanpercentile(draws, 2.5)), float(np.nanpercentile(draws, 97.5))]


def wspearman(x, y, w):
    rx, ry = rankdata(x), rankdata(y)
    mx, my = np.average(rx, weights=w), np.average(ry, weights=w)
    return float(np.average((rx - mx) * (ry - my), weights=w) /
                 np.sqrt(np.average((rx - mx) ** 2, weights=w) * np.average((ry - my) ** 2, weights=w)))


fmt_ci = lambda v, c, f='{:.1%}': f'{f.format(v)} [{f.format(c[0])}, {f.format(c[1])}]'
R, md = {}, []

# ---------- sanity ----------
md.append('## Sanity baselines (shared engine, declared capital)\n')
md.append('| Arm | Episodes | Traders | Reached | Mean depth past line | p99 max drawdown | Orders cut |\n|---|---|---|---|---|---|---|')
for arm in ('as_traded', 'stop'):
    g = arms[arms.arm == arm]
    w, _ = wmat(g)
    dd = g.max_drawdown.to_numpy()
    row = dict(reached=float(np.average(g.reached, weights=w)), depth=float(np.average(np.maximum(dd - .1, 0), weights=w)),
               p99=weighted_quantile(dd, w, .99), orders_cut=float(w @ g.cut_orders / (w @ g.increase_orders)))
    R[f'sanity_{arm}'] = row
    md.append(f"| {arm} | {len(g):,} | {g.account.nunique():,} | {row['reached']:.2%} | {row['depth']:.2%} | {row['p99']:.1%} | {row['orders_cut']:.1%} |")

# ---------- step 1 ----------
at = arms[arms.arm == 'as_traded'].set_index(['account', 'episode'])
nf = arms[arms.arm == 'as_traded_nf'].set_index(['account', 'episode'])
st = arms[arms.arm == 'stop'].set_index(['account', 'episode'])
d = static.set_index(['account', 'episode'])
d = d.join(at[['reached', 'max_drawdown', 'final_equity']]).join(nf[['final_equity']].rename(columns={'final_equity': 'nf_equity'}))
d = d.reset_index()
w, W = wmat(d)
d['liq'] = d.liquidations > 0
d['share'] = (d.rec_destroyed / d.rec_in_usd).where(d.rec_in_usd > 0, 0.0)
d['loss_usd'] = np.maximum(0.0, d.capital - d.final_equity)
d['engine_pnl'] = d.nf_equity - d.capital
d['record_net'] = d.rec_out_main - d.rec_in_usd
D, Dub, IN, LOSS = (d[c].to_numpy() for c in ('rec_destroyed', 'rec_destroyed_ub', 'rec_in_usd', 'loss_usd'))
liq_leg_destroyed = legs[legs.liquidated & ~legs.carry_in].groupby(['account', 'episode']).destroyed.sum()
d['liq_leg_destroyed'] = d.set_index(['account', 'episode']).index.map(liq_leg_destroyed).fillna(0.0).to_numpy()
s1 = dict(
    episodes=len(d), traders=int(d.account.nunique()), legs=int((~legs.carry_in).sum()), carry_in_legs=int(legs.carry_in.sum()),
    posted_musd=ci(lambda x: x @ IN / 1e6, w, W), posted_unweighted_musd=float(IN.sum() / 1e6),
    topups_share_of_posted=float(w @ d.rec_topup_usd / (w @ IN)), withdrawals_share_of_posted=float(w @ d.rec_withdraw_usd / (w @ IN)),
    destroyed_musd=ci(lambda x: x @ D / 1e6, w, W), destroyed_ub_musd=ci(lambda x: x @ Dub / 1e6, w, W),
    destroyed_unweighted_musd=float(D.sum() / 1e6),
    destroyed_share_of_posted=ci(lambda x: x @ D / (x @ IN), w, W),
    destroyed_on_liquidated_legs_share=ci(lambda x: x @ d.liq_leg_destroyed.to_numpy() / (x @ D), w, W),
    declared_loss_musd=ci(lambda x: x @ LOSS / 1e6, w, W),
    destroyed_over_declared_loss=ci(lambda x: (x @ D) / (x @ LOSS), w, W),
    episode_destroyed_share_mean=ci(lambda x: np.average(d.share, weights=x), w, W),
    episode_destroyed_share_median=weighted_quantile(d.share.to_numpy(), w, .5),
    episode_destroyed_share_p90=weighted_quantile(d.share.to_numpy(), w, .9),
    episodes_any_destroyed=float(np.average(d.rec_destroyed > 0.01, weights=w)),
    episodes_half_destroyed=float(np.average(d.share >= 0.5, weights=w)),
    capital_over_first_collateral_median=float(np.nanmedian(d.capital / d.first_coll)),
    capital_over_posted_median=float(np.nanmedian(d.capital / d.rec_in_usd)),
    capital_over_K_median=float(np.nanmedian(d.capital / d.K_records)),
)
s1['liquidated'] = float(np.average(d.liq, weights=w))
s1['reached'] = float(np.average(d.reached, weights=w))
# accounting agreement: frictionless engine (Binance prices, 5 bp fees, Binance funding) against the chain ledger
diff = (d.engine_pnl - d.record_net).abs() / d.rec_in_usd
s1['engine_vs_record'] = dict(pearson=float(np.corrcoef(d.engine_pnl, d.record_net)[0, 1]),
                              spearman=wspearman(d.engine_pnl, d.record_net, w),
                              median_abs_diff_over_posted=float(np.nanmedian(diff)),
                              share_within_5pct_of_posted=float(np.average(diff <= 0.05, weights=w)),
                              engine_total_musd=float(w @ d.engine_pnl / 1e6), record_total_musd=float(w @ d.record_net / 1e6))
s1['spearman_share_vs_declared_dd'] = ci(lambda x: wspearman(d.share, d.max_drawdown, x), w, W)
s1['spearman_destroyed_vs_declared_loss'] = ci(lambda x: wspearman(D, LOSS, x), w, W)
liqmask = d.liq.to_numpy()
s1['spearman_share_vs_dd_liquidated_eps'] = wspearman(d.share[liqmask], d.max_drawdown[liqmask], w[liqmask])
top = d.share >= weighted_quantile(d.share.to_numpy(), w, .9)
s1['top_decile_share_reach_rate'] = float(np.average(d.reached[top], weights=w[top]))
R['step1'] = s1

group = np.select([d.liq & d.reached, d.liq & ~d.reached, ~d.liq & d.reached], ['liquidated and reached', 'liquidated, never reached',
                  'reached, no liquidation'], 'neither')
md.append('\n## Step 1: collateral destroyed by declared-line status\n')
md.append('| Group | Episodes [95% CI] | Share of collateral destroyed [95% CI] | Share of liquidated collateral | Mean share of own posted collateral destroyed | Declared max drawdown: mean / median |\n|---|---|---|---|---|---|')
groups = {}
for gname in ('liquidated, never reached', 'liquidated and reached', 'reached, no liquidation', 'neither'):
    m = (group == gname).astype(float)
    ep = ci(lambda x: x @ m / x.sum(), w, W)
    sh = ci(lambda x: (x * m) @ D / (x @ D), w, W)
    lc = float((w * m) @ d.rec_liq_coll / (w @ d.rec_liq_coll))
    mk = m.astype(bool)
    ms = float(np.average(d.share[mk], weights=w[mk]))
    mdd, meddd = float(np.average(d.max_drawdown[mk], weights=w[mk])), weighted_quantile(d.max_drawdown.to_numpy()[mk], w[mk], .5)
    groups[gname] = dict(episodes=ep, destroyed_share=sh, liquidated_collateral_share=lc, mean_destroyed_share=ms,
                         declared_dd_mean=mdd, declared_dd_median=meddd,
                         destroyed_share_quantiles={q: weighted_quantile(d.share.to_numpy()[mk], w[mk], q) for q in (.25, .5, .75)})
    md.append(f'| {gname} | {fmt_ci(*ep)} | {fmt_ci(*sh)} | {lc:.1%} | {ms:.1%} | {mdd:.1%} / {meddd:.1%} |')
R['step1_groups'] = groups

# ---------- step 2 ----------
L = legs[~legs.carry_in].copy()
lw, LW = wmat(L)
L['w'] = lw
liq = L.liquidated.to_numpy()
tl = (L.t_liq // 60000) * 60000
variants = ['venue_hl', 'venue_open', 'm05_hl', 'm05_open', 'm10_hl', 'm10_open', 'm05_nocost_hl', 'm05_nocost_open']
s2 = {}
md.append('\n## Step 2: recorded liquidations reproduced by the re-simulation\n')
md.append('| Variant | Price | Within 5 min | Within 60 min [95% CI] | Simulated >60 min early | >60 min late or never | V1 within 60 | V2 within 60 | Unweighted within 60 | False liquidations (share of other legs) | False / recorded | Precision |\n|---|---|---|---|---|---|---|---|---|---|---|---|')
for v in variants:
    diffm = ((L[f'sim_{v}'] - tl) / 60000).to_numpy()
    lm = liq.astype(float)
    within5 = (np.abs(diffm) <= 5) & liq
    within60 = (np.abs(diffm) <= 60) & liq
    early = (diffm < -60) & liq
    late = ((diffm > 60) | np.isnan(diffm)) & liq
    f = ~liq & L[f'sim_{v}'].notna().to_numpy()
    r = lambda mask: (lambda x: x @ mask / (x @ lm))
    row = dict(within5=float(lw @ within5 / (lw @ lm)), within60=ci(r(within60.astype(float)), lw, LW),
               early=float(lw @ early / (lw @ lm)), late=float(lw @ late / (lw @ lm)),
               unweighted_within5=float(within5.sum() / liq.sum()), unweighted_within60=float(within60.sum() / liq.sum()),
               false_share=float(lw @ f / (lw @ (~liq))), false_over_recorded=float(lw @ f / (lw @ lm)),
               false_unweighted=int(f.sum()), precision=float(lw @ within60 / (lw @ (within60 | early | f))))
    for p in ('v1', 'v2'):
        pm = (L.protocol == p).to_numpy()
        row[f'{p}_within5'] = float(lw @ (within5 & pm) / (lw @ (liq & pm)))
        row[f'{p}_within60'] = float(lw @ (within60 & pm) / (lw @ (liq & pm)))
        row[f'{p}_liquidations'] = int((liq & pm).sum())
    if f'oracle_{v}' in L:
        od = ((L[f'oracle_{v}'] - tl) / 60000).to_numpy()
        row['oracle_within5'] = float(lw @ ((np.abs(od) <= 5) & liq) / (lw @ lm))
        row['oracle_within60'] = float(lw @ ((np.abs(od) <= 60) & liq) / (lw @ lm))
    tf = (L.t_final // 60000) * 60000
    fd = ((L[f'sim_{v}'] - tf) / 60000).to_numpy()
    row['false_within5_of_final_close'] = float(lw @ (f & (np.abs(fd) <= 5)) / max(lw @ f, 1e-12))
    row['false_final_order_types'] = {str(k): int(n) for k, n in L.loc[f, 'final_order'].fillna(-1).astype(int).value_counts().items()}
    s2[v] = row
    name, price = v.rsplit('_', 1)
    md.append(f"| {name} | {price} | {row['within5']:.1%} | {fmt_ci(*row['within60'])} | {row['early']:.1%} | {row['late']:.1%} | "
              f"{row['v1_within60']:.1%} | {row['v2_within60']:.1%} | {row['unweighted_within60']:.1%} | {row['false_share']:.2%} | "
              f"{row['false_over_recorded']:.2f} | {row['precision']:.1%} |")
R['step2'] = s2
R['step2_counts'] = dict(legs=int(len(L)), liquidated_legs=int(liq.sum()), v1_liquidated=int((liq & (L.protocol == 'v1')).sum()),
                         v2_liquidated=int((liq & (L.protocol == 'v2')).sum()), unsimulable=int((~L.simulable).sum()))
# GMX's own numbers at the liquidation: remaining collateral after PnL, impact and charges, per $ of size
lq = L[liq]
rem = (lq.liq_remaining / lq.liq_size)
R['step2_remaining_over_size'] = {p: {str(q): float(rem[lq.protocol == p].quantile(q)) for q in (.05, .1, .25, .5, .75, .9, .95)}
                                  for p in ('v1', 'v2')}
# missing top-ups
prim = 'venue_hl'
diffp = ((L[f'sim_{prim}'] - tl) / 60000).to_numpy()
gap_pos = (L.gap_before_liq > 0).to_numpy()
any_top = (L.topups > 0).to_numpy()
w60 = (np.abs(diffp) <= 60)
top = dict(
    legs_with_topup=float(lw @ any_top / lw.sum()), liquidated_legs_with_topup=float(lw @ (any_top & liq) / (lw @ liq)),
    liquidated_legs_topup_before_liq=float(lw @ (gap_pos & liq) / (lw @ liq)),
    topup_usd_share_of_posted=float(lw @ L.topup_usd / (lw @ L.in_usd)),
    within60_with_topup_before_liq=float(lw @ (w60 & liq & gap_pos) / max(lw @ (liq & gap_pos), 1e-12)),
    within60_without=float(lw @ (w60 & liq & ~gap_pos) / (lw @ (liq & ~gap_pos))),
    within60_any_topup=float(lw @ (w60 & liq & any_top) / max(lw @ (liq & any_top), 1e-12)),
    within60_no_topup=float(lw @ (w60 & liq & ~any_top) / (lw @ (liq & ~any_top))),
    recorded_later_than_sim_5=float(lw @ ((diffp < -5) & liq) / (lw @ liq)),
    recorded_later_than_sim_60=float(lw @ ((diffp < -60) & liq) / (lw @ liq)),
    of_which_topup_before_liq=float(lw @ ((diffp < -60) & liq & gap_pos) / max(lw @ ((diffp < -60) & liq), 1e-12)),
    of_which_in_last_segment=float(lw @ ((diffp < -60) & liq & L[f'simlast_{prim}'].fillna(False).to_numpy().astype(bool)) /
                                   max(lw @ ((diffp < -60) & liq), 1e-12)),
    oracle_gain_within60=s2[prim]['oracle_within60'] - s2[prim]['within60'][0],
)
# error by the time between the leg's last record before the liquidation and the liquidation
rec = read('records-*.parquet')[['account', 'episode', 'leg_id', 'item', 't_src', 'kind']].sort_values(['account', 'episode', 'item'])
rec['prev_t'] = rec.groupby(['account', 'episode', 'leg_id']).t_src.shift()
held = rec[rec.kind == 'source_liquidation'].set_index(['account', 'episode', 'leg_id']).prev_t
L['held_min'] = ((L.t_liq - L.set_index(['account', 'episode', 'leg_id']).index.map(held).to_numpy()) / 60000).to_numpy()
bins = pd.cut(L.held_min, [-1, 60, 24 * 60, 7 * 24 * 60, np.inf], labels=['<1h', '1h-1d', '1d-7d', '>7d'])
by_hold = {}
for b_ in bins.cat.categories:
    m = (bins == b_).to_numpy() & liq
    if m.any():
        by_hold[str(b_)] = dict(liquidations=int(m.sum()), share=float(lw @ m / (lw @ liq)),
                                within60=float(lw @ (w60 & m) / (lw @ m)), early=float(lw @ ((diffp < -60) & m) / (lw @ m)))
top['by_time_since_last_record'] = by_hold
R['step2_topups'] = top
md.append(f"\nPrimary variant (declared before results were read): venue, minute extreme. Gate for step 3: within 60 min >= 70% -> "
          f"{'PASSED' if s2[prim]['within60'][0] >= 0.70 else 'FAILED'} ({s2[prim]['within60'][0]:.1%}).")

# ---------- step 3 ----------
L3 = legs[legs.liquidated & ~legs.carry_in][['account', 'episode', 't_liq', 'liq_pre_coll']]
arm_names = ['stop', 'stop_nf', 'coll_25', 'coll_50', 'coll_75', 'both_25', 'both_50', 'both_75']
base_w, base_W = w, W
dd_static = d.set_index(['account', 'episode'])
liq_n = d.liquidations.to_numpy().astype(float)
liq_c = d.rec_liq_coll.to_numpy()
out3 = {}
LABEL = dict(stop='declared stop (shared engine)', stop_nf='declared stop (frictionless)', coll_25='collateral stop, phi = 25%',
             coll_50='collateral stop, phi = 50%', coll_75='collateral stop, phi = 75%',
             both_25='declared or collateral 25%', both_50='declared or collateral 50%', both_75='declared or collateral 75%')
md.append('\n## Step 3: arms (collateral destroyed, real liquidations avoided, orders cut)\n')
md.append('| Arm | Collateral destroyed $M [95% CI] | % of as traded [95% CI] | Recorded liquidations avoided [95% CI] | Liquidated collateral avoided | Orders cut [95% CI] | Episodes stopped | Declared line reached | Declared p99 drawdown |\n|---|---|---|---|---|---|---|---|---|')
md.append(f"| as traded (records) | {fmt_ci(*s1['destroyed_musd'], f='{:.1f}')} | 100% | 0% | 0% | 0% | 0% | {s1['reached']:.1%} | {R['sanity_as_traded']['p99']:.1%} |")
for arm in arm_names:
    g = arms[arms.arm == arm].set_index(['account', 'episode']).loc[pd.MultiIndex.from_frame(d[['account', 'episode']])].reset_index()
    stop_ms = g.stopped_ms
    av = L3.merge(g[['account', 'episode', 'stopped_ms']], on=['account', 'episode'])
    av['avoided'] = av.stopped_ms.notna() & (av.stopped_ms <= (av.t_liq // 60000) * 60000)
    per = av.groupby(['account', 'episode']).agg(avoided=('avoided', 'sum'),
                                                   coll=('liq_pre_coll', lambda s: float(s[av.loc[s.index, 'avoided']].sum())))
    per = per.reindex(pd.MultiIndex.from_frame(d[['account', 'episode']])).fillna(0.0)
    A_n, A_c = per.avoided.to_numpy(), per.coll.to_numpy()
    Dg = g.destroyed.to_numpy()
    cut, inc = g.cut_orders.to_numpy(), g.increase_orders.to_numpy()
    row = dict(destroyed_musd=ci(lambda x: x @ Dg / 1e6, w, W), destroyed_vs_as_traded=ci(lambda x: (x @ Dg) / (x @ D), w, W),
               liquidations_avoided=ci(lambda x: (x @ A_n) / (x @ liq_n), w, W),
               liquidated_collateral_avoided=float((w @ A_c) / (w @ liq_c)),
               engine_liquidations_not_applied=float(1 - (w @ g.liq_applied.to_numpy()) / (w @ liq_n)),
               orders_cut=ci(lambda x: (x @ cut) / (x @ inc), w, W), stopped=float(np.average(stop_ms.notna(), weights=w)),
               reached=float(np.average(g.reached, weights=w)), p99=weighted_quantile(g.max_drawdown.to_numpy(), w, .99),
               destroyed_share_mean=float(np.average((Dg / np.where(IN > 0, IN, 1)), weights=w)),
               destroyed_in_never_reached=float((w * ~d.reached.to_numpy()) @ Dg / (w @ Dg)))
    out3[arm] = row
    out3[arm]['_D'] = Dg; out3[arm]['_A'] = A_n; out3[arm]['_cut'] = cut; out3[arm]['_inc'] = inc
    label = LABEL[arm]
    md.append(f"| {label} | {fmt_ci(*row['destroyed_musd'], f='{:.1f}')} | {fmt_ci(*row['destroyed_vs_as_traded'])} | "
              f"{fmt_ci(*row['liquidations_avoided'])} | {row['liquidated_collateral_avoided']:.1%} | {fmt_ci(*row['orders_cut'])} | "
              f"{row['stopped']:.1%} | {row['reached']:.1%} | {row['p99']:.1%} |")
# paired differences against the declared stop (frictionless, the same engine as the collateral arms)
md.append('\n### Paired differences against the declared stop (frictionless engine)\n')
md.append('| Arm | Destroyed, change in % of as traded [95% CI] | Liquidations avoided, change [95% CI] | Orders cut, change [95% CI] |\n|---|---|---|---|')
b = out3['stop_nf']
for arm in ('coll_25', 'coll_50', 'coll_75', 'both_25', 'both_50', 'both_75'):
    a = out3[arm]
    dD = ci(lambda x: (x @ a['_D'] - x @ b['_D']) / (x @ D), w, W)
    dA = ci(lambda x: (x @ a['_A'] - x @ b['_A']) / (x @ liq_n), w, W)
    dC = ci(lambda x: (x @ a['_cut']) / (x @ a['_inc']) - (x @ b['_cut']) / (x @ b['_inc']), w, W)
    out3[arm]['vs_declared'] = dict(destroyed=dD, liquidations_avoided=dA, orders_cut=dC)
    md.append(f'| {arm} | {fmt_ci(*dD)} | {fmt_ci(*dA)} | {fmt_ci(*dC)} |')
# per-episode harm (each episode's own share of posted collateral destroyed; not dominated by large accounts)
md.append('\n### Harm per episode, and where the remaining harm sits\n')
md.append('| Arm | Mean share of own posted collateral destroyed [95% CI] | Episodes losing >= 50% of posted collateral | Remaining destroyed USD in episodes that never reach the declared line (as traded) |\n|---|---|---|---|')
half_at = (D >= 0.5 * IN) & (IN > 0)
md.append(f"| as traded (records) | {fmt_ci(*s1['episode_destroyed_share_mean'])} | {np.average(half_at, weights=w):.1%} | "
          f"{(w * ~d.reached.to_numpy()) @ D / (w @ D):.1%} |")
share_of = lambda Dg: np.where(IN > 0, Dg / np.where(IN > 0, IN, 1), 0.0)
for arm in arm_names:
    a = out3[arm]
    sh = share_of(a['_D'])
    m_ci = ci(lambda x: np.average(sh, weights=x), w, W)
    a['destroyed_share_mean'] = m_ci
    a['episodes_half_destroyed'] = float(np.average((a['_D'] >= 0.5 * IN) & (IN > 0), weights=w))
    md.append(f"| {LABEL[arm]} | {fmt_ci(*m_ci)} | {a['episodes_half_destroyed']:.1%} | {a['destroyed_in_never_reached']:.1%} |")
# where the declared line sits in the trader's own collateral: phi_eff = 0.1 x declared capital / committed collateral
phi_eff = 0.1 * d.capital.to_numpy() / np.where(d.K_records > 0, d.K_records, np.nan)
tiers = pd.cut(pd.Series(phi_eff), [0, 0.25, 0.5, 1.0, np.inf], labels=['<= 25%', '25-50%', '50-100%', '> 100%'])
md.append('\n### By where the declared 10% line sits in the trader\'s own committed collateral (phi_eff = 0.1 x declared capital / K)\n')
md.append('| phi_eff | Episodes | Share of as-traded destroyed USD | Episodes with a liquidation | Destroyed, % of tier as traded: declared stop / coll 50% / declared or coll 50% | Liquidations avoided: declared stop / coll 50% / declared or coll 50% | Orders cut: declared stop / coll 50% |\n|---|---|---|---|---|---|---|')
tier_rows = {}
for t in tiers.cat.categories:
    m = (tiers == t).to_numpy()
    if not m.any():
        continue
    wm = w * m
    dpct = [float(wm @ out3[a]['_D'] / (wm @ D)) for a in ('stop_nf', 'coll_50', 'both_50')]
    apct = [float(wm @ out3[a]['_A'] / max(wm @ liq_n, 1e-12)) for a in ('stop_nf', 'coll_50', 'both_50')]
    cpct = [float(wm @ out3[a]['_cut'] / (wm @ out3[a]['_inc'])) for a in ('stop_nf', 'coll_50')]
    tier_rows[str(t)] = dict(episodes=float(wm.sum() / w.sum()), destroyed_share=float(wm @ D / (w @ D)),
                             liquidated=float(np.average(d.liq.to_numpy()[m], weights=w[m])), destroyed_pct=dpct,
                             liquidations_avoided=apct, orders_cut=cpct)
    md.append(f"| {t} | {wm.sum() / w.sum():.1%} | {wm @ D / (w @ D):.1%} | {np.average(d.liq.to_numpy()[m], weights=w[m]):.1%} | "
              f"{dpct[0]:.0%} / {dpct[1]:.0%} / {dpct[2]:.0%} | {apct[0]:.0%} / {apct[1]:.0%} / {apct[2]:.0%} | {cpct[0]:.0%} / {cpct[1]:.0%} |")
R['step3_tiers'] = tier_rows
R['phi_eff_quantiles'] = {str(q): float(np.nanquantile(phi_eff, q)) for q in (.1, .25, .5, .75, .9)}
for arm in out3:
    for k in [k for k in out3[arm] if k.startswith('_')]:
        del out3[arm][k]
R['step3'] = out3

open(f'{OUT}/tables_rerun.md', 'w').write('\n'.join(md) + '\n')
json.dump(R, open(f'{OUT}/results_rerun.json', 'w'), indent=1, default=float)
print('\n'.join(md))
print(json.dumps({k: R[k] for k in ('step1', 'step2_topups', 'step2_remaining_over_size', 'step2_counts')}, indent=1, default=float))
