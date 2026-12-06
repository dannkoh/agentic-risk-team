"""Tables 4, 5 and 6 of the midterm report, once per training-data size, from the outputs of job_tables.sbatch.

Table 4 (rules). Every episode that starts on or after the scale's first training day and ends by 2025-01-01 (1x: the
development half-year from 2024-07-01, as in the report). Same measures and conventions as
liquidation_engine/verify/analyze_fixed.py: weights w = min(1, 10 / the trader's episodes in that window), 95% intervals
from 200 whole-trader draws (seed 0); random refusal is matched to the 10x cap's rate and tenths over the same window
and averaged over its 10 seeds.

Table 5 (model). The scale's models scored on the scoring-quarter decisions (identical rows at every scale): weighted
AUROC, log loss and Brier; Brier skill over the recalibrated barrier probability and over the position-only logistic
regression with 95% intervals from 200 paired whole-trader draws (seed 0); AUROC on the fixed-position label. The
barrier-and-stop-flag row refits liquidation_stops/verify/rule_ci.py's two-input logistic on the scale's training rows.

Table 6 (policy). The 19,421-style scoring-quarter replay (same episodes at every scale), point estimates as in the
report: the tree gate at its thresholds for 10%, 22% and 30% of training decisions; every other gate and the 14-cap
leverage frontier interpolated piecewise-linearly to the tree gate's share of orders refused; random refusal and
perfect foresight replayed at the tree gate's own rate; the lower block matched to the tree gate with the trim.

python -B tables.py --root <OUT> --scales 1 2 5 [--rc-work <dir>] -> <OUT>/tables/tables.md, tables.json
"""
import argparse
import glob
import json
import os
import pickle

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.special import logit
from sklearn.linear_model import LogisticRegression

DRAWS = 200
DAY = 86_400_000
SPLIT = 1727740800000   # 2024-10-01
RULE_ROWS = [('R0_as_traded', 'No-intervention replay'), ('R2_leg_N5', 'Leverage cap at 5x'), ('R2_leg_N10', 'Leverage cap at 10x'),
             ('R2_leg_N20', 'Leverage cap at 20x'), ('R2_leg_N50', 'Leverage cap at 50x'), ('R1_leg_f50', 'Exit threshold f = 50%'),
             ('R4_m5_15', 'Trim every 15 min'), ('R4_m5_120', 'Trim every 120 min'), ('R7b_N20_m5_15', 'Leverage cap at 20x and trim'),
             ('R1_acct_phi25', 'Account stop at 0.25K'), ('R8_declared_stop', "Proposal's loss-budget stop"),
             ('R6_chance', "Random refusal at the 10x cap's rate")]
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
PAPER = ['0.1', '0.22', '0.3']
DENSE_CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]


def read(pattern, cols=None):
    files = sorted(glob.glob(pattern))
    assert files, pattern
    # a shard with no episodes in the window is written with no columns
    return pd.concat([pd.read_parquet(p, columns=cols) for p in files if pq.read_metadata(p).num_rows], ignore_index=True)


def trader_draws(codes, n, seed=0):
    rng = np.random.default_rng(seed)
    return np.stack([np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(DRAWS)])[:, codes]


def ci(v):
    return [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]


# ---------------------------------------------------------------- Table 4
def table4(rules_dir, chance_dir, from_ms):
    cols = ['account', 'episode', 'arm', 'seed', 'start_ms', 'destroyed', 'posted', 'liq_events', 'increase_orders', 'cut_orders',
            'increase_notional', 'cut_notional', 'exposure']
    a = read(f'{rules_dir}/arms_rules-*.parquet', cols)
    a = a[a.start_ms >= from_ms]
    ch = read(f'{chance_dir}/arms_chance-*.parquet', cols)
    ch = ch[ch.start_ms >= from_ms].groupby(['account', 'episode'], sort=False)[cols[5:]].mean().reset_index().assign(arm='R6_chance')
    a = pd.concat([a, ch], ignore_index=True)
    base = a[a.arm == 'R0_as_traded'].sort_values(['account', 'episode']).reset_index(drop=True)
    key = pd.MultiIndex.from_frame(base[['account', 'episode']])
    acc, code = np.unique(base.account, return_inverse=True)
    w = np.minimum(1.0, 10 / np.bincount(code)[code])
    X = np.vstack([w[None], trader_draws(code, len(acc)) * w])
    get = lambda arm: a[a.arm == arm].set_index(['account', 'episode']).reindex(key)
    D0, L0, I0, N0, E0 = (base[c].to_numpy(float) for c in ('destroyed', 'liq_events', 'increase_orders', 'increase_notional', 'exposure'))
    out = dict(episodes=int(len(base)), traders=int(len(acc)), r0_destroyed_musd=float(w @ D0 / 1e6), rows={})
    for arm, label in RULE_ROWS:
        g = get(arm)
        assert g.destroyed.notna().all(), arm
        D, P, L = g.destroyed.to_numpy(float), g.posted.to_numpy(float), g.liq_events.to_numpy(float)
        liq, coll = 1 - X @ L / (X @ L0), X @ D / (X @ D0)
        out['rows'][arm] = dict(label=label, liq_avoided=float(liq[0]), liq_ci=ci(liq[1:]), coll_lost=float(coll[0]), coll_ci=ci(coll[1:]),
                                half_lost=float(w @ ((D >= 0.5 * P) & (P > 0)) / w.sum()),
                                orders_refused=float(w @ g.cut_orders.to_numpy(float) / (w @ I0)),
                                notional_refused=float(w @ g.cut_notional.to_numpy(float) / (w @ N0)),
                                exposure_removed=float(1 - w @ g.exposure.to_numpy(float) / (w @ E0)))
    return out


# ---------------------------------------------------------------- Table 5
def wmetrics(y, p, W):
    """Weighted AUROC (ties half), log loss and Brier for each weight row of W."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br = (p - y) ** 2
    out = []
    for w in W:
        pos, neg = np.bincount(inv, w * y, len(u)), np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        out.append(((pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()), (w * ll).sum() / w.sum(), (w * br).sum() / w.sum()))
    return np.array(out)


def table5(hz_work, stops_work, frozen_work, s):
    ph = pd.read_parquet(f'{hz_work}/preds_test_scale{s}.parquet')
    po = pd.read_parquet(f'{stops_work}/preds_test_scale{s}.parquet')
    key = ['decision_id', 'leg_id']
    assert (ph[key].to_numpy() == po[key].to_numpy()).all(), 'hazard and stops test rows differ'
    for c in ('p_y24_A_logistic', 'p_y24_A+S+T_hgb', 'p_y24_A+S+T_logistic'):
        assert np.allclose(ph[c], po[c], atol=1e-9), f'{c}: stops copy differs from the hazard fit'
    # barrier probability + stop flag (liquidation_stops/verify/rule_ci.py), fitted on this scale's training rows
    r = pd.read_parquet(f'{stops_work}/rows.parquet', columns=['period', 'start_ms', 'w', 'y24', 'p_arith', 'o_sl_before_liq', 'decision_id', 'leg_id'])
    start = pickle.load(open(f'{hz_work}/models_scale{s}.pkl', 'rb'))['train_start_ms']
    tr, te = ((r.period == 'train') & (r.start_ms >= start)).to_numpy(), (r.period == 'test').to_numpy()
    assert (r.decision_id[te].to_numpy() == ph.decision_id.to_numpy()).all()
    Xr = np.column_stack([logit(np.clip(r.p_arith.to_numpy(), 1e-6, 1 - 1e-6)), r.o_sl_before_liq.fillna(0).to_numpy()])
    rule = LogisticRegression(C=1e6, max_iter=2000).fit(Xr[tr], r.y24.to_numpy()[tr], sample_weight=r.w.to_numpy()[tr])
    P = {'raw': ph.p_arith.to_numpy(), 'cal': ph['p_y24_arith_cal_logistic'].to_numpy(), 'A_lr': ph['p_y24_A_logistic'].to_numpy(),
         'A_hgb': ph['p_y24_A_hgb'].to_numpy(), 'AS_hgb': ph['p_y24_A+S_hgb'].to_numpy(), 'AST_hgb': ph['p_y24_A+S+T_hgb'].to_numpy(),
         'AST_lr': ph['p_y24_A+S+T_logistic'].to_numpy(), 'rule': rule.predict_proba(Xr[te])[:, 1],
         'AO_lr': po['p_y24_A+O_logistic'].to_numpy(), 'ASTO_hgb': po['p_y24_A+S+T+O_hgb'].to_numpy(),
         'ASTO_lr': po['p_y24_A+S+T+O_logistic'].to_numpy()}
    y, w = ph.y24.to_numpy(float), ph.w.to_numpy(float)
    acc, code = np.unique(ph.account, return_inverse=True)
    W = np.vstack([w[None], trader_draws(code, len(acc)) * w])
    M = {k: wmetrics(y, v, W) for k, v in P.items()}
    fz = pd.read_parquet(f'{frozen_work}/frozen_labels.parquet', columns=key + ['y_frozen24'])
    yf = ph[key].merge(fz, on=key, how='left', validate='1:1').y_frozen24.to_numpy(float)
    ok = np.isfinite(yf)
    out = dict(train_start=str(pd.Timestamp(start, unit='ms', tz='UTC').date()), test_rows=int(len(ph)), frozen_missing=int((~ok).sum()),
               base_rate=float(w @ y / w.sum()), rule_coef=[float(c) for c in rule.coef_[0]], rows={})
    for k in P:
        m = M[k]
        sk = lambda ref: (1 - m[:, 2] / M[ref][:, 2])
        row = dict(auroc=float(m[0, 0]), logloss=float(m[0, 1]), brier=float(m[0, 2]))
        if k != 'raw':
            v = sk('cal')
            row.update(skill_barrier=float(v[0]), skill_barrier_ci=ci(v[1:]))
        if k not in ('raw', 'cal', 'A_hgb', 'AS_hgb'):
            v = sk('A_lr')
            row.update(skill_pos=float(v[0]), skill_pos_ci=ci(v[1:]))
        if k in ('raw', 'cal', 'A_lr', 'A_hgb', 'AS_hgb', 'AST_hgb', 'AST_lr'):
            row['auroc_fixed'] = float(wmetrics(yf[ok], P[k][ok], w[None, ok])[0, 0])
        out['rows'][k] = row
    return out


# ---------------------------------------------------------------- Table 6
def table6(base_dir, gates_dir):
    cols = ['account', 'episode', 'arm', 'seed', 'destroyed', 'liq_events', 'increase_orders', 'cut_orders', 'increase_notional', 'cut_notional']
    a = pd.concat([read(f'{base_dir}/arms_base-*.parquet', cols), read(f'{gates_dir}/arms_gates-*.parquet', cols),
                   read(f'{gates_dir}/arms_match-*.parquet', cols)], ignore_index=True)
    R0 = a[a.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
    key = pd.MultiIndex.from_frame(R0[['account', 'episode']])
    acc, code = np.unique(R0.account, return_inverse=True)
    w = np.minimum(1.0, 10 / np.bincount(code)[code])
    L0, D0, I0, N0 = (R0[c].to_numpy(float) for c in ('liq_events', 'destroyed', 'increase_orders', 'increase_notional'))
    S = {}
    for arm, g in a.groupby('arm', sort=False):
        g = g.groupby(['account', 'episode'], sort=False)[cols[4:]].mean().reindex(key)
        assert g.destroyed.notna().all(), arm
        S[arm] = dict(liq=1 - w @ g.liq_events.to_numpy() / (w @ L0), coll=w @ g.destroyed.to_numpy() / (w @ D0),
                      orders=w @ g.cut_orders.to_numpy() / (w @ I0), notional=w @ g.cut_notional.to_numpy() / (w @ N0))
    fam = {'cap': ['R0'] + [f'cap_N{N}' for N in DENSE_CAPS], 'capmon': ['mon_m5_15'] + [f'capmon_N{N}' for N in DENSE_CAPS]}
    for g in ('g1', 'g2', 'g3', 'g4'):
        fam[g] = ['R0'] + [f'{g}_q{q}' for q in LEVELS]
    for g in ('g1mon', 'g3mon'):
        fam[g] = ['mon_m5_15'] + [f'{g}_q{q}' for q in LEVELS]

    def interp(f, x):
        xs = np.array([S[a]['orders'] for a in fam[f]])
        o = np.argsort(xs, kind='stable')
        if not xs.min() - 1e-9 <= x <= xs.max() + 1e-9:
            return None
        return {m: float(np.interp(x, xs[o], np.array([S[a][m] for a in fam[f]])[o])) for m in ('liq', 'coll', 'notional')}

    pick = lambda arm: {m: float(S[arm][m]) for m in ('liq', 'coll', 'notional')}
    top, low = [], []
    for q in PAPER:
        x = S[f'g1_q{q}']['orders']
        lv = dict(orders=float(x), rows={'Tree gate': pick(f'g1_q{q}'), 'Barrier gate': interp('g3', x), 'Position-only gate': interp('g2', x),
                                         'Logistic gate': interp('g4', x), 'Leverage cap': interp('cap', x),
                                         'Random refusal': pick(f'chance_g1_q{q}')})
        if f'oracle_g1_q{q}' in S:
            lv['rows']['Perfect-foresight bound'] = pick(f'oracle_g1_q{q}')
        top.append(lv)
        xm = S[f'g1mon_q{q}']['orders']
        low.append(dict(orders=float(xm), rows={'Tree gate and trim': pick(f'g1mon_q{q}'), 'Barrier gate and trim': interp('g3mon', xm),
                                                'Leverage cap and trim': interp('capmon', xm)}))
    return dict(episodes=int(len(R0)), traders=int(len(acc)), r0_destroyed_musd=float(w @ D0 / 1e6),
                liq_per_episode=float(w @ L0 / w.sum()), top=top, trim=pick('mon_m5_15'), lower=low)


# ---------------------------------------------------------------- markdown
def pct(v, k=1):
    return '–' if v is None else f'{100 * v:.{k}f}'


def md4(t, s, start):
    L = [f'### Table 4 at {s}x: rules over the {t["episodes"]:,} episodes starting {start} .. 2024-12-31 ({t["traders"]:,} traders), '
         f'collateral lost as a share of the no-intervention ${t["r0_destroyed_musd"]:.1f}M', '',
         '| Policy | Liquidations avoided | Collateral lost | Episodes losing >=50% | Orders refused | Notional refused | Exposure removed |',
         '|---|---|---|---|---|---|---|']
    for arm, r in t['rows'].items():
        if arm == 'R0_as_traded':
            L.append(f"| {r['label']} | 0 | 100 | {pct(r['half_lost'])} | 0 | 0 | 0 |")
            continue
        L.append(f"| {r['label']} | {pct(r['liq_avoided'])} [{pct(r['liq_ci'][0])}, {pct(r['liq_ci'][1])}] | {pct(r['coll_lost'])} "
                 f"[{pct(r['coll_ci'][0])}, {pct(r['coll_ci'][1])}] | {pct(r['half_lost'])} | {pct(r['orders_refused'])} | "
                 f"{pct(r['notional_refused'])} | {pct(r['exposure_removed'])} |")
    return L


NAMES5 = [('raw', 'Barrier probability, raw', 'd, sigma'), ('cal', 'Barrier probability, recalibrated', 'd, sigma'),
          ('A_lr', 'Logistic regression (position-only gate)', 'Pos'), ('A_hgb', 'Trees', 'Pos'), ('AS_hgb', 'Trees', 'Pos, Acct'),
          ('AST_hgb', 'Trees (tree gate)', 'Pos, Acct, Hist'), ('AST_lr', 'Logistic regression (logistic gate)', 'Pos, Acct, Hist'),
          ('rule', 'Recalibrated barrier probability and stop flag', 'd, sigma, stop flag'), ('AO_lr', 'Logistic regression', 'Pos, Rest'),
          ('ASTO_hgb', 'Trees', 'Pos, Acct, Hist, Rest'), ('ASTO_lr', 'Logistic regression', 'Pos, Acct, Hist, Rest')]


def md5(t, s):
    sk = lambda r, k: '–' if k not in r else f"{100 * r[k]:.1f} [{100 * r[k + '_ci'][0]:.1f}, {100 * r[k + '_ci'][1]:.1f}]"
    L = [f'### Table 5 at {s}x: the liquidation model on {t["test_rows"]:,} scoring-quarter decisions (training episodes from {t["train_start"]})', '',
         '| Model | Inputs | AUROC | Log loss | Brier | Skill over barrier | Skill over position-only | Fixed-position AUROC |',
         '|---|---|---|---|---|---|---|---|']
    for k, name, inp in NAMES5:
        r = t['rows'][k]
        fx = f"{r['auroc_fixed']:.3f}" if 'auroc_fixed' in r else '–'
        zero_b = '0' if k == 'cal' else sk(r, 'skill_barrier')
        zero_p = '0' if k == 'A_lr' else sk(r, 'skill_pos')
        L.append(f"| {name} | {inp} | {r['auroc']:.3f} | {r['logloss']:.3f} | {r['brier']:.4f} | {zero_b} | {zero_p} | {fx} |")
    return L


def md6(t, s):
    L = [f'### Table 6 at {s}x: gates and rules on the {t["episodes"]:,} scoring-quarter episodes at equal shares of increase orders refused, '
         f'in % of the no-intervention replay (${t["r0_destroyed_musd"]:.1f}M lost, {t["liq_per_episode"]:.2f} liquidations per episode)', '']
    head = ' | '.join(f'{100 * lv["orders"]:.0f}% refused: Liq. avoided | Coll. lost | Notl. refused' for lv in t['top'])
    L += [f'| Policy | {head} |', '|---' * 10 + '|']
    names = ['Tree gate', 'Barrier gate', 'Position-only gate', 'Logistic gate', 'Leverage cap', 'Random refusal', 'Perfect-foresight bound']
    for n in names:
        cells = []
        for lv in t['top']:
            r = lv['rows'].get(n)
            cells += [pct(r['liq']), pct(r['coll']), pct(r['notional'])] if r else ['', '', '']
        L.append(f'| {n} | ' + ' | '.join(cells) + ' |')
    tr = t['trim']
    L.append(f"| Trim alone, no order refused | {pct(tr['liq'])} | {pct(tr['coll'])} | 0 | | | | | | |")
    head = ' | '.join(f'{100 * lv["orders"]:.0f}% refused: Liq. avoided | Coll. lost | Notl. refused' for lv in t['lower'])
    L += ['', f'| With the trim | {head} |', '|---' * 10 + '|']
    for n in ['Tree gate and trim', 'Barrier gate and trim', 'Leverage cap and trim']:
        cells = []
        for lv in t['lower']:
            r = lv['rows'][n]
            cells += [pct(r['liq']), pct(r['coll']), pct(r['notional'])] if r else ['', '', '']
        L.append(f'| {n} | ' + ' | '.join(cells) + ' |')
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--scales', nargs='+', default=['1', '2', '5'])
    a = ap.parse_args()
    R = a.root
    out = f'{R}/tables'
    os.makedirs(out, exist_ok=True)
    res, L = {}, ['# Tables 4, 5 and 6 at each training-data size', '']
    for s in a.scales:
        start_ms = pickle.load(open(f'{R}/hazard/models_scale{s}.pkl', 'rb'))['train_start_ms']
        from_ms = 1719792000000 if float(s) == 1 else start_ms      # 1x: the report's development half-year
        start = str(pd.Timestamp(from_ms, unit='ms', tz='UTC').date())
        t4 = table4(f'{R}/replay/rules', f'{R}/replay/scale{s}', from_ms)
        t5 = table5(f'{R}/hazard', f'{R}/stops/work', f'{R}/frozen', s)
        t6 = table6(f'{R}/replay/base', f'{R}/replay/scale{s}')
        res[s] = dict(table4=t4, table5=t5, table6=t6, window_start=start)
        L += [f'## {s}x training data', ''] + md4(t4, s, start) + [''] + md5(t5, s) + [''] + md6(t6, s) + ['']
    open(f'{out}/tables.md', 'w').write('\n'.join(L) + '\n')
    json.dump(res, open(f'{out}/tables.json', 'w'), indent=1)
    print('\n'.join(L))


if __name__ == '__main__':
    main()
