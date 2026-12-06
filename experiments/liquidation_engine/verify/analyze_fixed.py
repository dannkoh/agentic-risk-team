"""VERIFIER'S COPY of analyze.py: identical except WORK -> verify/work/fixed_AB and outputs -> verify/*_fixed.*.

Tables for results.md: validation of the simulated-liquidation engine, every arm with intervals, the frontier,
paired differences against R0, the entry-sizing versus later-action split, and the sensitivities.

Weights: each episode w = min(1, 10 / the trader's development episodes); legs carry their episode's weight. 95%
intervals: 200 bootstrap draws resampling whole traders (seed 0), paired across arms. Writes tables.md, results.json
and paper.json. python -B analyze.py"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import pickle

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the engine folder (this copy lives in verify/)
WORK = f'{HERE}/verify/work/fixed_AB'   # verifier: the fixed engine's outputs
RC = REPO_ROOT + '/experiments/real_collateral/work'
DRAWS, SEED = 200, 0
COLS = ['account', 'episode', 'arm', 'seed', 'destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'destroyed_on_liquidated',
        'liq_events', 'liq_coll', 'liq_size', 'policy_closes', 'policy_trims', 'leg_stops', 'increase_orders', 'cut_orders',
        'cut_notional', 'increase_notional', 'monitor_cut', 'exposure', 'stopped_ms', 'first_breach_ms', 'max_drawdown',
        'final_equity', 'capital', 'untracked', 'recorded_liquidations_applied']
read = lambda pat, cols=None: pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(pat))], ignore_index=True)

static = read(f'{RC}/static-*.parquet').sort_values(['account', 'episode']).reset_index(drop=True)
accounts, code = np.unique(static.account, return_inverse=True)
static['w'] = np.minimum(1.0, 10 / np.bincount(code)[code])
if os.environ.get('PARTIAL'):   # debugging on the shards replayed so far: keep the full-sample weights, bootstrap over the present traders
    done = pd.concat([pd.read_parquet(p, columns=['account', 'episode']) for p in sorted(glob.glob(f'{WORK}/arms_main-*.parquet'))]).drop_duplicates()
    static = static.merge(done, on=['account', 'episode']).reset_index(drop=True)
    accounts, code = np.unique(static.account, return_inverse=True)
static['code'] = code
rng = np.random.default_rng(SEED)
counts = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
pos = pd.Series(np.arange(len(static)), index=pd.MultiIndex.from_frame(static[['account', 'episode']]))
w = static.w.to_numpy()
W = counts[:, static.code.to_numpy()] * w


def aligned(frame):
    """Rows of frame in static's episode order (one row per episode required)."""
    i = pos.loc[pd.MultiIndex.from_frame(frame[['account', 'episode']])].to_numpy()
    out = frame.iloc[np.argsort(i)].reset_index(drop=True)
    assert len(out) == len(static), (len(out), len(static))
    return out


def ci(stat, w_=None, W_=None):
    w_ = w if w_ is None else w_
    W_ = W if W_ is None else W_
    draws = np.array([stat(row) for row in W_])
    return float(stat(w_)), [float(np.nanpercentile(draws, 2.5)), float(np.nanpercentile(draws, 97.5))]


def wq(values, weights, q):
    o = np.argsort(values)
    c = np.cumsum(weights[o]) / weights.sum()
    return float(values[o][min(np.searchsorted(c, q), len(values) - 1)])


fmt = lambda v, c, f='{:.1%}': f'{f.format(v)} [{f.format(c[0])}, {f.format(c[1])}]'
R, md = {}, []

# ---------- load arms ----------
main = read(f'{WORK}/arms_main-*.parquet', COLS)
chance_files = glob.glob(f'{WORK}/arms_chance-*.parquet')
chance = read(f'{WORK}/arms_chance-*.parquet', COLS) if chance_files else None
open_files = glob.glob(f'{WORK}/arms_open-*.parquet')
opens = read(f'{WORK}/arms_open-*.parquet', COLS) if open_files else None
arms = {arm: aligned(g.drop(columns=['arm'])) for arm, g in main.groupby('arm', sort=False)}
arms['R0r_recorded']['liq_events'] = arms['R0r_recorded']['recorded_liquidations_applied']   # its liquidations are the recorded ones
if chance is not None:
    num = [c for c in COLS if c not in ('account', 'episode', 'arm', 'seed')]
    per = chance.groupby(['account', 'episode'], sort=False)[num].mean().reset_index()
    arms['R6_chance'] = aligned(per)
    R['chance_seeds'] = int(chance.seed.nunique())
    if os.path.exists(f'{WORK}/chance_match.pkl'):
        cm = pickle.load(open(f'{WORK}/chance_match.pkl', 'rb'))
        R['chance_match'] = dict(rate=float(cm['rate']), fractions={str(v): float(p) for v, p in zip(cm['values'], cm['probabilities'])}, n=int(cm['n']))
R0 = arms['R0_as_traded']
D0, L0, E0, N0 = R0.destroyed.to_numpy(), R0.liq_events.to_numpy(), R0.exposure.to_numpy(), R0.increase_notional.to_numpy()
INC0 = R0.increase_orders.to_numpy()
LIQ_REC = static.liquidations.to_numpy().astype(float)
REC_D, REC_IN = static.rec_destroyed.to_numpy(), static.rec_in_usd.to_numpy()

# ---------- A. validation ----------
md.append('## A. Validation of the engine (as traded)\n')
r0r = arms['R0r_recorded']
diff = r0r.destroyed.to_numpy() - REC_D
val = dict(
    episodes=int(len(static)), traders=int(static.account.nunique()),
    ledger_destroyed_musd=ci(lambda x: x @ REC_D / 1e6), ledger_posted_musd=ci(lambda x: x @ REC_IN / 1e6),
    r0r_destroyed_musd=ci(lambda x: x @ r0r.destroyed.to_numpy() / 1e6), r0r_posted_musd=float(w @ r0r.posted.to_numpy() / 1e6),
    r0r_episodes_differing_over_1usd=int((np.abs(diff) > 1).sum()), r0r_max_abs_episode_diff=float(np.abs(diff).max()),
    r0r_total_abs_diff_unweighted=float(np.abs(diff).sum()),
    r0_destroyed_musd=ci(lambda x: x @ D0 / 1e6), r0_destroyed_over_ledger=ci(lambda x: (x @ D0) / (x @ REC_D)),
    r0_destroyed_ub_musd=ci(lambda x: x @ R0.destroyed_ub.to_numpy() / 1e6),
    r0_posted_musd=float(w @ R0.posted.to_numpy() / 1e6),
    r0_liq_events_per_episode=ci(lambda x: (x @ L0) / x.sum()), recorded_liq_per_episode=float(w @ LIQ_REC / w.sum()),
    r0_episodes_with_liq=ci(lambda x: (x @ (L0 > 0)) / x.sum()), recorded_episodes_with_liq=float(w @ (LIQ_REC > 0) / w.sum()),
    r0_liq_events_over_recorded=float((w @ L0) / (w @ LIQ_REC)),
    r0_destroyed_on_liquidated_share=float((w @ R0.destroyed_on_liquidated.to_numpy()) / (w @ D0)),
    ledger_destroyed_on_liquidated_share=None, untracked_legs=int(R0.untracked.sum()),
    r0_ledger_net_musd=float(w @ R0.ledger_net.to_numpy() / 1e6), ledger_net_musd=float(w @ (static.rec_out_main - static.rec_in_usd).to_numpy() / 1e6),
)
md.append('| Check | Value |\n|---|---|')
md.append(f"| Record ledger, collateral destroyed (trader-capped) | {fmt(*val['ledger_destroyed_musd'], f='${:.3f}M')} of {fmt(*val['ledger_posted_musd'], f='${:.1f}M')} posted |")
md.append(f"| R0r: engine with recorded liquidations, no simulation | {fmt(*val['r0r_destroyed_musd'], f='${:.3f}M')}; {val['r0r_episodes_differing_over_1usd']} of {val['episodes']} episodes differ from the ledger by > $1 (max ${val['r0r_max_abs_episode_diff']:.0f}, total ${val['r0r_total_abs_diff_unweighted']:.0f} unweighted) |")
md.append(f"| R0: engine with simulated liquidations (venue rule, minute extreme) | **{fmt(*val['r0_destroyed_musd'], f='${:.3f}M')}** = {fmt(*val['r0_destroyed_over_ledger'], f='{:.1%}')} of the ledger; upper bound (V2 remainder lost) {fmt(*val['r0_destroyed_ub_musd'], f='${:.3f}M')} |")
md.append(f"| R0 liquidation events per episode | {fmt(*val['r0_liq_events_per_episode'], f='{:.4f}')} against {val['recorded_liq_per_episode']:.4f} recorded ({val['r0_liq_events_over_recorded']:.3f}x) |")
md.append(f"| R0 episodes with a liquidation | {fmt(*val['r0_episodes_with_liq'])} against {val['recorded_episodes_with_liq']:.1%} recorded |")
md.append(f"| Destroyed on legs the venue liquidated, share of destroyed | {val['r0_destroyed_on_liquidated_share']:.1%} (R0) |")
md.append(f"| Net cash result of the traders (ledger out - in) | R0 ${val['r0_ledger_net_musd']:.2f}M; chain ledger ${val['ledger_net_musd']:.2f}M |")

# leg by leg
legs_rc = read(f'{RC}/legs-*.parquet', ['account', 'episode', 'leg_id', 'carry_in', 'liquidated', 't_liq', 'sim_venue_hl', 'sim_venue_open', 'destroyed',
                                        'gap_before_liq', 'liq_remaining', 'liq_size', 'protocol', 'simulable'])
legs_rc = legs_rc[~legs_rc.carry_in & legs_rc.simulable].merge(static[['account', 'episode']], on=['account', 'episode'])
legs_me = read(f'{WORK}/legs_R0-*.parquet')
first = legs_me[legs_me.life == 0]
Lj = legs_rc.merge(first[['account', 'episode', 'leg_id', 't_liq', 'closed_by', 'win', 'wout', 'destroyed', 'coll_at_liq', 'size_at_liq', 'life']]
                   .rename(columns={'t_liq': 't_mine', 'destroyed': 'destroyed_me'}), on=['account', 'episode', 'leg_id'], how='left')
lw = w[pos.loc[pd.MultiIndex.from_frame(Lj[['account', 'episode']])].to_numpy()]
LWb = counts[:, static.code.to_numpy()[pos.loc[pd.MultiIndex.from_frame(Lj[['account', 'episode']])].to_numpy()]] * lw
liq = Lj.liquidated.to_numpy()
tl = ((Lj.t_liq // 60000) * 60000).to_numpy()
rep = {}
for label, col in (('engine (this experiment)', 't_mine'), ('legs.simulate venue_hl', 'sim_venue_hl')):
    dm = ((Lj[col] - tl) / 60000).to_numpy()
    w5, w60 = (np.abs(dm) <= 5) & liq, (np.abs(dm) <= 60) & liq
    early, late = (dm < -60) & liq, ((dm > 60) | np.isnan(dm)) & liq
    f = ~liq & Lj[col].notna().to_numpy()
    rep[label] = dict(within5=float(lw @ w5 / (lw @ liq)), within60=ci(lambda x: (x @ w60) / (x @ liq), lw, LWb), early=float(lw @ early / (lw @ liq)),
                      late_or_never=float(lw @ late / (lw @ liq)), false_share=float(lw @ f / (lw @ ~liq)), false_per_recorded=float(lw @ f / (lw @ liq)),
                      precision=float(lw @ w60 / (lw @ (w60 | early | f))), unweighted_within60=float(w60.sum() / liq.sum()),
                      v1_within60=float(lw @ (w60 & (Lj.protocol == 'v1').to_numpy()) / (lw @ (liq & (Lj.protocol == 'v1').to_numpy()))),
                      v2_within60=float(lw @ (w60 & (Lj.protocol == 'v2').to_numpy()) / (lw @ (liq & (Lj.protocol == 'v2').to_numpy()))))
both = Lj.t_mine.notna() & Lj.sim_venue_hl.notna()
agree = dict(both_fire=int(both.sum()), same_minute=int((((Lj.t_mine - Lj.sim_venue_hl).abs() <= 60000) & both).sum()),
             only_simulate=int((Lj.sim_venue_hl.notna() & Lj.t_mine.isna()).sum()), only_engine=int((Lj.t_mine.notna() & Lj.sim_venue_hl.isna()).sum()),
             legs=int(len(Lj)), lifetimes=int(len(legs_me)), reopened_lifetimes=int((legs_me.life > 0).sum()))
R['validation'] = dict(val, reproduction=rep, agreement=agree)
md.append('\nLeg by leg against `legs.simulate` (venue rule, minute extreme), trader-capped shares of recorded liquidations:\n')
md.append('| Simulation | Within 5 min | Within 60 min [95% CI] | > 60 min early | > 60 min late or never | False (share of other legs) | Precision | V1 / V2 within 60 |\n|---|---|---|---|---|---|---|---|')
for label, r_ in rep.items():
    md.append(f"| {label} | {r_['within5']:.1%} | {fmt(*r_['within60'])} | {r_['early']:.1%} | {r_['late_or_never']:.1%} | {r_['false_share']:.2%} | {r_['precision']:.1%} | {r_['v1_within60']:.1%} / {r_['v2_within60']:.1%} |")
md.append(f"\nFiring minutes: both fire on {agree['both_fire']:,} legs, the same minute on {agree['same_minute']:,}; `legs.simulate` only {agree['only_simulate']}, engine only "
          f"{agree['only_engine']} ({agree['legs']:,} legs; the engine opened {agree['reopened_lifetimes']} second lifetimes where a recorded add followed an early simulated liquidation).")
# decomposition of R0 - ledger by leg category
dm = ((Lj.t_mine - tl) / 60000).to_numpy()
cat = np.select([liq & (np.abs(dm) <= 60), liq & (dm < -60), liq & ((dm > 60) | np.isnan(dm)), ~liq & Lj.t_mine.notna().to_numpy()],
                ['reproduced (within 60 min)', 'simulated > 60 min early', 'simulated > 60 min late or never', 'false liquidation'], 'no liquidation either way')
dec = {}
md.append('\nWhy R0 differs from the ledger, by leg (trader-capped $M; legs of the first lifetime; a second lifetime after an early simulated liquidation is in "other"):\n')
md.append('| Legs | Count | Ledger destroyed | Engine destroyed | Difference | Note |\n|---|---|---|---|---|---|')
note = {'reproduced (within 60 min)': 'engine returns min(remaining at the open, 0.5% x S) at the liquidation; the record returned 0.46% of S at the median',
        'simulated > 60 min early': 'top-ups revealed at the skipped liquidation record are not posted (their USD is in the next column)',
        'simulated > 60 min late or never': 'the leg survives longer and is valued when it closes or at the end',
        'false liquidation': 'legs closed by the trader near the liquidation price in the record, liquidated by the rule here',
        'no liquidation either way': 'identical flows'}
for c_ in ['reproduced (within 60 min)', 'simulated > 60 min early', 'simulated > 60 min late or never', 'false liquidation', 'no liquidation either way']:
    m = cat == c_
    led, eng = float((lw * m) @ Lj.destroyed.fillna(0).to_numpy() / 1e6), float((lw * m) @ Lj.destroyed_me.fillna(0).to_numpy() / 1e6)
    top = float((lw * m) @ Lj.gap_before_liq.fillna(0).clip(lower=0).to_numpy() / 1e6)
    dec[c_] = dict(legs=int(m.sum()), ledger_musd=led, engine_musd=eng, diff_musd=eng - led, topup_at_liq_musd=top)
    extra = f"; top-ups revealed at the liquidation record ${top:.3f}M" if c_ == 'simulated > 60 min early' else ''
    md.append(f"| {c_} | {m.sum():,} | ${led:.3f}M | ${eng:.3f}M | ${eng - led:+.3f}M | {note[c_]}{extra} |")
second = legs_me[legs_me.life > 0]
sw = w[pos.loc[pd.MultiIndex.from_frame(second[['account', 'episode']])].to_numpy()] if len(second) else np.zeros(0)
dec['second lifetimes'] = dict(legs=int(len(second)), engine_musd=float(sw @ second.destroyed.to_numpy() / 1e6) if len(second) else 0.0)
md.append(f"| second lifetimes (re-opened after an early simulated liquidation) | {len(second):,} | - | ${dec['second lifetimes']['engine_musd']:.3f}M | ${dec['second lifetimes']['engine_musd']:+.3f}M | the trader's later add re-opens the position |")
rem_rec = Lj.loc[liq & (Lj.protocol == 'v2'), 'liq_remaining'] / Lj.loc[liq & (Lj.protocol == 'v2'), 'liq_size']
R['validation']['decomposition'] = dec
R['validation']['recorded_v2_remainder_over_size_median'] = float(rem_rec.median())

# ---------- B. arms ----------
LABEL = {
    'R0_as_traded': 'R0 as traded (simulated liquidations)', 'R0r_recorded': 'R0r as traded, recorded liquidations (the ledger)',
    'R1_leg_f50': 'R1 leg stop: close at 50% of its collateral', 'R1_leg_f25': 'R1 leg stop: close at 25% of its collateral',
    'R1_acct_phi25': 'R1 account stop and lock: lost 25% of committed K', 'R1_acct_phi50': 'R1 account stop and lock: lost 50% of committed K',
    'R2_leg_N5': 'R2 leg cap S <= 5 x collateral', 'R2_leg_N10': 'R2 leg cap S <= 10 x collateral', 'R2_leg_N20': 'R2 leg cap S <= 20 x collateral',
    'R2_leg_N50': 'R2 leg cap S <= 50 x collateral', 'R2_acct_N5': 'R2 account cap, total S <= 5 x collateral', 'R2_acct_N10': 'R2 account cap 10x',
    'R2_acct_N20': 'R2 account cap 20x', 'R2_acct_N50': 'R2 account cap 50x',
    'R3_g75': 'R3 no adds when remaining / collateral < 75%', 'R3_g50': 'R3 no adds when remaining / collateral < 50%',
    'R3_loss25': 'R3 no adds when unrealised loss > 25% of collateral',
    'R4_m2_15': 'R4 distance monitor: remaining / S >= 2%, every 15 min', 'R4_m2_120': 'R4 remaining / S >= 2%, every 120 min',
    'R4_m5_15': 'R4 remaining / S >= 5%, every 15 min', 'R4_m5_120': 'R4 remaining / S >= 5%, every 120 min',
    'R5_first_book': 'R5 first book: only the first decision minute', 'R6_chance': 'R6 chance cuts matched to R2 10x',
    'R7a_N10_g50_f50': 'R7a: cap 10x + no adds < 50% + leg stop 50%', 'R7b_N20_m5_15': 'R7b: cap 20x + distance 5% every 15 min',
    'R8_declared_stop': 'R8 declared 10% stop with lock (old mandate)', 'R8_declared_stop_cppi1': 'R8 declared stop + CPPI monitor gamma = 1%',
    'R2_leg_N5_scaled': 'R2 leg cap 5x, collateral scaled with admitted size', 'R2_leg_N10_scaled': 'R2 leg cap 10x, scaled',
    'R2_leg_N20_scaled': 'R2 leg cap 20x, scaled', 'R2_leg_N50_scaled': 'R2 leg cap 50x, scaled', 'R7a_N10_g50_f50_scaled': 'R7a, scaled',
    'R7b_N20_m5_15_scaled': 'R7b, scaled'}
ORDER = ['R0_as_traded', 'R0r_recorded', 'R1_leg_f50', 'R1_leg_f25', 'R1_acct_phi25', 'R1_acct_phi50', 'R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20',
         'R2_leg_N50', 'R2_acct_N5', 'R2_acct_N10', 'R2_acct_N20', 'R2_acct_N50', 'R3_g75', 'R3_g50', 'R3_loss25', 'R4_m2_15', 'R4_m2_120',
         'R4_m5_15', 'R4_m5_120', 'R5_first_book', 'R6_chance', 'R7a_N10_g50_f50', 'R7b_N20_m5_15', 'R8_declared_stop', 'R8_declared_stop_cppi1']
BRACKET = ['R2_leg_N5_scaled', 'R2_leg_N10_scaled', 'R2_leg_N20_scaled', 'R2_leg_N50_scaled', 'R7a_N10_g50_f50_scaled', 'R7b_N20_m5_15_scaled']


def measures(a, base=R0, w_=w, W_=W):
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    Db, Lb, Eb, Nb, Ib = base.destroyed.to_numpy(), base.liq_events.to_numpy(), base.exposure.to_numpy(), base.increase_notional.to_numpy(), base.increase_orders.to_numpy()
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    cut, inc, cutn = a.cut_orders.to_numpy(), a.increase_orders.to_numpy(), a.cut_notional.to_numpy()
    closes = (a.policy_closes.to_numpy() > 0) | a.stopped_ms.notna().to_numpy()
    net = a.ledger_net.to_numpy()
    out = dict(
        destroyed_musd=ci(lambda x: x @ D / 1e6, w_, W_), destroyed_pct=ci(lambda x: (x @ D) / (x @ Db), w_, W_),
        destroyed_ub_pct=float((w_ @ a.destroyed_ub.to_numpy()) / (w_ @ base.destroyed_ub.to_numpy())),
        liq_per_episode=ci(lambda x: (x @ Lq) / x.sum(), w_, W_), liq_avoided=ci(lambda x: 1 - (x @ Lq) / (x @ Lb), w_, W_),
        episodes_with_liq=ci(lambda x: (x @ (Lq > 0)) / x.sum(), w_, W_),
        half_lost=ci(lambda x: (x @ ((D >= 0.5 * P) & (P > 0))) / x.sum(), w_, W_),
        mean_share=ci(lambda x: (x @ share) / x.sum(), w_, W_),
        liq_coll_musd=float(w_ @ a.liq_coll.to_numpy() / 1e6), liq_coll_avoided=float(1 - (w_ @ a.liq_coll.to_numpy()) / (w_ @ base.liq_coll.to_numpy())),
        destroyed_on_liq_musd=float(w_ @ a.destroyed_on_liquidated.to_numpy() / 1e6),
        orders_cut=ci(lambda x: (x @ cut) / (x @ Ib), w_, W_), notional_clipped=ci(lambda x: (x @ cutn) / (x @ Nb), w_, W_),
        stopped=float((w_ @ a.stopped_ms.notna().to_numpy()) / w_.sum()), episodes_policy_closed=float((w_ @ closes) / w_.sum()),
        episodes_trimmed=float((w_ @ (a.policy_trims.to_numpy() > 0)) / w_.sum()),
        exposure_removed=ci(lambda x: 1 - (x @ a.exposure.to_numpy()) / (x @ Eb), w_, W_),
        net_musd=ci(lambda x: x @ net / 1e6, w_, W_), net_vs_base_musd=float(w_ @ (net - base.ledger_net.to_numpy()) / 1e6),
        reached=float((w_ @ a.first_breach_ms.notna().to_numpy()) / w_.sum()),
        p99_declared_dd=wq(a.max_drawdown.to_numpy(), w_, 0.99), posted_musd=float(w_ @ P / 1e6),
    )
    return out


res = {arm: measures(arms[arm]) for arm in ORDER + BRACKET if arm in arms}
R['arms'] = res
md.append('\n## B. Arms (development period, trader-capped; 95% trader bootstrap, 200 draws)\n')
md.append('Harm. Collateral destroyed in USD and as a share of R0; venue liquidation events per episode and share of episodes with one; '
          'episodes losing at least half of the collateral they posted; mean share of own posted collateral destroyed; net cash result (out - in) as the cost.\n')
md.append('| Arm | Destroyed $M [CI] | % of R0 [CI] | Liq. events / episode [CI] | Liq. avoided [CI] | Episodes with a liq. | Episodes losing >= 50% | Mean share destroyed [CI] | Net PnL $M [CI] |\n|---|---|---|---|---|---|---|---|---|')
for arm in ORDER:
    if arm not in res:
        continue
    r_ = res[arm]
    md.append(f"| {LABEL[arm]} | {fmt(*r_['destroyed_musd'], f='{:.1f}')} | {fmt(*r_['destroyed_pct'])} | {fmt(*r_['liq_per_episode'], f='{:.4f}')} | {fmt(*r_['liq_avoided'])} | "
              f"{r_['episodes_with_liq'][0]:.1%} | {r_['half_lost'][0]:.1%} | {fmt(*r_['mean_share'])} | {fmt(*r_['net_musd'], f='{:+.1f}')} |")
md.append('\nInterference, in separate parts (never summed): share of increase orders cut (refused or clipped); share of as-traded increase notional '
          'clipped or refused; episodes stopped by an account-level stop (lock); episodes in which the policy closed at least one leg (leg stop, trim to zero, '
          'or account stop); episodes with at least one trim; exposure (notional x minutes) removed.\n')
md.append('| Arm | Orders cut [CI] | Notional clipped [CI] | Episodes stopped (lock) | Episodes with a policy close | Episodes trimmed | Exposure removed [CI] | Declared line reached | Declared p99 drawdown |\n|---|---|---|---|---|---|---|---|---|')
for arm in ORDER:
    if arm not in res:
        continue
    r_ = res[arm]
    md.append(f"| {LABEL[arm]} | {fmt(*r_['orders_cut'])} | {fmt(*r_['notional_clipped'])} | {r_['stopped']:.1%} | {r_['episodes_policy_closed']:.1%} | {r_['episodes_trimmed']:.1%} | "
              f"{fmt(*r_['exposure_removed'])} | {r_['reached']:.1%} | {r_['p99_declared_dd']:.1%} |")

# ---------- C. frontier ----------
md.append('\n## C. Frontier, sorted by notional clipped\n')
md.append('| Arm | Notional clipped | Orders cut | Exposure removed | Destroyed, % of R0 | Liq. avoided | Episodes losing >= 50% | Net PnL vs R0 ($M) | Destroyed points saved per point of notional clipped | per point of exposure removed |\n|---|---|---|---|---|---|---|---|---|---|')
front = []
for arm in ORDER:
    if arm not in res or arm in ('R0_as_traded', 'R0r_recorded'):
        continue
    r_ = res[arm]
    nc_, er_ = r_['notional_clipped'][0], r_['exposure_removed'][0]
    saved = 1 - r_['destroyed_pct'][0]
    front.append(dict(arm=arm, label=LABEL[arm], notional_clipped=nc_, orders_cut=r_['orders_cut'][0], exposure_removed=er_, destroyed_pct=r_['destroyed_pct'][0],
                      liq_avoided=r_['liq_avoided'][0], half_lost=r_['half_lost'][0], net_vs_base=r_['net_vs_base_musd'],
                      saved_per_clipped=saved / nc_ if nc_ > 1e-4 else np.nan, saved_per_exposure=saved / er_ if er_ > 1e-4 else np.nan))
front.sort(key=lambda d: d['notional_clipped'])
for f_ in front:
    spc = '-' if np.isnan(f_['saved_per_clipped']) else f"{f_['saved_per_clipped']:.2f}"
    spe = '-' if np.isnan(f_['saved_per_exposure']) else f"{f_['saved_per_exposure']:.2f}"
    md.append(f"| {f_['label']} | {f_['notional_clipped']:.1%} | {f_['orders_cut']:.1%} | {f_['exposure_removed']:.1%} | {f_['destroyed_pct']:.1%} | {f_['liq_avoided']:.1%} | "
              f"{f_['half_lost']:.1%} | {f_['net_vs_base']:+.1f} | {spc} | {spe} |")
R['frontier'] = front

# ---------- D. paired differences against R0 ----------
md.append('\n## D. Paired differences against R0 (points; same trader draws)\n')
md.append('| Arm | Destroyed, % of R0 [CI] | Liq. events, % of R0 [CI] | Episodes with a liq. [CI] | Episodes losing >= 50% [CI] | Mean share destroyed [CI] | Net PnL $M [CI] |\n|---|---|---|---|---|---|---|')
pairs = {}
P0 = R0.posted.to_numpy()
share0 = np.where(P0 > 0, D0 / np.where(P0 > 0, P0, 1), 0.0)
half0 = ((D0 >= 0.5 * P0) & (P0 > 0)).astype(float)
net0 = R0.ledger_net.to_numpy()
for arm in ORDER + BRACKET:
    if arm not in arms or arm == 'R0_as_traded':
        continue
    a = arms[arm]
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    net = a.ledger_net.to_numpy()
    pairs[arm] = dict(destroyed=ci(lambda x: (x @ (D - D0)) / (x @ D0)), liq=ci(lambda x: (x @ (Lq - L0)) / (x @ L0)),
                      episodes_with_liq=ci(lambda x: (x @ ((Lq > 0).astype(float) - (L0 > 0))) / x.sum()),
                      half=ci(lambda x: (x @ (half - half0)) / x.sum()), share=ci(lambda x: (x @ (share - share0)) / x.sum()),
                      net=ci(lambda x: (x @ (net - net0)) / 1e6))
    p_ = pairs[arm]
    if arm in ORDER:
        md.append(f"| {LABEL[arm]} | {fmt(*p_['destroyed'], f='{:+.1%}')} | {fmt(*p_['liq'], f='{:+.1%}')} | {fmt(*p_['episodes_with_liq'], f='{:+.1%}')} | "
                  f"{fmt(*p_['half'], f='{:+.1%}')} | {fmt(*p_['share'], f='{:+.1%}')} | {fmt(*p_['net'], f='{:+.1f}')} |")
R['paired_vs_R0'] = pairs

# ---------- E. entry sizing versus later action ----------
md.append('\n## E. Entry sizing (R2) against later action (R1, R3, R4)\n')
md.append('Destroyed on legs the venue liquidated, and what each family removes of it; interference as notional clipped (gates) or exposure removed (monitors and stops).\n')
md.append('| Arm | Destroyed on liquidated legs $M | Liquidated collateral $M | Liq. avoided | Destroyed, % of R0 | Notional clipped | Exposure removed | Net PnL vs R0 $M |\n|---|---|---|---|---|---|---|---|')
for arm in ['R0_as_traded', 'R2_leg_N20', 'R2_leg_N10', 'R2_leg_N5', 'R2_acct_N10', 'R3_g75', 'R3_g50', 'R1_leg_f50', 'R1_leg_f25', 'R4_m2_15', 'R4_m5_15', 'R4_m5_120',
            'R7a_N10_g50_f50', 'R7b_N20_m5_15', 'R5_first_book', 'R6_chance', 'R8_declared_stop', 'R8_declared_stop_cppi1']:
    if arm not in res:
        continue
    r_ = res[arm]
    md.append(f"| {LABEL[arm]} | {r_['destroyed_on_liq_musd']:.1f} | {r_['liq_coll_musd']:.1f} | {r_['liq_avoided'][0]:.1%} | {r_['destroyed_pct'][0]:.1%} | "
              f"{r_['notional_clipped'][0]:.1%} | {r_['exposure_removed'][0]:.1%} | {r_['net_vs_base_musd']:+.1f} |")
# chance control against R2 10x at matched cuts
if 'R6_chance' in res and 'R2_leg_N10' in res:
    a, b = arms['R2_leg_N10'], arms['R6_chance']
    Da, Db_ = a.destroyed.to_numpy(), b.destroyed.to_numpy()
    La, Lb_ = a.liq_events.to_numpy(), b.liq_events.to_numpy()
    R['r2_vs_chance'] = dict(destroyed=ci(lambda x: (x @ (Da - Db_)) / (x @ D0)), liq=ci(lambda x: (x @ (La - Lb_)) / (x @ L0)),
                             notional_clipped_r2=res['R2_leg_N10']['notional_clipped'][0], notional_clipped_chance=res['R6_chance']['notional_clipped'][0],
                             orders_cut_r2=res['R2_leg_N10']['orders_cut'][0], orders_cut_chance=res['R6_chance']['orders_cut'][0])
    md.append(f"\nR2 10x against chance cuts at its rate and tenths ({R.get('chance_seeds', 0)} seeds): destroyed {fmt(*R['r2_vs_chance']['destroyed'], f='{:+.1%}')} of R0, "
              f"liquidation events {fmt(*R['r2_vs_chance']['liq'], f='{:+.1%}')} of R0, at orders cut {R['r2_vs_chance']['orders_cut_r2']:.1%} vs {R['r2_vs_chance']['orders_cut_chance']:.1%} "
              f"and notional clipped {R['r2_vs_chance']['notional_clipped_r2']:.1%} vs {R['r2_vs_chance']['notional_clipped_chance']:.1%}.")

# ---------- F. brackets and sensitivities ----------
md.append('\n## F. Bracket: posted collateral scales with the admitted size\n')
md.append('| Arm | Collateral posted | Destroyed $M | % of R0 | Liq. avoided | Episodes losing >= 50% | Orders cut | Notional clipped | Posted $M |\n|---|---|---|---|---|---|---|---|---|')
for arm in ['R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20', 'R2_leg_N50', 'R7a_N10_g50_f50', 'R7b_N20_m5_15']:
    for suffix, lab in (('', 'same (main)'), ('_scaled', 'scaled')):
        key = arm + suffix
        if key in res:
            r_ = res[key]
            md.append(f"| {LABEL[arm]} | {lab} | {r_['destroyed_musd'][0]:.1f} | {r_['destroyed_pct'][0]:.1%} | {r_['liq_avoided'][0]:.1%} | {r_['half_lost'][0]:.1%} | "
                      f"{r_['orders_cut'][0]:.1%} | {r_['notional_clipped'][0]:.1%} | {r_['posted_musd']:.1f} |")
if opens is not None:
    md.append('\n## G. Sensitivity: venue check at the minute open instead of the minute\'s adverse extreme (first 20 shards)\n')
    oarms = {arm: g.drop(columns=['arm']) for arm, g in opens.groupby('arm', sort=False)}
    sub = pd.MultiIndex.from_frame(oarms['R0_as_traded_open'][['account', 'episode']])
    idx = pos.loc[sub].to_numpy()
    ws, Ws = w[idx], W[:, idx]
    base_o = oarms['R0_as_traded_open'].set_index(['account', 'episode']).loc[sub].reset_index()
    base_h = R0.iloc[idx].reset_index(drop=True)
    sens = {}
    md.append('| Arm | Price | Destroyed $M | % of its as traded | Liq. events / episode | Liq. avoided | Orders cut | Notional clipped | Exposure removed |\n|---|---|---|---|---|---|---|---|---|')
    for oarm in oarms:
        harm = oarm[:-len('_open')]
        ao = oarms[oarm].set_index(['account', 'episode']).loc[sub].reset_index()
        mo = measures(ao, base_o, ws, Ws)
        mh = measures(arms[harm].iloc[idx].reset_index(drop=True), base_h, ws, Ws)
        sens[harm] = dict(open=mo, hl=mh)
        for lab, m_ in (('extreme (primary)', mh), ('open', mo)):
            md.append(f"| {LABEL[harm]} | {lab} | {m_['destroyed_musd'][0]:.2f} | {m_['destroyed_pct'][0]:.1%} | {m_['liq_per_episode'][0]:.4f} | {m_['liq_avoided'][0]:.1%} | "
                      f"{m_['orders_cut'][0]:.1%} | {m_['notional_clipped'][0]:.1%} | {m_['exposure_removed'][0]:.1%} |")
    R['open_sensitivity'] = dict(shards=20, episodes=int(len(idx)), arms=sens)

open(f'{HERE}/verify/tables_fixed.md', 'w').write('\n'.join(md) + '\n')
json.dump(R, open(f'{HERE}/verify/results_fixed.json', 'w'), indent=1, default=float)

# ---------- paper.json (compact headline numbers; everything else is in results.json) ----------
HEAD = ['R0_as_traded', 'R0r_recorded', 'R1_leg_f50', 'R1_leg_f25', 'R1_acct_phi25', 'R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20', 'R2_leg_N50',
        'R3_g75', 'R3_g50', 'R4_m2_15', 'R4_m5_15', 'R4_m5_120', 'R5_first_book', 'R6_chance', 'R7a_N10_g50_f50', 'R7b_N20_m5_15',
        'R8_declared_stop', 'R8_declared_stop_cppi1', 'R2_leg_N10_scaled']
r3 = lambda v: round(float(v), 4)
cic = lambda c: [r3(c[0]), r3(c[1])]
e = rep['engine (this experiment)']
paper = dict(
    scope='development H2 2024, 53,701 episodes, 29,672 traders; weights min(1, 10 / trader episodes); 95% trader bootstrap, 200 draws',
    engine=dict(ledger_destroyed_musd=r3(val['ledger_destroyed_musd'][0]), r0r_recorded_destroyed_musd=r3(val['r0r_destroyed_musd'][0]),
                r0_simulated_destroyed_musd=r3(val['r0_destroyed_musd'][0]), r0_simulated_destroyed_ci=cic(val['r0_destroyed_musd'][1]),
                r0_over_ledger=r3(val['r0_destroyed_over_ledger'][0]), r0_over_ledger_ci=cic(val['r0_destroyed_over_ledger'][1]),
                reproduction=dict(within5=r3(e['within5']), within60=r3(e['within60'][0]), within60_ci=cic(e['within60'][1]), early=r3(e['early']),
                                  late_or_never=r3(e['late_or_never']), false_share=r3(e['false_share']), precision=r3(e['precision'])),
                same_minute_as_legs_simulate=f"{agree['same_minute']} of {agree['both_fire']}",
                liq_events_per_episode=r3(val['r0_liq_events_per_episode'][0]), recorded_per_episode=r3(val['recorded_liq_per_episode']),
                episodes_with_liq=r3(val['r0_episodes_with_liq'][0]), recorded_episodes_with_liq=r3(val['recorded_episodes_with_liq']),
                difference_decomposition_musd={k: r3(v['diff_musd']) if 'diff_musd' in v else r3(v['engine_musd']) for k, v in dec.items()}),
    arms={arm: dict(label=LABEL[arm], destroyed_musd=r3(res[arm]['destroyed_musd'][0]), destroyed_pct_of_R0=r3(res[arm]['destroyed_pct'][0]),
                    destroyed_pct_ci=cic(res[arm]['destroyed_pct'][1]), liq_avoided=r3(res[arm]['liq_avoided'][0]), liq_avoided_ci=cic(res[arm]['liq_avoided'][1]),
                    episodes_with_liq=r3(res[arm]['episodes_with_liq'][0]), half_lost=r3(res[arm]['half_lost'][0]), mean_share=r3(res[arm]['mean_share'][0]),
                    orders_cut=r3(res[arm]['orders_cut'][0]), notional_clipped=r3(res[arm]['notional_clipped'][0]), stopped=r3(res[arm]['stopped']),
                    episodes_policy_closed=r3(res[arm]['episodes_policy_closed']), episodes_trimmed=r3(res[arm]['episodes_trimmed']),
                    exposure_removed=r3(res[arm]['exposure_removed'][0]), net_vs_R0_musd=r3(res[arm]['net_vs_base_musd']),
                    net_vs_R0_ci=cic(pairs[arm]['net'][1]) if arm in pairs else None)
          for arm in HEAD if arm in res},
    r2_10x_vs_chance=R.get('r2_vs_chance'),
    open_sensitivity={k: dict(destroyed_pct_hl=r3(v['hl']['destroyed_pct'][0]), destroyed_pct_open=r3(v['open']['destroyed_pct'][0]),
                              liq_avoided_hl=r3(v['hl']['liq_avoided'][0]), liq_avoided_open=r3(v['open']['liq_avoided'][0]))
                      for k, v in R.get('open_sensitivity', {}).get('arms', {}).items()},
)
json.dump(paper, open(f'{HERE}/verify/paper_fixed.json', 'w'), indent=1, default=float)
print('\n'.join(md))
