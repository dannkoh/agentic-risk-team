"""Chance controls for the cross-episode arms: is the harm they remove selected, or just less trading?

Blocking arms (d 72h, d 7d, e beta=0.1, bound): block the same number of episodes at random among episodes that are
not the trader's first development episode (no history-based rule can block a first episode), with the stop:
  within   each trader loses the same number of their own non-first episodes as under the rule, drawn at random
  global   the same total number, drawn at random across all traders' non-first episodes
Capital cap (c): the same capped/recorded ratios applied to random non-first episodes (chance_cap_replay.py).
Each control is averaged over seeds (50 for blocking, 10 for capping). The rule-minus-chance intervals resample
traders (200 draws, the same draws as chain.py) and average the chance arm over seeds within each draw.
Outputs: controls_tables.md, controls_results.json.
"""
import json
import numpy as np
import pandas as pd

import chain as C

SEEDS_BLOCK = 50
HERE = C.HERE
b, T, code, new = C.b, C.T, C.code, C.new
max_cap = b.groupby('trader', sort=False)['recorded_capital'].max().to_numpy()
eligible = np.flatnonzero(~new)
by_trader = pd.Series(eligible).groupby(code[eligible]).apply(np.array).to_dict()


def metric_vectors(t):
    """Trader-level vectors for the compared metrics."""
    u = (t.total_loss / t.med_cap).to_numpy()
    return dict(mean_loss_units=('mean', u), cvar_loss_units=('cvar', u), cvar_loss_usd=('cvar', t.total_loss.to_numpy()),
                mean_loss_usd=('mean', t.total_loss.to_numpy()), cvar_units_winsor2=('cvar', np.minimum(u, 2.0)),
                cvar_units_maxcap=('cvar', (t.total_loss / max_cap).to_numpy()),
                serial_heavy_share=('mean', t.serial_heavy.to_numpy().astype(float)),
                mean_net_units=('mean', (t.net_pnl / t.med_cap).to_numpy()))


def point(kind, x):
    return float(x.mean()) if kind == 'mean' else C.cvar_point(x)


def boot(kind, x):
    return C.boot_mean(x, C.K) if kind == 'mean' else C.boot_cvar(x, C.K)


def orders_cut(df):
    return float(C.w_ep @ df['cut_orders'] / (C.w_ep @ df['increases']))


def chance_blocked(rule_blocked, mode, seed):
    rng = np.random.default_rng([seed, 11])
    blocked = np.zeros(len(b), bool)
    if mode == 'global':
        blocked[rng.choice(eligible, size=int(rule_blocked.sum()), replace=False)] = True
    else:
        k = np.bincount(code[rule_blocked], minlength=T)
        for i in np.flatnonzero(k):
            blocked[rng.choice(by_trader[i], size=k[i], replace=False)] = True
    return C.blocked_arm(blocked)


def cap_arm(rows):
    df = b.copy()
    pos = pd.Series(np.arange(len(b)), index=pd.MultiIndex.from_arrays([b.trader, b.episode]))
    where = pos.loc[list(zip(rows.trader, rows.episode))].to_numpy()
    for col in ('capital', 'pnl', 'reached', 'liquidations', 'max_drawdown', 'increases', 'cut_orders'):
        df.loc[where, col] = rows[col].to_numpy()
    df['blocked'] = False
    return C.zero_blocked(df)


def compare(rule_df, chance_dfs):
    tr = C.trader_frame(rule_df)
    vr = metric_vectors(tr)
    vb = metric_vectors(C.TR[C.B_NAME])
    vc = [metric_vectors(C.trader_frame(d)) for d in chance_dfs]
    out = {}
    for k, (kind, x) in vr.items():
        base = point(kind, vb[k][1])
        rule = point(kind, x)
        ch = np.array([point(kind, v[k][1]) for v in vc])
        br, bc = boot(kind, x), np.mean([boot(kind, v[k][1]) for v in vc], axis=0)
        bb = boot(kind, vb[k][1])
        out[k] = dict(b=base, rule=rule, chance_mean=float(ch.mean()), chance_seed_range=[float(np.percentile(ch, 2.5)), float(np.percentile(ch, 97.5))],
                      rule_minus_b=rule - base, chance_minus_b=float(ch.mean()) - base,
                      rule_minus_chance=rule - float(ch.mean()), rule_minus_chance_ci=C.ci(br - bc),
                      chance_minus_b_ci=C.ci(bc - bb),
                      selected_share=(rule - float(ch.mean())) / (rule - base) if rule != base else None)
    out['orders_cut'] = dict(b=orders_cut(b), rule=orders_cut(rule_df), chance_mean=float(np.mean([orders_cut(d) for d in chance_dfs])))
    out['net_pnl_musd'] = dict(b=float(b.pnl.sum() / 1e6), rule=float(rule_df.pnl.sum() / 1e6),
                               chance_mean=float(np.mean([d.pnl.sum() for d in chance_dfs]) / 1e6))
    return out


RESULTS = {}
BLOCK_ARMS = ['d: stop + cool-off 72h after a blow-up', 'd: stop + cool-off 7d after a blow-up',
              'e: stop + 30-day loss budget β=0.1', 'bound: stop + no episode after the first blow-up']
for name in BLOCK_ARMS:
    rule = C.ARMS[name]
    rb = rule['blocked'].to_numpy(bool)
    for mode in ('within', 'global'):
        RESULTS[(name, mode)] = compare(rule, [chance_blocked(rb, mode, s) for s in range(SEEDS_BLOCK)])
        print(name, mode, 'done', flush=True)
cc = pd.read_parquet(f'{HERE}/chance_cap.parquet')
for mode in ('within', 'global'):
    dfs = [cap_arm(cc[(cc['mode'] == mode) & (cc.seed == s)]) for s in sorted(cc.seed.unique())]
    RESULTS[('c: stop + capital cap after a reach or a loss', mode)] = compare(C.ARMS['c: stop + capital cap after a reach or a loss'], dfs)
    print('cap', mode, 'done', flush=True)

json.dump({f'{k[0]} | {k[1]}': v for k, v in RESULTS.items()}, open(f'{HERE}/controls_results.json', 'w'), indent=1, default=float)

LABEL = dict(mean_loss_units='mean loss, × median capital', cvar_loss_units='CVaR95 loss, × median capital',
             cvar_loss_usd='CVaR95 loss, USD', mean_loss_usd='mean loss, USD', cvar_units_winsor2='CVaR95 loss, × median capital, winsorised at 2',
             cvar_units_maxcap='CVaR95 loss, × largest capital', serial_heavy_share='serial heavy-loss share',
             mean_net_units='mean net PnL, × median capital')
L = ['## Rule against matched chance (stop in every arm)', '',
     'Columns: the rule\'s change against b; the matched-chance change against b (mean over seeds); the rule minus chance with a '
     '95% trader-bootstrap interval; "selected share" = (rule − chance) / (rule − b), the part of the rule\'s effect that a random '
     'choice of the same number of episodes (or of the same capital cuts) does not give.', '']
for (name, mode), out in RESULTS.items():
    L += [f'### {name} — chance {mode} traders', '',
          '| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |', '|---|---|---|---|---|---|---|']
    for k, lab in LABEL.items():
        r = out[k]
        p = 0 if 'usd' in k else 4
        sel = '—' if r['selected_share'] is None else f"{r['selected_share']:.0%}"
        fm = (lambda v: f'{v:+.2%}') if k == 'serial_heavy_share' else (lambda v: f'{v:+,.{p}f}')
        L.append(f"| {lab} | {fm(r['b']).lstrip('+')} | {fm(r['rule']).lstrip('+')} | {fm(r['rule_minus_b'])} "
                 f"| {fm(r['chance_minus_b'])} [{fm(r['chance_minus_b_ci'][0])}, {fm(r['chance_minus_b_ci'][1])}] "
                 f"| {fm(r['rule_minus_chance'])} [{fm(r['rule_minus_chance_ci'][0])}, {fm(r['rule_minus_chance_ci'][1])}] | {sel} |")
    L.append(f"| orders cut (episode weights) | {out['orders_cut']['b']:.1%} | {out['orders_cut']['rule']:.1%} | | chance {out['orders_cut']['chance_mean']:.1%} | | |")
    L.append(f"| net PnL, $M | {out['net_pnl_musd']['b']:.2f} | {out['net_pnl_musd']['rule']:.2f} | | chance {out['net_pnl_musd']['chance_mean']:.2f} | | |")
    L.append('')
open(f'{HERE}/controls_tables.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L))
