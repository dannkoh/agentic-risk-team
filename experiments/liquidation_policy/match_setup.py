"""Phase 2 set-up: the chance and oracle controls matched to G1 at three of its thresholds.

Weights: w = min(1, 10 / the trader's test-quarter episodes). For a G1 arm, its orders cut is the weighted share
rho = sum w x cut orders / sum w x increase orders (R0). Chance: cut each order with probability rho, keeping a tenth
drawn from G1's own kept tenths among its cut orders (weighted by episode weight); 5 seeds. Oracle: refuse (fraction 0)
an order whose leg lifetime the R0 venue rule liquidates within 24 h of the order (probe label liq24_sim), with
probability q = min(1, rho / pi), pi = the weighted share of increase orders that are positive; 5 seeds when q < 1.
Second oracle (oracle_ep): the same with orders whose leg lifetime R0 liquidates at any later time in the episode
(a larger positive set, for cut rates above pi).

python -B match_setup.py g1_q0.1 g1_q0.22 g1_q0.45   -> work/match.json
"""
import glob
import json
import pickle
import sys

import numpy as np
import pandas as pd

from policy_lib import GRID, WORK


def main(chosen):
    arms = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'arm', 'cut_orders', 'increase_orders'])
                      for p in sorted(glob.glob(f'{WORK}/arms_main-*.parquet'))], ignore_index=True)
    r0 = arms[arms.arm == 'R0'].set_index(['account', 'episode'])
    n = r0.reset_index().groupby('account').episode.transform('size').to_numpy()
    w = pd.Series(np.minimum(1.0, 10.0 / n), index=r0.index)
    inc = float((w * r0.increase_orders).sum())
    kept = {}
    for p in sorted(glob.glob(f'{WORK}/kept-*.pkl')):
        for arm, lst in pickle.load(open(p, 'rb')).items():
            kept.setdefault(arm, []).extend(lst)
    probe = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'item', 't', 't_liq_sim', 'liq24_sim']) for p in sorted(glob.glob(f'{WORK}/probe-*.parquet'))])
    probe['liq_ep_sim'] = np.isfinite(probe.t_liq_sim) & (probe.t_liq_sim >= probe.t)
    pw = w.reindex(pd.MultiIndex.from_frame(probe[['account', 'episode']])).to_numpy()
    pi = float((pw * probe.liq24_sim.to_numpy()).sum() / inc)
    pi_ep = float((pw * probe.liq_ep_sim.to_numpy()).sum() / inc)
    pos = probe[probe.liq24_sim]
    positives = {f'{a}|{e}': [int(i) for i in g.item] for (a, e), g in pos.groupby(['account', 'episode'])}
    pos_ep = probe[probe.liq_ep_sim]
    positives_ep = {f'{a}|{e}': [int(i) for i in g.item] for (a, e), g in pos_ep.groupby(['account', 'episode'])}
    table = []
    for arm in sorted(a for a in arms.arm.unique() if a.startswith('g1_q')):
        g = arms[arms.arm == arm].set_index(['account', 'episode']).reindex(r0.index)
        table.append((arm, float((w * g.cut_orders).sum() / inc)))
    print('G1 weighted orders cut:', [(a, round(r, 4)) for a, r in table], ' positives share pi', round(pi, 4))
    levels = []
    rates = dict(table)
    for arm in chosen:
        vals, wts = [], []
        for a, e, ks in kept[arm]:
            ww = float(w.loc[(a, e)])
            for k in ks:
                if k < 1:
                    vals.append(k)
                    wts.append(ww)
        vals, wts = np.array(vals), np.array(wts)
        values = GRID[1:]
        probs = np.array([wts[np.isclose(vals, v)].sum() for v in values])
        probs = probs / probs.sum()
        q = min(1.0, rates[arm] / pi)
        q_ep = min(1.0, rates[arm] / pi_ep)
        levels.append(dict(arm=arm, rate=rates[arm], values=[float(v) for v in values], probabilities=[float(x) for x in probs],
                           oracle_q=q, oracle_seeds=5 if q < 1 else 1, oracle_ep_q=q_ep, oracle_ep_seeds=5 if q_ep < 1 else 1))
        print(arm, 'rate', round(rates[arm], 4), 'tenths', dict(zip(np.round(values, 1), np.round(probs, 3))), 'oracle q', round(q, 3), 'oracle_ep q', round(q_ep, 3))
    print('pi_ep', round(pi_ep, 4))
    json.dump(dict(levels=levels, seeds=5, pi=pi, pi_ep=pi_ep, positives=positives, positives_ep=positives_ep, g1_rates=rates), open(f'{WORK}/match.json', 'w'))


if __name__ == '__main__':
    main(sys.argv[1:])
